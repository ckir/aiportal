"""The undo script, on scratch files and a recording `run`: no command here reaches sudo, caddy or systemd."""

import importlib.util
import io
import os
import pwd
import shlex
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import tomllib
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from aiportal.settings import USER_SETTINGS_FILE, load_settings

_PUBLIC = Path(__file__).resolve().parents[1] / "ops" / "public"


def _load():
    spec = importlib.util.spec_from_file_location("aiportal_undo", _PUBLIC / "undo.py")
    module = importlib.util.module_from_spec(spec)
    before, path = sys.dont_write_bytecode, list(sys.path)
    sys.dont_write_bytecode = True  # no cache folder beside the templates
    sys.modules[spec.name] = module  # dataclasses look their module up there
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = before
        sys.path[:] = path  # the script puts its own folder first
    return module


undo = _load()

STAMP = "20261226T120000Z"
LEFT = f".left-{STAMP}"
SHOWS = 5, 6
# Positions in the list of a good run: the question whether the old front desk runs, the first command with the
# database home, the first with the settings naming it.
FRONTDESK, SECRET, RELOAD_UNITS = 8, 9, 10
ENDS = ("", "-wal", "-shm", "-journal")


@pytest.fixture(autouse=True)
def signals_restored():
    """`main` installs handlers, which would stay in pytest's own process."""
    before = {number: signal.getsignal(number) for number in (signal.SIGHUP, signal.SIGTERM)}
    yield
    for number, handler in before.items():
        signal.signal(number, handler)


@pytest.fixture(autouse=True)
def no_real_command(monkeypatch):
    def refuse(arguments):
        raise AssertionError(f"a test would run {arguments}")

    monkeypatch.setattr(undo, "run", refuse)
    monkeypatch.setattr(undo, "_stamp", lambda: STAMP)
    for name in [name for name in os.environ if name.startswith("AIPORTAL_")]:
        monkeypatch.delenv(name)


