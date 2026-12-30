import re
import sqlite3
import threading
from contextlib import closing
from dataclasses import FrozenInstanceError
from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from aiportal import counting
from aiportal.counting import Consent
from aiportal.db import open_db

NOW = datetime(2026, 12, 30, 23, 30, tzinfo=UTC)
END = date(2027, 6, 28)
LAST = datetime(2027, 6, 27, 23, 59, 59, 999999, tzinfo=UTC)
FIRST_PAST = datetime(2027, 6, 28, tzinfo=UTC)


@pytest.fixture
def db(tmp_path):
    with closing(open_db(tmp_path / "a.db")) as connection:
        yield connection


def rows(db, table):
    return [tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY 1, 2")]


def test_agreeing_stores_a_number_its_end_and_the_day(db):
    consent = counting.agree(db, NOW)
    assert counting.DAYS == 180
    assert re.fullmatch(r"[0-9a-f]{32}", consent.number) and consent.end_day == END
    assert rows(db, "counted_reader") == [(consent.number, "2027-06-28")]
    assert rows(db, "counted_day") == [(consent.number, "2026-12-30")]
    assert counting.agree(db, NOW).number != consent.number
    with pytest.raises(FrozenInstanceError):
        consent.number = "a" * 32


def test_the_day_is_the_utc_day(db):
    athens = datetime(2026, 12, 31, 1, 30, tzinfo=timezone(timedelta(hours=2)))
    consent = counting.agree(db, athens)
    assert consent.end_day == END
    assert counting.act(db, consent, athens) is True
    assert rows(db, "counted_day") == [(consent.number, "2026-12-30")]


def test_acting_twice_on_a_day_is_one_row(db):
    consent = counting.agree(db, NOW)
    later = NOW + timedelta(hours=1)
    assert counting.act(db, consent, later) is True
    assert counting.act(db, consent, later) is True
    assert rows(db, "counted_day") == [(consent.number, "2026-12-30"), (consent.number, "2026-12-31")]


def test_later_days_do_not_move_the_end(db):
    consent = counting.agree(db, NOW)
    assert counting.act(db, consent, NOW + timedelta(days=100)) is True
    assert rows(db, "counted_reader") == [(consent.number, "2027-06-28")]


def test_nothing_is_noted_from_the_end_day_on(db):
    consent = counting.agree(db, NOW)
    assert counting.is_counted(db, consent, LAST) is True
    assert counting.act(db, consent, LAST) is True
    before = rows(db, "counted_day")
    # The stored end decides, also against a consent that claims a later one.
    longer = Consent(consent.number, date(2028, 1, 1))
    for claimed in (consent, longer):
        for moment in (FIRST_PAST, FIRST_PAST + timedelta(days=30)):
            assert counting.act(db, claimed, moment) is False
            assert counting.is_counted(db, claimed, moment) is False
    assert rows(db, "counted_day") == before


def test_a_number_that_is_not_stored_is_not_brought_back(db):
    consent = Consent("a" * 32, END)
    assert counting.is_counted(db, consent, NOW) is False
    assert counting.act(db, consent, NOW) is False
    assert rows(db, "counted_reader") == rows(db, "counted_day") == []


def test_a_number_removed_while_acting_waits_is_not_brought_back(tmp_path, db):
    consent = counting.agree(db, NOW)
    reached, outcome = threading.Event(), []

    def act():
        with closing(open_db(tmp_path / "a.db")) as other:
            other.set_trace_callback(lambda sql: reached.set() if sql == "BEGIN IMMEDIATE" else None)
            try:
                outcome.append(counting.act(other, consent, NOW + timedelta(days=1)))
            except sqlite3.Error as error:
                outcome.append(error)

    thread = threading.Thread(target=act)
    db.execute("BEGIN IMMEDIATE")  # an erasing or a stop holds the write lock
    db.execute("DELETE FROM counted_reader")
    thread.start()
    assert reached.wait(timeout=10)
    db.execute("COMMIT")
    thread.join(timeout=10)
    assert outcome == [False]
    assert rows(db, "counted_reader") == rows(db, "counted_day") == []


def test_stopping_removes_the_number_and_its_days_and_no_other(db):
    stopped, other = counting.agree(db, NOW), counting.agree(db, NOW)
    for consent in (stopped, other):
        counting.act(db, consent, NOW + timedelta(days=1))
    counting.stop(db, stopped.number)
    counting.stop(db, "f" * 32)  # not stored: nothing to do
    assert rows(db, "counted_reader") == [(other.number, "2027-06-28")]
    assert rows(db, "counted_day") == [(other.number, "2026-12-30"), (other.number, "2026-12-31")]
    assert counting.is_counted(db, stopped, NOW) is False and counting.is_counted(db, other, NOW) is True


def test_nothing_stored_holds_a_time_of_day_a_matchup_or_a_choice(db):
    consent = counting.agree(db, NOW)
    counting.act(db, consent, NOW + timedelta(days=1, hours=3))
    for table, columns in (("counted_reader", ["number", "end_day"]), ("counted_day", ["number", "day"])):
        assert [row["name"] for row in db.execute(f"PRAGMA table_info({table})")] == columns
        for number, day in rows(db, table):
            assert re.fullmatch(r"[0-9a-f]{32}", number) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day)
        with pytest.raises(sqlite3.OperationalError):
            db.execute(f"SELECT rowid FROM {table}")
