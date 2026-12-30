import json
import re
from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from conftest import FROZEN_ENV
from newsroom_data import (
    CHIEF,
    GOOD,
    START,
    WRITERS,
    Clock,
    answers,
    check_invariants,
    completions,
    note_kinds,
    on_duty,
    one,
    rows,
    suggests,
)

from aiportal.db import from_db, open_db, to_db
from aiportal.frontdesk.store import attempts_by_editor
from aiportal.interview import (
    INTERVIEW_INSTRUCTIONS,
    current_group,
    owing,
    start_interview,
    week_of,
    work_interview,
)
from aiportal.interview_config import load_interview_config
from aiportal.newsroom import Newsroom, _open_attempt, eligible_editors, run_once
from aiportal.newsroom_config import load_newsroom_config, load_prompts
from aiportal.roster import Roster
from aiportal.settings import load_settings

# The first three of the frozen roster's writers, in roster order: A comes first on the roster.
A, B, C = WRITERS[:3]
WEEK = "2026-12-20"  # the interview week that holds START


@pytest.fixture
def newsroom(client, roster, tmp_path):
    settings = load_settings(FROZEN_ENV)
    made_up = Roster(tuple(replace(editor, upstream_ids=(f"up/{editor.id}",)) for editor in roster.editors))
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        yield Newsroom(
            db=db,
            client=client,
            roster=made_up,
            prompts=load_prompts(settings.prompts_file),
            config=load_newsroom_config(settings.newsroom_file, made_up),
            clock=Clock(),
            interview=load_interview_config(settings.interview_file),
        )
        check_invariants(db)


def with_editors(newsroom, **changes_by_id):
    """The newsroom with some editors of its roster changed."""
    editors = tuple(replace(editor, **changes_by_id.get(editor.id, {})) for editor in newsroom.roster.editors)
    return replace(newsroom, roster=Roster(editors))


def all_switched_off(newsroom):
    return with_editors(newsroom, **{editor.id: {"interviews": False} for editor in newsroom.roster.editors})


def add_interview(newsroom, editor_id, group_id, week, state="published", withdrawn=False):
    at = to_db(datetime.fromisoformat(week).replace(tzinfo=UTC))
    newsroom.db.execute(
        "INSERT INTO interview (week, group_id, group_title, group_title_el, editor_id, display_name, maker,"
        " family, state, started_at, deadline_at, published_at, withdrawn_at, failed_reason)"
        " VALUES (?, ?, 't', 't', ?, 'n', 'm', 'f', ?, ?, ?, ?, ?, ?)",
        (
            week,
            group_id,
            editor_id,
            state,
            at,
            at,
            at if state == "published" else None,
            at if withdrawn else None,
            "deadline" if state == "failed" else None,
        ),
    )


def everybody_published(newsroom, group_id, first_week):
    """A published interview of the group for every editor, each in its own week."""
    for number, editor in enumerate(newsroom.roster.editors):
        week = date.fromisoformat(first_week) + timedelta(weeks=number)
        add_interview(newsroom, editor.id, group_id, week.isoformat())


def fail_open(newsroom):
    newsroom.db.execute("UPDATE interview SET state = 'failed', failed_reason = 'deadline' WHERE state = 'open'")


def add_try(newsroom, editor_id, week, reason="failed", group_id="existence"):
    newsroom.db.execute(
        "INSERT INTO interview_try (editor_id, group_id, week, reason, created_at) VALUES (?, ?, ?, ?, ?)",
        (editor_id, group_id, week, reason, to_db(START)),
    )


def tries(newsroom):
    return [
        (row["editor_id"], row["group_id"], row["week"], row["reason"])
        for row in rows(newsroom, "SELECT * FROM interview_try ORDER BY id")
    ]


def passed(newsroom):
    return [row["group_id"] for row in rows(newsroom, "SELECT group_id FROM interview_group")]


def group(newsroom, group_id):
    return next(group for group in newsroom.interview.groups if group.id == group_id)


def owing_ids(newsroom, group_id="existence", week=WEEK):
    owed = owing(newsroom.db, newsroom.roster, newsroom.interview, group(newsroom, group_id), week)
    return [editor.id for editor in owed]


def subject(newsroom, interview_id):
    return one(newsroom, "SELECT editor_id FROM interview WHERE id = ?", interview_id)["editor_id"]


def starts_nothing_and_asks_nothing(newsroom, g):
    before = len(g.requests)
    assert start_interview(newsroom) is None
    assert len(g.requests) == before


