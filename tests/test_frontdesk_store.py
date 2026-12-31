import sqlite3
import threading
from contextlib import closing
from datetime import timedelta

import pytest
from frontdesk_data import T0, add_matchup, add_votes, entry_ids

from aiportal.db import open_db, open_db_frontdesk, to_db
from aiportal.erasure import Due, erase
from aiportal.frontdesk.store import (
    ClosedEntry,
    ReactionView,
    attempts_by_editor,
    closed_entries_of,
    list_matchups,
    load_matchup,
    open_until,
    reactions_in_open,
    record_reaction,
)

OPEN = T0 + timedelta(hours=1)


@pytest.fixture
def db(tmp_path):
    with closing(open_db(tmp_path / "a.db")) as connection:
        yield connection


def vote(db, matchup, reader, entry, digest, now=OPEN, kind="vote", language="en"):
    return record_reaction(db, matchup_id=matchup, reader_id=reader, kind=kind, entry_id=entry,
                           range_digest=digest, entry_order=(3, 1, 2), language=language, now=now)


def reactions(db):
    return db.execute("SELECT * FROM reaction ORDER BY id").fetchall()


def votes_of(db, matchup):
    return {x.editor_id: x.votes for x in load_matchup(db, matchup, None, OPEN).entries}


def at_once(tmp_path, readers):
    """One vote per reader, each on its own thread and connection, all of one range."""
    with closing(open_db(tmp_path / "a.db")) as db:
        matchup = db.execute("SELECT id FROM matchup").fetchone()["id"]
        entry = entry_ids(db, matchup)["alpha-1"]
    barrier = threading.Barrier(len(readers), timeout=10)
    outcomes, raised = [], []

    def react(reader):
        try:
            with closing(open_db_frontdesk(tmp_path / "a.db")) as connection:
                barrier.wait()
                outcomes.append(vote(connection, matchup, reader, entry, "one-range"))
        except BaseException as error:  # noqa: BLE001 - a thread's failure is asserted below
            raised.append(error)

    threads = [threading.Thread(target=react, args=(reader,)) for reader in readers]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not any(thread.is_alive() for thread in threads)
    assert raised == []
    return outcomes


def test_first_vote_of_a_range_is_counted_and_the_second_is_not(db):
    m = add_matchup(db); e = entry_ids(db, m)
    assert vote(db, m, "r1", e["alpha-1"], "range-a") == "counted"
    assert vote(db, m, "r2", e["beta-2"], "range-a") == "not_counted"
    assert vote(db, m, "r3", e["beta-2"], "range-b") == "counted"
    assert {x.editor_id: x.votes for x in load_matchup(db, m, None, OPEN).entries} == {"alpha-1": 1, "beta-2": 1, "gamma-3": 0}


def test_a_reaction_keeps_the_language_of_the_answers_read(db):
    m = add_matchup(db); e = entry_ids(db, m)
    assert vote(db, m, "r1", e["alpha-1"], "range-a", language="el") == "counted"
    assert vote(db, m, "r2", None, "range-a", kind="skip", language="en") == "not_counted"
    assert [(row["language"], row["counted"]) for row in reactions(db)] == [("el", 1), ("en", 0)]


def test_a_matchup_carries_its_stored_greek_prompt(db):
    m = add_matchup(db)
    assert load_matchup(db, m, None, OPEN).prompt_text_el is None
    db.execute("UPDATE matchup SET prompt_text_el = 'Τι θα αλλάζατε;' WHERE id = ?", (m,))
    assert load_matchup(db, m, None, OPEN).prompt_text_el == list_matchups(db)[0].prompt_text_el == "Τι θα αλλάζατε;"


def test_a_reader_reacts_once(db):
    m = add_matchup(db); e = entry_ids(db, m)
    assert vote(db, m, "r1", e["alpha-1"], "range-a") == "counted"
    assert vote(db, m, "r1", e["beta-2"], "range-b") == "already"
    assert vote(db, m, "r2", None, "range-c", kind="skip") == "counted"
    assert vote(db, m, "r2", e["beta-2"], "range-d") == "already"
    assert [(row["reader_id"], row["kind"]) for row in reactions(db)] == [("r1", "vote"), ("r2", "skip")]


def test_a_skip_uses_up_the_range(db):
    m = add_matchup(db); e = entry_ids(db, m)
    assert vote(db, m, "r1", None, "range-a", kind="skip") == "counted"
    assert vote(db, m, "r2", e["alpha-1"], "range-a") == "not_counted"
    assert votes_of(db, m) == {"alpha-1": 0, "beta-2": 0, "gamma-3": 0}


