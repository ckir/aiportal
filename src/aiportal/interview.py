"""The weekly interview: which model is asked which group of questions, and when.

No gateway call is made inside a transaction.
"""

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aiportal.checks import check_answer, links_in
from aiportal.db import from_db, to_db, transaction
from aiportal.gateway import Attempt, GatewayUnreachable
from aiportal.interview_config import Group, InterviewConfig
from aiportal.newsroom import (
    Newsroom,
    _clean,
    _close_attempt,
    _on_duty,
    _open_attempt,
    _write_note,
)
from aiportal.roster import Editor, Roster, authorship_ok

INTERVIEW_INSTRUCTIONS = (
    "You are being interviewed for a public website that shows what AI models write. "
    "The interview will be published under your name, so you may say which model you are. "
    "Answer each question in your own voice, in 150 to 400 words of plain prose, "
    "with no headings, no lists and no links. You may refer to what you said earlier. "
    "Answer the question that was asked."
)


def week_of(now: datetime, timezone: ZoneInfo, weekday: int) -> str:
    """The first day of the interview week that holds `now`, as a local ISO date."""
    today: date = now.astimezone(timezone).date()
    return (today - timedelta(days=(today.weekday() - weekday) % 7)).isoformat()


def _may_be_interviewed(editor: Editor) -> bool:
    """Without upstream ids authorship cannot be checked."""
    return bool(editor.interviews and editor.upstream_ids)


def _eligible(roster: Roster) -> list[Editor]:
    """Those who may be interviewed, in roster order."""
    return [editor for editor in roster.editors if _may_be_interviewed(editor)]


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
        _write_note(newsroom, "interview_questions_used_up", "no roster model owes any group")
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


def work_interview(newsroom: Newsroom) -> str | None:
    """Continue the open interview or start this week's; make at most one call.

    The interview's state afterwards ('open', 'published', 'failed'), None when there is none.
    """
    config = newsroom.interview
    if config is None:
        return None
    db = newsroom.db
    interview = db.execute("SELECT * FROM interview WHERE state = 'open'").fetchone()
    if interview is None:
        interview_id = start_interview(newsroom)
        if interview_id is None:
            return None
        interview = db.execute("SELECT * FROM interview WHERE id = ?", (interview_id,)).fetchone()
    answers = db.execute(
        "SELECT * FROM interview_answer WHERE interview_id = ? ORDER BY position", (interview["id"],)
    ).fetchall()
    unanswered = next((answer for answer in answers if answer["text"] is None), None)

    editor = newsroom.roster.get(interview["editor_id"])
    now = newsroom.clock()
    if editor is None or not _may_be_interviewed(editor):
        reason = "left_roster"
    elif unanswered is None:
        with transaction(db):
            _publish(newsroom, interview["id"])
        return "published"
    elif now >= from_db(interview["deadline_at"]):
        reason = "deadline"
    elif interview["calls_used"] >= config.interview_max_calls:
        reason = "calls"
    elif interview["wait_until"] is not None and now < from_db(interview["wait_until"]):
        return "open"
    else:
        return _ask(newsroom, interview, editor, answers, unanswered)
    with transaction(db):
        _fail(newsroom, interview, reason)
    return "failed"


def _messages(answers: list[sqlite3.Row], asked: sqlite3.Row) -> list[dict[str, str]]:
    """The conversation so far and the next question, in English only."""
    messages = [{"role": "system", "content": INTERVIEW_INSTRUCTIONS}]
    for answer in answers:
        if answer["text"] is not None:
            messages.append({"role": "user", "content": answer["question"]})
            messages.append({"role": "assistant", "content": answer["text"]})
    messages.append({"role": "user", "content": asked["question"]})
    return messages