@pytest.mark.parametrize(
    ("now", "weekday", "week"),
    [
        (datetime(2026, 12, 27, 4, 0, tzinfo=UTC), 6, "2026-12-27"),  # Sunday 06:00 in Athens
        (datetime(2027, 1, 2, 21, 59, tzinfo=UTC), 6, "2026-12-27"),  # Saturday 23:59
        (datetime(2027, 1, 2, 22, 0, tzinfo=UTC), 6, "2027-01-03"),  # Sunday 00:00
        (datetime(2026, 12, 25, 8, 0, tzinfo=UTC), 0, "2026-12-21"),  # a Friday, weeks from Monday
    ],
)
def test_week_of(now, weekday, week):
    assert week_of(now, ZoneInfo("Europe/Athens"), weekday) == week


def test_an_interview_starts_with_the_first_group_and_its_questions(newsroom, g):
    on_duty(g, A, B)
    interview_id = start_interview(newsroom)

    interview = one(newsroom, "SELECT * FROM interview")
    editor = newsroom.roster.get(A)
    assert dict(interview) == {
        "id": interview_id,
        "week": WEEK,
        "group_id": "existence",
        "group_title": "On its existence",
        "group_title_el": "ΓΙΑ ΤΗΝ ΥΠΑΡΞΗ ΤΟΥ",
        "editor_id": A,
        "display_name": editor.display_name,
        "maker": editor.maker,
        "family": editor.family,
        "state": "open",
        "started_at": to_db(START),
        "deadline_at": to_db(START + timedelta(hours=72)),
        "wait_until": None,
        "published_at": None,
        "withdrawn_at": None,
        "failed_reason": None,
        "calls_used": 0,
    }
    answers = rows(newsroom, "SELECT * FROM interview_answer ORDER BY position")
    assert [
        (a["interview_id"], a["position"], a["question_id"], a["question"], a["question_el"], a["asks_for_questions"])
        for a in answers
    ] == [
        (interview_id, 1, "q01", "First question?", "Πρώτη ερώτηση;", 0),
        (interview_id, 2, "q02", "Second question?", "Δεύτερη ερώτηση;", 0),
    ]
    assert all(a["text"] is None and a["routed_via"] is None and a["accepted_at"] is None for a in answers)
    assert [(request.method, request.url.path) for request in g.requests] == [("GET", "/v1/models")]


def test_a_question_that_asks_for_questions_is_marked(newsroom, g):
    everybody_published(newsroom, "existence", "2026-01-04")
    on_duty(g, A)
    start_interview(newsroom)
    assert one(newsroom, "SELECT asks_for_questions FROM interview_answer")["asks_for_questions"] == 1


def test_nothing_starts_before_the_hour(newsroom, g):
    on_duty(g, A)
    newsroom.clock.now = datetime(2026, 12, 25, 3, 59, tzinfo=UTC)  # 05:59 in Athens
    starts_nothing_and_asks_nothing(newsroom, g)
    assert rows(newsroom, "SELECT * FROM interview") == []
    newsroom.clock.now = datetime(2026, 12, 25, 4, 0, tzinfo=UTC)
    assert start_interview(newsroom) is not None


def test_one_interview_per_week(newsroom, g):
    on_duty(g, A, B)
    start_interview(newsroom)
    fail_open(newsroom)
    newsroom.clock.now = START + timedelta(days=1)  # Saturday, the same week
    starts_nothing_and_asks_nothing(newsroom, g)
    assert one(newsroom, "SELECT count(*) AS n FROM interview")["n"] == 1


def test_nothing_starts_while_one_is_open(newsroom, g):
    on_duty(g, A, B)
    start_interview(newsroom)
    newsroom.clock.now = START + timedelta(weeks=1)
    starts_nothing_and_asks_nothing(newsroom, g)
    assert one(newsroom, "SELECT count(*) AS n FROM interview")["n"] == 1


@pytest.mark.parametrize("settings", ["switched off", "not given"])
def test_nothing_starts_when_interviews_are_switched_off(newsroom, g, settings):
    on_duty(g, A)
    config = None if settings == "not given" else replace(newsroom.interview, interviews_enabled=False)
    starts_nothing_and_asks_nothing(replace(newsroom, interview=config), g)
    for table in ("interview", "note", "interview_try", "interview_group"):
        assert rows(newsroom, f"SELECT * FROM {table}") == []


def test_the_subject_is_the_one_interviewed_longest_ago(newsroom, g):
    on_duty(g, A)
    assert subject(newsroom, start_interview(newsroom)) == A
    fail_open(newsroom)

    newsroom.clock.now = START + timedelta(weeks=1)
    on_duty(g, A, B)
    assert subject(newsroom, start_interview(newsroom)) == B
    fail_open(newsroom)

    newsroom.clock.now = START + timedelta(weeks=2)
    on_duty(g, A, B, C)
    assert subject(newsroom, start_interview(newsroom)) == C
    fail_open(newsroom)

    newsroom.clock.now = START + timedelta(weeks=3)
    assert subject(newsroom, start_interview(newsroom)) == A


