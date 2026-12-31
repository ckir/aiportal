"""Makes the preview's database: a copy of the live one without its readers' numbers and without the duels
whose voting is open, and with some closed duels opened again as new ones, to be voted on.

    /opt/aiportal-preview/.venv/bin/python prepare_db.py SOURCE.db TARGET.db [--duels 4]

The source is opened read-only and closed before the painting begins. The copy is changed in memory, and only
what is left of it is written out: nobody may learn who writes in an open duel, so not even a run that breaks
off may leave that on the disk. No gateway is asked.
"""

import argparse
import os
import random
import secrets
import sqlite3
import sys
from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from aiportal.brushwork import WAY
from aiportal.db import DatabaseError, error_text, open_db_readonly, to_db, transaction
from aiportal.newsroom import Newsroom
from aiportal.newsroom_config import ConfigError, load_newsroom_config
from aiportal.paintings import Engine, paint_faces, run_engine, work_paintings
from aiportal.portal_config import load_portal_config
from aiportal.roster import RosterError, load_roster
from aiportal.translations import TRANSLATED_LANGUAGES, Piece, public_translation

# The candidate's own files, never those that a settings file names.
_CONFIG = Path(__file__).resolve().parents[2] / "config"
_OPEN_FOR = timedelta(days=7)
_COMPANIONS = ("", "-wal", "-shm", "-journal")

# Every table and column for which this script knows what to do. A schema with anything else is refused: a new
# column could name an author or a reader.
TABLES = {
    table: set(columns.split())
    for table, columns in {
        "edition": "id day started_at deadline_at closed_at planned_by calls_used",
        "matchup": "id edition_id kind prompt_id prompt_text instructions state published_at voting_closes_at"
                   " range_salt range_v4_bits prompt_text_el",
        "assignment": "id matchup_id slot editor_id family state retry_at repeats replaces",
        "attempt": "id assignment_id edition_id editor_id purpose started_at outcome status_code finish_reason"
                   " routed_via fallback_trail retry_at duration_s check_codes accepted interview_id position",
        "entry": "id matchup_id assignment_id editor_id family text routed_via created_at",
        "suggestion": "id edition_id text suggested_by created_at handled_at",
        "note": "id at day kind detail",
        "reaction": "id matchup_id reader_id kind entry_id range_digest counted entry_order created_at language",
        "interview": "id week group_id group_title group_title_el editor_id display_name maker family state"
                     " started_at deadline_at wait_until published_at withdrawn_at failed_reason calls_used",
        "interview_answer": "id interview_id position question_id question question_el asks_for_questions text"
                            " routed_via accepted_at reasks",
        "question_suggestion": "id interview_id question_id text created_at handled_at",
        "interview_try": "id editor_id group_id week reason created_at",
        "interview_group": "group_id passed_at",
        "portrait": "id editor_id display_name maker family state words routed_via words_at painter picture small"
                    " painted_at made_by changed_at",
        "portrait_failure": "id editor_id day at step reason made_by",
        "counted_reader": "number end_day",
        "counted_day": "number day",
        "translation": "id kind piece_id language translator state made_by started_at finished_at changed_at",
        "translation_part": "id translation_id text_id part parts pairs routed_via created_at",
        "translation_failure": "id kind piece_id language translator at reason refusal made_by",
        "translator_rest": "translator until",
        "painting": "id kind language editor_id portrait_id entry_id way made_from small middle large near"
                    " near_place strokes painted_at",
        "painting_source": "painting_id kind source_id",
        "painting_failure": "id kind language editor_id entry_id day at reason",
    }.items()
}

# The editions that stay: finished, and with no duel but one that has closed or was never published. Asked this
# way round, so that a duel of which too little is known goes.
_KEEP = """CREATE TEMP TABLE kept AS SELECT id FROM edition WHERE closed_at IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM matchup WHERE matchup.edition_id = edition.id AND NOT coalesce(
        matchup.state = 'returned' OR (matchup.state = 'published' AND matchup.voting_closes_at <= ?), 0))"""
_DUELS = "(SELECT id FROM matchup WHERE edition_id IN (SELECT id FROM kept))"
_ENTRIES = f"(SELECT id FROM entry WHERE matchup_id IN {_DUELS})"