def test_a_vote_at_the_closing_instant_is_refused(db):
    m = add_matchup(db); e = entry_ids(db, m); closes = T0 + timedelta(hours=24)
    assert vote(db, m, "r1", e["alpha-1"], "a", now=closes) == "closed"
    assert vote(db, m, "r1", e["alpha-1"], "a", now=closes - timedelta(microseconds=1)) == "counted"


def test_a_matchup_is_closed_from_its_closing_instant(db):
    view = load_matchup(db, add_matchup(db), None, OPEN)
    closes = view.voting_closes_at
    assert not view.closed(closes - timedelta(microseconds=1))
    assert view.closed(closes) and view.closed(closes + timedelta(microseconds=1))


@pytest.mark.parametrize("state", ["open", "returned"])
def test_a_vote_on_an_unpublished_matchup_is_not_saved_even_before_a_closing_time(db, state):
    m = add_matchup(db, state=state)
    # The newsroom writes no closing time here; the statement must not rest on that.
    db.execute("UPDATE matchup SET voting_closes_at = ? WHERE id = ?", (to_db(T0 + timedelta(hours=24)), m))
    assert vote(db, m, "r1", entry_ids(db, m)["alpha-1"], "range-a") == "unknown"
    assert reactions(db) == []


def test_after_closing_everyone_is_told_so_also_who_reacted(db):
    m = add_matchup(db); e = entry_ids(db, m)
    assert vote(db, m, "r1", e["alpha-1"], "range-a") == "counted"
    assert vote(db, m, "r1", e["beta-2"], "range-b", now=T0 + timedelta(hours=24)) == "closed"
    assert vote(db, m, "r1", e["beta-2"], "range-b", now=T0 + timedelta(hours=24, microseconds=-1)) == "already"


def test_a_vote_whose_clock_was_read_before_an_erasure_is_refused_as_closed(db):
    # Its own number is erased, so the vote before it could not be found any more.
    m = add_matchup(db); e = entry_ids(db, m); closes = T0 + timedelta(hours=24)
    just_before = closes - timedelta(microseconds=1)
    assert vote(db, m, "r1", e["alpha-1"], "range-a") == "counted"
    assert erase(db, closes) == Due(duels=1, readers=0)
    assert vote(db, m, "r1", e["beta-2"], "range-a", now=just_before) == "closed"
    assert vote(db, m, "r2", e["beta-2"], "range-b", now=just_before) == "closed"
    assert len(reactions(db)) == 1 and votes_of(db, m) == {"alpha-1": 1, "beta-2": 0, "gamma-3": 0}


def test_a_closed_matchup_gives_no_reaction(db):
    m = add_matchup(db); e = entry_ids(db, m); closes = T0 + timedelta(hours=24)
    vote(db, m, "r1", e["alpha-1"], "range-a")
    assert load_matchup(db, m, "r1", closes - timedelta(microseconds=1)).reaction is not None
    assert load_matchup(db, m, "r1", closes).reaction is None


def test_an_erased_matchup_is_closed_whatever_the_clock_said(db):
    m = add_matchup(db); closes = T0 + timedelta(hours=24)
    erase(db, closes)
    view = load_matchup(db, m, "r1", closes - timedelta(microseconds=1))
    assert view.range_salt is None and view.closed(closes - timedelta(microseconds=1))


def test_open_until_gives_the_closing_times_of_open_duels_only(db):
    first = add_matchup(db)
    second = add_matchup(db, published_at=T0 + timedelta(hours=2))  # its closing time counts, not its publication
    unpublished, returned = add_matchup(db, state="open"), add_matchup(db, state="returned")
    db.execute("UPDATE matchup SET voting_closes_at = ?, range_salt = 's' WHERE id IN (?, ?)",
               (to_db(T0 + timedelta(hours=24)), unpublished, returned))
    asked = [first, second, unpublished, returned, 99, 2**63, 10**19 - 1]
    ends = {first: T0 + timedelta(hours=24), second: T0 + timedelta(hours=26)}
    assert open_until(db, asked, OPEN) == ends
    assert open_until(db, [first], OPEN) == {first: ends[first]}
    assert open_until(db, [], OPEN) == {}
    assert open_until(db, asked, ends[first] - timedelta(microseconds=1)) == ends
    assert open_until(db, asked, ends[first]) == {second: ends[second]}