def test_the_newest_interview_of_a_model_is_the_one_that_counts(newsroom, g):
    add_interview(newsroom, A, "old", "2026-10-04")
    add_interview(newsroom, B, "old", "2026-11-01")
    add_interview(newsroom, A, "older", "2026-12-06")
    on_duty(g, A, B)
    assert subject(newsroom, start_interview(newsroom)) == B


def test_a_model_with_interviews_false_or_without_upstream_ids_is_never_chosen_and_owes_nothing(newsroom, g):
    newsroom = with_editors(newsroom, **{A: {"interviews": False}, B: {"upstream_ids": ()}})
    assert A not in owing_ids(newsroom)
    assert B not in owing_ids(newsroom)

    on_duty(g, A, B)
    assert start_interview(newsroom) is None
    assert {editor_id for editor_id, *_ in tries(newsroom)} == set(owing_ids(newsroom))

    on_duty(g, A, B, C)
    assert subject(newsroom, start_interview(newsroom)) == C


def test_a_closed_gateway_records_nothing(newsroom, g):
    g.down()
    assert start_interview(newsroom) is None
    for table in ("interview", "note", "interview_try"):
        assert rows(newsroom, f"SELECT * FROM {table}") == []


def test_no_ready_model_writes_a_note_and_one_try_each_once_a_week(newsroom, g):
    on_duty(g)
    assert start_interview(newsroom) is None
    newsroom.clock.now = START + timedelta(minutes=15)
    assert start_interview(newsroom) is None

    assert tries(newsroom) == [
        (editor.id, "existence", WEEK, "not_ready") for editor in newsroom.roster.editors
    ]
    note = one(newsroom, "SELECT * FROM note")
    assert note["kind"] == "interview_no_model_ready"
    assert "no model that owes the group existence is ready" in note["detail"]
    assert rows(newsroom, "SELECT * FROM interview") == []


def test_a_later_start_in_the_same_week_deletes_the_not_ready_rows(newsroom, g):
    add_try(newsroom, A, "2026-12-13", "not_ready")
    add_try(newsroom, C, WEEK, "failed")
    on_duty(g)
    start_interview(newsroom)

    newsroom.clock.now = START + timedelta(days=1)
    on_duty(g, B)
    assert start_interview(newsroom) is not None
    assert tries(newsroom) == [(A, "existence", "2026-12-13", "not_ready"), (C, "existence", WEEK, "failed")]


def test_not_ready_rows_of_this_week_do_not_count_yet(newsroom):
    add_try(newsroom, A, "2026-12-13", "not_ready")
    add_try(newsroom, A, WEEK, "not_ready")
    assert A in owing_ids(newsroom)
    assert A not in owing_ids(newsroom, week="2026-12-27")


@pytest.mark.parametrize("reason", ["failed", "not_ready"])
def test_two_tries_end_a_models_claim_on_a_group(newsroom, reason):
    add_try(newsroom, A, "2026-12-06", reason)
    assert A in owing_ids(newsroom)
    add_try(newsroom, A, "2026-12-13", "failed")
    assert owing_ids(newsroom) == [editor.id for editor in newsroom.roster.editors if editor.id != A]
    assert A in owing_ids(newsroom, "future")


def test_a_group_nobody_owes_is_passed_and_the_next_begins(newsroom, g):
    everybody_published(newsroom, "existence", "2026-01-04")
    on_duty(g, A)
    interview_id = start_interview(newsroom)

    assert passed(newsroom) == ["existence"]
    assert one(newsroom, "SELECT passed_at FROM interview_group")["passed_at"] == to_db(START)
    assert one(newsroom, "SELECT group_id FROM interview WHERE id = ?", interview_id)["group_id"] == "future"


def test_a_passed_group_is_not_reopened_for_a_newcomer(newsroom, g):
    newcomer = replace(newsroom.roster.get(A), id="newcomer", family="New", upstream_ids=("up/newcomer",))
    newsroom.db.execute("INSERT INTO interview_group VALUES ('existence', ?)", (to_db(START),))
    newsroom = replace(newsroom, roster=Roster((*newsroom.roster.editors, newcomer)))
    on_duty(g, "newcomer")
    interview_id = start_interview(newsroom)
    assert one(newsroom, "SELECT group_id FROM interview WHERE id = ?", interview_id)["group_id"] == "future"


