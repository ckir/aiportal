"""The newsroom: starting an edition, commissioning its answers and publishing the matchup.

No gateway call is made inside a transaction: each call sits between two short ones.
"""

import json
import logging
import secrets
import sqlite3
import time
import traceback
from collections.abc import Callable, Collection, Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from aiportal.checks import check_answer
from aiportal.chief import chief_messages, read_suggestions
from aiportal.db import from_db, to_db, transaction
from aiportal.gateway import Attempt, GatewayClient, GatewayUnreachable
from aiportal.interview_config import InterviewConfig
from aiportal.newsroom_config import NewsroomConfig, Prompt
from aiportal.portal_config import PortalConfig
from aiportal.portrait_config import PortraitConfig
from aiportal.roster import Editor, Roster, authorship_ok
from aiportal.space import SpaceClient

# The word range asked for is inside the accepted one, so a slight miss is not dropped.
ANSWER_INSTRUCTIONS = (
    "Answer the prompt in your own voice, in 150 to 450 words of plain prose. "
    "You may say you are an AI. Do not say which model you are or who made you, "
    "and do not name any AI model, family or company. "
    "Use no headings, no lists and no links."
)
_LIVE_STATES = ("pending", "waiting", "delivered")
# The kinds of the notes the current firing has written; None outside `run_once`. The table
# cannot tell: writing a kind a second time on a day changes no more than the row's `at`.
_firing_notes: ContextVar[list[str] | None] = ContextVar("_firing_notes", default=None)
_LOGGER = logging.getLogger(__name__)


class GatewayClosed(Exception):
    """The gateway could not be asked, so nothing is known about who is left."""


@dataclass(frozen=True)
class Newsroom:
    db: sqlite3.Connection
    client: GatewayClient
    roster: Roster
    prompts: tuple[Prompt, ...]
    config: NewsroomConfig
    clock: Callable[[], datetime]  # aware UTC, read afresh at each step
    interview: InterviewConfig | None = None
    portraits: PortraitConfig | None = None
    portal: PortalConfig | None = None
    pause: Callable[[float], None] = time.sleep
    # The client of a Space, which the caller closes. It raises SettingsError without a usable token
    # file; None where no painter on a Space is to step in.
    open_space: Callable[[str], SpaceClient] | None = None


def _clean(text: str) -> str:
    """Model text with any lone surrogate replaced, so that it can be written."""
    return text.encode("utf-8", "replace").decode("utf-8")


def _write_note(newsroom: Newsroom, kind: str, text: str) -> None:
    """One row per day and kind: a later note moves `at` and the text; `detail` keeps the first time.

    One statement, so it may be used inside a transaction or on its own.
    """
    now = newsroom.clock()
    day = now.astimezone(newsroom.config.timezone).date().isoformat()
    at = to_db(now)
    newsroom.db.execute(
        "INSERT INTO note (at, day, kind, detail) VALUES (?, ?, ?, ?)"
        " ON CONFLICT (day, kind) DO UPDATE SET at = excluded.at,"
        " detail = json_set(detail, '$.text', json_extract(excluded.detail, '$.text'))",
        (at, day, kind, json.dumps({"first_at": at, "text": text})),
    )
    if (written := _firing_notes.get()) is not None:
        written.append(kind)


def _on_duty(newsroom: Newsroom) -> list[Editor]:
    """The editors the gateway lists as ready now; raises `GatewayUnreachable` when it cannot say."""
    return newsroom.roster.on_duty(newsroom.client.list_models())


def _last_turns(newsroom: Newsroom) -> dict[str, int]:
    """Each editor's newest assignment id. A turn is being asked, as a standby too, whatever came of it."""
    return dict(newsroom.db.execute("SELECT editor_id, max(id) FROM assignment GROUP BY editor_id").fetchall())


