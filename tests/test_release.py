"""The release script, run against a recording `run`: no command here reaches git, uv or systemd."""

import email.message
import http.client
import importlib.util
import os
import shlex
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from frontdesk_app import OPERATOR, OPERATOR_TOML
from test_frontdesk_operator import BAD_FILES, EXAMPLE_FILES, GOOD_FILES

from aiportal.frontdesk.operator import load_operator
from aiportal.newsroom_config import ConfigError

_PUBLIC = Path(__file__).resolve().parents[1] / "ops" / "public"


def _load():
    spec = importlib.util.spec_from_file_location("aiportal_release", _PUBLIC / "release.py")
    module = importlib.util.module_from_spec(spec)
    before = sys.dont_write_bytecode
    sys.dont_write_bytecode = True  # no cache folder beside the templates
    sys.modules[spec.name] = module  # dataclasses look their module up there
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = before
    return module


release = _load()
_really_run = release.run  # `_main` puts the recording one in its place
_really_sleep = time.sleep  # and this one, which `subprocess` uses when it waits with a time limit

C = "c" * 40
FORMER_N = "a" * 40
FORMER_F = "b" * 40
COPY = "/backups/aiportal-20261226T120000Z.db"
DB = "/var/lib/aiportal/aiportal.db"
UNIT_FILES = ["aiportal-frontdesk.socket", "aiportal-frontdesk.service"]
STOPPED = "the newsroom and backup timers are stopped"
LOOK = "look at the timers: systemctl --user list-timers 'aiportal*'"
STARTED = "the newsroom and backup timers were started again"
VERSIONS = ('import pathlib, sqlite3, sys; [print(sqlite3.connect(pathlib.Path(path).as_uri() + "?mode=ro", uri=True)'
            '.execute("PRAGMA user_version").fetchone()[0]) for path in sys.argv[1:]]')
# Positions in the list of a good run.
READ, STOP, BACKUP, TIMERS_START = 6, 7, 11, 19


@pytest.fixture
def places(tmp_path):
    made = release.Places(newsroom=tmp_path / "newsroom", frontdesk=tmp_path / "frontdesk",
                          units=tmp_path / "units", page="https://example.invalid/about", reports=tmp_path / "reports",
                          operator=tmp_path / "etc" / "operator.toml")
    (made.frontdesk / "ops" / "public").mkdir(parents=True)
    made.units.mkdir()
    for name in UNIT_FILES:
        (made.frontdesk / "ops" / "public" / name).write_text("[Unit]\n", encoding="utf-8")
        (made.units / name).write_text("[Unit]\n", encoding="utf-8")
    return made


@pytest.fixture(autouse=True)
def signals_restored():
    """`main` installs handlers, which would stay in pytest's own process."""
    before = {number: signal.getsignal(number) for number in (signal.SIGHUP, signal.SIGTERM)}
    yield
    for number, handler in before.items():
        signal.signal(number, handler)