def test_when_nobody_owes_anything_a_note_says_so(newsroom, g):
    everybody_published(newsroom, "existence", "2026-01-04")
    everybody_published(newsroom, "future", "2026-04-05")
    on_duty(g, A)
    starts_nothing_and_asks_nothing(newsroom, g)

    assert passed(newsroom) == ["existence", "future"]
    note = one(newsroom, "SELECT * FROM note")
    assert note["kind"] == "interview_questions_used_up"
    assert "no roster model owes any group" in note["detail"]


def test_no_group_is_passed_while_no_model_is_eligible(newsroom, g):
    off = all_switched_off(newsroom)
    on_duty(g, A)
    starts_nothing_and_asks_nothing(off, g)
    assert note_kinds(newsroom) == ["interview_nobody_eligible"]
    assert "no roster model may be interviewed" in one(newsroom, "SELECT detail FROM note")["detail"]
    assert current_group(off.db, off.roster, off.interview, WEEK) is None
    assert passed(newsroom) == []
    assert note_kinds(newsroom) == ["interview_nobody_eligible"]

    interview_id = start_interview(newsroom)
    assert one(newsroom, "SELECT group_id FROM interview WHERE id = ?", interview_id)["group_id"] == "existence"


def test_a_withdrawn_interview_still_counts_as_done(newsroom):
    add_interview(newsroom, A, "existence", "2026-12-06", withdrawn=True)
    assert A not in owing_ids(newsroom)


def test_a_missed_week_records_nothing(newsroom, g):
    on_duty(g, A, B)
    start_interview(newsroom)
    fail_open(newsroom)
    newsroom.clock.now = START + timedelta(weeks=2)
    assert start_interview(newsroom) is not None
    assert start_interview(newsroom) is None
    assert [row["week"] for row in rows(newsroom, "SELECT week FROM interview ORDER BY id")] == [WEEK, "2027-01-03"]
    assert tries(newsroom) == []


def test_current_group_reads_only(newsroom):
    everybody_published(newsroom, "existence", "2026-01-04")
    found = current_group(newsroom.db, newsroom.roster, newsroom.interview, WEEK)
    assert found == group(newsroom, "future")
    assert passed(newsroom) == []
    assert note_kinds(newsroom) == []


def no_edition_today(newsroom):
    """A closed edition for the local day, so that a firing makes none."""
    day = newsroom.clock.now.astimezone(newsroom.config.timezone).date().isoformat()
    at = to_db(newsroom.clock.now)
    newsroom.db.execute(
        "INSERT OR IGNORE INTO edition (day, started_at, deadline_at, planned_by, closed_at)"
        " VALUES (?, ?, ?, 'fallback', ?)",
        (day, at, at, at),
    )


def fire(newsroom, *, minutes=15):
    newsroom.clock.now += timedelta(minutes=minutes)
    no_edition_today(newsroom)
    return run_once(newsroom)


def interview(newsroom):
    return one(newsroom, "SELECT * FROM interview")


def answered(newsroom):
    return rows(newsroom, "SELECT * FROM interview_answer ORDER BY position")


def interview_attempts(newsroom):
    return rows(newsroom, "SELECT * FROM attempt WHERE purpose = 'interview' ORDER BY id")


def codes(newsroom):
    return [None if a["check_codes"] is None else json.loads(a["check_codes"]) for a in interview_attempts(newsroom)]


def text_of(words):
    return " ".join(["word"] * words)


def assert_failed(newsroom, reason):
    row = interview(newsroom)
    assert (row["state"], row["failed_reason"], row["published_at"]) == ("failed", reason, None)
    assert tries(newsroom) == [(A, "existence", WEEK, "failed")]
    assert rows(newsroom, "SELECT * FROM question_suggestion") == []
    detail = one(newsroom, "SELECT detail FROM note WHERE kind = 'interview_failed'")["detail"]
    assert json.loads(detail)["text"] == f"{A} on existence: {reason}"


def test_two_firings_make_a_two_question_interview(newsroom, g):
    on_duty(g, A)
    answers(g, A, f"first {GOOD}")
    assert fire(newsroom)["interview"] == "open"
    first = answered(newsroom)
    assert first[0]["text"] == f"first {GOOD}"
    assert first[0]["routed_via"] == f"host/up/{A}"
    assert first[0]["accepted_at"] == to_db(newsroom.clock.now)
    assert first[1]["text"] is None

    answers(g, A, f"second {GOOD}")
    assert fire(newsroom)["interview"] == "published"
    assert interview(newsroom)["published_at"] == to_db(newsroom.clock.now)
    assert [row["text"] for row in answered(newsroom)] == [f"first {GOOD}", f"second {GOOD}"]
    attempts = interview_attempts(newsroom)
    assert [a["position"] for a in attempts] == [1, 2]
    assert [(a["interview_id"], a["accepted"]) for a in attempts] == [(interview(newsroom)["id"], 1)] * 2
    assert codes(newsroom) == [[], []]


