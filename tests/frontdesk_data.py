"""Matchups, votes, interviews, translations and paintings written straight into a database, for the front desk's tests."""

import json
import re
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta

from aiportal.brushwork import WAY, Painted, Stroke
from aiportal.db import from_db, to_db, transaction
from aiportal.paintings import Line, Material, _strokes
from aiportal.sentences import split
from aiportal.translations import piece_of, texts_of

T0 = datetime(2026, 12, 25, 6, 0, tzinfo=UTC)
QUESTIONS = (("q01", "First question?", "Πρώτη ερώτηση;"), ("q02", "Second question?", "Δεύτερη ερώτηση;"))
# Not real pictures: the front desk only hands the bytes on. Different, so that a swap of the two shows.
FULL_PICTURE, SMALL_PICTURE = b"the full picture", b"the small picture"


def paragraphs(text: str) -> list[str]:
    """The rule by which a text falls into paragraphs, apart from the code it judges."""
    return [part for part in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()) if part]


def add_matchup(db, *, editors: Sequence[str] = ("alpha-1", "beta-2", "gamma-3"), published_at: datetime = T0,
                voting_hours: int = 24, texts: Sequence[str] | None = None, state: str = "published",
                prompt: str = "What would you change?", prompt_el: str | None = None) -> int:
    """One edition, matchup, and a delivered assignment, an accepted answer attempt and an entry per
    editor; family is the editor id's part before the dash, capitalised. Returns the matchup id.
    Each call uses the next day for its edition. Salt "s" * 32, 24 bits."""
    if texts is None:
        texts = [f"An answer by {editor_id}." for editor_id in editors]
    published = state == "published"
    at = to_db(published_at)
    with transaction(db):
        number = db.execute("SELECT count(*) FROM edition").fetchone()[0]
        edition_id = db.execute(
            "INSERT INTO edition (day, started_at, deadline_at, closed_at, planned_by) VALUES (?, ?, ?, ?, 'fallback')",
            ((T0 + timedelta(days=number)).date().isoformat(), at, at, None if state == "open" else at),
        ).lastrowid
        matchup_id = db.execute(
            "INSERT INTO matchup (edition_id, kind, prompt_id, prompt_text, instructions, state,"
            " published_at, voting_closes_at, range_salt, range_v4_bits, prompt_text_el)"
            " VALUES (?, 'prompt', 'a-prompt', ?, 'instructions', ?, ?, ?, ?, ?, ?)",
            (
                edition_id,
                prompt,
                state,
                at if published else None,
                to_db(published_at + timedelta(hours=voting_hours)) if published else None,
                "s" * 32 if published else None,
                24 if published else None,
                prompt_el,
            ),
        ).lastrowid
        for slot, (editor_id, text) in enumerate(zip(editors, texts, strict=True), 1):
            family = editor_id.split("-")[0].capitalize()
            assignment_id = db.execute(
                "INSERT INTO assignment (matchup_id, slot, editor_id, family, state)"
                " VALUES (?, ?, ?, ?, 'delivered')",
                (matchup_id, slot, editor_id, family),
            ).lastrowid
            db.execute(
                "INSERT INTO attempt (assignment_id, edition_id, editor_id, purpose, started_at, outcome, accepted)"
                " VALUES (?, ?, ?, 'answer', ?, 'answered', 1)",
                (assignment_id, edition_id, editor_id, at),
            )
            db.execute(
                "INSERT INTO entry (matchup_id, assignment_id, editor_id, family, text, routed_via, created_at)"
                " VALUES (?, ?, ?, ?, ?, 'host/up', ?)",
                (matchup_id, assignment_id, editor_id, family, text, at),
            )
    return matchup_id


def add_votes(db, matchup_id: int, votes: Mapping[str, int], *, at: datetime | None = None,
              language: str = "en") -> None:
    """`votes[editor_id]` counted votes, each from its own reader and its own range digest, whose answers were
    read in `language`."""
    entries = entry_ids(db, matchup_id)
    order = ",".join(str(entry_id) for entry_id in sorted(entries.values()))
    if at is None:
        row = db.execute("SELECT published_at FROM matchup WHERE id = ?", (matchup_id,)).fetchone()
        at = from_db(row["published_at"]) + timedelta(hours=1)
    with transaction(db):
        number = db.execute("SELECT count(*) FROM reaction").fetchone()[0]
        for editor_id, count in votes.items():
            for _ in range(count):
                number += 1
                db.execute(
                    "INSERT INTO reaction (matchup_id, reader_id, kind, entry_id, range_digest, counted,"
                    " entry_order, created_at, language) VALUES (?, ?, 'vote', ?, ?, 1, ?, ?, ?)",
                    (matchup_id, f"voter-{number}", entries[editor_id], f"digest-{number}", order, to_db(at),
                     language),
                )