# In this order: what refers to a row goes before it. Parts and sources go with their translation and painting.
_DELETIONS = (
    "DELETE FROM note",  # free text, which can name anybody
    f"DELETE FROM reaction WHERE matchup_id NOT IN {_DUELS}",
    "DELETE FROM counted_day",
    "DELETE FROM counted_reader",
    f"DELETE FROM translation WHERE kind = 'duel' AND piece_id NOT IN {_DUELS}",
    f"DELETE FROM translation_failure WHERE kind = 'duel' AND piece_id NOT IN {_DUELS}",
    f"DELETE FROM painting WHERE kind = 'answer' AND entry_id NOT IN {_ENTRIES}",
    # No face is made of an open duel; if one were, its strokes would hold the words.
    f"""DELETE FROM painting WHERE id IN (SELECT painting_id FROM painting_source
        WHERE (kind = 'entry' AND source_id NOT IN {_ENTRIES})
        OR (kind = 'translation' AND source_id NOT IN (SELECT id FROM translation)))""",
    f"DELETE FROM painting_failure WHERE kind = 'answer' AND coalesce(entry_id NOT IN {_ENTRIES}, 1)",
    f"DELETE FROM entry WHERE id NOT IN {_ENTRIES}",
    # A call that names no duel and no interview may have been about an open duel, as a translator's.
    f"""DELETE FROM attempt WHERE interview_id IS NULL AND NOT coalesce(
        assignment_id IN (SELECT id FROM assignment WHERE matchup_id IN {_DUELS})
        OR (assignment_id IS NULL AND edition_id IN (SELECT id FROM kept)), 0)""",
    f"DELETE FROM assignment WHERE matchup_id NOT IN {_DUELS}",
    "DELETE FROM suggestion WHERE edition_id NOT IN (SELECT id FROM kept)",
    f"DELETE FROM matchup WHERE id NOT IN {_DUELS}",
    "DELETE FROM edition WHERE id NOT IN (SELECT id FROM kept)",
)


class PrepareError(Exception):
    """No database was made."""


def _refuse_target(source: Path, target: Path) -> None:
    real = source.resolve()
    if target.resolve() in {real.with_name(real.name + suffix) for suffix in _COMPANIONS}:
        raise PrepareError(f"{target} is the source or belongs to it")
    for suffix in _COMPANIONS:  # an old `-wal` beside the new file would be read as a part of it
        beside = target.with_name(target.name + suffix)
        if os.path.lexists(beside):
            raise PrepareError(f"{beside} is there already")


def _refuse_schema(db: sqlite3.Connection) -> None:
    found = {
        name: {column["name"] for column in db.execute("SELECT name FROM pragma_table_xinfo(?)", (name,))}
        for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type != 'index'").fetchall()
    }
    for name in sorted(found.keys() | TABLES.keys()):
        if name not in TABLES:
            raise PrepareError(f"the database holds {name}, which this script does not know")
        if name not in found:
            raise PrepareError(f"the table {name} is missing from the database")
        if found[name] != TABLES[name]:
            columns = ", ".join(sorted(found[name] ^ TABLES[name]))
            raise PrepareError(f"the table {name} differs in columns this script does not know or misses: {columns}")


def _copied(source: Path) -> sqlite3.Connection:
    """The source as it is now, in memory."""
    db = sqlite3.connect(":memory:", isolation_level=None)
    try:
        with closing(open_db_readonly(source)) as live:
            live.backup(db)  # in one step: it holds up no writer
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA temp_store = MEMORY")
        db.execute("PRAGMA foreign_keys = ON")
        _refuse_schema(db)
    except BaseException:
        db.close()
        raise
    return db


def _to_open_again(db: sqlite3.Connection, most: int) -> list[sqlite3.Row]:
    """The newest closed duels that show all there is to try: Greek, and a painting for each author. Oldest first."""
    found = []
    for duel in db.execute(
        f"SELECT * FROM matchup WHERE state = 'published' AND id IN {_DUELS} AND NOT EXISTS"
        " (SELECT 1 FROM entry WHERE entry.matchup_id = matchup.id AND NOT EXISTS (SELECT 1 FROM portrait"
        " WHERE portrait.editor_id = entry.editor_id AND portrait.state = 'public'))"
        " ORDER BY published_at DESC, id DESC"
    ).fetchall():
        if len(found) == most:
            break
        if public_translation(db, Piece("duel", duel["id"])) is not None:
            found.append(duel)
    return found[::-1]


