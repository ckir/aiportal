"""What the owner reads and does about the translations into Greek.

As in `portrait_admin`: each function takes an open connection, a refusal is a `ValueError` with the
message to print, and each change is one short transaction. A change of state always writes
`changed_at`: a translation being made meanwhile sees from it that the owner has spoken.
"""

import json
import sqlite3
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from aiportal.db import from_db, to_db, transaction
from aiportal.newsroom import Newsroom
from aiportal.portal_config import PortalConfig
from aiportal.portrait_admin import one_line
from aiportal.sentences import split
from aiportal.translation_text import parts, request
from aiportal.translations import _GREEK, Piece, _shown, _used_up, piece_of, texts_of

# A piece's state as the list names it; an unfinished one carries its parts after this word.
_UNFINISHED = "unfinished"


def _visible(db: sqlite3.Connection) -> list[Piece]:
    """Every piece that a visitor can see now: those the timer translates."""
    pieces = [Piece("duel", row[0]) for row in db.execute("SELECT id FROM matchup WHERE state = 'published'")]
    pieces += [
        Piece("interview", row[0])
        for row in db.execute("SELECT id FROM interview WHERE state = 'published' AND withdrawn_at IS NULL")
    ]
    pieces += [piece_of(db, "portrait", row[0]) for row in db.execute("SELECT id FROM portrait WHERE state = 'public'")]
    return pieces


def _newest_first(db: sqlite3.Connection) -> list[Piece]:
    """The visible pieces, and the hidden ones that still have a stored translation."""
    stored = db.execute(
        "SELECT kind, piece_id FROM translation WHERE language = ? AND state IN ('public', 'withdrawn', 'making')",
        (_GREEK,),
    )
    pieces = set(_visible(db)) | {Piece(*row) for row in stored}

    def date(piece: Piece) -> tuple[str, int, str]:
        if piece.kind == "duel":
            sql = "SELECT published_at FROM matchup WHERE id = ?"
        elif piece.kind == "interview":
            sql = "SELECT published_at FROM interview WHERE id = ?"
        else:
            sql = "SELECT words_at FROM portrait WHERE id = ?"
        row = db.execute(sql, (piece.id,)).fetchone()
        return (row and row[0]) or "", piece.id, piece.kind

    return sorted(pieces, key=date, reverse=True)


def _parts_done(db: sqlite3.Connection, config: PortalConfig, piece: Piece, translation_id: int) -> str:
    """Finished parts of all the parts the piece needs now; a text cut otherwise by now has none."""
    done = needed = 0
    for text in texts_of(db, piece):
        sentences = split(text.text)
        ranges = parts(sentences, config.translation_sentences)
        needed += len(ranges)
        stored = db.execute(
            "SELECT part, parts, pairs FROM translation_part WHERE translation_id = ? AND text_id = ?",
            (translation_id, text.id),
        ).fetchall()
        if all(
            count == len(ranges)
            and [pair[1] for pair in json.loads(pairs)] == [sentences[n - 1].text for n in ranges[part - 1]]
            for part, count, pairs in stored
        ):
            done += len(stored)
    return f"{done} of {needed}"


def _failed(db: sqlite3.Connection, config: PortalConfig, piece: Piece) -> tuple[str, str] | None:
    """The translator and time of the last failure where the timer has no try left with any translator."""
    # The timer's own test; it reads no more of a newsroom than this.
    timer = Newsroom(db, None, None, (), None, clock=None, portal=config)
    if not all(_used_up(timer, piece, _GREEK, translator) for translator in config.translators):
        return None
    return tuple(
        db.execute(
            "SELECT translator, at FROM translation_failure WHERE kind = ? AND piece_id = ? AND language = ?"
            " AND refusal = 0 AND made_by = 'timer' ORDER BY at DESC, id DESC LIMIT 1",
            (piece.kind, piece.id, _GREEK),
        ).fetchone()
    )


