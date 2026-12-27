from contextlib import closing
from datetime import UTC, datetime

import pytest

from aiportal.db import open_db
from aiportal.interview_admin import (
    list_interviews,
    list_suggestions,
    mark_suggestions_done,
    restore,
    show_interview,
    withdraw,
)

NOW = datetime(2027, 1, 20, 12, 30, tzinfo=UTC)
NOW_TEXT = "2027-01-20T12:30:00.000000Z"
AT = "2027-01-04T09:00:00.000000Z"


@pytest.fixture
def db(tmp_path):
    with closing(open_db(tmp_path / "aiportal.db")) as connection:
        yield connection


def add_interview(
    db, interview_id, *, state="published", week=None, editor_id=None, withdrawn_at=None, failed_reason=None
):
    db.execute(
        "INSERT INTO interview (id, week, group_id, group_title, group_title_el, editor_id, display_name, maker,"
        " family, state, started_at, deadline_at, published_at, withdrawn_at, failed_reason)"
        " VALUES (?, ?, 'work', 'WORK', 'WORK-EL', ?, 'Model One', 'Maker', 'fam', ?, ?, ?, ?, ?, ?)",
        (
            interview_id,
            week or f"2027-01-{interview_id:02d}",
            editor_id or f"editor-{interview_id}",
            state,
            AT,
            AT,
            AT if state == "published" else None,
            withdrawn_at,
            failed_reason,
        ),
    )


def add_answer(db, interview_id, position, question, text=None):
    db.execute(
        "INSERT INTO interview_answer (interview_id, position, question_id, question, question_el,"
        " asks_for_questions, text, accepted_at) VALUES (?, ?, ?, ?, 'EL', 0, ?, ?)",
        (interview_id, position, f"q{position}", question, text, None if text is None else AT),
    )


def add_suggestion(db, suggestion_id, interview_id, text, *, created_at=AT, handled_at=None):
    db.execute(
        "INSERT INTO question_suggestion (id, interview_id, question_id, text, created_at, handled_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (suggestion_id, interview_id, f"q{suggestion_id}", text, created_at, handled_at),
    )


def withdrawn_at(db, interview_id):
    return db.execute("SELECT withdrawn_at FROM interview WHERE id = ?", (interview_id,)).fetchone()[0]


def test_no_interviews(db):
    assert list_interviews(db) == ["no interviews yet"]


def test_list_interviews_newest_first(db):
    add_interview(db, 1)
    add_interview(db, 2, withdrawn_at=AT)
    add_interview(db, 3, state="failed", failed_reason="checks")
    add_interview(db, 4, state="open")

    assert list_interviews(db) == [
        "4  2027-01-04  editor-4  work  open",
        "3  2027-01-03  editor-3  work  failed (checks)",
        "2  2027-01-02  editor-2  work  published withdrawn",
        "1  2027-01-01  editor-1  work  published",
    ]


def test_show_interview(db):
    add_interview(db, 1, state="open")
    add_answer(db, 1, 2, "Second?")
    add_answer(db, 1, 1, "First?", "One line.\n\n2. Not a question.")

    assert show_interview(db, 1) == [
        "Interview 1: Model One (Maker), WORK, week 2027-01-01, open",
        "",
        "1. First?",
        "   One line.",
        "   ",
        "   2. Not a question.",
        "",
        "2. Second?",
        "   (no answer yet)",
        "",
    ]


def test_show_a_withdrawn_interview(db):
    add_interview(db, 1, withdrawn_at=AT)

    assert show_interview(db, 1) == [
        "Interview 1: Model One (Maker), WORK, week 2027-01-01, published, withdrawn",
        "",
    ]


def test_show_an_unknown_interview(db):
    with pytest.raises(ValueError, match="^no interview 7$"):
        show_interview(db, 7)


def test_withdraw(db):
    add_interview(db, 1)

    assert withdraw(db, 1, NOW) == "interview 1 withdrawn"
    assert withdrawn_at(db, 1) == NOW_TEXT


@pytest.mark.parametrize(
    ("interview_id", "message"),
    [
        (9, "no interview 9"),
        (1, "interview 1 is not published"),
        (2, "interview 2 is not published"),
        (3, "interview 3 is already withdrawn"),
    ],
)
def test_withdraw_refusals(db, interview_id, message):
    add_interview(db, 1, state="open")
    add_interview(db, 2, state="failed", failed_reason="calls")
    add_interview(db, 3, withdrawn_at=AT)

    with pytest.raises(ValueError, match=f"^{message}$"):
        withdraw(db, interview_id, NOW)
    assert [withdrawn_at(db, number) for number in (1, 2, 3)] == [None, None, AT]