def _free_day(db: sqlite3.Connection, now: datetime) -> str:
    taken = {date.fromisoformat(day) for (day,) in db.execute("SELECT day FROM edition")}
    day = now.date() + timedelta(days=1)
    while day in taken:
        day += timedelta(days=1)
    return day.isoformat()


def _open_again(db: sqlite3.Connection, duel: sqlite3.Row, now: datetime) -> None:
    """A new duel about the answers of a closed one, which stays as it is: the faces are painted from it."""
    at, closes = to_db(now), to_db(now + _OPEN_FOR)
    edition = db.execute(
        "INSERT INTO edition (day, started_at, deadline_at, closed_at, planned_by)"
        " SELECT ?, ?, ?, ?, planned_by FROM edition WHERE id = ?",
        (_free_day(db, now), at, at, at, duel["edition_id"]),
    ).lastrowid
    db.execute("INSERT INTO kept (id) VALUES (?)", (edition,))
    matchup = db.execute(
        "INSERT INTO matchup (edition_id, kind, prompt_id, prompt_text, instructions, state, published_at,"
        " voting_closes_at, range_salt, range_v4_bits, prompt_text_el) VALUES (?, ?, ?, ?, ?, 'published', ?, ?, ?, ?, ?)",
        (edition, duel["kind"], duel["prompt_id"], duel["prompt_text"], duel["instructions"], at, closes,
         secrets.token_hex(16), duel["range_v4_bits"], duel["prompt_text_el"]),
    ).lastrowid
    entries = db.execute("SELECT * FROM entry WHERE matchup_id = ?", (duel["id"],)).fetchall()
    # The closed duel shows its answers in the order of their numbers, with the names.
    random.shuffle(entries)
    new = {}
    for slot, entry in enumerate(entries, 1):
        assignment = db.execute(
            "INSERT INTO assignment (matchup_id, slot, editor_id, family, state) VALUES (?, ?, ?, ?, 'delivered')",
            (matchup, slot, entry["editor_id"], entry["family"]),
        ).lastrowid
        new[entry["id"]] = db.execute(
            "INSERT INTO entry (matchup_id, assignment_id, editor_id, family, text, routed_via, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (matchup, assignment, entry["editor_id"], entry["family"], entry["text"], entry["routed_via"], at),
        ).lastrowid
    for translation in db.execute(
        "SELECT * FROM translation WHERE kind = 'duel' AND piece_id = ? AND state = 'public'", (duel["id"],)
    ).fetchall():
        number = db.execute(
            "INSERT INTO translation (kind, piece_id, language, translator, state, made_by, started_at, finished_at,"
            " changed_at) VALUES ('duel', ?, ?, ?, 'public', ?, ?, ?, ?)",
            (matchup, translation["language"], translation["translator"], translation["made_by"], at, at, at),
        ).lastrowid
        for part in db.execute(
            "SELECT * FROM translation_part WHERE translation_id = ?", (translation["id"],)
        ).fetchall():
            db.execute(
                "INSERT INTO translation_part (translation_id, text_id, part, parts, pairs, routed_via, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (number, new[part["text_id"]], part["part"], part["parts"], part["pairs"], part["routed_via"], at),
            )


def _count(db: sqlite3.Connection, sql: str) -> int:
    return db.execute(sql).fetchone()[0]


