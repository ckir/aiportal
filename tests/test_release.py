"""The release script, run against a recording `run`: no command here reaches git, uv or systemd."""

import email.message
import importlib.util
import os
import shlex
import shutil
import sys
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

import pytest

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

C = "c" * 40
FORMER_N = "a" * 40
FORMER_F = "b" * 40
COPY = "/backups/aiportal-20261226T120000Z.db"
DB = "/var/lib/aiportal/aiportal.db"
UNIT_FILES = ["aiportal-frontdesk.socket", "aiportal-frontdesk.service"]
STOPPED = "the newsroom and backup timers are stopped"
LOOK = "look at the timers: systemctl --user list-timers 'aiportal*'"
# Positions in the list of a good run.
STOP, BACKUP = 6, 10


@pytest.fixture
def places(tmp_path):
    made = release.Places(newsroom=tmp_path / "newsroom", frontdesk=tmp_path / "frontdesk",
                          units=tmp_path / "units", page="https://example.invalid/about")
    (made.frontdesk / "ops" / "public").mkdir(parents=True)
    made.units.mkdir()
    for name in UNIT_FILES:
        (made.frontdesk / "ops" / "public" / name).write_text("[Unit]\n", encoding="utf-8")
        (made.units / name).write_text("[Unit]\n", encoding="utf-8")
    return made


