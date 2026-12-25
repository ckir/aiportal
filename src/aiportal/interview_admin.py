"""What the owner reads and does about interviews and suggested questions.

Each function takes an open connection and returns the lines to print; a refusal is a `ValueError`
with the message to print. Each write is one statement whose WHERE clause holds its condition, so
that a newsroom run cannot come between the check and the change.
"""

import sqlite3
from datetime import datetime

from aiportal.db import to_db


def printable(text: str) -> str:
    """Without the characters that could move the cursor; the newline stays."""
    return "".join(character for character in text if character.isprintable() or character == "\n")


def list_interviews(db: sqlite3.Connection) -> list[str]:
    lines = []
    for row in db.execute("SELECT * FROM interview ORDER BY week DESC"):
        line = f"{row['id']}  {row['week']}  {row['editor_id']}  {row['group_id']}  {row['state']}"
        if row["withdrawn_at"] is not None:
            line += " withdrawn"
        if row["state"] == "failed":
            line += f" ({row['failed_reason']})"
        lines.append(line)
    return lines or ["no interviews yet"]


def show_interview(db: sqlite3.Connection, interview_id: int) -> list[str]:
    interview = db.execute("SELECT * FROM interview WHERE id = ?", (interview_id,)).fetchone()
    if interview is None:
        raise ValueError(f"no interview {interview_id}")
    lines = [
        (
            f"Interview {interview_id}: {printable(interview['display_name'])} ({printable(interview['maker'])}),"
            f" {printable(interview['group_title'])}, week {interview['week']}, {interview['state']}"
        ),
        "",
    ]
    for answer in db.execute(
        "SELECT position, question, text FROM interview_answer WHERE interview_id = ? ORDER BY position",
        (interview_id,),
    ):
        lines += [
            f"{answer['position']}. {printable(answer['question'])}",
            "(no answer yet)" if answer["text"] is None else printable(answer["text"]),
            "",
        ]
    return lines


def withdraw(db: sqlite3.Connection, interview_id: int, now: datetime) -> str:
    changed = db.execute(
        "UPDATE interview SET withdrawn_at = ? WHERE id = ? AND state = 'published' AND withdrawn_at IS NULL",
        (to_db(now), interview_id),
    ).rowcount
    if not changed:
        interview = db.execute("SELECT state FROM interview WHERE id = ?", (interview_id,)).fetchone()
        if interview is None:
            raise ValueError(f"no interview {interview_id}")
        if interview["state"] != "published":
            raise ValueError(f"interview {interview_id} is not published")
        raise ValueError(f"interview {interview_id} is already withdrawn")
    return f"interview {interview_id} withdrawn"


def restore(db: sqlite3.Connection, interview_id: int) -> str:
    changed = db.execute(
        "UPDATE interview SET withdrawn_at = NULL WHERE id = ? AND withdrawn_at IS NOT NULL", (interview_id,)
    ).rowcount
    if not changed:
        if db.execute("SELECT 1 FROM interview WHERE id = ?", (interview_id,)).fetchone() is None:
            raise ValueError(f"no interview {interview_id}")
        raise ValueError(f"interview {interview_id} is not withdrawn")
    return f"interview {interview_id} restored"


def list_suggestions(db: sqlite3.Connection) -> list[str]:
    lines = []
    for row in db.execute(
        "SELECT s.id, s.text, s.created_at, s.handled_at, interview.editor_id, interview.withdrawn_at"
        " FROM question_suggestion AS s JOIN interview ON interview.id = s.interview_id"
        " ORDER BY s.handled_at IS NOT NULL, s.id"
    ):
        state = "new" if row["handled_at"] is None else "done"
        line = f"{row['id']}  {row['created_at'][:10]}  {row['editor_id']}  {state}"
        if row["withdrawn_at"] is not None:
            line += "  (interview withdrawn)"
        lines.append(line)
        # Every line of the text is indented: none of them can pass for a suggestion's first line.
        lines += [f"  {part}" for part in printable(row["text"]).split("\n")]
    return lines or ["no suggestions yet"]


def mark_suggestion_done(db: sqlite3.Connection, suggestion_id: int, now: datetime) -> str:
    changed = db.execute(
        "UPDATE question_suggestion SET handled_at = ? WHERE id = ? AND handled_at IS NULL",
        (to_db(now), suggestion_id),
    ).rowcount
    if not changed:
        if db.execute("SELECT 1 FROM question_suggestion WHERE id = ?", (suggestion_id,)).fetchone() is None:
            raise ValueError(f"no suggestion {suggestion_id}")
        raise ValueError(f"suggestion {suggestion_id} is already done")
    return f"suggestion {suggestion_id} marked done"