def test_each_call_carries_the_conversation_so_far(newsroom, g):
    sent = []
    g.on_request(A, lambda request: sent.append(json.loads(request.content)))
    on_duty(g, A)
    answers(g, A, f"first {GOOD}")
    fire(newsroom)
    answers(g, A, f"second {GOOD}")
    fire(newsroom)

    system = {"role": "system", "content": INTERVIEW_INSTRUCTIONS}
    question = {"role": "user", "content": "First question?"}
    assert sent[0]["messages"] == [system, question]
    assert sent[1]["messages"] == [
        system,
        question,
        {"role": "assistant", "content": f"first {GOOD}"},
        {"role": "user", "content": "Second question?"},
    ]
    assert sent[0]["max_tokens"] == newsroom.interview.interview_max_tokens
    greek = re.compile("[\u0370-\u03ff\u1f00-\u1fff]")
    assert not any(greek.search(m["content"]) for body in sent for m in body["messages"])


def test_one_interview_call_per_firing(newsroom, g):
    on_duty(g, A)
    answers(g, A)
    fire(newsroom)
    assert len(completions(g)) == 1
    assert interview(newsroom)["calls_used"] == 1


def test_a_failed_check_is_asked_again_once(newsroom, g):
    on_duty(g, A)
    answers(g, A, text_of(20))
    assert fire(newsroom)["interview"] == "open"
    assert answered(newsroom)[0]["reasks"] == 1
    assert answered(newsroom)[0]["text"] is None
    answers(g, A)
    fire(newsroom)
    assert fire(newsroom)["interview"] == "published"

    assert [row["reasks"] for row in answered(newsroom)] == [1, 0]
    assert codes(newsroom) == [["too_short"], [], []]
    assert [a["accepted"] for a in interview_attempts(newsroom)] == [0, 1, 1]


def test_a_second_failed_check_on_one_question_fails_the_interview(newsroom, g):
    on_duty(g, A)
    answers(g, A, finish_reason="length")
    assert fire(newsroom)["interview"] == "open"
    assert fire(newsroom)["interview"] == "failed"
    assert codes(newsroom) == [["not_finished"], ["not_finished"]]
    assert_failed(newsroom, "checks")


@pytest.mark.parametrize(
    ("text", "routed_via", "expected"),
    [
        (f"{GOOD} https://example.org/a", f"host/up/{A}", ["has_link"]),
        (GOOD, "host/up/someone-else", ["wrong_author"]),
    ],
)
def test_an_answer_with_a_link_or_from_another_model_fails_the_check(newsroom, g, text, routed_via, expected):
    on_duty(g, A)
    g.answer(A, text, routed_via=routed_via)
    assert fire(newsroom)["interview"] == "open"
    assert codes(newsroom) == [expected]
    assert answered(newsroom)[0]["text"] is None
    assert answered(newsroom)[0]["reasks"] == 1


def test_an_answer_may_name_its_model(newsroom, g):
    text = f"I am {newsroom.roster.get(A).display_name}. {GOOD}"
    on_duty(g, A)
    answers(g, A, text)
    fire(newsroom)
    assert answered(newsroom)[0]["text"] == text


def waits_until(newsroom, g, until):
    """No call 15 minutes before `until`; one call at it."""
    answers(g, A)
    newsroom.clock.now = until - timedelta(minutes=30)
    assert fire(newsroom)["interview"] == "open"
    assert len(completions(g)) == 1
    fire(newsroom)
    assert len(completions(g)) == 2
    assert interview(newsroom)["wait_until"] is None
    assert interview(newsroom)["calls_used"] == 1


def test_a_refused_first_call_waits_and_costs_nothing(newsroom, g):
    on_duty(g, A)
    until = START + timedelta(minutes=45)  # 30 minutes after the first firing
    g.refuse(A, retry_at_ms=int(until.timestamp() * 1000))
    result = fire(newsroom)
    assert (result["interview"], result["calls"]) == ("open", 1)
    row = interview(newsroom)
    assert (row["calls_used"], row["wait_until"]) == (0, to_db(until))
    assert codes(newsroom) == [None]
    assert interview_attempts(newsroom)[0]["accepted"] is None

    waits_until(newsroom, g, until)