def entry_ids(db, matchup_id: int) -> dict[str, int]:
    """editor_id -> entry id."""
    rows = db.execute("SELECT editor_id, id FROM entry WHERE matchup_id = ?", (matchup_id,))
    return {row["editor_id"]: row["id"] for row in rows}


def add_interview(db, *, editor_id: str = "alpha-1", display_name: str = "Alpha One", maker: str = "A maker",
                  group_id: str = "existence", group_title: str = "On its existence",
                  group_title_el: str = "ΓΙΑ ΤΗΝ ΥΠΑΡΞΗ ΤΟΥ", published_at: datetime = T0,
                  state: str = "published", withdrawn: bool = False,
                  questions: Sequence[tuple[str, str, str]] = QUESTIONS,
                  texts: Sequence[str] | None = None) -> int:
    """One interview with an accepted answer to each question; returns its id.
    `week` is T0's date plus seven days per interview already stored. Family is the display name's
    first word. `texts` defaults to "Answer <position> by <editor_id>." Every answer is accepted
    whatever the state, so that an open or failed interview has text a page could wrongly show.
    state "open": no published_at; "failed": no published_at and failed_reason "checks"; `withdrawn` sets withdrawn_at
    to `published_at` and needs state "published"."""
    if texts is None:
        texts = [f"Answer {position} by {editor_id}." for position in range(1, len(questions) + 1)]
    at = to_db(published_at)
    with transaction(db):
        number = db.execute("SELECT count(*) FROM interview").fetchone()[0]
        interview_id = db.execute(
            "INSERT INTO interview (week, group_id, group_title, group_title_el, editor_id, display_name, maker,"
            " family, state, started_at, deadline_at, published_at, withdrawn_at, failed_reason)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                (T0 + timedelta(weeks=number)).date().isoformat(),
                group_id,
                group_title,
                group_title_el,
                editor_id,
                display_name,
                maker,
                display_name.split()[0],
                state,
                at,
                at,
                at if state == "published" else None,
                at if withdrawn else None,
                "checks" if state == "failed" else None,
            ),
        ).lastrowid
        for position, ((question_id, question, question_el), text) in enumerate(
            zip(questions, texts, strict=True), 1
        ):
            db.execute(
                "INSERT INTO interview_answer (interview_id, position, question_id, question, question_el,"
                " asks_for_questions, text, routed_via, accepted_at) VALUES (?, ?, ?, ?, ?, 0, ?, 'host/up', ?)",
                (interview_id, position, question_id, question, question_el, text, at),
            )
    return interview_id


def add_portrait(db, *, editor_id: str = "alpha-1", display_name: str = "Alpha One", maker: str = "A maker",
                 words: str = "I am sixty.", painter: str = "flux-2-klein-9b", state: str = "public") -> int:
    """One portrait; returns its id. Family is the display name's first word.
    State "words": not yet painted, so `painter` and both pictures are left empty."""
    at = to_db(T0)
    painted = (None,) * 4 if state == "words" else (painter, FULL_PICTURE, SMALL_PICTURE, at)
    with transaction(db):
        return db.execute(
            "INSERT INTO portrait (editor_id, display_name, maker, family, state, words, routed_via, words_at,"
            " painter, picture, small, painted_at, made_by, changed_at)"
            " VALUES (?, ?, ?, ?, ?, ?, 'host/up', ?, ?, ?, ?, ?, 'timer', ?)",
            (editor_id, display_name, maker, display_name.split()[0], state, words, at, *painted, at),
        ).lastrowid


def add_translation(db, kind: str, number: int, *, translator: str = "Delta", state: str = "public",
                    line: Callable[[str], str] = lambda text: "Ελληνικά: " + text) -> int:
    """A finished Greek translation of every text of a piece, stored as the translations store one; its id.
    `kind` is "duel", "interview" or "portrait" and `number` the piece's id. A "making" one is unfinished
    by its state alone: it holds every line too."""
    piece = piece_of(db, kind, number)
    at = to_db(T0)
    with transaction(db):
        translation_id = db.execute(
            "INSERT INTO translation (kind, piece_id, language, translator, state, made_by, started_at,"
            " finished_at, changed_at) VALUES (?, ?, 'el', ?, ?, 'timer', ?, ?, ?)",
            (piece.kind, piece.id, translator, state, at, None if state == "making" else at, at),
        ).lastrowid
        for text in texts_of(db, piece):
            pairs = [[sentence.paragraph, sentence.text, line(sentence.text)] for sentence in split(text.text)]
            db.execute(
                "INSERT INTO translation_part (translation_id, text_id, part, parts, pairs, routed_via, created_at)"
                " VALUES (?, ?, 1, 1, ?, 'host/up', ?)",
                (translation_id, text.id, json.dumps(pairs, ensure_ascii=False), at),
            )
    return translation_id