def test_restore(db):
    add_interview(db, 1, withdrawn_at=AT)

    assert restore(db, 1) == "interview 1 restored"
    assert withdrawn_at(db, 1) is None


@pytest.mark.parametrize(
    ("interview_id", "message"),
    [(9, "no interview 9"), (1, "interview 1 is not withdrawn"), (2, "interview 2 is not withdrawn")],
)
def test_restore_refusals(db, interview_id, message):
    add_interview(db, 1)
    add_interview(db, 2, state="open")

    with pytest.raises(ValueError, match=f"^{message}$"):
        restore(db, interview_id)


def test_withdraw_then_restore_round_trips(db):
    add_interview(db, 1)
    before = list_interviews(db)

    withdraw(db, 1, NOW)
    assert list_interviews(db) == ["1  2027-01-01  editor-1  work  published withdrawn"]
    restore(db, 1)

    assert list_interviews(db) == before


def test_no_suggestions(db):
    assert list_suggestions(db) == ["no suggestions yet"]


def add_prompt_suggestion(db, suggestion_id, text, *, handled_at=None, created_at=AT):
    """One of the chief's, for the daily edition."""
    db.execute(
        "INSERT OR IGNORE INTO edition (id, day, started_at, deadline_at, planned_by) VALUES (1, 'd', ?, ?, 'x')",
        (AT, AT),
    )
    db.execute(
        "INSERT INTO suggestion (id, edition_id, text, suggested_by, created_at, handled_at)"
        " VALUES (?, 1, ?, 'chief-1', ?, ?)",
        (suggestion_id, text, created_at, handled_at),
    )


def test_list_suggestions_of_both_kinds(db):
    add_interview(db, 1)
    add_interview(db, 2, withdrawn_at=AT)
    add_suggestion(db, 1, 1, "Handled.", handled_at=AT)
    add_suggestion(db, 2, 2, "From a withdrawn one.", created_at="2027-01-05T23:59:59.000000Z")
    add_suggestion(db, 3, 1, "1. A list?\n2. Of questions?")
    add_prompt_suggestion(db, 1, "Read.", handled_at=AT)
    add_prompt_suggestion(db, 2, "What is salt?", created_at="2027-01-06T01:00:00.000000Z")

    interviews = [
        "for interviews (config/interview.toml):",
        "i2  2027-01-05  editor-2  new  (interview withdrawn)",
        "  From a withdrawn one.",
        "i3  2027-01-04  editor-1  new",
        "  1. A list?",
        "  2. Of questions?",
    ]
    prompts = ["for the daily edition (config/prompts.toml):", "p2  2027-01-06  chief-1  new", "  What is salt?"]
    assert list_suggestions(db) == [*interviews, "", *prompts, "", "(2 done; --all shows them)"]
    assert list_suggestions(db, with_done=True) == [
        *interviews,
        "i1  2027-01-04  editor-1  done",
        "  Handled.",
        "",
        *prompts,
        "p1  2027-01-04  chief-1  done",
        "  Read.",
    ]


def test_each_part_lists_the_oldest_first_within_new_and_done(db):
    add_interview(db, 1)
    for number in (4, 3, 2, 1):
        handled_at = AT if number in (1, 3) else None
        add_suggestion(db, number, 1, "Why?", handled_at=handled_at)
        add_prompt_suggestion(db, number, "What?", handled_at=handled_at)

    numbers = [line.split()[0] for line in list_suggestions(db, with_done=True) if line.endswith(("  new", "  done"))]
    assert numbers == ["i2", "i4", "i1", "i3", "p2", "p4", "p1", "p3"]


def test_list_suggestions_when_all_are_done(db):
    add_prompt_suggestion(db, 1, "Read.", handled_at=AT)
    assert list_suggestions(db) == ["no new suggestions", "(1 done; --all shows them)"]


def handled(db):
    """The handled ones of each kind, with their time."""
    return [
        {row[0]: row[1] for row in db.execute(f"SELECT id, handled_at FROM {table} WHERE handled_at IS NOT NULL")}
        for table in ("question_suggestion", "suggestion")
    ]


@pytest.fixture
def suggested(db):
    """Interview suggestions 1 to 3 and the chief's 1 to 5, of which the chief's 2 is done."""
    add_interview(db, 1)
    for number in (1, 2, 3):
        add_suggestion(db, number, 1, "Why?")
    for number in (1, 2, 3, 4, 5):
        add_prompt_suggestion(db, number, "What?", handled_at=AT if number == 2 else None)
    return db