def _rank(
    newsroom: Newsroom,
    on_duty: list[Editor],
    exclude_ids: Collection[str] = (),
    exclude_families: Collection[str] = (),
) -> list[Editor]:
    """Those who may be commissioned, longest-rested first; those whose last answer failed come last."""
    # Only calls that reached a model count. `IS NOT`: most failures have no check codes.
    accepted = {
        row["editor_id"]: row["accepted"]
        for row in newsroom.db.execute(
            "SELECT editor_id, accepted FROM attempt WHERE purpose = 'answer'"
            " AND outcome IS NOT NULL AND outcome != 'unreachable' AND check_codes IS NOT ? ORDER BY id",
            (json.dumps(["interrupted"]),),
        )
    }
    turns = _last_turns(newsroom)
    return sorted(
        (
            editor
            for editor in on_duty
            if editor.upstream_ids and editor.id not in exclude_ids and editor.family not in exclude_families
        ),
        # Assignment ids start at 1, and the sort keeps roster order among equals.
        key=lambda editor: (not accepted.get(editor.id, True), turns.get(editor.id, 0)),
    )


def pick_writers(newsroom: Newsroom, eligible: Sequence[Editor], size: int) -> list[Editor]:
    """Up to `size` editors of different families: the longest-rested, then those least met.

    Editors have met when a published matchup holds an entry of each. Those asked in the last
    edition, its standbys too, sit out while others are left. A failed answer does not move an
    editor back here, or it would never get another turn.
    """
    turns = _last_turns(newsroom)
    rested = sorted(eligible, key=lambda editor: turns.get(editor.id, 0))
    met = {
        (row["one"], row["other"]): row["times"]
        for row in newsroom.db.execute(
            "SELECT a.editor_id AS one, b.editor_id AS other, count(*) AS times FROM entry AS a"
            " JOIN entry AS b ON b.matchup_id = a.matchup_id AND b.id != a.id"
            " JOIN matchup ON matchup.id = a.matchup_id WHERE matchup.state = 'published'"
            " GROUP BY a.editor_id, b.editor_id"
        )
    }
    last_asked = {
        row["editor_id"]
        for row in newsroom.db.execute(
            "SELECT editor_id FROM assignment WHERE matchup_id = (SELECT max(id) FROM matchup)"
        )
    }
    picked: list[Editor] = []
    while len(picked) < size:
        families = {editor.family for editor in picked}
        left = [editor for editor in rested if editor.family not in families]
        if not left:
            break
        bench = [editor for editor in left if editor.id not in last_asked] or left
        # `min` keeps the first of equals: the longest-rested.
        picked.append(min(bench, key=lambda editor: sum(met.get((editor.id, other.id), 0) for other in picked)))
    return picked


def eligible_editors(
    newsroom: Newsroom, exclude_ids: Collection[str] = (), exclude_families: Collection[str] = ()
) -> list[Editor] | None:
    try:
        on_duty = _on_duty(newsroom)
    except GatewayUnreachable:
        return None
    return _rank(newsroom, on_duty, exclude_ids, exclude_families)


def unused_prompts(newsroom: Newsroom) -> list[Prompt]:
    """The bank, longest-rested first, without the prompt run last unless it is the only one.

    Prompts that never ran come first, in bank order. A run is a matchup in any state.
    """
    last_run = {
        row["prompt_id"]: row["id"]
        for row in newsroom.db.execute("SELECT prompt_id, max(id) AS id FROM matchup GROUP BY prompt_id")
    }
    # Matchup ids start at 1, and the sort keeps bank order among equals.
    rested = sorted(newsroom.prompts, key=lambda prompt: last_run.get(prompt.id, 0))
    if len(rested) > 1 and rested[-1].id in last_run:
        del rested[-1]
    return rested


def _open_attempt(
    newsroom: Newsroom,
    editor_id: str,
    purpose: str,
    assignment_id: int | None = None,
    edition_id: int | None = None,
    *,
    interview_id: int | None = None,
    position: int | None = None,
) -> int:
    """The row written before a call; a null outcome marks a call that has not come back."""
    return newsroom.db.execute(
        "INSERT INTO attempt (assignment_id, edition_id, editor_id, purpose, started_at, interview_id, position)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (assignment_id, edition_id, editor_id, purpose, to_db(newsroom.clock()), interview_id, position),
    ).lastrowid


