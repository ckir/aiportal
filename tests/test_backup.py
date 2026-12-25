import fcntl
import os
import sqlite3
import stat
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest
from frontdesk_data import add_matchup

from aiportal import backup
from aiportal.db import DatabaseError, open_db, open_db_readonly
from aiportal.frontdesk.store import record_reaction

NOW = datetime(2026, 12, 25, 18, 30, tzinfo=UTC)


def name_at(moment: datetime) -> str:
    return f"aiportal-{moment:%Y%m%dT%H%M%S}Z.db"


def rows(path) -> dict[str, list[tuple]]:
    with closing(open_db_readonly(path)) as db:
        tables = [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
        return {table: [tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid")] for table in tables}


def names(folder) -> list[str]:
    return sorted(entry.name for entry in folder.iterdir())


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "a.db"
    with closing(open_db(path)) as db:
        add_matchup(db)
    return path


@pytest.fixture
def folder(tmp_path):
    return tmp_path / "backups"


def test_a_backup_is_a_whole_database(source, folder):
    path = backup.run(source, folder, NOW)

    assert path == folder / name_at(NOW)
    copied = rows(path)
    assert copied == rows(source)
    assert len(copied["entry"]) == 3
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert names(folder) == [path.name]


def test_a_vote_cast_during_the_copy(tmp_path, folder, monkeypatch):
    source = tmp_path / "a.db"
    with closing(open_db(source)) as db:
        matchups = [add_matchup(db, texts=["α" * 9000] * 3) for _ in range(5)]
        assert db.execute("PRAGMA page_count").fetchone()[0] > 60
    remaining_at_vote = []

    def vote(status, remaining, total):
        if remaining_at_vote:
            return
        remaining_at_vote.append(remaining)
        with closing(open_db(source)) as other:
            outcome = record_reaction(other, matchup_id=matchups[0], reader_id="A", kind="skip", entry_id=None,
                                      range_digest="A", entry_order=(1, 2, 3),
                                      now=datetime(2026, 12, 25, 7, 0, tzinfo=UTC))
        assert outcome == "counted"

    monkeypatch.setattr(backup, "_copied", vote)

    first = backup.run(source, folder, NOW)

    assert remaining_at_vote and remaining_at_vote[0] > 0
    with closing(sqlite3.connect(first)) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    held = rows(first)["reaction"] or rows(backup.run(source, folder, NOW + timedelta(seconds=1)))["reaction"]
    assert len(held) == 1


def test_fourteen_are_kept(source, folder):
    folder.mkdir()
    folder.chmod(0o700)
    (folder / "notes.txt").write_text("mine")
    (folder / "aiportal-v2-backup-20261225T110118Z.db").write_text("older")
    (folder / "aiportal-20200101T000000Z.db.d").mkdir()
    others = names(folder)
    days = [NOW + timedelta(days=day) for day in range(15)]

    for day in days:
        backup.run(source, folder, day)

    assert names(folder) == sorted(others + [name_at(day) for day in days[1:]])


def test_a_copy_that_fails_the_check_is_removed(source, folder, monkeypatch):
    for day in range(14):
        backup.run(source, folder, NOW + timedelta(days=day))
    before = names(folder)
    assert len(before) == 14
    monkeypatch.setattr(backup, "_problem", lambda copy, version: "row 1 missing")

    with pytest.raises(backup.BackupError, match="row 1 missing"):
        backup.run(source, folder, NOW + timedelta(days=14))

    assert names(folder) == before


def test_refusals(source, folder, tmp_path):
    folder.mkdir()
    for mode in (0o770, 0o707):
        folder.chmod(mode)
        with pytest.raises(backup.BackupError) as refused:
            backup.run(source, folder, NOW)
        assert str(refused.value) == f"backup folder {folder} can be written by group or others; run chmod go-w"
        assert names(folder) == []
    folder.chmod(0o700)

    with pytest.raises((DatabaseError, sqlite3.OperationalError)):
        backup.run(tmp_path / "missing.db", folder, NOW)
    assert names(folder) == [] and not (tmp_path / "missing.db").exists()

    empty = tmp_path / "empty.db"
    empty.touch()
    with pytest.raises(backup.BackupError):
        backup.run(empty, folder, NOW)
    assert names(folder) == []

    path = backup.run(source, folder, NOW)
    first = path.read_bytes()
    with closing(open_db(source)) as db:
        add_matchup(db)
    with pytest.raises(backup.BackupError):
        backup.run(source, folder, NOW)
    assert names(folder) == [path.name] and path.read_bytes() == first


def test_what_a_killed_run_left_is_removed(source, folder):
    folder.mkdir()
    folder.chmod(0o700)
    (folder / (name_at(NOW - timedelta(days=1)) + ".partial")).write_text("half a copy")

    path = backup.run(source, folder, NOW)

    assert names(folder) == [path.name]


def test_two_runs_at_once(source, folder):
    folder.mkdir()
    folder.chmod(0o700)
    partial = folder / (name_at(NOW - timedelta(days=1)) + ".partial")
    partial.write_text("being written")
    held = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(backup.BackupError, match="a backup is in progress"):
            backup.run(source, folder, NOW)
    finally:
        os.close(held)

    assert names(folder) == [partial.name]