def test_a_refusal_without_a_retry_time_waits_sixty_minutes(newsroom, g):
    on_duty(g, A)
    g.refuse(A)
    fire(newsroom)
    until = newsroom.clock.now + timedelta(minutes=60)
    assert interview(newsroom)["wait_until"] == to_db(until)

    waits_until(newsroom, g, until)


def test_the_refusal_wait_follows_the_setting(newsroom, g):
    newsroom = replace(newsroom, interview=replace(newsroom.interview, interview_refusal_wait_minutes=90))
    on_duty(g, A)
    g.refuse(A)
    fire(newsroom)
    assert interview(newsroom)["wait_until"] == to_db(newsroom.clock.now + timedelta(minutes=90))


@pytest.mark.parametrize(("behaviour", "outcome"), [("hang", "timeout"), ("server_error", "error")])
def test_a_timeout_counts_and_is_asked_again_at_the_next_firing(newsroom, g, behaviour, outcome):
    on_duty(g, A)
    getattr(g, behaviour)(A)
    assert fire(newsroom)["interview"] == "open"
    assert (interview(newsroom)["calls_used"], interview(newsroom)["wait_until"]) == (1, None)
    attempt = interview_attempts(newsroom)[0]
    assert (attempt["outcome"], attempt["check_codes"], attempt["accepted"]) == (outcome, None, None)

    answers(g, A)
    fire(newsroom)
    assert answered(newsroom)[0]["text"] == GOOD
    assert (interview(newsroom)["calls_used"], answered(newsroom)[0]["reasks"]) == (2, 0)


def test_an_unreachable_call_costs_nothing(newsroom, g):
    on_duty(g, A)
    g.disconnect(A)
    result = fire(newsroom)
    assert (result["interview"], result["calls"]) == ("open", 0)
    assert (interview(newsroom)["calls_used"], interview(newsroom)["wait_until"]) == (0, None)
    assert [a["outcome"] for a in interview_attempts(newsroom)] == ["unreachable"]


def test_the_call_limit_fails_the_interview(newsroom, g):
    on_duty(g, A)
    g.hang(A)
    assert [fire(newsroom)["interview"] for _ in range(5)] == ["open"] * 5
    assert fire(newsroom)["interview"] == "failed"
    assert len(completions(g)) == 5
    assert_failed(newsroom, "calls")


def test_the_last_allowed_call_may_still_publish(newsroom, g):
    on_duty(g, A)
    answers(g, A)
    fire(newsroom)
    g.hang(A)
    for _ in range(3):
        fire(newsroom)
    answers(g, A)
    assert fire(newsroom)["interview"] == "published"
    assert interview(newsroom)["calls_used"] == newsroom.interview.interview_max_calls


def test_the_deadline_fails_an_unfinished_interview(newsroom, g):
    on_duty(g, A)
    g.refuse(A, retry_at_ms=int((START + timedelta(days=30)).timestamp() * 1000))
    fire(newsroom)
    deadline = newsroom.clock.now + timedelta(hours=72)
    newsroom.clock.now = deadline - timedelta(minutes=16)
    assert fire(newsroom)["interview"] == "open"
    assert fire(newsroom, minutes=1)["interview"] == "failed"
    assert len(completions(g)) == 1
    assert_failed(newsroom, "deadline")


def test_an_interview_whose_answers_are_all_in_is_published_at_the_next_firing(newsroom, g):
    on_duty(g, A)
    answers(g, A)
    fire(newsroom)
    newsroom.db.execute(
        "UPDATE interview_answer SET text = ?, accepted_at = ? WHERE position = 2", (GOOD, to_db(newsroom.clock.now))
    )
    assert fire(newsroom)["interview"] == "published"
    assert len(completions(g)) == 1


@pytest.mark.parametrize("limit", ["past the deadline", "at the call limit"])
def test_an_interview_whose_answers_are_all_in_is_published_even_at_a_limit(newsroom, g, limit):
    on_duty(g, A)
    answers(g, A)
    fire(newsroom)
    newsroom.db.execute(
        "UPDATE interview_answer SET text = ?, accepted_at = ? WHERE position = 2", (GOOD, to_db(newsroom.clock.now))
    )
    if limit == "at the call limit":
        newsroom = replace(newsroom, interview=replace(newsroom.interview, interview_max_calls=1))
        assert interview(newsroom)["calls_used"] == newsroom.interview.interview_max_calls
        result = fire(newsroom)
    else:
        result = fire(newsroom, minutes=60 * newsroom.interview.interview_deadline_hours + 1)
        assert newsroom.clock.now > from_db(interview(newsroom)["deadline_at"])

    assert result["interview"] == "published"
    row = interview(newsroom)
    assert (row["state"], row["failed_reason"]) == ("published", None)
    assert row["published_at"] == to_db(newsroom.clock.now)
    assert tries(newsroom) == []
    assert len(completions(g)) == 1


