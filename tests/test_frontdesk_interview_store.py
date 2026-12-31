"""The front desk's interview reads."""

from contextlib import closing
from datetime import timedelta

import pytest
from frontdesk_data import T0, add_interview

from aiportal.db import open_db
from aiportal.frontdesk.interview_store import (
    answers_to,
    interviews_of,
    list_interviews,
    load_interview,
)
from aiportal.frontdesk.pages import snapshot


@pytest.fixture
def db(tmp_path):
    with closing(open_db(tmp_path / "a.db")) as connection:
        yield connection


def test_list_is_newest_first_and_holds_only_what_a_reader_may_see(db):
    old = add_interview(db, published_at=T0 - timedelta(days=7))
    new = add_interview(db, editor_id="beta-2", display_name="Beta Two")
    add_interview(db, editor_id="gamma-3", state="open")
    add_interview(db, editor_id="gamma-3", state="failed")
    add_interview(db, editor_id="gamma-3", withdrawn=True)
    assert [line.id for line in list_interviews(db)] == [new, old]
    assert [line.id for line in list_interviews(db, limit=1)] == [new]
    line = list_interviews(db)[0]
    assert (line.editor_id, line.display_name, line.maker, line.family) == ("beta-2", "Beta Two", "A maker", "Beta")
    assert (line.group_id, line.group_title, line.group_title_el) == ("existence", "On its existence", "ΓΙΑ ΤΗΝ ΥΠΑΡΞΗ ΤΟΥ")
    assert line.published_at == T0

def test_two_published_at_the_same_instant_are_ordered_by_id(db):
    first = add_interview(db)
    second = add_interview(db, editor_id="beta-2")
    assert [line.id for line in list_interviews(db)] == [second, first]

def test_load_gives_the_answers_in_order_and_the_others_on_the_group(db):
    mine = add_interview(db, texts=["One.", "Two."])
    other = add_interview(db, editor_id="beta-2", display_name="Beta Two")
    add_interview(db, editor_id="gamma-3", group_id="memory", group_title="On memory and continuity")
    add_interview(db, editor_id="delta-4", withdrawn=True)
    view = load_interview(db, mine)
    assert view.line.id == mine
    assert [(a.position, a.question_id, a.question, a.question_el, a.text) for a in view.answers] == [
        (1, "q01", "First question?", "Πρώτη ερώτηση;", "One."),
        (2, "q02", "Second question?", "Δεύτερη ερώτηση;", "Two."),
    ]
    assert [line.id for line in view.others] == [other]

@pytest.mark.parametrize("how", [{"state": "open"}, {"state": "failed"}, {"withdrawn": True}])
def test_load_gives_nothing_a_reader_may_not_see(db, how):
    assert load_interview(db, add_interview(db, **how)) is None
    assert load_interview(db, 999) is None

def test_load_reads_inside_the_snapshot_of_its_caller(db):
    interview_id = add_interview(db)
    statements = []
    with snapshot(db):
        db.set_trace_callback(statements.append)
        for number in (interview_id, 999):
            load_interview(db, number)
            assert db.in_transaction
        db.set_trace_callback(None)
    assert len(statements) >= 2 and all(s.lstrip().upper().startswith("SELECT") for s in statements)

def test_answers_to_a_question_newest_first_each_with_its_own_wording(db):
    old = add_interview(db, published_at=T0 - timedelta(days=7),
                        questions=(("q01", "First question, old wording?", "Παλιά ερώτηση;"),))
    new = add_interview(db, editor_id="beta-2", display_name="Beta Two")
    add_interview(db, editor_id="gamma-3", withdrawn=True)
    add_interview(db, editor_id="gamma-3", state="failed")
    found = answers_to(db, "q01")
    assert [a.position for a in found + answers_to(db, "q02")] == [1, 1, 2]
    assert [(a.line.id, a.question, a.question_el, a.text) for a in found] == [
        (new, "First question?", "Πρώτη ερώτηση;", "Answer 1 by beta-2."),
        (old, "First question, old wording?", "Παλιά ερώτηση;", "Answer 1 by alpha-1."),
    ]
    assert answers_to(db, "q02")[0].line.id == new and len(answers_to(db, "q02")) == 1
    assert answers_to(db, "q99") == [] and answers_to(db, "") == []

def test_interviews_of_a_model(db):
    first = add_interview(db, published_at=T0 - timedelta(days=7))
    second = add_interview(db, group_id="memory", group_title="On memory and continuity")
    add_interview(db, editor_id="beta-2")
    add_interview(db, group_id="truth", withdrawn=True)
    add_interview(db, group_id="creation", state="failed")
    add_interview(db, group_id="people", state="open")
    assert [line.id for line in interviews_of(db, "alpha-1")] == [second, first]
    assert interviews_of(db, "nobody") == []


def test_newest_first_goes_by_date_not_by_id(db):
    newer = add_interview(db)
    older = add_interview(db, editor_id="beta-2", published_at=T0 - timedelta(days=7))
    third = add_interview(db, editor_id="gamma-3", published_at=T0 - timedelta(days=3))
    assert [line.id for line in list_interviews(db)] == [newer, third, older]
    assert [line.id for line in load_interview(db, older).others] == [newer, third]
    assert [answer.line.id for answer in answers_to(db, "q01")] == [newer, third, older]
    first = add_interview(db, editor_id="delta-4", group_id="memory")
    second = add_interview(db, editor_id="delta-4", group_id="truth", published_at=T0 - timedelta(days=1))
    assert [line.id for line in interviews_of(db, "delta-4")] == [first, second]