def _close_attempt(
    newsroom: Newsroom,
    attempt_id: int,
    reply: Attempt,
    codes: list[str] | None = None,
    accepted: bool | None = None,
) -> None:
    newsroom.db.execute(
        "UPDATE attempt SET outcome = ?, status_code = ?, finish_reason = ?, routed_via = ?,"
        " fallback_trail = ?, retry_at = ?, duration_s = ?, check_codes = ?, accepted = ? WHERE id = ?",
        (
            reply.outcome,
            reply.status_code,
            None if reply.finish_reason is None else _clean(reply.finish_reason),
            reply.routed_via_raw,
            reply.fallback_trail,
            None if reply.retry_at is None else to_db(reply.retry_at),
            reply.duration_s,
            None if codes is None else json.dumps(codes),
            accepted,
            attempt_id,
        ),
    )


def start_edition(newsroom: Newsroom) -> int | None:
    """A new edition with its matchup and assignments; None, with a note, when none can be."""
    # Read before any call: one that crosses local midnight must not take the next day's edition.
    day = newsroom.clock().astimezone(newsroom.config.timezone).date()
    try:
        on_duty = _on_duty(newsroom)
    except GatewayUnreachable as error:
        # Its message is this program's own words: it never quotes the key.
        _write_note(newsroom, "gateway_closed", str(error))
        return None
    eligible = _rank(newsroom, on_duty)
    if len({editor.family for editor in eligible}) < 2:
        _write_note(newsroom, "too_few_editors", "fewer than two families can be asked")
        return None
    # Neither is a model's choice: a chief repeats some prompts and writers and never takes others.
    prompt = next(iter(unused_prompts(newsroom)), None)
    if prompt is None:
        _write_note(newsroom, "no_prompts", "the prompt bank is empty")
        return None
    writers = pick_writers(newsroom, eligible, newsroom.config.matchup_size)
    with transaction(newsroom.db):
        edition_id = _insert_edition(newsroom, prompt, writers, day)
    _ask_for_suggestions(newsroom, edition_id, {editor.id for editor in on_duty})
    return edition_id


def _ask_for_suggestions(newsroom: Newsroom, edition_id: int, ready: Collection[str]) -> None:
    """At most one call to a chief for new prompts; the edition does not depend on what comes of it."""
    chief = next((id for id in newsroom.config.chiefs if id in ready), None)
    if chief is None:
        return
    with transaction(newsroom.db):
        attempt_id = _open_attempt(newsroom, chief, "chief", edition_id=edition_id)
        _add_calls(newsroom, edition_id, 1)
    reply = newsroom.client.complete(
        chief,
        chief_messages(newsroom.prompts),
        purpose="chief",
        max_tokens=newsroom.config.chief_max_tokens,
        timeout_s=newsroom.config.chief_timeout_s,
    )
    with transaction(newsroom.db):
        _close_attempt(newsroom, attempt_id, reply)
        if reply.outcome == "unreachable":
            # As for an answer: no model was reached, so the call is not counted.
            _add_calls(newsroom, edition_id, -1)
        for text in read_suggestions(reply.text):
            newsroom.db.execute(
                "INSERT INTO suggestion (edition_id, text, suggested_by, created_at) VALUES (?, ?, ?, ?)",
                (edition_id, _clean(text), chief, to_db(newsroom.clock())),
            )


def _insert_edition(newsroom: Newsroom, prompt: Prompt, writers: Sequence[Editor], day: date) -> int:
    """The edition, its matchup and assignments, inside the caller's transaction."""
    started_at = newsroom.clock()
    deadline_at = started_at + timedelta(minutes=newsroom.config.deadline_minutes)
    # `planned_by` held the chief's id, or "fallback", while a chief picked the writers.
    edition_id = newsroom.db.execute(
        "INSERT INTO edition (day, started_at, deadline_at, planned_by) VALUES (?, ?, ?, 'rotation')",
        (day.isoformat(), to_db(started_at), to_db(deadline_at)),
    ).lastrowid
    matchup_id = newsroom.db.execute(
        "INSERT INTO matchup (edition_id, kind, prompt_id, prompt_text, prompt_text_el, instructions, state)"
        " VALUES (?, 'prompt', ?, ?, ?, ?, 'open')",
        (edition_id, prompt.id, prompt.text, prompt.text_el, ANSWER_INSTRUCTIONS),
    ).lastrowid
    for slot, editor in enumerate(writers, 1):
        _insert_assignment(newsroom, matchup_id, slot, editor)
    return edition_id


