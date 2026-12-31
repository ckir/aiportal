"""What the front desk sends, made from the stores without Flask's request."""

import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from aiportal.frontdesk.texts import named
from aiportal.translations import Piece, shown

_PORTRAIT_LABEL = named("piece_portrait")
_DUEL_LABEL = named("piece_duel")
_INTERVIEW_LABEL = named("piece_interview")
# Control characters but for tab, newline and carriage return.
_CONTROLS = dict.fromkeys((*range(0x09), 0x0B, 0x0C, *range(0x0E, 0x20), *range(0x7F, 0xA0)))


def without_controls(value: object) -> object:
    """Applied to everything a template prints and to every text in the stroke data.
    `translate` keeps escaped text marked as escaped."""
    return value.translate(_CONTROLS) if isinstance(value, str) else value


@contextmanager
def snapshot(db: sqlite3.Connection) -> Iterator[None]:
    """All reads inside see the database as it was at the first of them."""
    db.execute("BEGIN")
    try:
        yield
    finally:
        if db.in_transaction:  # SQLite has already rolled back after some errors
            db.execute("ROLLBACK")


def _label(db: sqlite3.Connection, kind: str, number: int, words: Callable[..., str], language: str) -> str | None:
    """What a piece is called on a page in `language`; None when no visitor can see the piece."""
    if not shown(db, Piece(kind, number)):
        return None
    if kind == "portrait":
        return words(_PORTRAIT_LABEL)
    if kind == "duel":
        sql, name = "SELECT prompt_text, prompt_text_el FROM matchup WHERE id = ?", _DUEL_LABEL
    else:
        sql, name = "SELECT group_title, group_title_el FROM interview WHERE id = ?", _INTERVIEW_LABEL
    english, greek = db.execute(sql, (number,)).fetchone()
    return words(name, title=greek if language == "el" and greek else english)


def stroke_data(db: sqlite3.Connection, stored: dict, *, editor_id: str, words: Callable[..., str],
                address: Callable[..., str], language: str, position: int | None = None) -> str | None:
    """The JSON for the site's script, from the stored strokes of a painting; None when one of its pieces can no
    longer be seen. `position` is the answer's in this reader's order, for an answer painting only.

    No entry's number is sent: it would be the same for every reader."""
    pieces, marks = [], []  # marks: how the ids of a piece's sentences begin, None for an interview's
    for kind, number, *_ in stored["pieces"]:
        label = _label(db, kind, number, words, language)
        if label is None:
            return None
        if position is not None:
            href, mark = address("matchup", matchup_id=number, language=language), f"a{position}"
        elif kind == "interview":
            href, mark = address("interview", interview_id=number, language=language), None
        else:
            href = address("profile", editor_id=editor_id, language=language)
            mark = "w" if kind == "portrait" else f"d{number}"
        pieces.append([without_controls(label), href])
        marks.append(mark)
    return json.dumps(
        {
            "strokes": [
                [band, size, gap, dark, sentence, without_controls(text), points]
                for band, size, gap, dark, sentence, text, points in stored["strokes"]
            ],
            "sentences": [
                [without_controls(text), without_controls(original), piece, f"{marks[piece] or f'a{answer}'}-{place}"]
                for piece, answer, place, text, original in stored["sentences"]
            ],
            "pieces": pieces,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