def _ask(
    newsroom: Newsroom, interview: sqlite3.Row, editor: Editor, answers: list[sqlite3.Row], asked: sqlite3.Row
) -> str:
    """One call for one question; the interview's state afterwards."""
    with transaction(newsroom.db):
        attempt_id = _open_attempt(
            newsroom, editor.id, "interview", interview_id=interview["id"], position=asked["position"]
        )
        _add_calls(newsroom, interview["id"], 1)
    reply = newsroom.client.complete(
        editor.id,
        _messages(answers, asked),
        purpose="interview",
        max_tokens=newsroom.interview.interview_max_tokens,
        timeout_s=newsroom.interview.interview_timeout_s,
    )
    with transaction(newsroom.db):
        if reply.outcome == "answered":
            last = all(answer["text"] is not None or answer["id"] == asked["id"] for answer in answers)
            return _take_answer(newsroom, interview, editor, asked, attempt_id, reply, last=last)
        _close_attempt(newsroom, attempt_id, reply)
        # No model was reached or it turned the call down: the call is not counted against the cap.
        if reply.outcome in ("refused", "unreachable"):
            _add_calls(newsroom, interview["id"], -1)
        if reply.outcome == "refused":
            wait = timedelta(minutes=newsroom.interview.interview_refusal_wait_minutes)
            newsroom.db.execute(
                "UPDATE interview SET wait_until = ? WHERE id = ?",
                (to_db(reply.retry_at or newsroom.clock() + wait), interview["id"]),
            )
    return "open"


def _take_answer(
    newsroom: Newsroom,
    interview: sqlite3.Row,
    editor: Editor,
    asked: sqlite3.Row,
    attempt_id: int,
    reply: Attempt,
    *,
    last: bool,
) -> str:
    """Check and keep an answer, inside the caller's transaction; the interview's state."""
    text = _clean(reply.text or "")
    if authorship_ok(editor, reply.routed_via):
        # No names: the interview is signed, so a model may say which it is.
        codes = check_answer(
            text,
            reply.finish_reason,
            (),
            min_words=newsroom.interview.interview_min_words,
            max_words=newsroom.interview.interview_max_words,
        )
        if links_in(text):
            codes.append("has_link")
    else:
        codes = ["wrong_author"]
    _close_attempt(newsroom, attempt_id, reply, codes, not codes)
    if codes:
        if asked["reasks"]:
            _fail(newsroom, interview, "checks")
            return "failed"
        newsroom.db.execute("UPDATE interview_answer SET reasks = 1 WHERE id = ?", (asked["id"],))
        return "open"
    newsroom.db.execute(
        "UPDATE interview_answer SET text = ?, routed_via = ?, accepted_at = ? WHERE id = ?",
        (text, reply.routed_via_raw, to_db(newsroom.clock()), asked["id"]),
    )
    newsroom.db.execute("UPDATE interview SET wait_until = NULL WHERE id = ?", (interview["id"],))
    if not last:
        return "open"
    _publish(newsroom, interview["id"])
    return "published"


def _add_calls(newsroom: Newsroom, interview_id: int, number: int) -> None:
    newsroom.db.execute("UPDATE interview SET calls_used = calls_used + ? WHERE id = ?", (number, interview_id))


def _publish(newsroom: Newsroom, interview_id: int) -> None:
    """Publish, keeping the questions the model suggests, inside the caller's transaction."""
    at = to_db(newsroom.clock())
    newsroom.db.execute("UPDATE interview SET state = 'published', published_at = ? WHERE id = ?", (at, interview_id))
    newsroom.db.execute(
        "INSERT INTO question_suggestion (interview_id, question_id, text, created_at)"
        " SELECT interview_id, question_id, text, ? FROM interview_answer"
        " WHERE interview_id = ? AND asks_for_questions = 1 ORDER BY position",
        (at, interview_id),
    )


def _fail(newsroom: Newsroom, interview: sqlite3.Row, reason: str) -> None:
    """Fail the interview and record the model's try, inside the caller's transaction."""
    newsroom.db.execute(
        "UPDATE interview SET state = 'failed', failed_reason = ? WHERE id = ?", (reason, interview["id"])
    )
    newsroom.db.execute(
        "INSERT OR IGNORE INTO interview_try (editor_id, group_id, week, reason, created_at)"
        " VALUES (?, ?, ?, 'failed', ?)",
        (interview["editor_id"], interview["group_id"], interview["week"], to_db(newsroom.clock())),
    )
    _write_note(newsroom, "interview_failed", f"{interview['editor_id']} on {interview['group_id']}: {reason}")