def _insert_assignment(
    newsroom: Newsroom, matchup_id: int, slot: int, editor: Editor, replaces: int | None = None
) -> int:
    return newsroom.db.execute(
        "INSERT INTO assignment (matchup_id, slot, editor_id, family, state, replaces)"
        " VALUES (?, ?, ?, ?, 'pending', ?)",
        (matchup_id, slot, editor.id, editor.family, replaces),
    ).lastrowid


def _assignment(newsroom: Newsroom, assignment_id: int) -> sqlite3.Row:
    """The assignment with what its matchup and edition say about it."""
    return newsroom.db.execute(
        "SELECT assignment.*, matchup.edition_id, matchup.prompt_text, matchup.instructions,"
        " edition.calls_used, edition.deadline_at FROM assignment"
        " JOIN matchup ON matchup.id = assignment.matchup_id"
        " JOIN edition ON edition.id = matchup.edition_id WHERE assignment.id = ?",
        (assignment_id,),
    ).fetchone()


def _set_state(
    newsroom: Newsroom, assignment_id: int, state: str, *, retry_at: datetime | None = None, repeats: int = 0
) -> None:
    """`repeats` is added to the count of times asked again."""
    newsroom.db.execute(
        "UPDATE assignment SET state = ?, retry_at = ?, repeats = repeats + ? WHERE id = ?",
        (state, None if retry_at is None else to_db(retry_at), repeats, assignment_id),
    )


def _add_calls(newsroom: Newsroom, edition_id: int, number: int) -> None:
    newsroom.db.execute("UPDATE edition SET calls_used = calls_used + ? WHERE id = ?", (number, edition_id))


def commission(newsroom: Newsroom, assignment_id: int) -> str:
    """At most one call for one pending assignment; its new state, or "unreachable"."""
    row = _assignment(newsroom, assignment_id)
    if row["state"] != "pending":
        return row["state"]
    editor = newsroom.roster.get(row["editor_id"])
    if editor is None:
        with transaction(newsroom.db):
            _set_state(newsroom, assignment_id, "cancelled")
        return "cancelled"
    if row["calls_used"] >= newsroom.config.max_calls_per_edition:
        with transaction(newsroom.db):
            _set_state(newsroom, assignment_id, "failed")
            _write_note(newsroom, "cap_reached", "the edition has used all its calls")
        return "failed"

    with transaction(newsroom.db):
        attempt_id = _open_attempt(newsroom, editor.id, "answer", assignment_id, row["edition_id"])
        _add_calls(newsroom, row["edition_id"], 1)
    reply = newsroom.client.complete(
        editor.id,
        [{"role": "system", "content": row["instructions"]}, {"role": "user", "content": row["prompt_text"]}],
        purpose="answer",
        max_tokens=newsroom.config.answer_max_tokens,
        timeout_s=newsroom.config.answer_timeout_s,
    )
    if reply.outcome == "answered":
        return _take_answer(newsroom, row, editor, attempt_id, reply)
    return _take_no_answer(newsroom, row, attempt_id, reply)


def _take_answer(newsroom: Newsroom, row: sqlite3.Row, editor: Editor, attempt_id: int, reply: Attempt) -> str:
    text = _clean(reply.text or "")
    if authorship_ok(editor, reply.routed_via):
        codes = check_answer(
            text,
            reply.finish_reason,
            newsroom.roster.names(),
            min_words=newsroom.config.answer_min_words,
            max_words=newsroom.config.answer_max_words,
        )
    else:
        codes = ["wrong_author"]
    # Design 6.6: an answer whose only fault is naming a model is asked for once more.
    ask_again = codes == ["names_a_model"] and row["repeats"] == 0
    state = "delivered" if not codes else "pending" if ask_again else "failed"
    with transaction(newsroom.db):
        _close_attempt(newsroom, attempt_id, reply, codes, not codes)
        _set_state(newsroom, row["id"], state, repeats=int(ask_again))
        if state == "delivered":
            newsroom.db.execute(
                "INSERT INTO entry (matchup_id, assignment_id, editor_id, family, text, routed_via, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    row["matchup_id"],
                    row["id"],
                    editor.id,
                    row["family"],
                    text,
                    reply.routed_via_raw,
                    to_db(newsroom.clock()),
                ),
            )
    return state