@pytest.mark.parametrize(
    ("behaviour", "outcome"),
    [("hang", "timeout"), ("server_error", "error"), ("refuse", "refused"), ("disconnect", "unreachable")],
)
def test_a_call_that_brings_no_answer_during_a_reask_is_not_a_second_failed_check(newsroom, g, behaviour, outcome):
    on_duty(g, A)
    answers(g, A, text_of(20))
    assert fire(newsroom)["interview"] == "open"
    assert answered(newsroom)[0]["reasks"] == 1

    getattr(g, behaviour)(A)
    assert fire(newsroom)["interview"] == "open"
    row = interview(newsroom)
    assert (row["state"], row["failed_reason"]) == ("open", None)
    assert [a["outcome"] for a in interview_attempts(newsroom)] == ["answered", outcome]
    assert (answered(newsroom)[0]["reasks"], answered(newsroom)[0]["text"]) == (1, None)
    assert tries(newsroom) == []

    answers(g, A)
    assert fire(newsroom, minutes=61)["interview"] == "open"  # past a refusal's sixty minutes
    assert fire(newsroom)["interview"] == "published"
    assert [row["text"] for row in answered(newsroom)] == [GOOD, GOOD]
    assert tries(newsroom) == []


@pytest.mark.parametrize("how", ["switched off", "removed"])
def test_a_model_that_left_the_roster_fails_its_open_interview(newsroom, g, how):
    on_duty(g, A)
    answers(g, A)
    fire(newsroom)
    if how == "removed":
        roster = Roster(tuple(editor for editor in newsroom.roster.editors if editor.id != A))
        left = replace(newsroom, roster=roster)
    else:
        left = with_editors(newsroom, **{A: {"interviews": False}})
    # Even with every answer in, it is failed and not published.
    left.db.execute(
        "UPDATE interview_answer SET text = ?, accepted_at = ? WHERE position = 2", (GOOD, to_db(left.clock.now))
    )
    assert fire(left)["interview"] == "failed"
    assert len(completions(g)) == 1
    assert_failed(left, "left_roster")


def test_a_list_answer_to_the_questions_question_is_stored_whole(newsroom, g):
    newsroom.db.execute("INSERT INTO interview_group VALUES ('existence', ?)", (to_db(START),))
    text = "\n".join(f"{n}. " + text_of(9) for n in range(1, 11))
    on_duty(g, A)
    answers(g, A, text)
    assert fire(newsroom)["interview"] == "published"
    suggestion = one(newsroom, "SELECT * FROM question_suggestion")
    assert (suggestion["interview_id"], suggestion["question_id"]) == (interview(newsroom)["id"], "q03")
    assert suggestion["text"] == text
    assert suggestion["created_at"] == to_db(newsroom.clock.now)


def test_an_open_interview_keeps_its_questions_when_the_file_changes(newsroom, g):
    sent = []
    g.on_request(A, lambda request: sent.append(json.loads(request.content)["messages"]))
    on_duty(g, A)
    answers(g, A)
    fire(newsroom)

    first = newsroom.interview.groups[0]
    reworded = tuple(replace(q, text=f"Other {q.id}?", asks_for_questions=True) for q in first.questions)
    third = replace(reworded[0], id="q09")
    groups = (replace(first, questions=(*reworded, third)), *newsroom.interview.groups[1:])
    changed = replace(newsroom, interview=replace(newsroom.interview, groups=groups))

    assert fire(changed)["interview"] == "published"
    assert sent[1][-1] == {"role": "user", "content": "Second question?"}
    assert sent[1][1] == {"role": "user", "content": "First question?"}
    assert len(answered(changed)) == 2
    assert rows(changed, "SELECT * FROM question_suggestion") == []


def test_a_killed_interview_call_is_closed_and_counts_as_a_call_only(newsroom, g):
    on_duty(g, A)
    no_edition_today(newsroom)
    interview_id = start_interview(newsroom)
    # What a run killed during the call leaves behind.
    _open_attempt(newsroom, A, "interview", interview_id=interview_id, position=1)
    newsroom.db.execute("UPDATE interview SET calls_used = 1")

    answers(g, A)
    fire(newsroom)

    killed, again = interview_attempts(newsroom)
    assert (killed["outcome"], json.loads(killed["check_codes"])) == ("error", ["interrupted"])
    assert (again["position"], again["outcome"]) == (1, "answered")
    # The killed call stays counted, beside the one that asked again.
    assert interview(newsroom)["calls_used"] == 2
    assert answered(newsroom)[0]["reasks"] == 0
    assert answered(newsroom)[0]["text"] == GOOD


