"""Every painting read of the front desk. Who may see one is `aiportal.paintings.VISIBLE`. It writes nothing.

An answer painting tells who wrote the answer: that this reader has voted is asked by the caller, before.
"""

import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from aiportal.brushwork import WAY
from aiportal.db import to_db
from aiportal.paintings import VISIBLE, visible_answer, visible_face


@dataclass(frozen=True)
class FaceView:
    editor_id: str
    language: str  # of the painting, which may be English on a Greek page
    near_place: int | None  # None where it was painted another way: the number then names another place
    credits: tuple[str, ...]  # stored translators of its sources, each once, by translation id


def faces(db: sqlite3.Connection, language: str, now: datetime) -> dict[str, FaceView]:
    """By editor id, without pictures and strokes; the English face where there is none in `language`."""
    # One statement: a face painted again between two of them would lose its credits.
    rows = db.execute(
        "SELECT painting.editor_id, painting.language, painting.near_place, painting.way, translation.translator"
        " FROM painting"
        " LEFT JOIN painting_source AS used ON used.painting_id = painting.id AND used.kind = 'translation'"
        " LEFT JOIN translation ON translation.id = used.source_id"
        f" WHERE painting.kind = 'face' AND painting.language IN ('en', :language) AND {VISIBLE}"
        " ORDER BY painting.language = :language, translation.id",
        {"language": language, "now": to_db(now)},
    )
    found: dict[str, FaceView] = {}
    for row in rows:
        before = found.get(row["editor_id"])
        # The rows in `language` come last and take the place of the English face.
        credits = before.credits if before is not None and before.language == row["language"] else ()
        if row["translator"] is not None and row["translator"] not in credits:
            credits += (row["translator"],)
        near_place = row["near_place"] if row["way"] == WAY else None
        found[row["editor_id"]] = FaceView(row["editor_id"], row["language"], near_place, credits)
    return found


def face_picture(db: sqlite3.Connection, editor_id: str, language: str,
                 size: Literal["small", "middle", "large", "near"], now: datetime) -> bytes | None:
    row = visible_face(db, editor_id, language, now)
    return None if row is None else row[size]


def face_strokes(db: sqlite3.Connection, editor_id: str, language: str, now: datetime) -> dict | None:
    """As stored. Never those of the English face for another language: they would not fit its picture."""
    row = visible_face(db, editor_id, language, now)
    return None if row is None else json.loads(row["strokes"])


def answer_views(db: sqlite3.Connection, matchup_id: int, language: str, now: datetime) -> set[int]:
    """The entries of a duel that have a painting in `language`."""
    rows = db.execute(
        "SELECT painting.entry_id FROM painting JOIN entry AS painted ON painted.id = painting.entry_id"
        " WHERE painting.kind = 'answer' AND painted.matchup_id = :matchup AND painting.language = :language"
        f" AND {VISIBLE}",
        {"matchup": matchup_id, "language": language, "now": to_db(now)},
    )
    return {row["entry_id"] for row in rows}


def answer_picture(db: sqlite3.Connection, entry_id: int, language: str, now: datetime) -> bytes | None:
    row = visible_answer(db, entry_id, language, now)
    return None if row is None else row["large"]


def answer_strokes(db: sqlite3.Connection, entry_id: int, language: str, now: datetime) -> dict | None:
    """As stored."""
    row = visible_answer(db, entry_id, language, now)
    return None if row is None else json.loads(row["strokes"])


def face_of_day(faces: Mapping[str, FaceView], day: date) -> FaceView | None:
    """The same for every reader of a day; each model has its turn."""
    editor_ids = sorted(faces)
    return faces[editor_ids[day.toordinal() % len(editor_ids)]] if editor_ids else None