def painted_bytes(size: str, editor_id: str, language: str = "en") -> bytes:
    """What `add_painting` stores as a picture; an answer painting has "large" alone."""
    return f"{size} {language} painting of {editor_id}".encode()


def add_painting(db, *, editor_id: str, language: str = "en", entry_id: int | None = None,
                 sources: Sequence[tuple[str, int]] = (), near_place: int = 4) -> int:
    """One painting on the model's newest portrait, a face or, with `entry_id`, an answer painting; its id.
    It takes the place of the one before, as a repaint does. `sources` are its rows of `painting_source`.

    Its strokes, one for each sentence, are in the form that `aiportal.paintings` stores. A face's sentences are
    those of the portrait and of the entries and interviews in `sources`, an answer painting's those of its entry;
    in Greek only the pieces whose translation is in `sources`."""
    face = entry_id is None
    portrait = db.execute(
        "SELECT id, words, picture FROM portrait WHERE editor_id = ? ORDER BY id DESC LIMIT 1", (editor_id,)
    ).fetchone()
    used = [number for kind, number in sources if kind == "translation"]
    pieces, lines = [], []

    def add_piece(piece, texts):
        """`texts`: the answer's position, the text's id, the English."""
        found = []
        for answer, text_id, text in texts:
            if language == "en":
                pairs = [(sentence.text, None) for sentence in split(text)]
            else:
                pairs = [
                    (line, original)
                    for number in used
                    for (stored,) in db.execute(
                        "SELECT part.pairs FROM translation_part AS part JOIN translation"
                        " ON translation.id = part.translation_id"
                        " WHERE translation.id = ? AND translation.kind = ? AND part.text_id = ? ORDER BY part.part",
                        (number, piece[0], text_id),
                    )
                    for _, original, line in json.loads(stored)
                ]
            found += [Line(len(pieces), answer, place, *pair) for place, pair in enumerate(pairs)]
        if found:
            pieces.append(piece)
            lines.extend(found)

    if face:
        first = piece_of(db, "portrait", portrait["id"]).id
        add_piece(("portrait", portrait["id"]), [(None, first, portrait["words"])])
    for kind, number in sources:
        if kind == "entry":
            matchup_id, text = db.execute("SELECT matchup_id, text FROM entry WHERE id = ?", (number,)).fetchone()
            add_piece(("duel", matchup_id, number), [(None, number, text)])
        elif kind == "interview":
            answers = db.execute(
                "SELECT position, id, text FROM interview_answer WHERE interview_id = ? ORDER BY position", (number,)
            ).fetchall()
            add_piece(("interview", number), [tuple(answer) for answer in answers])

    material = Material(portrait["id"], portrait["picture"], tuple(lines), tuple(pieces), tuple(sources), "")
    strokes = tuple(
        Stroke(18.5, 12.25, 0.5, bool(number % 2), number, line.text, (number, 10, 20, 30))
        for number, line in enumerate(lines)
    )
    small, middle, large, near = (
        painted_bytes(size, editor_id, language) for size in ("small", "middle", "large", "near")
    )
    kind = "face" if face else "answer"
    with transaction(db):
        db.execute(
            "DELETE FROM painting WHERE kind = ? AND editor_id = ? AND entry_id IS ? AND language = ?",
            (kind, editor_id, entry_id, language),
        )
        painting_id = db.execute(
            "INSERT INTO painting (kind, language, editor_id, portrait_id, entry_id, way, made_from, small, middle,"
            " large, near, near_place, strokes, painted_at) VALUES (?, ?, ?, ?, ?, ?, 'digest', ?, ?, ?, ?, ?, ?, ?)",
            (kind, language, editor_id, portrait["id"], entry_id, WAY, small if face else None,
             middle if face else None, large, near if face else None, near_place if face else None,
             _strokes(material, Painted({}, None, None, strokes)), to_db(T0)),
        ).lastrowid
        db.executemany(
            "INSERT INTO painting_source (painting_id, kind, source_id) VALUES (?, ?, ?)",
            [(painting_id, *source) for source in sources],
        )
    return painting_id
