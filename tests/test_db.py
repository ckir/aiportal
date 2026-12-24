import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta, timezone

import pytest

from aiportal.db import SCHEMA_VERSION, DatabaseError, from_db, open_db, open_db_readonly, to_db, transaction

NOW = "2026-12-24T10:00:00.000000Z"
LATER = "2026-12-24T10:15:00.000000Z"


@pytest.fixture
def c(tmp_path):
    with closing(open_db(tmp_path / "a.db")) as connection:
        yield connection


def insert(connection, table, **values):
    columns = ", ".join(values)
    marks = ", ".join("?" * len(values))
    return connection.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", tuple(values.values())).lastrowid


def edition(connection, day="2026-12-24"):
    return insert(connection, "edition", day=day, started_at=NOW, deadline_at=LATER, planned_by="fallback")


def matchup(connection, edition_id, state="open"):
    return insert(connection, "matchup", edition_id=edition_id, kind="prompt", prompt_id="p", prompt_text="t",
                  instructions="i", state=state)


def assignment(connection, matchup_id, slot, editor_id):
    return insert(connection, "assignment", matchup_id=matchup_id, slot=slot, editor_id=editor_id, family="f",
                  state="pending")


def fail(connection, assignment_id):
    connection.execute("UPDATE assignment SET state = 'failed' WHERE id = ?", (assignment_id,))


def count(connection, table):
    return connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_new_file_gets_schema_and_wal(tmp_path):
    with closing(open_db(tmp_path / "d" / "a.db")) as connection:
        assert (tmp_path / "d").is_dir()
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert connection.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION == 1
        names = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert names >= {"edition", "matchup", "assignment", "attempt", "entry", "suggestion", "note"}


def test_reopening_keeps_rows(tmp_path):
    with closing(open_db(tmp_path / "a.db")) as connection:
        edition(connection)
    with closing(open_db(tmp_path / "a.db")) as connection:
        assert [row["day"] for row in connection.execute("SELECT day FROM edition")] == ["2026-12-24"]


def test_unknown_schema_version_is_refused(tmp_path):
    path = tmp_path / "a.db"
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("PRAGMA user_version = 2")
    before = path.read_bytes()
    with pytest.raises(DatabaseError) as e:
        open_db(path)
    assert str(e.value) == f"database {path} has schema version 2; this program knows 1"
    assert path.read_bytes() == before


def test_transaction_commits_or_rolls_back(c):
    with pytest.raises(KeyError):
        with transaction(c):
            edition(c)
            raise KeyError
    assert count(c, "edition") == 0 and not c.in_transaction
    with transaction(c):
        edition(c)
    assert count(c, "edition") == 1 and not c.in_transaction


def test_nested_transaction_is_refused(c):
    with transaction(c):
        with pytest.raises(RuntimeError, match="^nested transaction$"):
            with transaction(c):
                pass


def test_second_live_assignment_for_a_slot_is_refused(c):
    m = matchup(c, edition(c))
    first = assignment(c, m, 0, "a")
    with pytest.raises(sqlite3.IntegrityError):
        assignment(c, m, 0, "b")
    fail(c, first)
    assignment(c, m, 0, "b")


def test_same_editor_twice_in_a_matchup_is_refused(c):
    m = matchup(c, edition(c))
    first = assignment(c, m, 0, "a")
    fail(c, first)
    with pytest.raises(sqlite3.IntegrityError):
        assignment(c, m, 1, "a")


def test_entry_needs_its_assignment(c):
    m = matchup(c, edition(c))
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        insert(c, "entry", matchup_id=m, assignment_id=999, editor_id="a", family="f", text="x", routed_via="r",
               created_at=NOW)


def test_attempt_without_edition_or_assignment_is_allowed(c):
    insert(c, "attempt", editor_id="a", purpose="chief", started_at=NOW)
    row = c.execute("SELECT * FROM attempt").fetchone()
    assert row["edition_id"] is None and row["assignment_id"] is None


def test_matchup_state_outside_the_three_is_refused(c):
    e = edition(c)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        matchup(c, e, state="closed")


def test_times_are_fixed_width_utc_and_sort_as_text():
    noon = datetime(2026, 12, 24, 12, 0, 0, tzinfo=timezone(timedelta(hours=2)))
    assert to_db(noon) == "2026-12-24T10:00:00.000000Z"
    later = noon + timedelta(microseconds=1)
    assert to_db(noon) < to_db(later) < to_db(noon + timedelta(seconds=1))
    for moment in (noon, later):
        assert from_db(to_db(moment)) == moment
        assert from_db(to_db(moment)).tzinfo == UTC
    with pytest.raises(ValueError):
        to_db(datetime(2026, 12, 24, 12, 0, 0))


def test_second_note_of_a_kind_on_a_day_updates_the_first(c):
    upsert = (
        "INSERT INTO note (at, day, kind, detail) VALUES (?, '2026-12-24', 'gateway_closed', ?) "
        "ON CONFLICT(day, kind) DO UPDATE SET at = excluded.at"
    )
    c.execute(upsert, (NOW, f"first at {NOW}"))
    c.execute(upsert, (LATER, f"first at {LATER}"))
    rows = [tuple(row) for row in c.execute("SELECT at, detail FROM note")]
    assert rows == [(LATER, f"first at {NOW}")]


def test_readonly_open_never_creates_a_file(tmp_path):
    path = tmp_path / "d" / "a.db"
    with pytest.raises(sqlite3.OperationalError):
        open_db_readonly(path)
    assert not path.parent.exists()
    path = tmp_path / "a.db"
    with pytest.raises(sqlite3.OperationalError):
        open_db_readonly(path)
    assert not path.exists()


def test_readonly_open_refuses_a_wrong_version(tmp_path):
    path = tmp_path / "a.db"
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("PRAGMA user_version = 2")
    with pytest.raises(DatabaseError) as e:
        open_db_readonly(path)
    assert str(e.value) == f"database {path} has schema version 2; this program knows 1"


def test_readonly_connection_cannot_write(tmp_path):
    path = tmp_path / "a.db"
    with closing(open_db(path)) as connection:
        edition(connection)
    with closing(open_db_readonly(path)) as connection:
        assert [row["day"] for row in connection.execute("SELECT day FROM edition")] == ["2026-12-24"]
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            edition(connection, "2026-12-25")


def test_transaction_takes_the_write_lock_at_once(c, tmp_path):
    with closing(sqlite3.connect(tmp_path / "a.db", timeout=0, isolation_level=None)) as second:
        with transaction(c):
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                second.execute("BEGIN IMMEDIATE")


def test_non_empty_file_without_a_version_is_refused(tmp_path):
    path = tmp_path / "a.db"
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("CREATE TABLE somebody_elses (x)")
    before = path.read_bytes()
    with pytest.raises(DatabaseError):
        open_db(path)
    assert path.read_bytes() == before