def test_the_open_duels_in_which_a_number_reacted(db):
    first, second, third = (add_matchup(db, published_at=T0 + timedelta(hours=h)) for h in range(3))
    now = T0 + timedelta(hours=3)
    vote(db, first, "r1", entry_ids(db, first)["alpha-1"], "range-a", now=now)
    vote(db, second, "r1", None, "range-a", now=now, kind="skip")
    vote(db, third, "r2", None, "range-a", now=now, kind="skip")
    assert reactions_in_open(db, "r1", now) == [first, second]
    assert reactions_in_open(db, "r2", now) == [third]
    assert reactions_in_open(db, "r9", now) == []
    assert reactions_in_open(db, "r1", T0 + timedelta(hours=24)) == [second]


def test_an_erased_duel_is_not_open_whatever_the_clock_said(db):
    m = add_matchup(db); closes = T0 + timedelta(hours=24)
    vote(db, m, "r1", None, "range-a", kind="skip")
    db.execute("UPDATE matchup SET range_salt = NULL WHERE id = ?", (m,))
    just_before = closes - timedelta(microseconds=1)
    assert open_until(db, [m], just_before) == {} and reactions_in_open(db, "r1", just_before) == []


def test_a_database_error_that_is_no_integrity_error_reaches_the_caller(db):
    m = add_matchup(db); e = entry_ids(db, m)
    db.execute("PRAGMA query_only = ON")
    with pytest.raises(sqlite3.OperationalError):
        vote(db, m, "r1", e["alpha-1"], "range-a")


def test_unknown_or_unpublished_matchup(db):
    unpublished = add_matchup(db, state="open")
    entry = entry_ids(db, unpublished)["alpha-1"]
    assert vote(db, 99, "r1", entry, "range-a") == "unknown"
    assert vote(db, unpublished, "r1", entry, "range-a") == "unknown"
    assert reactions(db) == []
    assert load_matchup(db, 99, None, OPEN) is None
    assert load_matchup(db, unpublished, None, OPEN) is None


def test_an_entry_of_another_matchup_is_unknown(db):
    m = add_matchup(db); other = add_matchup(db)
    assert vote(db, m, "r1", entry_ids(db, other)["alpha-1"], "range-a") == "unknown"
    assert reactions(db) == []


def test_a_vote_without_an_entry_is_unknown(db):
    m = add_matchup(db)
    assert vote(db, m, "r1", None, "range-a") == "unknown"
    assert reactions(db) == []
    assert not db.in_transaction


def test_the_reader_s_reaction_and_order_come_back(db):
    m = add_matchup(db); e = entry_ids(db, m)
    vote(db, m, "r1", e["alpha-1"], "range-a")
    assert load_matchup(db, m, "r1", OPEN).reaction == ReactionView("vote", e["alpha-1"], True, (3, 1, 2))
    assert load_matchup(db, m, "r9", OPEN).reaction is None


def test_a_loaded_matchup_carries_its_publication(db):
    m = add_matchup(db, texts=("first", "second", "third"), prompt="Why?")
    view = load_matchup(db, m, None, OPEN)
    assert (view.id, view.prompt_text) == (m, "Why?")
    assert (view.published_at, view.voting_closes_at) == (T0, T0 + timedelta(hours=24))
    assert (view.range_salt, view.range_v4_bits) == ("s" * 32, 24)
    assert [(x.editor_id, x.family, x.text) for x in view.entries] == [
        ("alpha-1", "Alpha", "first"), ("beta-2", "Beta", "second"), ("gamma-3", "Gamma", "third")
    ]
    assert [x.id for x in view.entries] == sorted(entry_ids(db, m).values())


def test_twenty_readers_of_one_range_at_once_give_one_counted_vote(db, tmp_path):
    add_matchup(db)
    outcomes = at_once(tmp_path, [f"r{number}" for number in range(20)])
    assert sorted(outcomes) == ["counted"] + ["not_counted"] * 19
    assert len(reactions(db)) == 20
    assert sum(row["counted"] for row in reactions(db)) == 1


def test_one_reader_twice_at_once_gives_one_row(db, tmp_path):
    add_matchup(db)
    outcomes = at_once(tmp_path, ["r1", "r1"])
    assert sorted(outcomes) == ["already", "counted"]
    assert len(reactions(db)) == 1


def test_list_matchups_is_newest_first_and_leaves_out_unpublished(db):
    older = add_matchup(db)
    newer = add_matchup(db, published_at=T0 + timedelta(days=1))
    add_matchup(db, state="open")
    add_matchup(db, state="returned")
    add_votes(db, older, {"alpha-1": 2, "beta-2": 1})
    add_votes(db, older, {"alpha-1": 1})
    listed = list_matchups(db)
    assert [x.id for x in listed] == [newer, older]
    assert all(x.reaction is None for x in listed)
    assert [entry.text for x in listed for entry in x.entries] == [""] * 6
    assert {x.editor_id: x.votes for x in listed[1].entries} == {"alpha-1": 3, "beta-2": 1, "gamma-3": 0}


