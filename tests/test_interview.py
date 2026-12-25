from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from conftest import FROZEN_ENV
from newsroom_data import (
    START,
    WRITERS,
    Clock,
    check_invariants,
    note_kinds,
    on_duty,
    one,
    rows,
)

from aiportal.db import open_db, to_db
from aiportal.interview import current_group, owing, start_interview, week_of
from aiportal.interview_config import load_interview_config
from aiportal.newsroom import Newsroom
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
    assert "every model has answered every group" in note["detail"]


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
