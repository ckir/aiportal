"""Every interview read of the front desk, with the one rule for what a reader may see. It writes nothing."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from aiportal.db import from_db

_VISIBLE = "interview.state = 'published' AND interview.withdrawn_at IS NULL"

_LINE_COLUMNS = (
    "interview.id, interview.editor_id, interview.display_name, interview.maker, interview.family,"
    " interview.group_id, interview.group_title, interview.group_title_el, interview.published_at"
)

_NEWEST_FIRST = "ORDER BY interview.published_at DESC, interview.id DESC"


@dataclass(frozen=True)
class InterviewLine:
    id: int
    editor_id: str
    display_name: str
    maker: str
    family: str
    group_id: str
    group_title: str
    group_title_el: str
    published_at: datetime


@dataclass(frozen=True)
class AnswerView:
    position: int
    question_id: str
    question: str
    question_el: str
    text: str


@dataclass(frozen=True)
class InterviewView:
    line: InterviewLine
    answers: tuple[AnswerView, ...]  # by position
    others: tuple[InterviewLine, ...]  # visible interviews of the same group_id, this one left out, newest first


@dataclass(frozen=True)
class QuestionAnswer:
    line: InterviewLine
    question: str
    question_el: str
    text: str


def list_interviews(db: sqlite3.Connection, limit: int | None = None) -> list[InterviewLine]:
    """Visible interviews, newest first."""
    rows = db.execute(
        f"SELECT {_LINE_COLUMNS} FROM interview WHERE {_VISIBLE} {_NEWEST_FIRST} LIMIT ?",
        (-1 if limit is None else limit,),  # a negative limit is no limit
    )
    return [_line(row) for row in rows]


def load_interview(db: sqlite3.Connection, interview_id: int) -> InterviewView | None:
    """A visible interview, read in one snapshot; None for any other."""
    db.execute("BEGIN")
    try:
        row = db.execute(
            f"SELECT {_LINE_COLUMNS} FROM interview WHERE interview.id = ? AND {_VISIBLE}", (interview_id,)
        ).fetchone()
        if row is None:
            return None
        line = _line(row)
        answers = tuple(
            AnswerView(**answer)
            for answer in db.execute(
                "SELECT answer.position, answer.question_id, answer.question, answer.question_el, answer.text"
                " FROM interview JOIN interview_answer AS answer ON answer.interview_id = interview.id"
                f" WHERE interview.id = ? AND {_VISIBLE} ORDER BY answer.position",
                (interview_id,),
            )
        )
        others = tuple(
            _line(other)
            for other in db.execute(
                f"SELECT {_LINE_COLUMNS} FROM interview"
                f" WHERE interview.group_id = ? AND interview.id != ? AND {_VISIBLE} {_NEWEST_FIRST}",
                (line.group_id, interview_id),
            )
        )
        return InterviewView(line, answers, others)
    finally:
        if db.in_transaction:  # SQLite has already rolled back after some errors
            db.execute("ROLLBACK")


def answers_to(db: sqlite3.Connection, question_id: str) -> list[QuestionAnswer]:
    """Every visible interview's answer to this question, newest interview first."""
    rows = db.execute(
        f"SELECT {_LINE_COLUMNS}, answer.question, answer.question_el, answer.text"
        " FROM interview JOIN interview_answer AS answer ON answer.interview_id = interview.id"
        f" WHERE answer.question_id = ? AND {_VISIBLE} {_NEWEST_FIRST}",
        (question_id,),
    )
    return [QuestionAnswer(_line(row), row["question"], row["question_el"], row["text"]) for row in rows]


def interviews_of(db: sqlite3.Connection, editor_id: str) -> list[InterviewLine]:
    """This model's visible interviews, newest first."""
    rows = db.execute(
        f"SELECT {_LINE_COLUMNS} FROM interview WHERE interview.editor_id = ? AND {_VISIBLE} {_NEWEST_FIRST}",
        (editor_id,),
    )
    return [_line(row) for row in rows]


def stored_names(db: sqlite3.Connection) -> dict[str, str]:
    """Editor id to the display name of its newest visible interview: the name a model keeps once it has
    left the roster."""
    names: dict[str, str] = {}
    for row in db.execute(f"SELECT editor_id, display_name FROM interview WHERE {_VISIBLE} {_NEWEST_FIRST}"):
        names.setdefault(row["editor_id"], row["display_name"])
    return names


def _line(row: sqlite3.Row) -> InterviewLine:
    return InterviewLine(
        id=row["id"],
        editor_id=row["editor_id"],
        display_name=row["display_name"],
        maker=row["maker"],
        family=row["family"],
        group_id=row["group_id"],
        group_title=row["group_title"],
        group_title_el=row["group_title_el"],
        published_at=from_db(row["published_at"]),
    )