def _state(db: sqlite3.Connection, config: PortalConfig | None, piece: Piece) -> tuple[str, str, str] | None:
    """State, translator and time of one piece; the last two are empty for one that waits.

    None for a piece with nothing to say: hidden or waiting ones without the settings.
    """
    rows = {
        row["state"]: row
        for row in db.execute(
            "SELECT id, translator, state, started_at, finished_at FROM translation"
            " WHERE kind = ? AND piece_id = ? AND language = ? AND state != 'replaced' ORDER BY changed_at, id",
            (piece.kind, piece.id, _GREEK),
        )
    }
    for state in ("public", "withdrawn"):
        if state in rows:
            return state, rows[state]["translator"], rows[state]["finished_at"]
    # Failed and waiting are the timer's words: only of what it could translate.
    due = config is not None and _shown(db, piece)
    failed = _failed(db, config, piece) if due else None
    if failed is not None:
        return "failed", *failed
    if "making" in rows:
        row = rows["making"]
        state = _UNFINISHED
        if config is not None:
            state += f" {_parts_done(db, config, piece, row['id'])}"
        return state, row["translator"], row["started_at"]
    return ("waiting", "", "") if due else None


def list_translations(db: sqlite3.Connection, config: PortalConfig | None, timezone: ZoneInfo) -> list[str]:
    """One line a piece, newest first. Without the portal settings only what is stored."""
    lines = []
    for piece in _newest_first(db):
        found = _state(db, config, piece)
        if found is None:
            continue
        state, translator, at = found
        line = f"{piece.kind}  {piece.id}  {state}"
        if at:
            day = from_db(at).astimezone(timezone).date().isoformat()
            line += f"  {one_line(translator)}  {day}"
        lines.append(line)
    return lines or ["no translations yet" if config is None else "no pieces to translate yet"]


def show_translation(db: sqlite3.Connection, piece: Piece) -> list[str]:
    """The public translation, else the withdrawn one: each sentence with its Greek beneath."""
    name = f"{piece.kind} {piece.id}"
    row = db.execute(
        "SELECT id, translator, state FROM translation WHERE kind = ? AND piece_id = ? AND language = ?"
        " AND state IN ('public', 'withdrawn') ORDER BY state = 'public' DESC, changed_at DESC, id DESC LIMIT 1",
        (piece.kind, piece.id, _GREEK),
    ).fetchone()
    if row is None:
        raise ValueError(f"{name} has no translation")
    lines = [f"{name}: {row['state']}, translated by {one_line(row['translator'])}", ""]
    for text in texts_of(db, piece):
        lines += [f"text {text.id}: {one_line(text.title)}", ""]
        for stored in db.execute(
            "SELECT pairs FROM translation_part WHERE translation_id = ? AND text_id = ? ORDER BY part",
            (row["id"], text.id),
        ):
            for _, original, greek in json.loads(stored["pairs"]):
                lines += [one_line(original), one_line(greek), ""]
    return lines


def withdraw(db: sqlite3.Connection, piece: Piece, now: datetime) -> str:
    name = f"{piece.kind} {piece.id}"
    with transaction(db):
        changed = db.execute(
            "UPDATE translation SET state = 'withdrawn', changed_at = ? WHERE kind = ? AND piece_id = ?"
            " AND language = ? AND state = 'public'",
            (to_db(now), piece.kind, piece.id, _GREEK),
        ).rowcount
        if not changed:
            raise ValueError(f"{name} has no public translation")
    return f"translation of {name} withdrawn"