def test_interview_attempts_do_not_change_the_matchup_order(newsroom, g):
    on_duty(g, A, B, C)
    before = eligible_editors(newsroom)
    answers(g, A, text_of(20))
    fire(newsroom)
    assert [a["editor_id"] for a in interview_attempts(newsroom)] == [before[0].id]
    assert eligible_editors(newsroom) == before


def test_the_firing_counts_the_interview_call(newsroom, g):
    on_duty(g, A)
    answers(g, A)
    result = fire(newsroom)
    assert result == {"edition": None, "matchup": None, "calls": 1, "note": None, "interview": "open", "portrait": None, "translation": None, "painting": None}
    assert list(result)[-1] == "painting"


def test_interview_attempts_are_not_in_the_reliability_figures(newsroom, g):
    on_duty(g, A)
    answers(g, A)
    fire(newsroom)
    assert fire(newsroom)["interview"] == "published"
    assert attempts_by_editor(newsroom.db, newsroom.clock.now) == {}


def test_an_open_interview_is_finished_after_interviews_are_switched_off(newsroom, g):
    on_duty(g, A)
    answers(g, A)
    fire(newsroom)
    off = replace(newsroom, interview=replace(newsroom.interview, interviews_enabled=False))
    assert fire(off)["interview"] == "published"


def test_without_interview_settings_a_firing_makes_no_interview(newsroom, g):
    on_duty(g, A)
    newsroom = replace(newsroom, interview=None)
    assert fire(newsroom)["interview"] is None
    assert rows(newsroom, "SELECT * FROM interview") == []


def test_a_firing_with_nothing_to_start_reports_no_interview(newsroom, g):
    on_duty(g, A)
    off = replace(newsroom, interview=replace(newsroom.interview, interviews_enabled=False))
    assert fire(off)["interview"] is None
    assert completions(g) == []


def test_surrogates_in_an_answer_are_replaced_before_storing(newsroom, g):
    on_duty(g, A)
    answers(g, A, f"\ud800 {GOOD}")
    fire(newsroom)
    assert answered(newsroom)[0]["text"] == f"? {GOOD}"


def test_the_interview_call_follows_the_editions_with_its_row_written_and_no_transaction(newsroom, g):
    db = newsroom.db
    on_duty(g, A)
    start_interview(newsroom)
    on_duty(g, CHIEF, *WRITERS[:2])
    suggests(g, CHIEF)
    for writer in WRITERS[:2]:
        answers(g, writer)
    seen = []

    def look(request):
        # A writes for the edition too: only the interview's call carries its instructions.
        if json.loads(request.content)["messages"][0]["content"] != INTERVIEW_INSTRUCTIONS:
            return
        attempts = db.execute("SELECT outcome FROM attempt WHERE purpose = 'interview' ORDER BY id")
        calls_used = db.execute("SELECT calls_used FROM interview").fetchone()[0]
        seen.append((db.in_transaction, calls_used, [row[0] for row in attempts]))

    g.on_request(A, look)
    result = run_once(newsroom)

    assert seen == [(False, 1, [None])]
    asked = [json.loads(request.content)["messages"][0]["content"] for request in completions(g)]
    edition_calls = len(asked) - 1
    assert edition_calls >= 1
    assert [system == INTERVIEW_INSTRUCTIONS for system in asked] == [False] * edition_calls + [True]
    assert result["calls"] == edition_calls + 1
    assert result["interview"] == "open"


def test_the_editions_note_is_reported_before_the_interviews(newsroom, g):
    everybody_published(newsroom, "existence", "2026-01-04")
    everybody_published(newsroom, "future", "2026-04-05")
    on_duty(g, A)
    result = run_once(newsroom)
    assert note_kinds(newsroom)[:2] == ["too_few_editors", "interview_questions_used_up"]
    assert result["note"] == "too_few_editors"


def test_the_interviews_note_is_reported_when_the_edition_wrote_none(newsroom, g):
    everybody_published(newsroom, "existence", "2026-01-04")
    everybody_published(newsroom, "future", "2026-04-05")
    on_duty(g, A)
    assert fire(newsroom)["note"] == "interview_questions_used_up"


def test_a_model_whose_upstream_ids_were_emptied_fails_its_open_interview_without_a_call(newsroom, g):
    on_duty(g, A)
    start_interview(newsroom)
    left = with_editors(newsroom, **{A: {"upstream_ids": ()}})
    assert work_interview(left) == "failed"
    assert completions(g) == []
    assert_failed(left, "left_roster")