@pytest.fixture(autouse=True)
def uv_found(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")


def _expected(places) -> list[list[str]]:
    n, f = str(places.newsroom), str(places.frontdesk)
    return [
        ["git", "-C", n, "status", "--porcelain"],
        ["git", "-C", f, "status", "--porcelain"],
        ["git", "-C", n, "rev-parse", "--verify", "v2^{commit}"],
        ["git", "-C", f, "rev-parse", "--verify", "v2^{commit}"],
        ["git", "-C", n, "rev-parse", "HEAD"],
        ["git", "-C", f, "rev-parse", "HEAD"],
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

    def __call__(self, arguments: list[str]) -> str:
        at = len(self.calls)
        self.calls.append(arguments)
        if at == self.fail_at:
            raise release.StepFailed("it broke")
        if at in self.answers:
            return self.answers[at]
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
    finally:
        os.umask(before)


def _way_back(places, restore: bool) -> list[str]:
    n, f = str(places.newsroom), str(places.frontdesk)
    lines = [
        "To go back, type:",
        "systemctl --user stop aiportal-newsroom.timer aiportal-backup.timer",
        "# repeat the next two until each says inactive or failed",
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
            "# ONLY if the schema version changed: restore the backup now, before anything is started.",
            "# A -wal or -shm that is not there is no fault.",
            f"mv -i {DB} {DB}.replaced",
            f"mv -i {DB}-wal {DB}.replaced-wal",
            f"mv -i {DB}-shm {DB}.replaced-shm",
            f"cp {COPY} {DB}",
            f"chmod 660 {DB}",
            f"""python3 -c 'import sqlite3; sqlite3.connect("{DB}").execute("PRAGMA journal_mode = WAL")'""",
            "",
        ]
    return lines + [
        "systemctl --user daemon-reload",
        "sudo systemctl start aiportal-frontdesk.socket aiportal-frontdesk.service",
        "systemctl --user start aiportal-newsroom.timer aiportal-backup.timer",
    ]


def _printed_way_back(message: str) -> list[str]:
    lines = message.rstrip("\n").split("\n")
    return lines[lines.index("To go back, type:"):]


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

    def looking(arguments):
        now = os.umask(0)
        os.umask(now)
        seen.append(now)
        return run(arguments)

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


@pytest.mark.parametrize("at", range(STOP, 21))
def test_a_failure_from_the_stop_on_runs_nothing_more_and_says_how_to_go_back(monkeypatch, places, capsys, at):
    run = Recorder(places, fail_at=at)

    assert _main(monkeypatch, places, run, fetch=None) == 1

    assert run.calls == _expected(places)[:at + 1]
    message = capsys.readouterr().err
    lines = message.split("\n")
    assert f"failed: {shlex.join(_expected(places)[at])}" in lines
    assert f"former commits: newsroom {FORMER_N}, front desk {FORMER_F}" in lines
    assert (LOOK in lines, STOPPED in lines) == ((True, False) if at == STOP else (False, True))
    assert (f"backup: {COPY}" in lines) == (at > BACKUP)
    assert _printed_way_back(message) == _way_back(places, restore=at > BACKUP)


def test_backup_output_without_the_copys_path_fails_the_step(monkeypatch, places, capsys):
    run = Recorder(places, answers={BACKUP: "nothing to back up"})

    assert _main(monkeypatch, places, run) == 1

    assert run.calls == _expected(places)[:BACKUP + 1]
    message = capsys.readouterr().err
    assert "names no backup" in message and STOPPED in message.split("\n")
    assert _printed_way_back(message) == _way_back(places, restore=False)


@pytest.mark.parametrize("at", [19, 20])
def test_checkouts_that_are_not_both_at_the_commit_fail(monkeypatch, places, capsys, at):
    run = Recorder(places, answers={at: "d" * 40})

    assert _main(monkeypatch, places, run, fetch=None) == 1

    message = capsys.readouterr().err
    assert "d" * 40 in message and "are not both at" in message
    assert _printed_way_back(message) == _way_back(places, restore=True)


def _timed_out(url):
    raise release.StepFailed("cannot fetch: timed out")


@pytest.mark.parametrize(("fetch", "said"), [(lambda url: 502, "502"), (_timed_out, "timed out")])
def test_a_page_that_does_not_answer_200_fails(monkeypatch, places, capsys, fetch, said):
    assert _main(monkeypatch, places, Recorder(places), fetch) == 1

    captured = capsys.readouterr()
    assert said in captured.err
    assert "released" not in captured.out
    assert STOPPED not in captured.err  # they were started again before the page was asked for
    assert _printed_way_back(captured.err) == _way_back(places, restore=True)


@pytest.mark.parametrize("argv", [[], ["-h"], ["--force"], ["one", "two"]])
def test_anything_but_one_commit_is_refused_with_the_usage(monkeypatch, capsys, argv):
    monkeypatch.setattr(release, "release", None)  # it must not be reached

    assert release.main(argv) == 2
    assert capsys.readouterr().err.startswith("usage: ")


def test_the_real_places_are_these():
    assert release.PLACES == release.Places(
        newsroom=Path("~/.local/share/aiportal-runtime/newsroom"), frontdesk=Path("/opt/aiportal"),
        units=Path("/etc/systemd/system"), page="https://kirgoussios.com/about")


def test_the_home_folder_is_put_in_by_the_script(monkeypatch, places, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    home = release.Places(newsroom=Path("~/newsroom"), frontdesk=places.frontdesk, units=places.units,
                          page=places.page)
    run = Recorder(places)

    assert _main(monkeypatch, home, run) == 0
    assert run.calls == _expected(places)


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


def test_a_unit_that_never_rests_is_given_up_after_75_minutes():
    slept = []

    with pytest.raises(release.StepFailed, match="x.service"):
        release.wait_until_at_rest("x.service", lambda arguments: "activating", slept.append)

    assert set(slept) == {5}
    assert sum(slept) == 75 * 60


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


def test_run_names_the_command_its_exit_code_and_the_end_of_what_it_said():
    command = _python("import sys; sys.stderr.write('lost' + 'x' * 600 + ' the end'); sys.exit(3)")

    with pytest.raises(release.StepFailed) as raised:
        release.run(command)

    message = str(raised.value)
    start = f"{shlex.join(command)} exited with 3: "
    assert message.startswith(start)
    said = message.removeprefix(start)
    assert len(said) == 500 and said.endswith("x the end")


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
                                   ConnectionResetError("reset")])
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
