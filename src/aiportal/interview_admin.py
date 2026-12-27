"""What the owner reads and does about interviews and suggested questions.

Each function takes an open connection and returns the lines to print; a refusal is a `ValueError`
with the message to print. Each change is one statement whose WHERE clause holds its condition, so
that a newsroom run cannot come between the check and the change.
"""

import re
import sqlite3
from collections.abc import Sequence
from datetime import datetime

from aiportal.db import to_db, transaction


def printable(text: str) -> str:
    """Without the characters that could move the cursor; the newline stays.

    A tab or another unprintable space becomes one space, so that it still separates its words.
    """
    return "".join(
        character if character.isprintable() or character == "\n" else " " if character.isspace() else ""
        for character in text
    )


def _indented(text: str, indent: str) -> list[str]:
    """Model text behind a margin: none of its lines can pass for a line of the listing itself."""
    return [indent + line for line in printable(text).split("\n")]


def _check_id(kind: str, number: int) -> None:
    """An id the database cannot hold names nothing; sqlite would raise `OverflowError` for it."""
    if not -(2**63) <= number < 2**63:
        raise ValueError(f"no {kind} {number}")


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
    _check_id("interview", interview_id)
    interview = db.execute("SELECT * FROM interview WHERE id = ?", (interview_id,)).fetchone()
    if interview is None:
        raise ValueError(f"no interview {interview_id}")
    withdrawn = "" if interview["withdrawn_at"] is None else ", withdrawn"
    lines = [
        (
            f"Interview {interview_id}: {printable(interview['display_name'])} ({printable(interview['maker'])}),"
            f" {printable(interview['group_title'])}, week {interview['week']}, {interview['state']}{withdrawn}"
        ),
        "",
    ]
    for answer in db.execute(
        "SELECT position, question, text FROM interview_answer WHERE interview_id = ? ORDER BY position",
        (interview_id,),
    ):
        text = "(no answer yet)" if answer["text"] is None else answer["text"]
        lines += [f"{answer['position']}. {printable(answer['question'])}", *_indented(text, "   "), ""]
    return lines


def withdraw(db: sqlite3.Connection, interview_id: int, now: datetime) -> str:
    _check_id("interview", interview_id)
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
    _check_id("interview", interview_id)
    changed = db.execute(
        "UPDATE interview SET withdrawn_at = NULL WHERE id = ? AND withdrawn_at IS NOT NULL", (interview_id,)
    ).rowcount
    if not changed:
        if db.execute("SELECT 1 FROM interview WHERE id = ?", (interview_id,)).fetchone() is None:
            raise ValueError(f"no interview {interview_id}")
        raise ValueError(f"interview {interview_id} is not withdrawn")
    return f"interview {interview_id} restored"


def list_suggestions(db: sqlite3.Connection, *, with_done: bool = False) -> list[str]:
    """The questions models suggested, those for interviews first; the done ones are only counted, unless asked for."""
    lines: list[str] = []
    done = 0
    for letter, heading, rows in (
        ("i", "for interviews (config/interview.toml):", db.execute(
            "SELECT s.id, s.text, s.created_at, s.handled_at, interview.editor_id, interview.withdrawn_at"
            " FROM question_suggestion AS s JOIN interview ON interview.id = s.interview_id"
            " ORDER BY s.handled_at IS NOT NULL, s.id"
        )),
        ("p", "for the daily edition (config/prompts.toml):", db.execute(
            "SELECT id, text, created_at, handled_at, suggested_by AS editor_id, NULL AS withdrawn_at"
            " FROM suggestion ORDER BY handled_at IS NOT NULL, id"
        )),
    ):
        section: list[str] = []
        for row in rows:
            if row["handled_at"] is not None:
                done += 1
                if not with_done:
                    continue
            state = "new" if row["handled_at"] is None else "done"
            line = f"{letter}{row['id']}  {row['created_at'][:10]}  {row['editor_id']}  {state}"
            if row["withdrawn_at"] is not None:
                line += "  (interview withdrawn)"
            section.append(line)
            section += _indented(row["text"], "  ")
        if section:
            lines += [*([""] if lines else []), heading, *section]
    if done and not with_done:
        lines += ["" if lines else "no new suggestions", f"({done} done; --all shows them)"]
    return lines or ["no suggestions yet"]


_SUGGESTION_TABLES = {"i": "question_suggestion", "p": "suggestion"}
# Eighteen digits always fit in SQLite's integer.
_SUGGESTION_IDS = re.compile(r"([ip])([0-9]{1,18})(?:-([ip])?([0-9]{1,18}))?")


def mark_suggestions_done(db: sqlite3.Connection, wanted: Sequence[str], now: datetime) -> list[str]:
    """Marks each `p7`, `i2` or range `p1-p7`: all that was asked for, or nothing when any part is refused.

    In a range, those already done and numbers never used are passed over.
    """
    with transaction(db):
        return [_mark_done(db, item, now) for item in wanted]


def _mark_done(db: sqlite3.Connection, item: str, now: datetime) -> str:
    found = _SUGGESTION_IDS.fullmatch(item)
    if found is None and item.isascii() and item.isdigit():
        raise ValueError(f"say i{item} (for interviews) or p{item} (for the daily edition)")
    if found is None or found[3] not in (None, found[1]):
        raise ValueError(f"{item!r} is not a suggestion's number (p7) or a range (p1-p7)")
    table = _SUGGESTION_TABLES[found[1]]
    first, last = int(found[2]), int(found[4] or found[2])
    changed = db.execute(
        f"UPDATE {table} SET handled_at = ? WHERE id BETWEEN ? AND ? AND handled_at IS NULL",
        (to_db(now), first, last),
    ).rowcount
    if found[4] is not None:
        if not changed:
            raise ValueError(f"no new suggestion in {item}")
        return f"suggestions {item}: {changed} marked done"
    if not changed:
        if db.execute(f"SELECT 1 FROM {table} WHERE id = ?", (first,)).fetchone() is None:
            raise ValueError(f"no suggestion {item}")
        raise ValueError(f"suggestion {item} is already done")
    return f"suggestion {item} marked done"
