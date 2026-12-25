"""The weekly interview: which model is asked which group of questions, and when.

No gateway call is made inside a transaction.
"""

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aiportal.db import to_db, transaction
from aiportal.gateway import GatewayUnreachable
from aiportal.interview_config import Group, InterviewConfig
from aiportal.newsroom import Newsroom, _on_duty, _write_note
from aiportal.roster import Editor, Roster


def week_of(now: datetime, timezone: ZoneInfo, weekday: int) -> str:
    """The first day of the interview week that holds `now`, as a local ISO date."""
    today: date = now.astimezone(timezone).date()
    return (today - timedelta(days=(today.weekday() - weekday) % 7)).isoformat()


def _eligible(roster: Roster) -> list[Editor]:
    """Those who may be interviewed: without upstream ids authorship cannot be checked."""
    return [editor for editor in roster.editors if editor.interviews and editor.upstream_ids]


def owing(
    db: sqlite3.Connection, roster: Roster, config: InterviewConfig, group: Group, week: str
) -> list[Editor]:
    """Roster order. Reads only."""
    # A withdrawn interview stays published, so it counts as done.
    done = {
        row[0]
        for row in db.execute(
            "SELECT editor_id FROM interview WHERE group_id = ? AND state = 'published'", (group.id,)
        )
    }
    # This week's tries do not count yet: an interview may still start.
    tries = dict(
        db.execute(
            "SELECT editor_id, count(*) FROM interview_try WHERE group_id = ? AND week < ? GROUP BY editor_id",
            (group.id, week),
        ).fetchall()
    )
    return [
        editor
        for editor in _eligible(roster)
        if editor.id not in done and tries.get(editor.id, 0) < config.interview_tries
    ]


def _unpassed(db: sqlite3.Connection, config: InterviewConfig) -> Iterator[Group]:
    passed = {row[0] for row in db.execute("SELECT group_id FROM interview_group")}
    return (group for group in config.groups if group.id not in passed)


def current_group(db: sqlite3.Connection, roster: Roster, config: InterviewConfig, week: str) -> Group | None:
    """The first group, in file order, that is not passed and that somebody owes. Reads only."""
    return next((group for group in _unpassed(db, config) if owing(db, roster, config, group, week)), None)


def start_interview(newsroom: Newsroom) -> int | None:
    """Start this week's interview if one is due and a model is ready; its id."""
    config = newsroom.interview
    if config is None or not config.interviews_enabled:
        return None
    now = newsroom.clock()
    timezone = newsroom.config.timezone
    if now.astimezone(timezone).time() < newsroom.config.not_before:
        return None
    week = week_of(now, timezone, config.interview_weekday)
    db = newsroom.db
    if db.execute("SELECT 1 FROM interview WHERE week = ? OR state = 'open'", (week,)).fetchone() is not None:
        return None
    # Before any group is looked at: passing one while every model is switched off would use it up.
    if not _eligible(newsroom.roster):
        _write_note(newsroom, "interview_nobody_eligible", "no roster model may be interviewed")
        return None
    for group in _unpassed(db, config):
        owed = owing(db, newsroom.roster, config, group, week)
        if owed:
            break
        db.execute("INSERT INTO interview_group (group_id, passed_at) VALUES (?, ?)", (group.id, to_db(now)))
    else:
        _write_note(newsroom, "interview_questions_used_up", "every model has answered every group")
        return None

    try:
        on_duty = {editor.id for editor in _on_duty(newsroom)}
    except GatewayUnreachable:
        return None
    ready = [editor for editor in owed if editor.id in on_duty]
    if not ready:
        _record_not_ready(newsroom, group, owed, week)
        return None
    return _insert_interview(newsroom, group, _longest_ago(db, ready), week)


def _record_not_ready(newsroom: Newsroom, group: Group, owed: list[Editor], week: str) -> None:
    """One try for each owing model and week, dropped if an interview starts later in the week."""
    with transaction(newsroom.db):
        _write_note(newsroom, "interview_no_model_ready", f"no model that owes the group {group.id} is ready")
        created_at = to_db(newsroom.clock())
        newsroom.db.executemany(
            "INSERT OR IGNORE INTO interview_try (editor_id, group_id, week, reason, created_at)"
            " VALUES (?, ?, ?, 'not_ready', ?)",
            [(editor.id, group.id, week, created_at) for editor in owed],
        )


def _longest_ago(db: sqlite3.Connection, ready: list[Editor]) -> Editor:
    """The one interviewed longest ago; never interviewed comes first, ties keep the order given."""
    latest = dict(db.execute("SELECT editor_id, max(started_at) FROM interview GROUP BY editor_id").fetchall())
    return min(ready, key=lambda editor: latest.get(editor.id, ""))


def _insert_interview(newsroom: Newsroom, group: Group, editor: Editor, week: str) -> int:
    """The interview and one unanswered row for each question of its group."""
    started_at = newsroom.clock()
    deadline_at = started_at + timedelta(hours=newsroom.interview.interview_deadline_hours)
    with transaction(newsroom.db):
        newsroom.db.execute("DELETE FROM interview_try WHERE week = ? AND reason = 'not_ready'", (week,))
        interview_id = newsroom.db.execute(
            "INSERT INTO interview (week, group_id, group_title, group_title_el, editor_id, display_name,"
            " maker, family, state, started_at, deadline_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?)",
            (
                week,
                group.id,
                group.title,
                group.title_el,
                editor.id,
                editor.display_name,
                editor.maker,
                editor.family,
                to_db(started_at),
                to_db(deadline_at),
            ),
        ).lastrowid
        newsroom.db.executemany(
            "INSERT INTO interview_answer (interview_id, position, question_id, question, question_el,"
            " asks_for_questions) VALUES (?, ?, ?, ?, ?, ?)",
            [
                (interview_id, position, q.id, q.text, q.text_el, q.asks_for_questions)
                for position, q in enumerate(group.questions, 1)
            ],
        )
    return interview_id