def restore(db: sqlite3.Connection, piece: Piece, now: datetime) -> str:
    """Makes the newest withdrawn translation the public one again."""
    name = f"{piece.kind} {piece.id}"
    of_piece = "kind = ? AND piece_id = ? AND language = ?"
    values = (piece.kind, piece.id, _GREEK)
    with transaction(db):
        if db.execute(f"SELECT 1 FROM translation WHERE {of_piece} AND state = 'public'", values).fetchone():
            raise ValueError(f"{name} already has a public translation")
        row = db.execute(
            f"SELECT id FROM translation WHERE {of_piece} AND state = 'withdrawn'"
            " ORDER BY changed_at DESC, id DESC LIMIT 1",
            values,
        ).fetchone()
        if row is None:
            raise ValueError(f"{name} has no withdrawn translation")
        db.execute("UPDATE translation SET state = 'public', changed_at = ? WHERE id = ?", (to_db(now), row["id"]))
    return f"translation of {name} is public"


def status_lines(
    db: sqlite3.Connection, timezone: ZoneInfo, now: datetime, config: PortalConfig | None
) -> list[str]:
    """What was made and failed today and yesterday, and who rests.

    While translations are switched on also what has failed for good, how many pieces stand where, and
    the open duels that are not Greek yet.
    """
    today = now.astimezone(timezone).date()
    window = (
        _GREEK,
        *(
            to_db(datetime.combine(day, time(), timezone))
            for day in (today - timedelta(days=1), today + timedelta(days=1))
        ),
    )
    lines = [
        f"translation made: {row['kind']} {row['piece_id']} at {row['finished_at']} by {row['made_by']},"
        f" translator {one_line(row['translator'])}"
        for row in db.execute(
            "SELECT kind, piece_id, finished_at, made_by, translator FROM translation"
            " WHERE language = ? AND state != 'making' AND finished_at >= ? AND finished_at < ?"
            " ORDER BY finished_at, id",
            window,
        )
    ]
    # A refusal for too many calls is no failure.
    lines += [
        f"translation failed: {row['kind']} {row['piece_id']} at {row['at']} by {row['made_by']},"
        f" translator {one_line(row['translator'])}: {one_line(row['reason'])}"
        for row in db.execute(
            "SELECT kind, piece_id, at, made_by, translator, reason FROM translation_failure"
            " WHERE language = ? AND refusal = 0 AND at >= ? AND at < ? ORDER BY at, id",
            window,
        )
    ]
    enabled = config is not None and config.translations_enabled
    if enabled:
        visible = set(_visible(db))
        states = [(piece, _state(db, config, piece)[0]) for piece in _newest_first(db) if piece in visible]
        lines += [f"translation marked failed: {piece.kind} {piece.id}" for piece, state in states if state == "failed"]
        public = sum(state == "public" for _, state in states)
        unfinished = sum(state.startswith(_UNFINISHED) for _, state in states)
        waiting = sum(state == "waiting" for _, state in states)
        lines.append(f"translations: {public} public, {unfinished} unfinished, {waiting} waiting")
    lines += [
        f"translator resting: {one_line(row['translator'])} until {row['until']}"
        for row in db.execute(
            "SELECT translator, until FROM translator_rest WHERE until > ? ORDER BY translator", (to_db(now),)
        )
    ]
    if enabled:
        lines += [
            f"open duel {row['id']} has no Greek translation"
            for row in db.execute(
                "SELECT id FROM matchup WHERE state = 'published' AND voting_closes_at > ? AND NOT EXISTS"
                " (SELECT 1 FROM translation WHERE kind = 'duel' AND piece_id = matchup.id AND language = ?"
                " AND state = 'public') ORDER BY id",
                (to_db(now), _GREEK),
            )
        ]
    return lines


def translation_sheet(db: sqlite3.Connection, piece: Piece) -> str:
    """What a translator outside the gateway is given: every text of the piece in one request each.

    Each sentence and title is made one line, so that no line of a model can pass for a `==` line.
    """
    blocks = []
    for text in texts_of(db, piece):
        numbered = [(number, one_line(sentence.text)) for number, sentence in enumerate(split(text.text), 1)]
        header = f"== {piece.kind} {piece.id} text {text.id} =="
        blocks.append(f"{header}\n{request(piece.kind, one_line(text.title), numbered)}")
    return "\n\n".join(blocks)