def _paint(newsroom: Newsroom, engine: Engine) -> list[str]:
    """The faces painted another way than the candidate paints, and every answer of the new duels."""
    db = newsroom.db
    editors = [row[0] for row in db.execute(
        "SELECT DISTINCT editor_id FROM painting WHERE kind = 'face' AND way != ?"
        " AND editor_id IN (SELECT editor_id FROM portrait WHERE state = 'public') ORDER BY editor_id", (WAY,))]
    lines = [line for editor in editors for line in paint_faces(newsroom, editor, engine)]
    work_paintings(newsroom, engine)
    # Numbers alone: whose painting failed would tell the owner, who votes here too, who wrote an answer.
    entries = _count(db, "SELECT count(*) FROM entry JOIN matchup ON matchup.id = entry.matchup_id"
                         " WHERE matchup.range_salt IS NOT NULL")
    wanted = entries * (1 + len(TRANSLATED_LANGUAGES))  # and English
    made = _count(db, "SELECT count(*) FROM painting WHERE kind = 'answer'")
    return [*lines, f"answer paintings: {made} of {wanted}"]


def _write_out(db: sqlite3.Connection, target: Path) -> None:
    # Made here and not by SQLite: private from its first byte, and never over a file that came meanwhile.
    os.close(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    try:
        db.execute("VACUUM INTO ?", (str(target),))  # writes the rows that are left, and no free page
        with closing(open_db_readonly(target)) as written:
            if [row[0] for row in written.execute("PRAGMA integrity_check")] != ["ok"]:
                raise PrepareError("the new file fails SQLite's check")
            if written.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise PrepareError("the new file has a row that refers to none")
        # The live database's mode, which the front desk does not set. Closed again, the file stands alone.
        with closing(sqlite3.connect(target, isolation_level=None)) as written:
            if written.execute("PRAGMA journal_mode = WAL").fetchone()[0] != "wal":
                raise PrepareError("the new file cannot be put into WAL mode")
    except BaseException:
        for suffix in _COMPANIONS:
            target.with_name(target.name + suffix).unlink(missing_ok=True)
        raise


def prepare(source: Path, target: Path, *, duels: int, clock: Callable[[], datetime], engine: Engine = run_engine,
            config: Path = _CONFIG) -> list[str]:
    """Writes `target`; returns what to say of it."""
    _refuse_target(source, target)
    roster = load_roster(config / "roster.toml")
    newsroom_config = load_newsroom_config(config / "newsroom.toml", roster)
    portal = load_portal_config(config / "portal.toml", roster)
    now = clock()  # before the copy is taken: a duel that closes meanwhile still counts as open
    with closing(_copied(source)) as db:
        with transaction(db):
            db.execute(_KEEP, (to_db(now),))
            # As `erase` leaves a closed duel, but in every duel: one may have closed without a firing since.
            db.execute("UPDATE reaction SET reader_id = NULL, range_digest = NULL")
            db.execute("UPDATE matchup SET range_salt = NULL")
            # Before the deletions, so that no new number is one that an open duel had.
            again = _to_open_again(db, duels)
            for duel in again:
                _open_again(db, duel, now)
            for deletion in _DELETIONS:
                db.execute(deletion)
        newsroom = Newsroom(
            db=db,
            client=None,  # painting asks no gateway
            roster=roster,
            prompts=(),
            config=newsroom_config,
            clock=clock,
            # Without the timer's limits, and no face but those painted by name.
            portal=replace(portal, paintings_enabled=True, painting_minutes=24 * 60, painting_faces=0),
        )
        lines = [f"duels opened again: {len(again)} of {duels}", *_paint(newsroom, engine)]
        _write_out(db, target)
    return [*lines, f"written: {target}"]


def _number(text: str) -> int:
    number = int(text)
    if number < 0:
        raise ValueError
    return number


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make the preview's database from a copy of the live one.")
    parser.add_argument("source", type=Path, metavar="SOURCE.db")
    parser.add_argument("target", type=Path, metavar="TARGET.db")
    parser.add_argument("--duels", type=_number, default=4, help="closed duels to open again (default: 4)")
    args = parser.parse_args(argv)
    try:
        lines = prepare(args.source, args.target, duels=args.duels, clock=lambda: datetime.now(UTC))
    except (PrepareError, DatabaseError, ConfigError, RosterError, OSError) as error:
        print(f"nothing was made: {error}", file=sys.stderr)
        return 1
    except sqlite3.DatabaseError as error:
        print(f"nothing was made: {error_text(error)}", file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":  # the painting's child process loads this file again
    sys.exit(main())