@pytest.fixture(autouse=True)
def uv_found(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")


@pytest.fixture(autouse=True)
def plain_shell(monkeypatch):
    """`main` refuses a shell that sets the program's variables; the one running the tests may."""
    for name in [name for name in os.environ if name.startswith("AIPORTAL_")]:
        monkeypatch.delenv(name)


def _expected(places) -> list[list[str]]:
    n, f = str(places.newsroom), str(places.frontdesk)
    return [
        ["git", "-C", n, "status", "--porcelain"],
        ["git", "-C", f, "status", "--porcelain"],
        ["git", "-C", n, "rev-parse", "--verify", "v2^{commit}"],
        ["git", "-C", f, "rev-parse", "--verify", "v2^{commit}"],
        ["git", "-C", n, "rev-parse", "HEAD"],
        ["git", "-C", f, "rev-parse", "HEAD"],
        ["sudo", "-u", "aiportal-web", "cat", str(places.operator)],
        ["systemctl", "--user", "stop", "aiportal-newsroom.timer", "aiportal-backup.timer"],
        ["systemctl", "--user", "show", "aiportal-newsroom.service", "-p", "ActiveState", "--value"],
        ["systemctl", "--user", "show", "aiportal-backup.service", "-p", "ActiveState", "--value"],
        ["sudo", "systemctl", "stop", "aiportal-frontdesk.socket", "aiportal-frontdesk.service"],
        [f"{n}/.venv/bin/aiportal", "db-backup"],
        ["git", "-C", n, "checkout", "--quiet", "--detach", C],
        ["git", "-C", f, "checkout", "--quiet", "--detach", C],
        ["uv", "sync", "--locked", "--python", "/usr/bin/python3.14", "--project", n],
        ["uv", "sync", "--locked", "--python", "/usr/bin/python3.14", "--project", f],
        [f"{n}/.venv/bin/aiportal", "db-upgrade"],
        ["systemctl", "--user", "daemon-reload"],
        ["sudo", "systemctl", "start", "aiportal-frontdesk.socket", "aiportal-frontdesk.service"],
        ["systemctl", "--user", "start", "aiportal-newsroom.timer", "aiportal-backup.timer"],
        ["git", "-C", n, "rev-parse", "HEAD"],
        ["git", "-C", f, "rev-parse", "HEAD"],
    ]


class Recorder:
    """A `run` that records every command and answers as a good installation would."""

    def __init__(self, places, fail_at=None, answers=None):
        self.places, self.fail_at, self.answers = places, fail_at, answers or {}
        self.calls: list[list[str]] = []

    def __call__(self, arguments: list[str], *, raw: bool = False) -> str | bytes:
        at = len(self.calls)
        assert raw == ("cat" in arguments)  # the one command whose bytes count as they are
        self.calls.append(arguments)
        if at == self.fail_at:
            raise release.StepFailed("it broke")
        if at in self.answers:
            return self.answers[at]
        if raw:
            return OPERATOR_TOML.encode()
        if arguments[-2:] == ["rev-parse", "HEAD"]:
            if at < STOP:
                return FORMER_N if arguments[2] == str(self.places.newsroom) else FORMER_F
            return C
        if "--verify" in arguments:
            return C
        if arguments[-1] == "db-backup":
            return f"backed up to {COPY}"
        return "inactive" if "show" in arguments else ""


def _never_sleep(seconds):
    raise AssertionError("nothing here is still working")


def _main(monkeypatch, places, run, fetch=lambda url: 200, commit="v2") -> int:
    monkeypatch.setattr(release, "PLACES", places)
    monkeypatch.setattr(release, "run", run)
    monkeypatch.setattr(release, "fetch", fetch)
    monkeypatch.setattr(release.time, "sleep", _never_sleep)
    before = os.umask(0o077)
    try:
        return release.main([commit])
    except KeyboardInterrupt:  # left to pytest it would end the whole run
        pytest.fail("Ctrl-C was not caught")
    finally:
        os.umask(before)


def _way_back(places, restore: bool) -> list[str]:
    n, f = str(places.newsroom), str(places.frontdesk)
    lines = [
        "To go back, type:",
        "umask 022",
        "systemctl --user stop aiportal-newsroom.timer aiportal-backup.timer",
        "## repeat the next two until each says inactive or failed",
        "systemctl --user show aiportal-newsroom.service -p ActiveState --value",
        "systemctl --user show aiportal-backup.service -p ActiveState --value",
        "sudo systemctl stop aiportal-frontdesk.socket aiportal-frontdesk.service",
        f"git -C {n} checkout --quiet --detach {FORMER_N}",
        f"git -C {f} checkout --quiet --detach {FORMER_F}",
        f"uv sync --locked --python /usr/bin/python3.14 --project {n}",
        f"uv sync --locked --python /usr/bin/python3.14 --project {f}",
    ]
    if restore:
        lines += [
            "",
            "## The two numbers below are schema versions: first of the live database, then of the backup.",
            shlex.join(["python3", "-c", VERSIONS, DB, COPY]),
            ("## Restore of the database, ONLY if the two numbers differ: run the lines that begin with a single hash,"
             " without it."),
            ("## If the front desk and the timers were started already, first type again the lines above that stop the"
             " timers and the front desk, and wait until both services are at rest. After the restore, type the start"
             " lines again."),
            "## A -journal, -wal or -shm that is not there is no fault. The last line must print wal.",
            f"# mv -i {DB}-journal {DB}.replaced-journal",
            f"# mv -i {DB}-wal {DB}.replaced-wal",
            f"# mv -i {DB}-shm {DB}.replaced-shm",
            f"# mv -i {DB} {DB}.replaced",
            f"# cp {COPY} {DB}",
            f"# chmod 660 {DB}",
            (f"""# python3 -c 'import sqlite3; print(sqlite3.connect("{DB}")"""
             """.execute("PRAGMA journal_mode = WAL").fetchone()[0])'"""),
            "## End of the restore.",
            "",
        ]
    return lines + [
        "systemctl --user daemon-reload",
        "sudo systemctl start aiportal-frontdesk.socket aiportal-frontdesk.service",
        "systemctl --user start aiportal-newsroom.timer aiportal-backup.timer",
    ]


def _printed_way_back(message: str) -> list[str]:
    lines = message.rstrip("\n").split("\n")
    if lines[-1].startswith("this report is also in "):  # said after the report, so no part of the way back
        del lines[-1]
    return lines[lines.index("To go back, type:"):]


@pytest.mark.parametrize("restore", [False, True], ids=["no backup", "backup"])
def test_the_lines_that_begin_with_one_hash_are_the_restores_commands_and_no_others(restore):
    way = release._way_back(["/n", "/f"], [FORMER_N, FORMER_F], COPY if restore else None)

    wal = f'''python3 -c 'import sqlite3; print(sqlite3.connect("{DB}").execute("PRAGMA journal_mode = WAL")'''
    commands = [*(f"# mv -i {DB}{end} {DB}.replaced{end}" for end in ("-journal", "-wal", "-shm", "")),
                f"# cp {COPY} {DB}", f"# chmod 660 {DB}", f"# {wal}.fetchone()[0])'"]
    assert [line for line in way if line.startswith("# ")] == (commands if restore else [])


@pytest.mark.parametrize("stood", [(), (0,), (1,), (0, 1)], ids=["neither", "newsroom", "front desk", "both"])
def test_a_failed_release_says_when_an_earlier_report_is_the_way_back(monkeypatch, places, capsys, stood):
    # Whatever commits stood there: the second try may be of a later commit, with a correction.
    # The answers to the two questions for HEAD, the fifth and sixth command.
    run = Recorder(places, fail_at=STOP, answers={4 + which: C for which in stood})

    assert _main(monkeypatch, places, run) == 1

    lines = capsys.readouterr().err.split("\n")
    former = [C if which in stood else commit for which, commit in enumerate((FORMER_N, FORMER_F))]
    after = lines[lines.index(f"former commits: newsroom {former[0]}, front desk {former[1]}") + 1]
    note = ("note: if a release before this one failed too and was not taken back, go back by the report of the first "
            "that failed: it names the commit that last worked, and its backup is from before the upgrade")
    assert [line for line in lines if line.startswith("note:")] == [note]
    assert after == note


def test_a_good_run_is_exactly_these_commands_and_then_the_page(monkeypatch, places, capsys):
    run, fetched = Recorder(places), []

    def fetch(url):
        fetched.append((url, len(run.calls)))
        return 200

    assert _main(monkeypatch, places, run, fetch) == 0

    assert run.calls == _expected(places)
    assert fetched == [(places.page, len(_expected(places)))]
    captured = capsys.readouterr()
    assert captured.err == ""
    assert f"released {C}" in captured.out.splitlines()


def test_the_script_leaves_new_files_readable_whatever_the_shell_says(monkeypatch, places):
    seen = []
    run = Recorder(places)

    def looking(arguments, **how):
        now = os.umask(0)
        os.umask(now)
        seen.append(now)
        return run(arguments, **how)

    assert _main(monkeypatch, places, looking) == 0
    assert set(seen) == {0o022}


@pytest.mark.parametrize("name", UNIT_FILES)
@pytest.mark.parametrize("state", ["differs", "is missing"])
def test_a_unit_that_is_not_the_checkouts_is_named_in_a_warning(monkeypatch, places, capsys, name, state):
    if state == "differs":
        (places.units / name).write_text("[Unit]\nDescription=old\n", encoding="utf-8")
    else:
        (places.units / name).unlink()

    assert _main(monkeypatch, places, Recorder(places)) == 0

    warnings = capsys.readouterr().err
    assert str(places.units / name) in warnings
    assert [other for other in UNIT_FILES if str(places.units / other) in warnings] == [name]


@pytest.mark.parametrize("at", [0, 1])
def test_a_checkout_with_changes_stops_before_anything_is_stopped(monkeypatch, places, capsys, at):
    run = Recorder(places, answers={at: " M file"})

    assert _main(monkeypatch, places, run) == 1

    assert run.calls == _expected(places)[:at + 1]
    message = capsys.readouterr().err
    assert str([places.newsroom, places.frontdesk][at]) in message and "has changes" in message


@pytest.mark.parametrize("at", range(STOP))
def test_a_failure_before_the_stop_such_as_an_unknown_commit_stops_nothing(monkeypatch, places, capsys, at):
    run = Recorder(places, fail_at=at)

    assert _main(monkeypatch, places, run) == 1

    assert run.calls == _expected(places)[:at + 1]
    message = capsys.readouterr().err
    assert "it broke" in message and "nothing was stopped" in message
    assert "To go back" not in message


FILES = {
    **{name: (content, None) for name, content in GOOD_FILES.items()},
    **BAD_FILES,
    **{name: (content, f": {key} is still an example") for name, (content, key) in EXAMPLE_FILES.items()},
}


@pytest.mark.parametrize("which", FILES)
def test_the_script_and_the_program_refuse_the_same_files(monkeypatch, places, capsys, which):
    # Through a real `cat`, so that nothing between the file and the check may change what is checked.
    content, problem = FILES[which]
    path = places.operator
    path.parent.mkdir()
    path.write_bytes(content)
    recorder = Recorder(places)

    def run(arguments, *, raw=False):
        answer = recorder(arguments, raw=raw)
        if not raw:
            return answer
        monkeypatch.setattr(release.time, "sleep", _really_sleep)
        try:
            return _really_run(arguments[3:], raw=True)
        finally:
            monkeypatch.setattr(release.time, "sleep", _never_sleep)

    try:
        load_operator(path, public=True)
        program = None
    except ConfigError as error:
        program = str(error)
    code = _main(monkeypatch, places, run)

    captured = capsys.readouterr()
    if problem is None:
        assert (program, code, captured.err) == (None, 0, "")
        assert recorder.calls == _expected(places)
    else:
        (report,) = places.reports.iterdir()
        assert program == f"{path}{problem}"
        assert code == 1 and recorder.calls == _expected(places)[:READ + 1]
        # Whole, so no value stands in it.
        assert captured.err == f"{program}\nnothing was stopped\nthis report is also in {report}\n"
        assert report.read_text(encoding="utf-8") == f"{program}\nnothing was stopped\n"
        assert "Maro" not in captured.out


@pytest.mark.parametrize("which", BAD_FILES)
def test_the_script_s_refusal_carries_no_error_that_holds_the_file_s_text(which):
    content, problem = BAD_FILES[which]

    with pytest.raises(release.StepFailed) as raised:
        release.check_operator(content, Path("/etc/operator.toml"))

    assert str(raised.value) == f"/etc/operator.toml{problem}"
    assert raised.value.__cause__ is None and raised.value.__context__ is None


def test_a_file_the_front_desk_s_account_cannot_read_stops_nothing(monkeypatch, places, capsys):
    recorder = Recorder(places)

    def run(arguments, *, raw=False):
        answer = recorder(arguments, raw=raw)
        if raw:
            raise release.StepFailed(f"{shlex.join(arguments)} exited with 1: Permission denied")
        return answer

    assert _main(monkeypatch, places, run) == 1

    assert recorder.calls == _expected(places)[:READ + 1]
    lines = capsys.readouterr().err.splitlines()
    assert lines[:2] == [f"sudo -u aiportal-web cat {places.operator} exited with 1: Permission denied",
                         "nothing was stopped"]


def test_no_detail_of_the_operator_is_printed(monkeypatch, places, capsys):
    # Also not after a failure later on, nor in the way back, which asks nothing of the file.
    assert _main(monkeypatch, places, Recorder(places)) == 0
    assert _main(monkeypatch, places, Recorder(places, fail_at=BACKUP + 1)) == 1

    captured = capsys.readouterr()
    for value in vars(OPERATOR).values():
        assert value not in captured.out + captured.err
    assert places.operator.name not in "\n".join(_printed_way_back(captured.err))


def test_no_uv_on_the_path_stops_before_anything_is_stopped(monkeypatch, places, capsys):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    run = Recorder(places)

    assert _main(monkeypatch, places, run) == 1

    assert run.calls == []
    assert "uv is not on the PATH" in capsys.readouterr().err


def test_a_name_that_means_two_commits_stops_before_anything_is_stopped(monkeypatch, places, capsys):
    run = Recorder(places, answers={3: "d" * 40})

    assert _main(monkeypatch, places, run) == 1

    assert run.calls == _expected(places)[:4]
    assert "not the same commit" in capsys.readouterr().err


@pytest.mark.parametrize("at", range(STOP, 22))
def test_a_failure_from_the_stop_on_runs_nothing_more_and_says_how_to_go_back(monkeypatch, places, capsys, at):
    run = Recorder(places, fail_at=at)

    assert _main(monkeypatch, places, run, fetch=None) == 1

    assert run.calls == _expected(places)[:at + 1]
    message = capsys.readouterr().err
    lines = message.split("\n")
    assert f"failed: {shlex.join(_expected(places)[at])}" in lines
    assert f"former commits: newsroom {FORMER_N}, front desk {FORMER_F}" in lines
    timers = LOOK if at in (STOP, TIMERS_START) else STARTED if at > TIMERS_START else STOPPED
    assert [line for line in (LOOK, STOPPED, STARTED) if line in lines] == [timers]
    assert (f"backup: {COPY}" in lines) == (at > BACKUP)
    assert _printed_way_back(message) == _way_back(places, restore=at > BACKUP)


def test_backup_output_without_the_copys_path_fails_the_step(monkeypatch, places, capsys):
    run = Recorder(places, answers={BACKUP: "nothing to back up"})

    assert _main(monkeypatch, places, run) == 1

    assert run.calls == _expected(places)[:BACKUP + 1]
    message = capsys.readouterr().err
    assert "names no backup" in message and STOPPED in message.split("\n")
    assert _printed_way_back(message) == _way_back(places, restore=False)


def test_backup_output_with_an_empty_path_prints_no_restore(monkeypatch, places, capsys):
    run = Recorder(places, answers={BACKUP: "backed up to "})

    assert _main(monkeypatch, places, run) == 1

    assert run.calls == _expected(places)[:BACKUP + 1]
    message = capsys.readouterr().err
    assert "names no backup" in message
    assert not any(line.startswith("backup:") for line in message.split("\n"))
    assert _printed_way_back(message) == _way_back(places, restore=False)


def test_the_copys_path_is_found_among_other_lines_of_output(monkeypatch, places, capsys):
    run = Recorder(places, fail_at=BACKUP + 1, answers={BACKUP: f"note: slow disk\nbacked up to {COPY}\ndone"})

    assert _main(monkeypatch, places, run) == 1

    message = capsys.readouterr().err
    assert f"backup: {COPY}" in message.split("\n")
    assert _printed_way_back(message) == _way_back(places, restore=True)


@pytest.mark.parametrize("at", [20, 21])
def test_checkouts_that_are_not_both_at_the_commit_fail(monkeypatch, places, capsys, at):
    run = Recorder(places, answers={at: "d" * 40})

    assert _main(monkeypatch, places, run, fetch=None) == 1

    message = capsys.readouterr().err
    assert "d" * 40 in message and "are not both at" in message
    assert message.split("\n")[0] == "failed: comparing the commits"
    assert _printed_way_back(message) == _way_back(places, restore=True)


def _timed_out(url):
    raise release.StepFailed("cannot fetch: timed out")


@pytest.mark.parametrize(("fetch", "said"), [(lambda url: 502, "502"), (_timed_out, "timed out")])
def test_a_page_that_does_not_answer_200_fails(monkeypatch, places, capsys, fetch, said):
    assert _main(monkeypatch, places, Recorder(places), fetch) == 1

    captured = capsys.readouterr()
    assert said in captured.err
    assert "released" not in captured.out
    assert STARTED in captured.err.split("\n") and STOPPED not in captured.err
    assert _printed_way_back(captured.err) == _way_back(places, restore=True)


@pytest.mark.parametrize("busy", ["activating", "active"])
@pytest.mark.parametrize("show", [8, 9], ids=["newsroom", "backup"])
def test_release_waits_for_a_firing_that_is_under_way(places, show, busy):
    run = Recorder(places, answers={show: busy})

    release.release("v2", places, run, lambda seconds: run.calls.append(["sleep", seconds]), lambda url: 200)

    # Asked again after 5 seconds, and the front desk is stopped only after the answer `inactive`.
    good = _expected(places)
    assert run.calls == good[:show + 1] + [["sleep", 5]] + good[show:]


@pytest.mark.parametrize("names", [["AIPORTAL_DB_FILE"], ["AIPORTAL_DATA_DIR", "AIPORTAL_SETTINGS_FILE"],
                                   ["AIPORTAL_ANYTHING"]])
def test_a_shell_that_sets_the_programs_variables_is_refused(monkeypatch, places, capsys, names):
    for name in names:
        monkeypatch.setenv(name, "/scratch/private-value")
    run = Recorder(places)

    assert _main(monkeypatch, places, run) == 1

    assert run.calls == []
    message = capsys.readouterr().err
    assert all(name in message for name in names) and "nothing was stopped" in message
    assert "private-value" not in message


def _interrupt(*args):
    raise KeyboardInterrupt


class Interrupted(Recorder):
    """As `Recorder`, but Ctrl-C arrives where the other one fails."""

    def __call__(self, arguments, **how):
        if len(self.calls) == self.fail_at:
            self.calls.append(arguments)
            raise KeyboardInterrupt
        return super().__call__(arguments, **how)


@pytest.mark.parametrize("at", range(STOP))
def test_ctrl_c_before_the_stop_says_that_nothing_was_stopped(monkeypatch, places, capsys, at):
    run = Interrupted(places, fail_at=at)

    assert _main(monkeypatch, places, run) == 130

    assert run.calls == _expected(places)[:at + 1]
    (written,) = places.reports.iterdir()
    assert capsys.readouterr().err == f"interrupted\nnothing was stopped\nthis report is also in {written}\n"


@pytest.mark.parametrize("at", range(STOP, 22))
def test_ctrl_c_from_the_stop_on_runs_nothing_more_and_says_how_to_go_back(monkeypatch, places, capsys, at):
    run = Interrupted(places, fail_at=at)

    assert _main(monkeypatch, places, run, fetch=None) == 130

    assert run.calls == _expected(places)[:at + 1]
    message = capsys.readouterr().err
    lines = message.split("\n")
    assert lines[:2] == [f"failed: {shlex.join(_expected(places)[at])}", "interrupted"]
    timers = LOOK if at in (STOP, TIMERS_START) else STARTED if at > TIMERS_START else STOPPED
    assert [line for line in (LOOK, STOPPED, STARTED) if line in lines] == [timers]
    assert f"former commits: newsroom {FORMER_N}, front desk {FORMER_F}" in lines
    assert (f"backup: {COPY}" in lines) == (at > BACKUP)
    assert _printed_way_back(message) == _way_back(places, restore=at > BACKUP)


def test_ctrl_c_while_waiting_for_a_firing_says_how_to_go_back(monkeypatch, places, capsys):
    run = Recorder(places, answers={STOP + 1: "activating"})
    monkeypatch.setattr(release, "PLACES", places)
    monkeypatch.setattr(release, "run", run)
    monkeypatch.setattr(release.time, "sleep", _interrupt)
    before = os.umask(0o077)
    try:
        code = release.main(["v2"])
    except KeyboardInterrupt:
        pytest.fail("Ctrl-C was not caught")
    finally:
        os.umask(before)

    assert code == 130
    assert run.calls == _expected(places)[:STOP + 2]
    message = capsys.readouterr().err
    assert STOPPED in message.split("\n")
    assert _printed_way_back(message) == _way_back(places, restore=False)


def test_ctrl_c_while_the_page_is_fetched_says_how_to_go_back(monkeypatch, places, capsys):
    assert _main(monkeypatch, places, Recorder(places), fetch=_interrupt) == 130

    message = capsys.readouterr().err
    assert message.split("\n")[:3] == [f"failed: fetching {places.page}", "interrupted", STARTED]
    assert _printed_way_back(message) == _way_back(places, restore=True)


def test_ctrl_c_after_the_page_still_says_how_to_go_back(monkeypatch, places, capsys):
    monkeypatch.setattr(release, "_warn_of_other_units", _interrupt)

    assert _main(monkeypatch, places, Recorder(places)) == 130

    message = capsys.readouterr().err
    assert message.split("\n")[:3] == ["failed: comparing the installed units", "interrupted", STARTED]
    assert _printed_way_back(message) == _way_back(places, restore=True)


def _database(path: Path, version: int) -> None:
    path.parent.mkdir()
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA journal_mode = WAL")
        db.execute(f"PRAGMA user_version = {version}")


def _version_command(monkeypatch, places, capsys, live: Path, copy: Path) -> list[str]:
    """The command of the printed way back that shows both versions, as a shell would read it."""
    monkeypatch.setattr(release, "DATABASE", str(live))
    run = Recorder(places, answers={BACKUP: f"backed up to {copy}"})
    assert _main(monkeypatch, places, run, fetch=lambda url: 502) == 1
    (line,) = [line for line in _printed_way_back(capsys.readouterr().err) if line.startswith("python3 -c ")]
    monkeypatch.setattr(release.time, "sleep", _really_sleep)  # the caller runs the command for real
    return shlex.split(line)


def test_the_printed_command_shows_the_version_of_the_live_database_and_of_the_backup(monkeypatch, places, capsys,
                                                                                    tmp_path):
    live, copy = tmp_path / "a folder" / "aiportal.db", tmp_path / "back ups" / "copy #1?.db"
    _database(live, 4)
    _database(copy, 3)
    command = _version_command(monkeypatch, places, capsys, live, copy)

    assert _really_run(command) == "4\n3"


@pytest.mark.parametrize("gone", ["live", "copy"])
def test_the_printed_command_creates_no_database(monkeypatch, places, capsys, tmp_path, gone):
    paths = {"live": tmp_path / "a folder" / "aiportal.db", "copy": tmp_path / "back ups" / "copy.db"}
    for path in paths.values():
        _database(path, 3)
    paths[gone].unlink()
    command = _version_command(monkeypatch, places, capsys, paths["live"], paths["copy"])

    with pytest.raises(release.StepFailed):
        _really_run(command)

    assert not paths[gone].exists()


def _rows(path: Path) -> tuple[int, list[str]]:
    with closing(sqlite3.connect(path)) as db:
        return db.execute("PRAGMA user_version").fetchone()[0], [row[0] for row in db.execute("SELECT name FROM vote")]


def test_the_printed_restore_puts_the_backup_in_place_and_keeps_the_database(monkeypatch, places, capsys, tmp_path):
    made, live = tmp_path / "made" / "aiportal.db", tmp_path / "a folder" / "aiportal.db"
    copy = tmp_path / "back ups" / "copy #1?.db"
    _database(made, 4)
    live.parent.mkdir()
    # As under a writer that was killed: its vote stands in the -wal only, which would be replayed into the backup.
    with closing(sqlite3.connect(made)) as writer:
        with writer:
            writer.execute("CREATE TABLE vote (name TEXT)")
            writer.execute("INSERT INTO vote VALUES ('late')")
        for end in ("", "-wal", "-shm"):
            shutil.copy(f"{made}{end}", f"{live}{end}")
    copy.parent.mkdir()
    with closing(sqlite3.connect(copy)) as db, db:  # not in WAL mode, as a backup is
        db.execute("PRAGMA user_version = 3")
        db.execute("CREATE TABLE vote (name TEXT)")
        db.execute("INSERT INTO vote VALUES ('backed up')")
    monkeypatch.setattr(release, "DATABASE", str(live))
    run = Recorder(places, answers={BACKUP: f"backed up to {copy}"})
    assert _main(monkeypatch, places, run, fetch=lambda url: 502) == 1
    lines = _printed_way_back(capsys.readouterr().err)
    restore = [line[2:] for line in lines[lines.index(""):] if line.startswith("# ")]
    assert len(restore) == 7

    # No `timeout`: subprocess would wait with the `time.sleep` that `_main` has replaced.
    done = subprocess.run(["sh", "-c", "\n".join(restore)], check=False, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True)

    assert (done.returncode, done.stdout) == (0, "wal\n")
    assert stat.S_IMODE(live.stat().st_mode) == 0o660
    assert _rows(live) == (3, ["backed up"])
    assert _rows(live.with_name("aiportal.db.replaced")) == (4, ["late"])


@pytest.mark.parametrize("argv", [[], ["-h"], ["--force"], ["one", "two"]])
def test_anything_but_one_commit_is_refused_with_the_usage(monkeypatch, capsys, argv):
    monkeypatch.setattr(release, "release", None)  # it must not be reached

    assert release.main(argv) == 2
    assert capsys.readouterr().err.startswith("usage: ")


def test_the_real_places_are_these():
    assert release.PLACES == release.Places(
        newsroom=Path("~/.local/share/aiportal-runtime/newsroom"), frontdesk=Path("/opt/aiportal"),
        units=Path("/etc/systemd/system"), page="https://kirgoussios.com/about",
        reports=Path("~/.local/state/aiportal"), operator=Path("/etc/aiportal/operator.toml"))


def test_the_home_folder_is_put_in_by_the_script(monkeypatch, places, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    home = release.Places(newsroom=Path("~/newsroom"), frontdesk=places.frontdesk, units=places.units,
                          page=places.page, reports=Path("~/reports"), operator=places.operator)
    run = Recorder(places)

    assert _main(monkeypatch, home, run) == 0
    assert run.calls == _expected(places)
    assert _main(monkeypatch, home, Recorder(places, fail_at=0)) == 1
    assert len(list((tmp_path / "reports").iterdir())) == 1


def test_the_database_named_in_the_way_back_is_the_owners_settings():
    settings = tomllib.loads((_PUBLIC / "settings-owner.toml").read_text(encoding="utf-8"))
    assert release.DATABASE == settings["AIPORTAL_DB_FILE"] == DB


@pytest.mark.parametrize("rest", ["inactive", "failed"])
def test_waiting_goes_on_until_the_unit_is_at_rest(rest):
    states, asked, slept = ["activating", "deactivating", rest], [], []

    def run(arguments):
        asked.append(arguments)
        return states.pop(0)

    release.wait_until_at_rest("x.service", run, slept.append)

    assert asked == [["systemctl", "--user", "show", "x.service", "-p", "ActiveState", "--value"]] * 3
    assert slept == [5, 5]


def test_a_unit_that_never_rests_is_given_up_after_120_minutes():
    slept = []

    with pytest.raises(release.StepFailed, match="x.service is still activating after 120 minutes"):
        release.wait_until_at_rest("x.service", lambda arguments: "activating", slept.append)

    assert set(slept) == {5}
    assert sum(slept) == 120 * 60


def _python(code: str, *more: str) -> list[str]:
    return [sys.executable, "-c", code, *more]


def test_run_gives_the_output_stripped_and_uses_no_shell():
    code = "import sys; print(' ' + sys.argv[1] + ' ')"
    assert release.run(_python(code, "$HOME; false")) == "$HOME; false"


def test_run_closes_standard_input():
    # pytest's own standard input is empty already: give this process something a command could read.
    reading, writing = os.pipe()
    saved = os.dup(0)
    try:
        os.write(writing, b"typed")
        os.close(writing)
        os.dup2(reading, 0)

        assert release.run(_python("import sys; print(repr(sys.stdin.read()))")) == "''"
    finally:
        os.dup2(saved, 0)
        os.close(saved)
        os.close(reading)


def test_a_command_that_does_not_end_in_time_fails_the_step(monkeypatch):
    monkeypatch.setattr(release, "_RUN_SECONDS", 0.2)
    command = _python("import time; time.sleep(5)")

    with pytest.raises(release.StepFailed) as raised:
        release.run(command)

    assert str(raised.value) == f"{shlex.join(command)} did not end within 10 minutes; it may still be running"


def test_a_command_is_given_10_minutes():
    assert release._RUN_SECONDS == 10 * 60


def test_run_names_the_command_its_exit_code_and_the_end_of_what_it_said():
    command = _python("import sys; sys.stderr.write('lost' + 'x' * 600 + ' the end'); sys.exit(3)")

    with pytest.raises(release.StepFailed) as raised:
        release.run(command)

    message = str(raised.value)
    start = f"{shlex.join(command)} exited with 3: "
    assert message.startswith(start)
    said = message.removeprefix(start)
    assert len(said) == 500 and said.endswith("x the end")


def test_run_can_give_the_bytes_as_they_are():
    code = r"import sys; sys.stdout.buffer.write(b'\x0c\xff\r \r\n\n')"
    assert release.run(_python(code), raw=True) == b"\x0c\xff\r \r\n\n"


def test_a_raw_command_that_fails_says_its_error_and_nothing_of_its_output():
    code = r"import sys; print(chr(77) + 'aro'); sys.stderr.buffer.write(b'cat: \xff denied\n'); sys.exit(1)"

    with pytest.raises(release.StepFailed) as raised:
        release.run(_python(code), raw=True)

    assert str(raised.value) == f"{shlex.join(_python(code))} exited with 1: cat: \ufffd denied"
    assert raised.value.__context__ is None


def test_a_raw_command_that_does_not_end_keeps_nothing_of_its_output(monkeypatch):
    monkeypatch.setattr(release, "_RUN_SECONDS", 1)

    with pytest.raises(release.StepFailed) as raised:
        release.run(_python("import time; print(chr(77) + 'aro', flush=True); time.sleep(5)"), raw=True)

    assert raised.value.__cause__.output is None and raised.value.__cause__.stderr is None


def test_run_fails_the_same_way_for_a_program_that_is_not_there(tmp_path):
    with pytest.raises(release.StepFailed) as raised:
        release.run([str(tmp_path / "nothing"), "now"])

    assert str(raised.value).startswith(f"{tmp_path / 'nothing'} now exited with 127: ")


class _Opener:
    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def open(self, url, timeout):
        self.asked.append((url, timeout))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


class _Answer:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _fetch_through(monkeypatch, answer):
    opener, handlers = _Opener(answer), []

    def build(*given):
        handlers.extend(given)
        return opener

    monkeypatch.setattr(urllib.request, "build_opener", build)
    return opener, handlers


def _refused(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://example.invalid/", code, "no", email.message.Message(), None)


@pytest.mark.parametrize(("answer", "status"), [(_Answer(), 200), (_refused(502), 502), (_refused(301), 301)])
def test_fetch_returns_the_status(monkeypatch, answer, status):
    opener, _ = _fetch_through(monkeypatch, answer)

    assert release.fetch("https://example.invalid/") == status
    assert opener.asked == [("https://example.invalid/", 15)]


@pytest.mark.parametrize("error", [TimeoutError("timed out"), urllib.error.URLError("refused"),
                                   ConnectionResetError("reset"), http.client.BadStatusLine("bad")])
def test_fetch_fails_the_step_on_a_timeout_or_a_connection_error(monkeypatch, error):
    _fetch_through(monkeypatch, error)

    with pytest.raises(release.StepFailed, match="cannot fetch https://example.invalid/"):
        release.fetch("https://example.invalid/")


def test_fetch_follows_no_redirect(monkeypatch):
    _, handlers = _fetch_through(monkeypatch, _Answer())

    release.fetch("https://example.invalid/")

    (handler,) = handlers
    assert issubclass(handler, urllib.request.HTTPRedirectHandler)
    assert handler().redirect_request(None, None, 301, "moved", {}, "https://elsewhere.invalid/") is None


class _Clock:
    @staticmethod
    def now(zone):
        assert zone is UTC
        return datetime(2026, 12, 26, 12, 0, 0, tzinfo=UTC)


def test_a_report_is_written_to_a_new_private_file_and_printed(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(release, "datetime", _Clock)
    folder = tmp_path / "state" / "aiportal"
    before = os.umask(0)
    try:
        for message in ("first", "second", "third"):
            release.report(message, folder, "release")
    finally:
        os.umask(before)

    name = "release-20261226T120000Z.txt"
    written = [folder / name, folder / f"{name}.2", folder / f"{name}.3"]
    assert sorted(folder.iterdir()) == written
    assert [path.read_text(encoding="utf-8") for path in written] == ["first\n", "second\n", "third\n"]
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert [stat.S_IMODE(path.stat().st_mode) for path in written] == [0o600] * 3
    assert capsys.readouterr().err == "".join(
        f"{message}\nthis report is also in {path}\n"
        for message, path in zip(("first", "second", "third"), written))


def test_a_report_that_cannot_be_written_is_printed_all_the_same(tmp_path, capsys):
    (tmp_path / "taken").write_text("no folder", encoding="utf-8")

    release.report("the way back", tmp_path / "taken", "release")

    first, second = capsys.readouterr().err.splitlines()
    assert first == "the way back"
    assert second.startswith("this report could not be written to a file: ")


class _Gone:
    def __init__(self, error):
        self.error = error

    def write(self, text):
        raise self.error

    def flush(self):
        raise self.error


@pytest.mark.parametrize("error", [OSError("gone"), ValueError("closed")], ids=["OSError", "ValueError"])
def test_a_report_that_cannot_be_printed_is_written_all_the_same(monkeypatch, tmp_path, error):
    monkeypatch.setattr(sys, "stderr", _Gone(error))

    release.report("the way back", tmp_path / "reports", "release")

    (written,) = (tmp_path / "reports").iterdir()
    assert written.read_text(encoding="utf-8") == "the way back\n"


def test_a_report_that_names_a_file_whose_name_is_not_utf_8_is_written(tmp_path):
    release.report(f"kept {os.fsdecode(b'cookie-\xff')}", tmp_path / "reports", "release")

    (written,) = (tmp_path / "reports").iterdir()
    assert written.read_text(encoding="utf-8") == "kept cookie-\\udcff\n"


@pytest.mark.parametrize("number", [signal.SIGHUP, signal.SIGTERM], ids=["hang-up", "terminate"])
def test_a_hang_up_is_one_interruption_and_a_second_one_is_ignored(number):
    release.stop_on_hangup()

    with pytest.raises(KeyboardInterrupt):
        signal.raise_signal(number)

    assert [signal.getsignal(each) for each in (signal.SIGHUP, signal.SIGTERM)] == [signal.SIG_IGN] * 2


@pytest.mark.parametrize(("fail", "code"), [(Recorder, 1), (None, 130)], ids=["failure", "ctrl-c"])
def test_main_leaves_the_report_of_a_release_in_a_file(monkeypatch, places, capsys, fail, code):
    run = (fail or Interrupted)(places, fail_at=BACKUP)

    assert _main(monkeypatch, places, run) == code

    (written,) = places.reports.iterdir()
    assert written.name.startswith("release-")
    message = written.read_text(encoding="utf-8")
    assert _printed_way_back(message) == _way_back(places, restore=False)
    assert capsys.readouterr().err == f"{message}this report is also in {written}\n"


@pytest.mark.parametrize("refusal", ["usage", "variables"])
def test_a_refusal_writes_no_file_and_leaves_the_signals_alone(monkeypatch, places, refusal):
    before = [signal.getsignal(each) for each in (signal.SIGHUP, signal.SIGTERM)]
    if refusal == "variables":
        monkeypatch.setenv("AIPORTAL_DB_FILE", "/scratch/db")
    monkeypatch.setattr(release, "PLACES", places)

    assert release.main([] if refusal == "usage" else ["v2"]) == (2 if refusal == "usage" else 1)

    assert not places.reports.exists()
    assert [signal.getsignal(each) for each in (signal.SIGHUP, signal.SIGTERM)] == before


def test_progress_that_cannot_be_printed_after_the_stop_gives_the_way_back(monkeypatch, places, capsys):
    real = print

    def gone(*given, **named):
        if given == ("starting the front desk",):
            raise OSError("gone")
        real(*given, **named)

    monkeypatch.setattr("builtins.print", gone)

    assert _main(monkeypatch, places, Recorder(places)) == 1

    message = capsys.readouterr().err
    assert "gone" in message.split("\n")
    assert _printed_way_back(message) == _way_back(places, restore=True)


@pytest.mark.parametrize("unprintable", ["warning: ", "released "])
def test_a_release_that_stands_is_no_failure_when_its_last_words_cannot_be_printed(monkeypatch, places, unprintable):
    (places.units / "aiportal-frontdesk.socket").write_text("[Unit]\n# another\n", encoding="utf-8")
    real, refused = print, []

    def gone(*given, **named):
        if given[0].startswith(unprintable):
            refused.append(given[0])
            raise BrokenPipeError
        real(*given, **named)

    monkeypatch.setattr("builtins.print", gone)

    assert _main(monkeypatch, places, Recorder(places)) == 0

    assert refused
    assert not places.reports.exists()


def test_a_first_line_that_cannot_be_printed_stops_nothing(monkeypatch, places):
    monkeypatch.setattr(sys, "stdout", _Gone(BrokenPipeError("gone")))
    run = Recorder(places)

    assert _main(monkeypatch, places, run) == 1

    assert run.calls == []
    (written,) = places.reports.iterdir()
    assert written.read_text(encoding="utf-8") == "gone\nnothing was stopped\n"


# The script's own `main` in a process of its own, with scratch places and a `run` that runs nothing.
_CHILD = """
import shutil, sys, time
from pathlib import Path
public, tmp = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(public))
import release

release.PLACES = release.Places(newsroom=tmp / "newsroom", frontdesk=tmp / "frontdesk", units=tmp / "units",
                                page="https://example.invalid/about", reports=tmp / "reports",
                                operator=tmp / "operator.toml")

def run(arguments, *, raw=False):
    if raw:
        return (tmp / "operator.toml").read_bytes()
    if arguments[:3] == ["sudo", "systemctl", "stop"]:
        print("waiting here", flush=True)
        for _ in range(400):
            if (tmp / "go").exists():
                break
            time.sleep(0.05)
    if arguments[-1] == "db-backup":
        return "backed up to /backups/copy.db"
    if arguments[-2:] == ["rev-parse", "HEAD"] or "--verify" in arguments:
        return "c" * 40
    return "inactive" if "show" in arguments else ""

release.run, release.fetch = run, lambda url: 200
shutil.which = lambda name: "/usr/bin/uv"
(tmp / "code").write_text(str(release.main(["v2"])))
"""


@pytest.mark.parametrize(("streams", "number", "code", "said"), [
    ("open", signal.SIGHUP, "130", "interrupted"),
    ("open", signal.SIGTERM, "130", "interrupted"),
    ("closed", signal.SIGHUP, "130", "interrupted"),
    ("closed", None, "1", "[Errno 32] Broken pipe"),
], ids=["hang-up", "terminate", "closed terminal", "closed output"])
def test_a_release_that_loses_its_terminal_leaves_the_way_back_in_a_file(tmp_path, streams, number, code, said):
    (tmp_path / "operator.toml").write_text(OPERATOR_TOML, encoding="utf-8")
    child = subprocess.Popen([sys.executable, "-B", "-c", _CHILD, str(_PUBLIC), str(tmp_path)],
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             env={**os.environ, "HOME": str(tmp_path)})
    try:
        while (line := child.stdout.readline()) != "waiting here\n":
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

    (written,) = (tmp_path / "reports").iterdir()
    lines = written.read_text(encoding="utf-8").split("\n")
    assert lines[1] == said
    assert "To go back, type:" in lines
    assert "sudo systemctl start aiportal-frontdesk.socket aiportal-frontdesk.service" in lines
    assert (tmp_path / "code").read_text() == code