def _take_no_answer(newsroom: Newsroom, row: sqlite3.Row, attempt_id: int, reply: Attempt) -> str:
    """A closed gateway, a refusal, a timeout or an error."""
    state, retry_at = "failed", None
    if reply.outcome == "unreachable":
        state = "pending"
    elif reply.outcome == "refused" and reply.retry_at is not None:
        limit = newsroom.clock() + timedelta(minutes=newsroom.config.retry_limit_minutes)
        if reply.retry_at <= min(limit, from_db(row["deadline_at"])):
            state, retry_at = "waiting", reply.retry_at
    with transaction(newsroom.db):
        _close_attempt(newsroom, attempt_id, reply, accepted=False)
        _set_state(newsroom, row["id"], state, retry_at=retry_at)
        if reply.outcome == "unreachable":
            # No model was reached: the call is not counted against the edition's cap.
            _add_calls(newsroom, row["edition_id"], -1)
    return "unreachable" if reply.outcome == "unreachable" else state


def appoint_standby(newsroom: Newsroom, failed_assignment_id: int) -> int | None:
    """A new pending assignment in a failed or cancelled one's slot; None when there is none to make."""
    row = _assignment(newsroom, failed_assignment_id)
    if row["calls_used"] >= newsroom.config.max_calls_per_edition:
        _write_note(newsroom, "cap_reached", "the edition has used all its calls")
        return None
    asked = newsroom.db.execute(
        "SELECT editor_id, family, state, replaces FROM assignment WHERE matchup_id = ?", (row["matchup_id"],)
    ).fetchall()
    if row["state"] not in ("failed", "cancelled") or any(a["replaces"] == failed_assignment_id for a in asked):
        return None
    eligible = eligible_editors(
        newsroom,
        {a["editor_id"] for a in asked},
        {a["family"] for a in asked if a["state"] in _LIVE_STATES},
    )
    if eligible is None:
        raise GatewayClosed("the gateway did not list its models")
    if not eligible:
        return None
    with transaction(newsroom.db):
        return _insert_assignment(newsroom, row["matchup_id"], row["slot"], eligible[0], failed_assignment_id)


def close_interrupted(newsroom: Newsroom) -> int:
    """Close the attempts a killed run left open, and fail their pending assignments."""
    with transaction(newsroom.db):
        newsroom.db.execute(
            "UPDATE assignment SET state = 'failed' WHERE state = 'pending'"
            " AND id IN (SELECT assignment_id FROM attempt WHERE outcome IS NULL)"
        )
        return newsroom.db.execute(
            "UPDATE attempt SET outcome = 'error', check_codes = ?, accepted = 0 WHERE outcome IS NULL",
            (json.dumps(["interrupted"]),),
        ).rowcount