def test_list_matchups_asks_for_no_entry_s_text(db):
    add_matchup(db)

    def refuse_entry_text(action, table, column, *_):
        refused = action == sqlite3.SQLITE_READ and (table, column) == ("entry", "text")
        return sqlite3.SQLITE_DENY if refused else sqlite3.SQLITE_OK

    db.set_authorizer(refuse_entry_text)
    assert len(list_matchups(db)) == 1


def test_list_matchups_reads_no_entry_of_an_unpublished_matchup(db):
    m = add_matchup(db)
    unpublished = add_matchup(db, state="open")
    # An entry that cannot be decoded: reading its row at all raises.
    db.execute("UPDATE entry SET editor_id = CAST(x'ff' AS TEXT) WHERE matchup_id = ? AND editor_id = 'alpha-1'",
               (unpublished,))
    assert [x.id for x in list_matchups(db)] == [m]


def test_closed_entries_of_one_model(db):
    first = add_matchup(db, texts=("one", "b", "c"), prompt="First?")
    second = add_matchup(db, published_at=T0 + timedelta(days=1), texts=("two", "b", "c"), prompt="Second?")
    add_matchup(db, published_at=T0 + timedelta(days=2), texts=("three", "b", "c"))
    db.execute("UPDATE matchup SET prompt_text_el = 'Δεύτερη;' WHERE id = ?", (second,))
    # The second matchup's closing instant: it is closed from then on.
    now = T0 + timedelta(days=2)
    assert closed_entries_of(db, "alpha-1", now) == [
        ClosedEntry(second, "Second?", "Δεύτερη;", T0 + timedelta(days=1), entry_ids(db, second)["alpha-1"], "two"),
        ClosedEntry(first, "First?", None, T0, entry_ids(db, first)["alpha-1"], "one"),
    ]


def add_call(db, matchup, editor_id, outcome, accepted):
    row = db.execute(
        "SELECT id FROM assignment WHERE matchup_id = ? AND editor_id = ?", (matchup, editor_id)
    ).fetchone()
    db.execute(
        "INSERT INTO attempt (assignment_id, editor_id, purpose, started_at, outcome, accepted)"
        " VALUES (?, ?, 'answer', ?, ?, ?)",
        (row["id"], editor_id, to_db(T0), outcome, accepted),
    )


def test_attempts_count_only_closed_matchups_and_reachable_calls(db):
    a = add_matchup(db)
    add_call(db, a, "beta-2", "refused", 0)
    add_call(db, a, "gamma-3", "unreachable", 0)
    db.execute(
        "INSERT INTO assignment (matchup_id, slot, editor_id, family, state)"
        " VALUES (?, 4, 'delta-4', 'Delta', 'cancelled')",
        (a,),
    )
    add_call(db, a, "delta-4", "refused", 0)
    add_matchup(db, published_at=T0 + timedelta(days=1))
    assert attempts_by_editor(db, T0 + timedelta(hours=25)) == {
        "alpha-1": (1, 1), "beta-2": (1, 2), "gamma-3": (1, 1)
    }


def test_attempts_leave_out_a_call_the_newsroom_closed_as_interrupted(db):
    matchup = add_matchup(db)
    before = attempts_by_editor(db, T0 + timedelta(hours=25))
    add_call(db, matchup, "alpha-1", "error", 0)
    db.execute("UPDATE attempt SET check_codes = ? WHERE outcome = 'error'", ('["interrupted"]',))
    assert attempts_by_editor(db, T0 + timedelta(hours=25)) == before
    # Any other failure still counts, with check codes or, as most have, without.
    add_call(db, matchup, "beta-2", "error", 0)
    add_call(db, matchup, "gamma-3", "answered", 0)
    db.execute(
        "UPDATE attempt SET check_codes = ? WHERE editor_id = 'gamma-3' AND accepted = 0", ('["too_short"]',)
    )
    assert attempts_by_editor(db, T0 + timedelta(hours=25)) == {
        "alpha-1": (1, 1), "beta-2": (1, 2), "gamma-3": (1, 2)
    }


def test_attempts_count_a_returned_matchup_and_leave_out_a_call_in_flight(db):
    returned = add_matchup(db, editors=("alpha-1",), state="returned")
    add_call(db, returned, "alpha-1", None, None)
    add_matchup(db, editors=("beta-2",), state="open")
    assert attempts_by_editor(db, T0) == {"alpha-1": (1, 1)}