def test_suggestions_are_marked_done_one_by_one_and_by_range(suggested):
    assert mark_suggestions_done(suggested, ["i2", "p1-p4"], NOW) == [
        "suggestion i2 marked done",
        "suggestions p1-p4: 3 marked done",
    ]
    assert handled(suggested) == [{2: NOW_TEXT}, {1: NOW_TEXT, 2: AT, 3: NOW_TEXT, 4: NOW_TEXT}]
    # The second letter may be left out, and a range may reach past the last one.
    assert mark_suggestions_done(suggested, ["p5-999999999999999999"], NOW) == [
        "suggestions p5-999999999999999999: 1 marked done"
    ]


def test_marking_again_does_no_harm_and_keeps_the_first_time(suggested):
    assert mark_suggestions_done(suggested, ["p2", "p2-p2", "p1-p3", "p3", "i1", "i1"], NOW) == [
        "suggestion p2 was already done",
        "suggestions p2-p2: 0 marked done",
        "suggestions p1-p3: 2 marked done",
        "suggestion p3 was already done",
        "suggestion i1 marked done",
        "suggestion i1 was already done",
    ]
    assert handled(suggested) == [{1: NOW_TEXT}, {1: NOW_TEXT, 2: AT, 3: NOW_TEXT}]


@pytest.mark.parametrize(("item", "message"), [
    ("p9", "no suggestion p9"),
    ("i9", "no suggestion i9"),
    ("p0", "no suggestion p0"),
    ("p6-p9", "no suggestions in p6-p9"),
    ("p4-p1", "no suggestions in p4-p1"),
    ("1", "say i1 (for interviews) or p1 (for the daily edition)"),
    ("p1-i3", "'p1-i3' is not a suggestion's number (p7) or a range (p1-p7)"),
    ("x1", "'x1' is not a suggestion's number (p7) or a range (p1-p7)"),
    ("p", "'p' is not a suggestion's number (p7) or a range (p1-p7)"),
    ("p" + "9" * 20, f"'p{'9' * 20}' is not a suggestion's number (p7) or a range (p1-p7)"),
])
def test_a_refused_suggestion_marks_none(suggested, item, message):
    before = handled(suggested)
    with pytest.raises(ValueError) as error:
        mark_suggestions_done(suggested, ["p1", item], NOW)
    assert str(error.value) == message
    assert handled(suggested) == before


def test_model_text_cannot_move_the_cursor(db):
    hostile = "a\x1b[2Jb\rc\u2028d\ne\tf\u00a0g\u200dh"
    add_interview(db, 1)
    add_answer(db, 1, 1, "Q?", hostile)
    add_suggestion(db, 1, 1, hostile)
    add_prompt_suggestion(db, 1, hostile)

    shown = show_interview(db, 1)
    suggested = list_suggestions(db)

    assert shown[3:5] == ["   a[2Jb c d", "   e f gh"]
    assert suggested[2:4] == suggested[7:] == ["  a[2Jb c d", "  e f gh"]
    for output in ("\n".join(shown), "\n".join(suggested)):
        assert "\x1b" not in output
        assert "\r" not in output


@pytest.mark.parametrize(
    ("table", "column", "line"),
    [
        ("interview", "display_name", 0),
        ("interview", "maker", 0),
        ("interview", "group_title", 0),
        ("interview_answer", "question", 2),
    ],
    ids=["display-name", "maker", "group-title", "question"],
)
def test_the_heading_and_the_questions_cannot_move_the_cursor(db, table, column, line):
    add_interview(db, 1)
    add_answer(db, 1, 1, "Q?", "An answer.")
    db.execute(f"UPDATE {table} SET {column} = ?", ("zq\x1b[2J\rqz",))

    shown = show_interview(db, 1)

    assert "zq[2J qz" in shown[line]
    assert not [text for text in shown if "\x1b" in text or "\r" in text]


@pytest.mark.parametrize("number", [2**63, -(2**63) - 1])
def test_an_id_the_database_cannot_hold_is_unknown(db, number):
    for refused, message in [
        (lambda: show_interview(db, number), f"no interview {number}"),
        (lambda: withdraw(db, number, NOW), f"no interview {number}"),
        (lambda: restore(db, number), f"no interview {number}"),
    ]:
        with pytest.raises(ValueError, match=f"^{message}$"):
            refused()
