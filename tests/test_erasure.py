"""What is erased when voting has closed and when a consent has ended, and what stays."""

import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from frontdesk_data import T0, add_matchup, add_votes, entry_ids
from newsroom_data import check_invariants
from test_db import (  # noqa: F401 - the last is a fixture
    found_in,
    made_up,
    sqlite_leaves_deleted_text,
    stored_bytes,
)

from aiportal.db import open_db, to_db, transaction
from aiportal.erasure import Due, erase, overdue
from aiportal.frontdesk.store import list_matchups

CLOSES = T0 + timedelta(hours=24)
INSTANT = timedelta(microseconds=1)
NOTHING = Due(duels=0, readers=0)


def salts(db):
    return [row["range_salt"] for row in db.execute("SELECT range_salt FROM matchup ORDER BY id")]


def everything(db):
    return {table: [tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY 1, 2")]
            for table in ("matchup", "reaction", "counted_reader", "counted_day")}


def numbers(db, matchup):
    return [tuple(row) for row in db.execute(
        "SELECT reader_id, range_digest FROM reaction WHERE matchup_id = ? ORDER BY id", (matchup,))]


def results(db):
    """The listed matchups without the salt, which is what an erasure takes from them."""
    return [replace(view, range_salt=None) for view in list_matchups(db)]


def add_reader(db, number, end_day, *days):
    with transaction(db):
        db.execute("INSERT INTO counted_reader (number, end_day) VALUES (?, ?)", (number, end_day))
        db.executemany("INSERT INTO counted_day (number, day) VALUES (?, ?)", [(number, day) for day in days])


def test_a_closed_duel_loses_numbers_digests_and_salt_and_keeps_its_result(db):
    m = add_matchup(db)
    add_votes(db, m, {"alpha-1": 3, "beta-2": 1})
    kept = "SELECT id, matchup_id, kind, entry_id, counted, entry_order, created_at FROM reaction ORDER BY id"
    listed, before = results(db), [tuple(row) for row in db.execute(kept)]
    check_invariants(db, CLOSES)

    assert erase(db, CLOSES + timedelta(hours=1)) == Due(duels=1, readers=0)

    assert numbers(db, m) == [(None, None)] * 4 and salts(db) == [None]
    assert results(db) == listed and [entry.votes for entry in listed[0].entries] == [3, 1, 0]
    assert [tuple(row) for row in db.execute(kept)] == before
    check_invariants(db, CLOSES)


def test_a_salt_that_is_missing_though_nothing_was_erased_is_still_found(db):
    m = add_matchup(db)
    add_votes(db, m, {"alpha-1": 1})
    db.execute("UPDATE matchup SET range_salt = NULL")
    problem = "a published matchup has no salt"
    for now in (None, CLOSES - INSTANT, CLOSES):  # at the last, voting is over but a number is still there
        with pytest.raises(AssertionError, match=problem):
            check_invariants(db, now)
    db.execute("UPDATE reaction SET reader_id = NULL, range_digest = NULL")
    check_invariants(db, CLOSES)
    for now in (None, CLOSES - INSTANT):
        with pytest.raises(AssertionError, match=problem):
            check_invariants(db, now)


def test_the_closing_moment_itself_is_due(db):
    add_votes(db, add_matchup(db), {"alpha-1": 1})
    assert erase(db, CLOSES - INSTANT) == NOTHING
    assert erase(db, CLOSES) == Due(duels=1, readers=0)


def test_a_closed_duel_nobody_voted_in_loses_its_salt(db):
    add_matchup(db)
    assert erase(db, CLOSES) == Due(duels=1, readers=0)
    assert salts(db) == [None]


def test_an_open_duel_is_left_alone(db):
    closed = add_matchup(db)
    opened = add_matchup(db, published_at=T0 + timedelta(hours=1))
    unpublished = add_matchup(db, state="open")
    for matchup in (closed, opened):
        add_votes(db, matchup, {"alpha-1": 2})
    before = numbers(db, opened)

    assert erase(db, CLOSES) == Due(duels=1, readers=0)

    assert numbers(db, opened) == before and len(before) == 2
    assert salts(db) == [None, "s" * 32, None] and unpublished == 3


def test_a_reaction_saved_late_is_erased_by_the_next_run(db):
    m = add_matchup(db)
    add_votes(db, m, {"alpha-1": 1})
    erase(db, CLOSES)
    # The front desk refuses such a vote; a row that is there all the same must not stay for ever.
    db.execute(
        "INSERT INTO reaction (matchup_id, reader_id, kind, range_digest, counted, entry_order, created_at)"
        " VALUES (?, 'late', 'skip', 'late', 1, '1,2,3', ?)", (m, to_db(CLOSES - INSTANT)))
    assert overdue(db, CLOSES + timedelta(hours=2)) == Due(duels=1, readers=0)

    assert erase(db, CLOSES + timedelta(minutes=15)) == Due(duels=1, readers=0)

    assert numbers(db, m) == [(None, None)] * 2


def test_a_counting_number_goes_with_all_its_days_on_its_end_day(db):
    add_reader(db, "ends", "2027-06-28", "2026-12-30", "2027-06-27")
    add_reader(db, "stays", "2027-06-29", "2026-12-31")
    last = datetime(2027, 6, 27, 23, 59, 59, tzinfo=UTC)
    before = everything(db)
    assert erase(db, last) == NOTHING and everything(db) == before

    assert erase(db, last + timedelta(seconds=1)) == Due(duels=0, readers=1)

    assert everything(db)["counted_reader"] == [("stays", "2027-06-29")]
    assert everything(db)["counted_day"] == [("stays", "2026-12-31")]


def test_the_end_day_is_a_utc_day_in_whatever_zone_the_clock_is(db):
    add_reader(db, "ends", "2027-06-28", "2026-12-30")
    athens = datetime(2027, 6, 28, 2, 59, tzinfo=ZoneInfo("Europe/Athens"))  # 23:59 UTC of the day before
    assert erase(db, athens) == NOTHING
    assert erase(db, athens + timedelta(minutes=1)) == Due(duels=0, readers=1)


def test_erasing_twice_changes_nothing(db):
    add_votes(db, add_matchup(db), {"alpha-1": 2})
    add_reader(db, "ends", "2026-12-26", "2026-12-25")
    assert erase(db, CLOSES) == Due(duels=1, readers=1)
    before = everything(db)
    assert erase(db, CLOSES) == NOTHING
    assert everything(db) == before


def test_an_erasure_that_fails_erases_nothing(db):
    add_votes(db, add_matchup(db), {"alpha-1": 2})
    add_reader(db, "ends", "2026-12-26", "2026-12-25")
    before = everything(db)
    db.execute("CREATE TRIGGER stop BEFORE DELETE ON counted_reader BEGIN SELECT RAISE(ABORT, 'stopped'); END")
    with pytest.raises(sqlite3.IntegrityError, match="stopped"):
        erase(db, CLOSES)
    assert everything(db) == before and not db.in_transaction


def test_overdue_waits_two_hours(db):
    add_votes(db, add_matchup(db), {"alpha-1": 2})
    add_reader(db, "one", "2026-12-26", "2026-12-25")
    add_reader(db, "two", "2026-12-26")
    before = everything(db)
    midnight = datetime(2026, 12, 26, tzinfo=UTC)
    two = timedelta(hours=2)
    assert overdue(db, midnight + two - INSTANT) == NOTHING
    assert overdue(db, midnight + two) == Due(duels=0, readers=2)
    assert overdue(db, CLOSES + two - INSTANT) == Due(duels=0, readers=2)
    assert overdue(db, CLOSES + two) == Due(duels=1, readers=2)
    assert everything(db) == before
    erase(db, CLOSES)
    assert overdue(db, CLOSES + timedelta(days=9)) == NOTHING


def fill(db, reactions):
    """A closed duel and an open one with this many votes each, in turn; returns the texts of each."""
    duels = [add_matchup(db), add_matchup(db, published_at=T0 + timedelta(days=1))]
    texts = []
    for matchup in duels:
        salt = made_up("a salt", matchup, 32)
        db.execute("UPDATE matchup SET range_salt = ? WHERE id = ?", (salt, matchup))
        texts.append([salt])
    with transaction(db):
        for number in range(reactions):
            for matchup, held in zip(duels, texts, strict=True):
                values = made_up(f"a reader of {matchup}", number, 32), made_up(f"a range of {matchup}", number)
                db.execute(
                    "INSERT INTO reaction (matchup_id, reader_id, kind, entry_id, range_digest, counted, entry_order,"
                    " created_at) VALUES (?, ?, 'vote', ?, ?, 1, '1,2,3', ?)",
                    (matchup, values[0], entry_ids(db, matchup)["alpha-1"], values[1], to_db(T0)))
                held.extend(values)
    return texts


def test_the_erased_text_is_not_in_the_files_bytes(tmp_path, sqlite_leaves_deleted_text):  # noqa: F811
    path = tmp_path / "a.db"
    # A second connection, so that closing the first does not empty the `-wal`: that is the erasure's own work.
    with closing(open_db(path)) as db, closing(open_db(path)):
        erased, kept = fill(db, 2000)
        add_reader(db, made_up("counting", 1, 32), "2026-12-26", "2026-12-25")
        erased.append(made_up("counting", 1, 32))
        assert found_in(stored_bytes(path), erased) == erased

        assert erase(db, CLOSES) == Due(duels=1, readers=1)

        data = stored_bytes(path)
        assert found_in(data, erased) == []
        assert found_in(data, kept) == kept
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


@pytest.mark.parametrize("due", [Due(duels=1, readers=0), Due(duels=0, readers=1)], ids=["duels", "readers"])
def test_the_erased_text_leaves_the_files_after_one_kind_alone(tmp_path, sqlite_leaves_deleted_text, due):  # noqa: F811
    path = tmp_path / "a.db"
    number = made_up("counting", 1, 32)
    with closing(open_db(path)) as db, closing(open_db(path)):
        closed, _ = fill(db, 20)
        add_reader(db, number, "2026-12-01" if due.readers else "2027-12-01", "2026-11-30")
        erased = [number] if due.readers else closed
        assert found_in(stored_bytes(path), erased) == erased

        assert erase(db, CLOSES if due.duels else T0) == due

        assert found_in(stored_bytes(path), erased) == []


def test_the_indexes_are_rebuilt_when_reactions_were_emptied(db):
    # Split index pages keep copies of a few keys, which only chance would show in the bytes: so the statement itself.
    add_matchup(db)
    add_votes(db, add_matchup(db, published_at=T0 + timedelta(days=1)), {"alpha-1": 1})
    said = []
    db.set_trace_callback(said.append)
    for now, rebuilt in ((CLOSES, 0), (CLOSES + timedelta(days=1), 1), (CLOSES + timedelta(days=1), 0)):
        said.clear()
        erase(db, now)
        assert said.count("REINDEX reaction") == rebuilt
        if rebuilt:
            assert said.index("BEGIN IMMEDIATE") < said.index("REINDEX reaction") < said.index("COMMIT")


def test_an_erasure_is_done_though_a_reader_keeps_the_log_from_being_emptied(tmp_path):
    path = tmp_path / "a.db"
    with closing(open_db(path)) as db, closing(open_db(path)) as reader:
        add_votes(db, add_matchup(db), {"alpha-1": 1})
        reader.execute("BEGIN")
        reader.execute("SELECT count(*) FROM reaction").fetchall()
        db.execute("PRAGMA busy_timeout = 50")
        assert erase(db, CLOSES) == Due(duels=1, readers=0)
        assert salts(db) == [None]
