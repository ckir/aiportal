import fcntl
import os
import sqlite3
import stat
from contextlib import closing
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from frontdesk_data import add_matchup
from test_db import stored_text_not_utf_8, version_4_file

from aiportal import backup
from aiportal.db import SCHEMA_VERSION, DatabaseError, open_db, open_db_readonly
from aiportal.frontdesk.store import record_reaction

NOW = datetime(2026, 12, 25, 18, 30, tzinfo=UTC)


def name_at(moment: datetime) -> str:
    return f"aiportal-{moment:%Y%m%dT%H%M%S}Z.db"


def rows(path) -> dict[str, list[tuple]]:
    with closing(open_db_readonly(path, older=True)) as db:
        tables = [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
        return {table: [tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY 1, 2")] for table in tables}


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


def test_an_older_database_is_backed_up_as_it_is(tmp_path, folder):
    # A release that stopped before the upgrade starts again with a backup, made by the new program.
    path = tmp_path / "old.db"
    version_4_file(path)
    before = path.read_bytes()
    copy = backup.run(path, folder, NOW)
    with closing(sqlite3.connect(copy)) as raw:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 4
    assert rows(copy) == rows(path)
    assert path.read_bytes() == before


def test_votes_during_the_copy_do_not_hold_it_up(tmp_path, folder, monkeypatch):
    source = tmp_path / "a.db"
    with closing(open_db(source)) as db:
        matchups = [add_matchup(db, texts=["α" * 9000] * 3) for _ in range(5)]
        assert db.execute("PRAGMA page_count").fetchone()[0] > 60
    readers = []

    def vote(status, remaining, total):
        if len(readers) == 20:
            raise RuntimeError("the copy does not end")
        reader = f"reader-{len(readers)}"
        with closing(open_db(source)) as other:
            outcome = record_reaction(other, matchup_id=matchups[0], reader_id=reader, kind="skip", entry_id=None,
                                      range_digest=reader, entry_order=(1, 2, 3), language="en",
                                      now=datetime(2026, 12, 25, 7, 0, tzinfo=UTC))
        assert outcome == "counted"
        readers.append(reader)

    silent = backup._copied
    monkeypatch.setattr(backup, "_copied", vote)

    first = backup.run(source, folder, NOW)

    assert readers
    with closing(sqlite3.connect(first)) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    monkeypatch.setattr(backup, "_copied", silent)
    held = {row[2] for path in (first, backup.run(source, folder, NOW + timedelta(seconds=1)))
            for row in rows(path)["reaction"]}
    assert held == set(readers)


def test_a_damaged_copy_is_refused(source, folder, monkeypatch):
    for day in range(14):
        backup.run(source, folder, NOW + timedelta(days=day))
    before = names(folder)
    check = backup._problem

    def damage_then_check(copy, version, partial_path):
        [partial] = folder.glob("*.partial")
        with partial.open("r+b") as file:
            file.seek(100)
            file.write(bytes(3900))
        return check(copy, version, partial_path)

    monkeypatch.setattr(backup, "_problem", damage_then_check)

    # SQLite raises here, and its words alone would read as if the database itself were damaged.
    with pytest.raises(backup.BackupError, match="^the copy failed the check: "):
        backup.run(source, folder, NOW + timedelta(days=14))

    assert len(before) == 14 and names(folder) == before


def test_what_the_check_reports_is_believed(source, folder, monkeypatch):
    check = backup._problem
    reported = []

    def damage_then_check(copy, version, partial_path):
        [partial] = folder.glob("*.partial")
        with closing(open_db_readonly(source)) as db:
            page = db.execute("SELECT rootpage FROM sqlite_master WHERE name = 'matchup_edition_kind'").fetchone()[0]
            size = db.execute("PRAGMA page_size").fetchone()[0]
        with partial.open("r+b") as file:
            file.seek((page - 1) * size)
            assert file.read(1) == b"\x0a"  # a leaf page of an index
            # The page's header after its type: with the type gone too, SQLite raises and reports nothing.
            file.seek((page - 1) * size + 1)
            file.write(bytes(7))
        reported.extend(row[0] for row in copy.execute("PRAGMA integrity_check"))
        return check(copy, version, partial_path)

    monkeypatch.setattr(backup, "_problem", damage_then_check)

    with pytest.raises(backup.BackupError) as refused:
        backup.run(source, folder, NOW)

    assert reported != ["ok"] and any("\n" in row for row in reported)
    assert str(refused.value).startswith("the copy failed the check: ")
    assert len(str(refused.value).splitlines()) == 1
    assert names(folder) == []


def test_a_copy_cut_short_is_refused(source, folder, monkeypatch):
    # A long text, stored last: the file then ends in a page of text, which the integrity check passes cut short.
    with closing(open_db(source)) as db:
        db.execute("UPDATE matchup SET instructions = ?", ("α" * 9000,))
    check = backup._problem
    reported = []

    def cut_then_check(copy, version, partial_path):
        [partial] = folder.glob("*.partial")
        os.truncate(partial, partial.stat().st_size - 100)
        reported.extend(row[0] for row in copy.execute("PRAGMA integrity_check"))
        return check(copy, version, partial_path)

    monkeypatch.setattr(backup, "_problem", cut_then_check)

    with pytest.raises(backup.BackupError, match="^the copy failed the check: .* bytes long"):
        backup.run(source, folder, NOW)

    assert reported == ["ok"]
    assert names(folder) == []


def test_a_copy_of_another_version_is_refused(source, folder):
    path = backup.run(source, folder, NOW)

    with closing(open_db_readonly(path)) as copy:
        assert backup._problem(copy, SCHEMA_VERSION, path) is None
        assert backup._problem(copy, SCHEMA_VERSION + 1, path) == (
            f"it has schema version {SCHEMA_VERSION}, the database has {SCHEMA_VERSION + 1}")


def test_the_copy_has_no_final_name_until_it_is_checked(source, folder, monkeypatch):
    check = backup._problem
    seen = []

    def look_then_check(copy, version, partial_path):
        seen.append([(entry.name, stat.S_IMODE(entry.stat().st_mode)) for entry in folder.iterdir()])
        return check(copy, version, partial_path)

    monkeypatch.setattr(backup, "_problem", look_then_check)

    backup.run(source, folder, NOW)

    assert seen == [[(name_at(NOW) + ".partial", 0o600)]]


def test_the_name_is_utc(source, folder):
    with pytest.raises(ValueError):
        backup.run(source, folder, datetime(2026, 12, 25, 18, 30))
    assert not folder.exists()

    path = backup.run(source, folder, datetime(2026, 12, 25, 23, 30, tzinfo=timezone(timedelta(hours=5))))

    assert path.name == "aiportal-20261225T183000Z.db"


def test_after_a_clock_set_back_the_new_copy_stays(source, folder):
    folder.mkdir()
    folder.chmod(0o700)
    later = [name_at(NOW + timedelta(days=day)) for day in range(1, 15)]
    for name in later:
        (folder / name).write_text("a later copy")

    path = backup.run(source, folder, NOW)

    assert names(folder) == sorted([path.name, *later])


def test_the_rename_is_flushed_before_anything_older_goes(source, folder, monkeypatch):
    old = backup.run(source, folder, NOW)
    done = []
    rename, fsync, unlink = os.rename, os.fsync, Path.unlink

    def renaming(from_, to):
        done.append("rename")
        rename(from_, to)

    def flushing(descriptor):
        done.append("fsync" if os.path.samestat(os.fstat(descriptor), folder.stat()) else "fsync elsewhere")
        fsync(descriptor)

    def deleting(path, missing_ok=False):
        done.append(f"delete {path.name}")
        unlink(path, missing_ok)

    monkeypatch.setattr(os, "rename", renaming)
    monkeypatch.setattr(os, "fsync", flushing)
    monkeypatch.setattr(Path, "unlink", deleting)

    backup.run(source, folder, NOW + timedelta(days=1), keep=1)

    assert done == ["rename", "fsync", f"delete {old.name}"]


def test_fourteen_are_kept(source, folder):
    folder.mkdir()
    folder.chmod(0o700)
    (folder / "notes.txt").write_text("mine")
    (folder / "aiportal-v2-backup-20261225T110118Z.db").write_text("older")
    (folder / "aiportal-20200101T000000Z.db.d").mkdir()
    (folder / "aiportal-20200101T000000Z.db").symlink_to("notes.txt")
    others = names(folder)
    days = [NOW + timedelta(days=day) for day in range(15)]

    for day in days:
        backup.run(source, folder, day)

    assert names(folder) == sorted(others + [name_at(day) for day in days[1:]])


@pytest.mark.parametrize("error", [OSError(28, "No space left on device"), sqlite3.OperationalError("disk I/O error")])
def test_a_copy_that_cannot_be_made_is_removed(source, folder, monkeypatch, error):
    first = backup.run(source, folder, NOW)

    def fails(status, remaining, total):
        [partial] = folder.glob("*.partial")
        partial.with_name(partial.name + "-wal").write_text("left by SQLite")
        raise error

    monkeypatch.setattr(backup, "_copied", fails)
    with pytest.raises(backup.BackupError) as raised:
        backup.run(source, folder, NOW + timedelta(days=1))

    assert str(raised.value) == f"the copy of {source} failed: {error}"
    assert names(folder) == [first.name]


def test_a_copy_that_fails_the_check_is_removed(source, folder, monkeypatch):
    for day in range(14):
        backup.run(source, folder, NOW + timedelta(days=day))
    before = names(folder)
    assert len(before) == 14
    monkeypatch.setattr(backup, "_problem", lambda copy, version, partial: "row 1 missing")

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
    for companion in ("", "-journal", "-wal", "-shm"):
        (folder / (name_at(NOW - timedelta(days=1)) + ".partial" + companion)).write_text("half a copy")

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


_ROUGH = "one\ntwo\x1b[31mthree\r" + "x" * 600


def _returns(copy, version, partial):
    return _ROUGH


def _raises(copy, version, partial):
    raise sqlite3.OperationalError(_ROUGH)


@pytest.mark.parametrize("check", [_returns, _raises], ids=["reported", "raised"])
def test_what_the_check_says_is_one_short_printable_line(source, folder, monkeypatch, check):
    monkeypatch.setattr(backup, "_problem", check)

    with pytest.raises(backup.BackupError) as refused:
        backup.run(source, folder, NOW)

    assert str(refused.value) == ("the copy failed the check: one two [31mthree " + "x" * 600)[:500]
    assert names(folder) == []


def test_a_damaged_schema_is_a_failed_check(source, folder, monkeypatch):
    check = backup._problem

    def damage_then_check(copy, version, partial_path):
        content = partial_path.read_bytes()
        assert b"CREATE TABLE" in content
        partial_path.write_bytes(content.replace(b"CREATE TABLE", b"CREATE TABL\xff"))
        return check(copy, version, partial_path)

    monkeypatch.setattr(backup, "_problem", damage_then_check)

    with pytest.raises(backup.BackupError, match="^the copy failed the check: a stored text is not UTF-8$"):
        backup.run(source, folder, NOW)

    assert names(folder) == []


def test_a_folder_whose_name_is_not_utf_8(source, tmp_path):
    folder = tmp_path / os.fsdecode(b"backups-\xff")

    path = backup.run(source, folder, NOW)

    assert path == folder / name_at(NOW)
    assert rows(path) == rows(source)


def test_a_database_of_part_pages_is_refused(source, folder):
    older = backup.run(source, folder, NOW - timedelta(days=1))
    with closing(open_db_readonly(source)) as db:
        size = db.execute("PRAGMA page_size").fetchone()[0]
    length = source.stat().st_size - 100
    os.truncate(source, length)

    with pytest.raises(backup.BackupError) as refused:
        backup.run(source, folder, NOW)

    assert str(refused.value) == (
        f"database {source} is damaged: it is {length} bytes long, not whole pages of {size}"
    )
    assert names(folder) == [older.name]


def test_a_copy_stopped_by_a_stored_text_does_not_quote_it(source, folder, monkeypatch):
    monkeypatch.setattr(backup, "_copied", lambda *_: None)
    monkeypatch.setattr(backup, "_copy", stored_text_not_utf_8)

    with pytest.raises(backup.BackupError) as refused:
        backup.run(source, folder, NOW)

    assert str(refused.value) == f"the copy of {source} failed: a stored text is not UTF-8"


def test_a_check_stopped_by_a_stored_text_does_not_quote_it(source, folder, monkeypatch):
    monkeypatch.setattr(backup, "_problem", stored_text_not_utf_8)

    with pytest.raises(backup.BackupError) as refused:
        backup.run(source, folder, NOW)

    assert str(refused.value) == "the copy failed the check: a stored text is not UTF-8"