def settle(newsroom: Newsroom, edition_id: int) -> str:
    """Decide an open edition's matchup once, from the database: "published", "returned" or "open"."""
    with transaction(newsroom.db):
        row = newsroom.db.execute(
            "SELECT matchup.id, matchup.state, edition.deadline_at FROM matchup"
            " JOIN edition ON edition.id = matchup.edition_id WHERE edition.id = ?",
            (edition_id,),
        ).fetchone()
        if row["state"] != "open":
            return row["state"]
        now = newsroom.clock()
        entries, families = newsroom.db.execute(
            "SELECT count(*), count(DISTINCT family) FROM entry WHERE matchup_id = ?", (row["id"],)
        ).fetchone()
        # A slot's newest assignment says whether anything more can come of it.
        unsettled = newsroom.db.execute(
            "SELECT 1 FROM assignment WHERE state IN ('pending', 'waiting') AND id IN"
            " (SELECT max(id) FROM assignment WHERE matchup_id = ? GROUP BY slot)",
            (row["id"],),
        ).fetchone()
        past_deadline = now >= from_db(row["deadline_at"])
        if families >= 2 and (past_deadline or unsettled is None):
            state = "published"
            newsroom.db.execute(
                "UPDATE matchup SET state = ?, published_at = ?, voting_closes_at = ?,"
                " range_salt = ?, range_v4_bits = ? WHERE id = ?",
                (
                    state,
                    to_db(now),
                    to_db(now + timedelta(hours=newsroom.config.voting_hours)),
                    secrets.token_hex(16),
                    newsroom.config.vote_range_v4_bits,
                    row["id"],
                ),
            )
        elif past_deadline:
            state = "returned"
            newsroom.db.execute("UPDATE matchup SET state = ? WHERE id = ?", (state, row["id"]))
            _write_note(newsroom, "returned", f"the matchup had {entries} {'entry' if entries == 1 else 'entries'}")
        else:
            return "open"
        newsroom.db.execute(
            "UPDATE assignment SET state = 'failed', retry_at = NULL"
            " WHERE matchup_id = ? AND state IN ('pending', 'waiting')",
            (row["id"],),
        )
        newsroom.db.execute("UPDATE edition SET closed_at = ? WHERE id = ?", (to_db(now), edition_id))
    return state


def _fill_slots(newsroom: Newsroom, matchup_id: int, deadline_at: datetime) -> bool:
    """Commission and appoint standbys until nothing changes, the gateway closes or time is up.

    False when it stopped because no standby could be looked for.
    """
    changed = True
    while changed:
        changed = False
        pending = newsroom.db.execute(
            "SELECT id FROM assignment WHERE matchup_id = ? AND state = 'pending' ORDER BY slot", (matchup_id,)
        ).fetchall()
        for row in pending:
            if newsroom.clock() >= deadline_at or commission(newsroom, row["id"]) == "unreachable":
                return True
            changed = True
        unreplaced = newsroom.db.execute(
            "SELECT id FROM assignment AS old WHERE matchup_id = ? AND state IN ('failed', 'cancelled')"
            " AND NOT EXISTS (SELECT 1 FROM assignment WHERE replaces = old.id) ORDER BY slot",
            (matchup_id,),
        ).fetchall()
        for row in unreplaced:
            if newsroom.clock() >= deadline_at:
                return True
            try:
                standby = appoint_standby(newsroom, row["id"])
            except GatewayClosed:
                return False
            changed = changed or standby is not None
    return True


def _work(newsroom: Newsroom, edition_id: int) -> str:
    """Do what can be done now for an open edition, then settle it; its matchup's state."""
    row = newsroom.db.execute(
        "SELECT matchup.id, edition.deadline_at FROM matchup"
        " JOIN edition ON edition.id = matchup.edition_id WHERE edition.id = ?",
        (edition_id,),
    ).fetchone()
    with transaction(newsroom.db):
        newsroom.db.execute(
            "UPDATE assignment SET state = 'pending', retry_at = NULL"
            " WHERE matchup_id = ? AND state = 'waiting' AND retry_at <= ?",
            (row["id"], to_db(newsroom.clock())),
        )
    deadline_at = from_db(row["deadline_at"])
    # Before the deadline, a failed slot nobody could be looked for is not yet dead.
    if not _fill_slots(newsroom, row["id"], deadline_at) and newsroom.clock() < deadline_at:
        return "open"
    return settle(newsroom, edition_id)


def _may_start(newsroom: Newsroom) -> bool:
    """No edition is open or dated today, and today's hour has come."""
    local = newsroom.clock().astimezone(newsroom.config.timezone)
    if local.time() < newsroom.config.not_before:
        return False
    in_the_way = newsroom.db.execute(
        "SELECT 1 FROM edition WHERE closed_at IS NULL OR day = ?", (local.date().isoformat(),)
    ).fetchone()
    return in_the_way is None


def _log_translation_error(error: Exception) -> None:
    _LOGGER.error("the translations failed", exc_info=error)