def _database(path: Path, votes: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA journal_mode = WAL")
        db.execute("PRAGMA user_version = 3")
        db.execute("CREATE TABLE IF NOT EXISTS vote (name TEXT)")
        db.execute('CREATE TABLE IF NOT EXISTS "odd "" name" (x)')
        db.executemany("INSERT INTO vote VALUES (?)", [(vote,) for vote in votes])


def _votes(path: Path) -> list[str]:
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
        return [row[0] for row in db.execute("SELECT name FROM vote ORDER BY rowid")]


def _listing(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


def _bytes(folder: Path) -> dict[str, bytes]:
    """What is stored: not SQLite's shared memory, nor the empty -wal a read-only opening may leave."""
    return {path.name: path.read_bytes() for path in folder.iterdir()
            if not path.name.endswith("-shm") and not (path.name == "aiportal.db-wal" and not path.stat().st_size)}


@pytest.fixture
def new(tmp_path):
    path = tmp_path / "var" / "aiportal.db"
    _database(path, ["copied before the cutover"])
    return path


@pytest.fixture
def old(tmp_path):
    return tmp_path / "share" / "aiportal.db"


@pytest.fixture
def after_cutover(new):
    """A vote that stands in the new database's -wal only, as under a writer that was killed."""
    with closing(sqlite3.connect(new)) as writer:
        with writer:
            writer.execute("INSERT INTO vote VALUES ('after the cutover')")
        yield ["copied before the cutover", "after the cutover"]


def test_the_copy_holds_what_was_written_after_the_cutover(new, old, after_cutover):
    before = _bytes(new.parent)
    assert before["aiportal.db-wal"]

    counts = undo.move_back(new, old)

    assert counts == {"vote": 2, 'odd " name': 0}
    assert _listing(old.parent) == ["aiportal.db"]
    assert stat.S_IMODE(old.stat().st_mode) == 0o600
    assert _bytes(new.parent) == before
    assert _votes(old) == after_cutover
    with closing(sqlite3.connect(old)) as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert db.execute("PRAGMA user_version").fetchone()[0] == 3


def _kept(name: str, left: str = LEFT) -> str:
    """The kept name of a file at the old place: a companion's end stays last, so that SQLite pairs the two."""
    return f"aiportal.db{left}{name.removeprefix('aiportal.db')}"


def _old_files(old: Path) -> dict[str, bytes]:
    old.parent.mkdir(parents=True)
    files = {old.name + end: f"old{end}".encode() for end in ("", "-wal", "-shm", "-journal")}
    for name, content in files.items():
        (old.parent / name).write_bytes(content)
    return files


def test_what_stands_at_the_old_name_and_beside_it_is_kept(new, old, capsys):
    files = _old_files(old)

    undo.move_back(new, old)

    assert _listing(old.parent) == sorted(["aiportal.db", *map(_kept, files)])
    assert {name: (old.parent / _kept(name)).read_bytes() for name in files} == files
    assert _votes(old) == ["copied before the cutover"]
    out = capsys.readouterr().out
    assert all(f"kept {old.parent / _kept(name)}\n" in out for name in files)


@pytest.mark.parametrize("taken", ENDS)
def test_a_kept_name_that_exists_is_not_written_over(new, old, taken):
    files = _old_files(old)
    (old.parent / f"aiportal.db{LEFT}{taken}").write_bytes(b"from an earlier run")

    undo.move_back(new, old)

    assert (old.parent / f"aiportal.db{LEFT}{taken}").read_bytes() == b"from an earlier run"
    assert {name: (old.parent / _kept(name, f"{LEFT}.2")).read_bytes() for name in files} == files
    assert len(_listing(old.parent)) == 6


@pytest.mark.parametrize("taken", ENDS[1:])
def test_a_kept_database_gets_no_companion_that_is_not_its_own(new, old, taken):
    old.parent.mkdir(parents=True)
    old.write_bytes(b"old, without companions")
    (old.parent / f"aiportal.db{LEFT}{taken}").write_bytes(b"from an earlier run")

    undo.move_back(new, old)

    assert (old.parent / f"aiportal.db{LEFT}.2").read_bytes() == b"old, without companions"
    assert _listing(old.parent) == sorted(["aiportal.db", f"aiportal.db{LEFT}{taken}", f"aiportal.db{LEFT}.2"])


def test_a_broken_link_at_a_kept_name_counts_as_taken(new, old):
    files = _old_files(old)
    taken = old.parent / f"aiportal.db{LEFT}-wal"
    taken.symlink_to("nowhere")

    undo.move_back(new, old)

    assert taken.is_symlink()
    assert {name: (old.parent / _kept(name, f"{LEFT}.2")).read_bytes() for name in files} == files


def test_a_link_at_the_old_name_is_kept_as_a_link(new, old, tmp_path):
    elsewhere = tmp_path / "elsewhere.db"
    elsewhere.write_bytes(b"another disk")
    old.parent.mkdir(parents=True)
    old.symlink_to(elsewhere)

    undo.move_back(new, old)

    assert (old.parent / f"aiportal.db{LEFT}").readlink() == elsewhere
    assert elsewhere.read_bytes() == b"another disk"
    assert not old.is_symlink() and _votes(old) == ["copied before the cutover"]


def _killed_old_database(old: Path) -> list[str]:
    """An old database as a killed service leaves it: the later vote stands in its -wal only."""
    made = old.parent.parent / "made" / old.name
    _database(made, ["in the file"])
    old.parent.mkdir(parents=True)
    with closing(sqlite3.connect(made)) as writer:
        with writer:
            writer.execute("INSERT INTO vote VALUES ('in the -wal only')")
        for end in ("", "-wal", "-shm"):
            shutil.copy(f"{made}{end}", f"{old}{end}")
    Path(f"{old}-journal").touch()
    return ["in the file", "in the -wal only"]


def _readable(old: Path, scratch: Path) -> list[list[str]]:
    """The votes SQLite shows for the old name and for each kept one, read from copies of the files."""
    found = []
    for path in old.parent.iterdir():
        if path.name.endswith((*ENDS[1:], ".partial")):
            continue
        shutil.rmtree(scratch, ignore_errors=True)
        scratch.mkdir()
        for end in ENDS:
            if os.path.lexists(f"{path}{end}"):
                shutil.copy(f"{path}{end}", scratch / f"{path.name}{end}")
        with closing(sqlite3.connect(scratch / path.name)) as db:
            found.append([row[0] for row in db.execute("SELECT name FROM vote ORDER BY rowid")])
    return found


@pytest.mark.parametrize("call", ["link", "unlink"])
@pytest.mark.parametrize("at", range(4))
def test_a_break_at_any_link_or_unlink_loses_nothing(monkeypatch, tmp_path, new, old, call, at):
    votes = _killed_old_database(old)
    keep = undo._keep
    owner, name = (undo.os, "link") if call == "link" else (Path, "unlink")
    real, calls = getattr(owner, name), []

    def stop_after(*arguments, **named):
        real(*arguments, **named)
        calls.append(arguments)
        if len(calls) == at + 1:
            raise KeyboardInterrupt

    def keep_and_stop(*arguments):
        with monkeypatch.context() as patch:
            patch.setattr(owner, name, stop_after)
            keep(*arguments)

    with monkeypatch.context() as patch:
        patch.setattr(undo, "_keep", keep_and_stop)
        with pytest.raises(KeyboardInterrupt):
            undo.move_back(new, old)

    assert votes in _readable(old, tmp_path / "read")

    undo.move_back(new, old)

    assert _votes(old) == ["copied before the cutover"]
    assert votes in _readable(old, tmp_path / "read")


def test_the_companions_leave_the_old_name_before_the_database(monkeypatch, new, old):
    _old_files(old)
    unlink, gone = Path.unlink, []

    def record(path, *arguments, **named):
        gone.append(path.name)
        unlink(path, *arguments, **named)

    monkeypatch.setattr(Path, "unlink", record)

    undo.move_back(new, old)

    ours = [name for name in gone if name in {f"aiportal.db{end}" for end in ENDS}]
    assert sorted(ours) == sorted(f"aiportal.db{end}" for end in ENDS)
    assert ours[-1] == "aiportal.db"


@pytest.mark.parametrize("end", ENDS[1:])
def test_a_companion_that_appears_again_keeps_the_copy_from_its_name(monkeypatch, new, old, end):
    _old_files(old)
    keep = undo._keep

    def keep_then_appear(*arguments):
        keep(*arguments)
        Path(f"{old}{end}").write_bytes(b"new again")

    monkeypatch.setattr(undo, "_keep", keep_then_appear)

    with pytest.raises(undo.StepFailed, match="appeared again"):
        undo.move_back(new, old)

    assert not old.exists()
    (partial,) = old.parent.glob("*.partial")
    assert _votes(partial) == ["copied before the cutover"]


@pytest.mark.parametrize("mode", ["WAL", "DELETE"])
def test_the_copy_is_checked_as_one_file_and_delivered_in_wal_mode(monkeypatch, new, old, mode):
    with closing(sqlite3.connect(new)) as db:
        assert db.execute(f"PRAGMA journal_mode = {mode}").fetchone()[0] == mode.lower()
    check, seen = undo._problem, []

    def look_then_check(copy, version, counts, partial):
        seen.append((copy.execute("PRAGMA journal_mode").fetchone()[0], _listing(old.parent) == [partial.name]))
        return check(copy, version, counts, partial)

    monkeypatch.setattr(undo, "_problem", look_then_check)

    undo.move_back(new, old)

    assert seen == [("delete", True)]
    with closing(sqlite3.connect(old)) as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_a_journal_mode_that_does_not_change_fails_the_step():
    # A database in memory answers with the mode it keeps, as SQLite does wherever it cannot change it.
    with pytest.raises(undo.StepFailed, match="^the copy stays in journal mode memory$"):
        undo._journal_mode(Path(":memory:"), "WAL")


def test_a_companion_left_beside_the_copy_fails_and_goes_with_it(monkeypatch, new, old):
    switch = undo._journal_mode

    def switch_and_leave(path, mode):
        switch(path, mode)
        if mode == "WAL":
            Path(f"{path}-wal").write_bytes(b"pages")

    monkeypatch.setattr(undo, "_journal_mode", switch_and_leave)

    with pytest.raises(undo.StepFailed, match="SQLite left a file beside"):
        undo.move_back(new, old)

    assert _listing(old.parent) == []


def test_a_missing_new_database_creates_nothing(tmp_path, old):
    with pytest.raises(undo.StepFailed, match="no database"):
        undo.move_back(tmp_path / "var" / "aiportal.db", old)

    assert list(tmp_path.iterdir()) == []


def test_the_copy_is_private_while_it_is_made(monkeypatch, new, old):
    old.parent.mkdir(parents=True)
    modes = []

    def look(status, remaining, total):
        modes.extend(stat.S_IMODE(path.stat().st_mode) for path in old.parent.iterdir())

    monkeypatch.setattr(undo, "_copied", look)
    before = os.umask(0)
    try:
        undo.move_back(new, old)
    finally:
        os.umask(before)

    assert modes and set(modes) == {0o600}


def _later(new: Path, statement: str):
    """The new database changes after it was copied: the copy no longer equals it."""

    def change(status, remaining, total):
        with closing(sqlite3.connect(new)) as db, db:
            db.execute(statement)

    return change


@pytest.mark.parametrize(("statement", "said"), [
    ("INSERT INTO vote VALUES ('late')", "rows"),
    ("""INSERT INTO "odd "" name" VALUES (1)""", "rows"),
    ("PRAGMA user_version = 4", "schema version"),
])
def test_a_copy_that_does_not_equal_the_database_leaves_the_old_folder(monkeypatch, new, old, statement, said):
    files = _old_files(old)
    monkeypatch.setattr(undo, "_copied", _later(new, statement))

    with pytest.raises(undo.StepFailed, match=said):
        undo.move_back(new, old)

    assert _bytes(old.parent) == {name: content for name, content in files.items() if not name.endswith("-shm")}
    assert _listing(old.parent) == sorted(files)


def test_a_database_that_fails_the_integrity_check_is_not_moved(new, old):
    with closing(sqlite3.connect(new)) as db:
        with db:
            db.execute("CREATE TABLE t (a, b)")
            db.execute("INSERT INTO t VALUES (1, 2)")
            db.execute("CREATE INDEX i ON t (a)")
        db.execute("PRAGMA writable_schema = ON")
        with db:
            db.execute("UPDATE sqlite_master SET sql = 'CREATE INDEX i ON t (b)' WHERE name = 'i'")
    files = _old_files(old)

    with pytest.raises(undo.StepFailed, match="index"):
        undo.move_back(new, old)

    assert _listing(old.parent) == sorted(files)


def test_a_copy_cut_short_is_not_moved(monkeypatch, new, old):
    with closing(sqlite3.connect(new)) as db, db:
        db.execute("INSERT INTO vote VALUES (?)", ("a" * 9000,))
    check = undo._problem

    def cut_then_check(copy, version, counts, partial):
        os.truncate(partial, partial.stat().st_size - 100)
        return check(copy, version, counts, partial)

    monkeypatch.setattr(undo, "_problem", cut_then_check)

    with pytest.raises(undo.StepFailed, match="bytes long"):
        undo.move_back(new, old)

    assert _listing(old.parent) == []


def test_a_database_cut_short_in_its_last_page_is_not_copied(monkeypatch, new, old):
    _database(new, ["a" * 3000] * 9)
    os.truncate(new, new.stat().st_size - 100)  # `integrity_check` finds nothing wrong with that
    files = _old_files(old)

    def reached(status, remaining, total):
        pytest.fail("the copy was started")

    monkeypatch.setattr(undo, "_copied", reached)
    length = new.stat().st_size

    with pytest.raises(undo.StepFailed, match=f"is damaged: it is {length} bytes long, not whole pages of 4096$"):
        undo.move_back(new, old)

    assert _listing(old.parent) == sorted(files)
    assert {name: (old.parent / name).read_bytes() for name in files} == files


def test_ctrl_c_during_the_copy_removes_only_its_own_file(monkeypatch, new, old):
    files = _old_files(old)
    (old.parent / "aiportal.db.killed.partial").write_bytes(b"left by a killed run")

    def stop(status, remaining, total):
        raise KeyboardInterrupt

    monkeypatch.setattr(undo, "_copied", stop)

    with pytest.raises(KeyboardInterrupt):
        undo.move_back(new, old)

    assert _listing(old.parent) == sorted([*files, "aiportal.db.killed.partial"])


@pytest.fixture
def places(tmp_path, new, old):
    made = undo.UndoPlaces(caddyfile=tmp_path / "etc" / "Caddyfile", new_db=new, old_db=old,
                           web_secret=tmp_path / "web" / "cookie.secret",
                           owner_secret=tmp_path / "config" / "cookie.secret",
                           owner_settings=tmp_path / "config" / "settings.toml",
                           newsroom=tmp_path / "newsroom", owner="someone", reports=tmp_path / "reports")
    (made.newsroom / "ops" / "dev").mkdir(parents=True)
    (made.newsroom / "ops" / "dev" / "aiportal-frontdesk.service").write_text("[Unit]\n", encoding="utf-8")
    made.owner_settings.parent.mkdir()
    made.owner_settings.write_text('AIPORTAL_DB_FILE = "/var/lib/aiportal/aiportal.db"\n', encoding="utf-8")
    return made


@pytest.fixture
def backup_file(tmp_path):
    path = tmp_path / "Caddyfile.before"
    path.write_text(":80\n", encoding="utf-8")
    return path


def _expected(places, backup_file) -> list[list[str]]:
    return [
        ["sudo", "test", "-f", str(places.web_secret)],
        ["sudo", "-u", "caddy", "caddy", "validate", "--adapter", "caddyfile", "--config", str(backup_file)],
        ["sudo", "install", "-o", "root", "-g", "root", "-m", "644", str(backup_file), str(places.caddyfile)],
        ["sudo", "systemctl", "reload", "caddy"],
        ["systemctl", "--user", "stop", "aiportal-newsroom.timer", "aiportal-backup.timer"],
        ["systemctl", "--user", "show", "aiportal-newsroom.service", "-p", "ActiveState", "--value"],
        ["systemctl", "--user", "show", "aiportal-backup.service", "-p", "ActiveState", "--value"],
        ["sudo", "systemctl", "disable", "--now", "aiportal-frontdesk.socket", "aiportal-frontdesk.service"],
        ["systemctl", "--user", "show", "aiportal-frontdesk.service", "-p", "ActiveState", "--value"],
        ["sudo", "install", "-o", places.owner, "-g", places.owner, "-m", "600", str(places.web_secret),
         str(places.owner_secret)],
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", "--now", f"{places.newsroom}/ops/dev/aiportal-frontdesk.service"],
        ["systemctl", "--user", "start", "aiportal-newsroom.timer", "aiportal-backup.timer"],
    ]


class Recorder:
    """A `run` that records every command, and what had been moved home when it was called."""

    def __init__(self, places, fail_at=None, error=None, answers=None):
        self.places, self.fail_at, self.answers = places, fail_at, answers or {}
        self.error = error or undo.StepFailed("it broke")
        self.calls: list[list[str]] = []
        self.home: list[bool] = []
        self.named: list[bool] = []

    def __call__(self, arguments: list[str]) -> str:
        at = len(self.calls)
        self.calls.append(arguments)
        self.home.append(self.places.old_db.exists())
        self.named.append(str(self.places.old_db.parent.name) in self.places.owner_settings.read_text("utf-8"))
        if at == self.fail_at:
            raise self.error
        if at in self.answers:
            return self.answers[at]
        return "inactive" if "show" in arguments else ""


def _never_sleep(seconds):
    raise AssertionError("nothing here is still working")


def test_a_good_run_is_exactly_these_commands_with_the_move_in_its_place(places, backup_file):
    run = Recorder(places)

    undo.undo(backup_file, places, run, _never_sleep)

    expected = _expected(places, backup_file)
    assert run.calls == expected
    assert run.home == [at >= SECRET for at in range(len(expected))]
    assert run.named == [at >= RELOAD_UNITS for at in range(len(expected))]
    assert _votes(places.old_db) == ["copied before the cutover"]


@pytest.mark.parametrize("show", SHOWS)
def test_a_firing_that_is_under_way_is_waited_for(places, backup_file, show):
    run = Recorder(places, answers={show: "activating"})

    undo.undo(backup_file, places, run, lambda seconds: run.calls.append(["sleep", seconds]))

    good = _expected(places, backup_file)
    assert run.calls == good[:show + 1] + [["sleep", 5]] + good[show:]


@pytest.mark.parametrize("state", ["active", "activating", "reloading", "deactivating"])
def test_an_old_front_desk_that_runs_is_stopped_before_the_database_moves(places, backup_file, state):
    run = Recorder(places, answers={FRONTDESK: state})

    undo.undo(backup_file, places, run, _never_sleep)

    good = _expected(places, backup_file)
    stop = ["systemctl", "--user", "stop", "aiportal-frontdesk.service"]
    assert run.calls == good[:FRONTDESK + 1] + [stop] + good[FRONTDESK + 1:]
    assert run.home[FRONTDESK + 1] is False


@pytest.mark.parametrize("state", ["inactive", "failed"])
def test_an_old_front_desk_at_rest_is_left_alone(places, backup_file, state):
    run = Recorder(places, answers={FRONTDESK: state})

    undo.undo(backup_file, places, run, _never_sleep)

    assert run.calls == _expected(places, backup_file)


def test_a_front_desk_that_does_not_stop_leaves_the_database_where_it_is(places, backup_file):
    run = Recorder(places, answers={FRONTDESK: "active"}, fail_at=FRONTDESK + 1)

    with pytest.raises(undo.StepFailed, match="it broke"):
        undo.undo(backup_file, places, run, _never_sleep)

    assert len(run.calls) == FRONTDESK + 2
    assert not places.old_db.parent.exists()


@pytest.mark.parametrize(("missing", "said"), [
    ("new database", "there is no database at"), ("not a database", "not a database"),
    ("empty file", "schema version 0"), ("cut file", "is damaged"),
    ("cut row", "bytes long"), ("backup", "there is no Caddyfile backup at"),
    ("newsroom", "there is no checkout at"), ("unit", "there is no unit at"),
])
def test_something_missing_changes_nothing_at_all(places, backup_file, missing, said):
    if missing == "new database":
        places.new_db.unlink()
    elif missing == "not a database":
        places.new_db.write_bytes(b"not a database " * 100)
    elif missing == "empty file":
        for end in ("", "-wal", "-shm"):
            places.new_db.with_name(places.new_db.name + end).unlink(missing_ok=True)
        places.new_db.touch()
    elif missing == "cut file":  # it opens, and gives its version
        # inside the last page: SQLite notices a missing whole page by itself
        _database(places.new_db, ["a" * 3000] * 9)
        os.truncate(places.new_db, places.new_db.stat().st_size - 4000)
        with closing(sqlite3.connect(f"{places.new_db.as_uri()}?mode=ro", uri=True)) as db:
            assert db.execute("PRAGMA user_version").fetchone()[0] == 3
    elif missing == "cut row":  # only the end of a row is gone: `integrity_check` finds nothing wrong
        _database(places.new_db, ["a" * 3000] * 9)
        os.truncate(places.new_db, places.new_db.stat().st_size - 100)
        with closing(sqlite3.connect(f"{places.new_db.as_uri()}?mode=ro", uri=True)) as db:
            assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    elif missing == "backup":
        backup_file.unlink()
    elif missing == "newsroom":
        shutil.rmtree(places.newsroom)
    else:
        (places.newsroom / "ops" / "dev" / "aiportal-frontdesk.service").unlink()
    settings = places.owner_settings.read_bytes()
    run = Recorder(places)

    with pytest.raises(undo.StepFailed) as raised:
        undo.undo(backup_file, places, run, _never_sleep)

    assert run.calls == []
    assert not places.old_db.parent.exists()
    assert places.owner_settings.read_bytes() == settings
    lines = str(raised.value).split("\n")
    assert lines[lines.index("done:") + 1] == "  nothing"
    assert said in lines[1]
    last = "there is no database at" if missing == "new database" else "the new database is still at"
    assert lines[-1].startswith(last)


@pytest.mark.parametrize("at", range(13))
@pytest.mark.parametrize("interrupted", [False, True], ids=["failure", "ctrl-c"])
def test_a_failure_runs_nothing_more_and_says_how_far_it_came(places, backup_file, at, interrupted):
    run = Recorder(places, fail_at=at, error=KeyboardInterrupt() if interrupted else None)
    before = _bytes(places.new_db.parent)

    with pytest.raises(undo.StepFailed) as raised:
        undo.undo(backup_file, places, run, _never_sleep)

    assert isinstance(raised.value, undo.Interrupted) == interrupted
    assert run.calls == _expected(places, backup_file)[:at + 1]
    assert places.old_db.exists() == (at >= SECRET)
    assert _bytes(places.new_db.parent) == before
    message = str(raised.value)
    lines = message.split("\n")
    assert lines[0].startswith("failed: ")
    assert lines[1] == ("interrupted" if interrupted else "it broke")
    assert lines[-1] == f"the new database is still at {places.new_db}, unchanged"
    done = lines[lines.index("done:") + 1:lines.index("not done:")]
    not_done = lines[lines.index("not done:") + 1:-1]
    steps = _described(places, backup_file)
    failed = at if at < SECRET else at + 2 if at == SECRET else at + 3  # the move, the copy, the settings: no command
    assert lines[0] == f"failed: {steps[failed]}"
    assert done == ([f"  {step}" for step in steps[:failed]] or ["  nothing"])
    assert not_done == ([f"  {step}" for step in steps[failed + 1:]] or ["  nothing"])


def _described(places, backup_file) -> list[str]:
    """The sixteen steps: the check, the twelve other commands, the move, the secret's copy and the settings file."""
    commands = [shlex.join(command) for command in _expected(places, backup_file)]
    commands[5:7] = ["wait until aiportal-newsroom.service is at rest", "wait until aiportal-backup.service is at rest"]
    unit = places.newsroom / "ops" / "dev" / "aiportal-frontdesk.service"
    return [(f"check that {places.new_db} opens and that {backup_file}, {places.newsroom}, {unit} and "
             f"{places.web_secret} exist"),
            *commands[1:8], "stop aiportal-frontdesk.service of the user, if it is running",
            f"copy {places.new_db} to {places.old_db}, keeping what is there under a .left- name",
            f"keep a copy of {places.owner_secret} under a .left- name, if it is there", commands[9],
            f"write {places.owner_settings} naming {places.old_db}, keeping the present file under a .left- name",
            *commands[10:]]


@pytest.mark.parametrize("step", ["move_back", "_write_settings"])
def test_a_failure_of_a_step_that_is_no_command_stops_there(monkeypatch, places, backup_file, step):
    def broken(*arguments):
        raise OSError("disk full")

    monkeypatch.setattr(undo, step, broken)
    run = Recorder(places)

    with pytest.raises(undo.StepFailed, match="disk full"):
        undo.undo(backup_file, places, run, _never_sleep)

    calls = SECRET if step == "move_back" else SECRET + 1
    assert run.calls == _expected(places, backup_file)[:calls]


WARNING = "do not start aiportal-frontdesk.service before this script has run again to its end"


def _break_the_move(monkeypatch, places, backup_file, patch_of, error):
    """Run with `patch_of` = (owner, name, replacement) and give the lines of the report."""
    with monkeypatch.context() as patch:
        patch.setattr(*patch_of)
        with pytest.raises(error) as raised:
            undo.undo(backup_file, places, Recorder(places), _never_sleep)
    return str(raised.value).split("\n")


def _stop(*arguments, **named):
    raise KeyboardInterrupt


@pytest.mark.parametrize("there", [True, False], ids=["a database", "nothing"])
def test_a_break_during_the_copy_says_what_stands_at_the_old_name(monkeypatch, places, backup_file, there):
    if there:
        _database(places.old_db, ["old"])

    lines = _break_the_move(monkeypatch, places, backup_file, (undo, "_copied", _stop), undo.Interrupted)

    assert f"now at {places.old_db}: {'a database' if there else 'nothing'}" in lines
    assert WARNING in lines
    assert not any("checked copy" in line for line in lines)


@pytest.mark.parametrize("error", [KeyboardInterrupt(), OSError("disk full")], ids=["ctrl-c", "failure"])
def test_a_break_after_the_copy_says_where_the_checked_copy_lies(monkeypatch, places, backup_file, error):
    _database(places.old_db, ["old"])
    keep = undo._keep

    def keep_then_break(*arguments):
        keep(*arguments)
        raise error

    kind = undo.Interrupted if isinstance(error, KeyboardInterrupt) else undo.StepFailed
    lines = _break_the_move(monkeypatch, places, backup_file, (undo, "_keep", keep_then_break), kind)

    (partial,) = places.old_db.parent.glob("*.partial")
    assert f"now at {places.old_db}: nothing" in lines
    assert f"a finished, checked copy lies at {partial}" in lines
    assert WARNING in lines


def test_a_break_when_the_copy_has_its_name_speaks_of_no_other_file(monkeypatch, places, backup_file):
    sync = undo._sync

    def fail_at_the_end(path):
        if places.old_db.exists():
            raise OSError("disk full")
        sync(path)

    lines = _break_the_move(monkeypatch, places, backup_file, (undo, "_sync", fail_at_the_end), undo.StepFailed)

    assert f"now at {places.old_db}: a database" in lines
    assert WARNING in lines
    assert not any("checked copy" in line for line in lines)


def test_a_break_at_another_step_does_not_speak_of_the_old_name(places, backup_file):
    with pytest.raises(undo.StepFailed) as raised:
        undo.undo(backup_file, places, Recorder(places, fail_at=SECRET), _never_sleep)

    message = str(raised.value)
    assert WARNING not in message and "now at " not in message


def _installing(places, seen):
    """A `run` that writes into the owner's secret as `install` may: into the same file."""
    record = Recorder(places)

    def run(arguments):
        if arguments[:2] == ["sudo", "install"] and arguments[-1] == str(places.owner_secret):
            seen.extend(_listing(places.owner_secret.parent))
            places.owner_secret.write_bytes(b"the public secret")
        return record(arguments)

    return run


def test_the_owners_secret_is_kept_before_the_public_one_is_written_over_it(monkeypatch, places, backup_file, capsys):
    places.owner_secret.write_bytes(b"the owner's own")
    places.owner_secret.chmod(0o644)
    earlier = places.owner_secret.parent / f"cookie.secret{LEFT}"
    earlier.write_bytes(b"from an earlier run")
    # What was on the disk, and how much of it, when the public secret was written over the old one.
    synced, fsync, seen = [], os.fsync, []

    def sync(descriptor):
        if not seen:
            now = os.fstat(descriptor)
            synced.append((now.st_ino, now.st_size))
        fsync(descriptor)

    monkeypatch.setattr(os, "fsync", sync)
    before = os.umask(0)
    try:
        undo.undo(backup_file, places, _installing(places, seen), _never_sleep)
    finally:
        os.umask(before)

    kept = places.owner_secret.parent / f"cookie.secret{LEFT}.2"
    assert kept.name in seen
    assert kept.read_bytes() == b"the owner's own"
    assert stat.S_IMODE(kept.stat().st_mode) == 0o600
    content = (kept.stat().st_ino, len(b"the owner's own"))
    assert content in synced
    folder = places.owner_secret.parent.stat().st_ino
    assert folder in [inode for inode, _ in synced[synced.index(content) + 1:]]
    assert earlier.read_bytes() == b"from an earlier run"
    assert f"kept {kept}\n" in capsys.readouterr().out


@pytest.mark.parametrize("there", ["nothing", "a link that points nowhere"])
def test_no_secret_to_keep_is_no_fault(places, backup_file, capsys, there):
    if there != "nothing":
        places.owner_secret.symlink_to("nowhere")

    undo.undo(backup_file, places, Recorder(places), _never_sleep)

    assert not list(places.owner_secret.parent.glob("cookie.secret.*"))
    assert os.path.lexists(places.owner_secret) == (there != "nothing")
    assert "cookie.secret.left" not in capsys.readouterr().out


def test_a_secret_that_cannot_be_copied_is_not_written_over(places, backup_file):
    places.owner_secret.mkdir()
    run = Recorder(places)

    with pytest.raises(undo.StepFailed):
        undo.undo(backup_file, places, run, _never_sleep)

    assert run.calls == _expected(places, backup_file)[:SECRET]


def test_the_settings_name_the_old_place_also_with_a_space_and_a_quote(places, backup_file, tmp_path):
    odd = replace(places, old_db=tmp_path / 'a "b" c' / "aiportal.db")
    former = places.owner_settings.read_bytes()

    undo.undo(backup_file, odd, Recorder(odd), _never_sleep)

    assert load_settings({"AIPORTAL_SETTINGS_FILE": str(odd.owner_settings)}).db_file == odd.old_db
    assert stat.S_IMODE(odd.owner_settings.stat().st_mode) == 0o600
    assert (odd.owner_settings.parent / f"settings.toml{LEFT}").read_bytes() == former
    assert _listing(odd.owner_settings.parent) == ["settings.toml", f"settings.toml{LEFT}"]


def test_no_settings_file_before_is_no_fault(places, backup_file):
    places.owner_settings.unlink()

    def quiet(arguments):
        return "inactive" if "show" in arguments else ""

    undo.undo(backup_file, places, quiet, _never_sleep)

    assert _listing(places.owner_settings.parent) == ["settings.toml"]


def test_a_settings_file_that_does_not_read_back_is_not_put_in_place(monkeypatch, places, backup_file):
    monkeypatch.setattr(undo.tomllib, "loads", lambda text: {})
    former = places.owner_settings.read_bytes()

    with pytest.raises(undo.StepFailed, match="read back"):
        undo.undo(backup_file, places, Recorder(places), _never_sleep)

    assert places.owner_settings.read_bytes() == former
    assert _listing(places.owner_settings.parent) == ["settings.toml"]


def test_a_second_run_keeps_what_the_old_service_wrote_in_the_meantime(places, backup_file, capsys):
    undo.undo(backup_file, places, Recorder(places), _never_sleep)
    _database(places.old_db, ["taken by the old service"])
    first = places.owner_settings.read_bytes()
    capsys.readouterr()

    undo.undo(backup_file, places, Recorder(places), _never_sleep)

    kept = places.old_db.parent / f"aiportal.db{LEFT}"
    assert _votes(kept) == ["copied before the cutover", "taken by the old service"]
    assert _votes(places.old_db) == ["copied before the cutover"]
    assert str(kept) in capsys.readouterr().out
    assert (places.owner_settings.parent / f"settings.toml{LEFT}.2").read_bytes() == first


def test_a_run_broken_off_after_the_old_files_were_kept_is_completed_by_the_next(monkeypatch, places, backup_file):
    files = _old_files(places.old_db)
    keep = undo._keep

    def keep_then_stop(*arguments):
        keep(*arguments)
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(undo, "_keep", keep_then_stop)
        with pytest.raises(undo.Interrupted):
            undo.undo(backup_file, places, Recorder(places), _never_sleep)

    undo.undo(backup_file, places, Recorder(places), _never_sleep)

    assert _votes(places.old_db) == ["copied before the cutover"]
    for name, content in files.items():
        assert (places.old_db.parent / _kept(name)).read_bytes() == content


def _main(monkeypatch, places, backup_file, run, typed="undo\n") -> int:
    monkeypatch.setattr(undo, "PLACES", places)
    monkeypatch.setattr(undo, "run", run)
    monkeypatch.setattr(undo.time, "sleep", _never_sleep)
    monkeypatch.setattr(sys, "stdin", io.StringIO(typed))
    try:
        return undo.main([str(backup_file)])
    except KeyboardInterrupt:  # left to pytest it would end the whole run
        pytest.fail("Ctrl-C was not caught")


def _account() -> str:
    return pwd.getpwuid(os.getuid()).pw_name


def test_the_steps_are_shown_and_after_the_word_the_owner_is_the_account(monkeypatch, places, backup_file, capsys):
    run = Recorder(places)

    assert _main(monkeypatch, places, backup_file, run) == 0

    assert run.calls == _expected(replace(places, owner=_account()), backup_file)
    captured = capsys.readouterr()
    assert captured.err == ""
    shown = captured.out[:captured.out.index("Type undo")]
    for part in ("caddy validate", "aiportal-newsroom.timer", str(places.old_db), str(places.owner_settings)):
        assert part in shown
    done = captured.out[captured.out.index("Type undo"):]
    assert "copied, rows per table: {'vote': 1, 'odd \" name': 0}\n" in done
    assert done.endswith("\nundone\n")


@pytest.mark.parametrize("typed", ["", "\n", "yes\n", "UNDO\n", " undo\n", "undo it\n"])
def test_anything_but_the_word_changes_nothing(monkeypatch, places, backup_file, capsys, typed):
    run = Recorder(places)

    assert _main(monkeypatch, places, backup_file, run, typed) == 1

    assert run.calls == []
    assert not places.old_db.parent.exists()
    assert "nothing was changed" in capsys.readouterr().err


@pytest.mark.parametrize("there", [True, False], ids=["a database", "nothing"])
def test_before_the_word_is_asked_it_is_said_what_becomes_of_the_old_database(monkeypatch, places, backup_file,
                                                                            capsys, there):
    if there:
        _database(places.old_db, ["old"])

    assert _main(monkeypatch, places, backup_file, Recorder(places), "no\n") == 1

    shown = capsys.readouterr().out
    said = (f"{places.old_db} holds a database. It will be kept under a .left- name and replaced by a copy of "
            f"{places.new_db}.\nVotes given since an earlier undo would be only in the kept file.\n")
    assert (said in shown[:shown.index("Type undo")]) == there
    assert ("holds a database" in shown) == there


def test_ctrl_c_at_the_question_changes_nothing(monkeypatch, places, backup_file, capsys):
    def stop(prompt):
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", stop)
    run = Recorder(places)

    assert _main(monkeypatch, places, backup_file, run) == 130

    assert run.calls == []
    assert "nothing was changed" in capsys.readouterr().err


@pytest.mark.parametrize(("error", "code"), [(None, 1), (KeyboardInterrupt(), 130)])
def test_main_reports_a_failure_without_a_traceback(monkeypatch, places, backup_file, capsys, error, code):
    assert _main(monkeypatch, places, backup_file, Recorder(places, fail_at=3, error=error)) == code

    message = capsys.readouterr().err
    assert message.startswith("failed: sudo systemctl reload caddy\n")
    assert "Traceback" not in message


@pytest.mark.parametrize("name", ["AIPORTAL_DB_FILE", "AIPORTAL_ANYTHING"])
def test_a_shell_that_sets_the_programs_variables_is_refused(monkeypatch, places, backup_file, capsys, name):
    monkeypatch.setenv(name, "/scratch/private-value")
    run = Recorder(places)

    assert _main(monkeypatch, places, backup_file, run) == 1

    assert run.calls == []
    message = capsys.readouterr().err
    assert name in message and "private-value" not in message


def test_root_is_refused(monkeypatch, places, backup_file, capsys):
    monkeypatch.setattr(undo.os, "getuid", lambda: 0)
    run = Recorder(places)

    assert _main(monkeypatch, places, backup_file, run) == 1

    assert run.calls == []
    assert "root" in capsys.readouterr().err


@pytest.mark.parametrize("argv", [[], ["-h"], ["--force"], ["one", "two"]])
def test_anything_but_one_file_is_refused_with_the_usage(monkeypatch, capsys, argv):
    monkeypatch.setattr(undo, "undo", None)  # it must not be reached

    assert undo.main(argv) == 2
    assert capsys.readouterr().err.startswith("usage: ")


def test_the_script_finds_release_beside_it_in_isolated_mode(tmp_path):
    # A copy, so that the run can leave no cache folder in the repository unnoticed.
    for name in ("undo.py", "release.py"):
        shutil.copy(_PUBLIC / name, tmp_path / name)

    done = subprocess.run([sys.executable, "-I", str(tmp_path / "undo.py")], cwd="/", capture_output=True, text=True,
                          check=False)

    assert (done.returncode, done.stderr.split()[0]) == (2, "usage:")
    assert _listing(tmp_path) == ["release.py", "undo.py"]


def test_the_real_places_are_the_applications_own(monkeypatch, tmp_path):
    settings_file = Path("~") / USER_SETTINGS_FILE.relative_to(Path.home())
    monkeypatch.setenv("HOME", str(tmp_path))
    empty = tmp_path / "empty.toml"  # or the settings of this machine would be read
    empty.write_text("", encoding="utf-8")
    defaults = load_settings({"AIPORTAL_SETTINGS_FILE": str(empty)})

    places = undo.real_places()

    assert defaults.db_file.is_relative_to(tmp_path)
    assert places.old_db == defaults.db_file
    assert places.owner_secret == defaults.cookie_secret_file
    assert places.owner_settings == settings_file.expanduser()
    assert places.reports == tmp_path / ".local" / "state" / "aiportal"
    assert places.newsroom == tmp_path / ".local" / "share" / "aiportal-runtime" / "newsroom"
    assert places.caddyfile == Path("/etc/caddy/Caddyfile")
    web = tomllib.loads((_PUBLIC / "settings-web.toml").read_text(encoding="utf-8"))
    assert places.new_db == Path(web["AIPORTAL_DB_FILE"]) == Path("/var/lib/aiportal/aiportal.db")
    assert places.web_secret == Path(web["AIPORTAL_COOKIE_SECRET_FILE"]) == Path("/var/lib/aiportal-web/cookie.secret")
    assert places.owner == _account()


@pytest.mark.parametrize(("error", "code"), [(None, 1), (KeyboardInterrupt(), 130)], ids=["failure", "ctrl-c"])
def test_main_leaves_the_report_of_an_undo_in_a_file(monkeypatch, places, backup_file, capsys, error, code):
    assert _main(monkeypatch, places, backup_file, Recorder(places, fail_at=3, error=error)) == code

    (written,) = places.reports.iterdir()
    assert written.name.startswith("undo-")
    message = written.read_text(encoding="utf-8")
    assert message.startswith("failed: sudo systemctl reload caddy\n")
    assert capsys.readouterr().err == f"{message}this report is also in {written}\n"


@pytest.mark.parametrize("refusal", ["usage", "variables", "root", "another word", "ctrl-c at the question"])
def test_a_refusal_writes_no_file_and_leaves_the_signals_alone(monkeypatch, places, backup_file, refusal):
    before = [signal.getsignal(each) for each in (signal.SIGHUP, signal.SIGTERM)]
    if refusal == "variables":
        monkeypatch.setenv("AIPORTAL_DB_FILE", "/scratch/db")
    if refusal == "root":
        monkeypatch.setattr(undo.os, "getuid", lambda: 0)
    if refusal == "ctrl-c at the question":
        def stop(prompt):
            raise KeyboardInterrupt

        monkeypatch.setattr("builtins.input", stop)
    monkeypatch.setattr(undo, "PLACES", places)
    monkeypatch.setattr(sys, "stdin", io.StringIO("no\n"))

    assert undo.main([] if refusal == "usage" else [str(backup_file)]) != 0

    assert not places.reports.exists()
    assert [signal.getsignal(each) for each in (signal.SIGHUP, signal.SIGTERM)] == before


# The script's own `main` in a process of its own, with scratch places and a `run` that runs nothing.
_CHILD = """
import sys, time
from pathlib import Path
public, tmp = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(public))
import release, undo

undo.PLACES = undo.UndoPlaces(
    caddyfile=tmp / "etc" / "Caddyfile", new_db=tmp / "var" / "aiportal.db", old_db=tmp / "share" / "aiportal.db",
    web_secret=tmp / "web" / "cookie.secret", owner_secret=tmp / "config" / "cookie.secret",
    owner_settings=tmp / "config" / "settings.toml", newsroom=tmp / "newsroom", owner="someone",
    reports=tmp / "reports")

def run(arguments):
    if arguments[:3] == ["sudo", "systemctl", "reload"]:
        print("waiting here", flush=True)
        for _ in range(400):
            if (tmp / "go").exists():
                break
            time.sleep(0.05)
    return "inactive" if "show" in arguments else ""

def refuse(arguments):
    raise AssertionError(f"a test would run {arguments}")

undo.run, release.run = run, refuse
(tmp / "code").write_text(str(undo.main([str(tmp / "Caddyfile.before")])))
"""


@pytest.mark.parametrize(("streams", "number", "code", "said"), [
    ("open", signal.SIGHUP, "130", "interrupted"),
    ("open", signal.SIGTERM, "130", "interrupted"),
    ("closed", signal.SIGHUP, "130", "interrupted"),
    ("closed", None, "1", "[Errno 32] Broken pipe"),
], ids=["hang-up", "terminate", "closed terminal", "closed output"])
def test_an_undo_that_loses_its_terminal_leaves_how_far_it_came_in_a_file(tmp_path, places, backup_file, streams,
                                                                        number, code, said):
    child = subprocess.Popen([sys.executable, "-B", "-c", _CHILD, str(_PUBLIC), str(tmp_path)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             env={**os.environ, "HOME": str(tmp_path)})
    try:
        child.stdin.write("undo\n")
        child.stdin.close()
        while not (line := child.stdout.readline()).endswith("waiting here\n"):
            assert line, "the script ended before the step that waits"
        if streams == "closed":
            child.stdout.close()
            child.stderr.close()
        if number is None:
            (tmp_path / "go").touch()
        else:
            child.send_signal(number)
        child.wait(timeout=30)
    finally:
        child.kill()
        child.wait()

    (written,) = places.reports.iterdir()
    lines = written.read_text(encoding="utf-8").split("\n")
    assert said in lines[1]
    assert "done:" in lines and "not done:" in lines
    assert (tmp_path / "code").read_text() == code