def _log_class_and_places(what: str, error: Exception) -> None:
    places = "; ".join(
        f"{frame.filename}:{frame.lineno} {frame.name}" for frame in traceback.extract_tb(error.__traceback__)
    )
    _LOGGER.error("%s failed: %s at %s", what, type(error).__name__, places)


def _log_painting_error(error: Exception) -> None:
    """The class and the places only: a message, or a line of the source, could tell who wrote an open duel's answer."""
    _log_class_and_places("the paintings", error)


def _log_backup_error(error: Exception) -> None:
    """The class and the places only: a message could quote what was sent to the Space, and the token goes there."""
    _log_class_and_places("the backup painter", error)


def _guarded(
    newsroom: Newsroom, kind: str, work: Callable[[], str | None], log: Callable[[Exception], None]
) -> str | None:
    """A part of the firing whose fault is noted and logged, and ends that part only; its outcome, or None."""
    try:
        return work()
    except sqlite3.DatabaseError:
        raise
    except Exception as error:  # noqa: BLE001 - the firing goes on
        log(error)
        _write_note(newsroom, kind, type(error).__name__)
        return None


def run_once(newsroom: Newsroom) -> dict:
    """One firing: close, continue, publish and start what can be done without waiting."""
    # Here, not at the top: those modules import this one.
    from aiportal.interview import work_interview
    from aiportal.paintings import delete_closed_answers, work_paintings
    from aiportal.portraits import work_backup, work_portrait
    from aiportal.translations import work_translations

    notes: list[str] = []
    token = _firing_notes.set(notes)
    try:
        close_interrupted(newsroom)
        before = newsroom.db.execute("SELECT coalesce(max(id), 0) FROM attempt").fetchone()[0]
        edition_id = state = None
        row = newsroom.db.execute("SELECT id FROM edition WHERE closed_at IS NULL").fetchone()
        if row is not None:
            edition_id = row["id"]
            state = _work(newsroom, edition_id)
        if _may_start(newsroom):
            started = start_edition(newsroom)
            if started is not None:
                edition_id = started
                state = _work(newsroom, edition_id)
        edition_note = notes[-1] if notes else None
        interview_state = work_interview(newsroom) if newsroom.interview is not None else None
        # A portrait is made only in a firing that has called no model so far.
        called = newsroom.db.execute("SELECT 1 FROM attempt WHERE id > ?", (before,)).fetchone() is not None
        portrait = None if called else work_portrait(newsroom)
        if not called and portrait is None:
            # Only now, so that a firing uses one painter and the backup never goes before a first try.
            portrait = _guarded(newsroom, "backup_error", lambda: work_backup(newsroom), _log_backup_error)
        translation = painting = None
        if newsroom.portal is not None:
            # Asked again: the portrait may have called a model.
            quiet = newsroom.db.execute("SELECT 1 FROM attempt WHERE id > ?", (before,)).fetchone() is None
            translation = _guarded(
                newsroom,
                "translation_error",
                lambda: work_translations(newsroom, quiet=quiet),
                _log_translation_error,
            )
            painting = _guarded(newsroom, "painting_error", lambda: work_paintings(newsroom), _log_painting_error)
        else:
            # Closed duels lose their paintings at the first firing after the close, whatever the settings.
            _guarded(
                newsroom,
                "painting_error",
                lambda: delete_closed_answers(newsroom.db, newsroom.clock()),
                _log_painting_error,
            )
        # Every call has its attempt row; one that did not reach the gateway is not counted.
        calls = newsroom.db.execute(
            "SELECT count(*) FROM attempt WHERE id > ? AND outcome != 'unreachable'", (before,)
        ).fetchone()[0]
        result = {
            "edition": edition_id,
            "matchup": state,
            "calls": calls,
            # The edition's note comes first; only without one, the last that a later part of the firing wrote.
            "note": edition_note or (notes[-1] if notes else None),
            "interview": interview_state,
            "portrait": portrait,
            "translation": translation,
            "painting": painting,
        }
        # Last, and not in the `finally`: a killed run leaves no such note.
        _write_note(newsroom, "last_run", "a firing finished")
    finally:
        _firing_notes.reset(token)
    return result
