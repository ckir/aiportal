"""Roll a release out to the public site: both running copies to one commit, or stop and say how to go back.

Run as the owner, from the working repository: python3 -I ops/public/release.py COMMIT
Standard library only, so that it needs no environment of its own.
"""

import http.client
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
import tomllib
import unicodedata
import urllib.error
import urllib.request
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

# The same path as in settings-owner.toml; only the printed way back names it.
DATABASE = "/var/lib/aiportal/aiportal.db"

_TIMERS = ["aiportal-newsroom.timer", "aiportal-backup.timer"]
_SERVICES = ["aiportal-newsroom.service", "aiportal-backup.service"]
_FRONTDESK = ["aiportal-frontdesk.socket", "aiportal-frontdesk.service"]
_BACKED_UP = "backed up to "
# Prints the schema version of each file named after it, and can neither write to one nor create it.
_VERSIONS = ('import pathlib, sqlite3, sys; [print(sqlite3.connect(pathlib.Path(path).as_uri() + "?mode=ro", uri=True)'
             '.execute("PRAGMA user_version").fetchone()[0]) for path in sys.argv[1:]]')
# A command that hangs would leave the site stopped and nothing said.
_RUN_SECONDS = 10 * 60
# the newsroom's longest firing is 70 minutes
_REST_SECONDS = 75 * 60
# The rules for the operator's file, as in src/aiportal/frontdesk/operator.py, which this script cannot import;
# test_the_script_and_the_program_refuse_the_same_files holds the two together.
_OPERATOR_KEYS = ("name", "name_el", "address", "address_el", "email", "host", "host_el")
_LONGEST = 200
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_PLAIN_KEY = re.compile(r"[A-Za-z0-9_-]{1,40}")
_EXAMPLES = ("example", "παραδειγμα")


class StepFailed(Exception):
    """A step that did not do its work: nothing after it may run."""


class Interrupted(StepFailed):
    """Ctrl-C or a hang-up during a release: the message says what a failed step's would."""


@dataclass(frozen=True)
class Places:
    newsroom: Path
    frontdesk: Path
    units: Path
    page: str
    reports: Path
    operator: Path


PLACES = Places(newsroom=Path("~/.local/share/aiportal-runtime/newsroom"), frontdesk=Path("/opt/aiportal"),
                units=Path("/etc/systemd/system"), page="https://kirgoussios.com/about",
                reports=Path("~/.local/state/aiportal"), operator=Path("/etc/aiportal/operator.toml"))


def stop_on_hangup() -> None:
    """A closed terminal or a stop from outside is an interruption, and is reported as one."""
    numbers = (signal.SIGHUP, signal.SIGTERM)

    def interrupt(*args):
        for number in numbers:  # a second one would cut the report short
            signal.signal(number, signal.SIG_IGN)
        raise KeyboardInterrupt

    for number in numbers:
        signal.signal(number, interrupt)


def report(message: str, folder: Path, name: str) -> None:
    """Write the message to a new file, then print it: after a closed terminal the file is all there is."""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        path, number = folder / f"{name}-{stamp}.txt", 1
        while True:
            try:
                descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                break
            except FileExistsError:
                number += 1
                path = folder / f"{name}-{stamp}.txt.{number}"
        with os.fdopen(descriptor, "w", encoding="utf-8", errors="backslashreplace") as file:
            os.fchmod(file.fileno(), 0o600)  # whatever the umask says
            file.write(f"{message}\n")
        where = f"this report is also in {path}"
    except (OSError, ValueError) as error:
        where = f"this report could not be written to a file: {error}"
    for line in (message, where):
        with suppress(OSError, ValueError):
            print(line, file=sys.stderr, flush=True)


def run(arguments: list[str], *, raw: bool = False) -> str | bytes:
    """The command's standard output, stripped; with `raw` its bytes as they are. No shell reads the arguments.

    An error holds what the command said on standard error, never its output."""
    command = shlex.join(arguments)
    try:
        done = subprocess.run(arguments, stdin=subprocess.DEVNULL, capture_output=True, check=False,
                              timeout=_RUN_SECONDS, **({} if raw else {"text": True, "errors": "replace"}))
    except subprocess.TimeoutExpired as error:
        error.output = error.stderr = None  # what was written so far would go on with the chained error
        # `sudo`'s own child, or a child of the command, can outlive the one that was killed.
        raise StepFailed(f"{command} did not end within 10 minutes; it may still be running") from error
    except OSError as error:
        raise StepFailed(f"{command} exited with 127: {error}") from error  # as a shell would number it
    if done.returncode != 0:
        said = done.stderr.decode("utf-8", errors="replace") if raw else done.stderr
        raise StepFailed(f"{command} exited with {done.returncode}: {said.strip()[-500:]}")
    return done.stdout if raw else done.stdout.strip()


def _is_example(value: str) -> bool:
    """Whatever the case and the accents, which Greek capitals often leave out."""
    letters = unicodedata.normalize("NFKD", value).casefold()
    plain = "".join(letter for letter in letters if not unicodedata.combining(letter))
    return any(example in plain for example in _EXAMPLES)


def check_operator(content: bytes, path: Path) -> None:
    """Refuse a file of the operator's details on which the public front desk would not start.

    The message names the file and the key, never a value or other text of the file."""
    # Raised after the `try`: inside `except` the new error would keep the old one, which quotes the file.
    values = None
    with suppress(ValueError, RecursionError):  # bad TOML, bad UTF-8, and lists in lists without end
        values = tomllib.loads(content.decode("utf-8"))
    if values is None:
        raise StepFailed(f"{path} is not valid TOML in UTF-8")

    for key in _OPERATOR_KEYS:
        if key not in values:
            raise StepFailed(f"{path}: {key} is missing")
    for key in values:
        if key not in _OPERATOR_KEYS:
            # Anything else may be a detail that stands where a key belongs.
            if not _PLAIN_KEY.fullmatch(key):
                raise StepFailed(f"{path}: a key that is no plain word is not known")
            raise StepFailed(f"{path}: {key} is not a known key")
    for key in _OPERATOR_KEYS:
        value = values[key]
        if not isinstance(value, str) or not value.strip():
            raise StepFailed(f"{path}: {key} must be a text that is not blank")
        if not value.isprintable():
            raise StepFailed(f"{path}: {key} must be one line of printable characters")
        if len(value) > _LONGEST:
            raise StepFailed(f"{path}: {key} must be at most {_LONGEST} characters")
        if key == "email" and not _EMAIL.fullmatch(value):
            raise StepFailed(f"{path}: {key} must be an e-mail address")
        if _is_example(value):
            raise StepFailed(f"{path}: {key} is still an example")


def wait_until_at_rest(unit: str, run, sleep) -> None:
    """Return when the unit is doing nothing: a firing that is under way is left to finish."""
    waited = 0
    while True:
        state = run(["systemctl", "--user", "show", unit, "-p", "ActiveState", "--value"])
        if state in ("inactive", "failed"):
            return
        if waited >= _REST_SECONDS:
            raise StepFailed(f"{unit} is still {state} after 75 minutes")
        sleep(5)
        waited += 5


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # the status of the page that was asked for is the answer


def fetch(url: str) -> int:
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(url, timeout=15) as response:
            return response.status
    except urllib.error.HTTPError as error:  # an answer, so before the errors that are none
        return error.code
    except (OSError, http.client.HTTPException) as error:
        raise StepFailed(f"cannot fetch {url}: {error}") from error


def _checkout(path: str, commit: str) -> list[str]:
    return ["git", "-C", path, "checkout", "--quiet", "--detach", commit]


def _sync(path: str) -> list[str]:
    return ["uv", "sync", "--locked", "--python", "/usr/bin/python3.14", "--project", path]


def _way_back(checkouts: list[str], former: list[str], backup: str | None) -> list[str]:
    """Commands for the owner to type. The script runs none of them."""
    # Stopped first: a restart is what loads the former code, and nothing may hold a database being restored.
    # The owner's own umask could leave the files of the former commit unreadable for the front desk's account.
    lines = ["To go back, type:", "umask 022", shlex.join(["systemctl", "--user", "stop", *_TIMERS]),
             "## repeat the next two until each says inactive or failed"]
    lines += [shlex.join(["systemctl", "--user", "show", unit, "-p", "ActiveState", "--value"]) for unit in _SERVICES]
    commands = [["sudo", "systemctl", "stop", *_FRONTDESK]]
    commands += [_checkout(path, commit) for path, commit in zip(checkouts, former)]
    commands += [_sync(path) for path in checkouts]
    lines += map(shlex.join, commands)
    if backup is not None:
        database = shlex.quote(DATABASE)
        wal = (f'import sqlite3; print(sqlite3.connect("{DATABASE}")'
               '.execute("PRAGMA journal_mode = WAL").fetchone()[0])')
        # A -journal or -wal left beside the restored file would be replayed into it.
        restore = [shlex.join(["mv", "-i", DATABASE + end, f"{DATABASE}.replaced{end}"])
                   for end in ("-journal", "-wal", "-shm", "")]
        # `cp` into the folder, so that the copy takes the folder's group; `mv` or `cp -p` would keep the old one.
        restore += [f"cp {shlex.quote(backup)} {database}", f"chmod 660 {database}", f"python3 -c '{wal}'"]
        # The files and not the commits: after a second try of a release the former commit may be the new one.
        # A line that begins `# ` is a command of the restore, one that begins `## ` is prose: pasting the whole way
        # back leaves the live database alone. The prose holds nothing that a shell which does not skip comments
        # would act on.
        differ = ("## Restore of the database, ONLY if the two numbers differ: run the lines that begin with a single "
                  "hash, without it.")
        started = ("## If the front desk and the timers were started already, first type again the lines above that "
                   "stop the timers and the front desk, and wait until both services are at rest. After the restore, "
                   "type the start lines again.")
        numbers = "## The two numbers below are schema versions: first of the live database, then of the backup."
        lines += ["", numbers,
                  shlex.join(["python3", "-c", _VERSIONS, DATABASE, backup]),
                  differ, started,
                  "## A -journal, -wal or -shm that is not there is no fault. The last line must print wal.",
                  *[f"# {line}" for line in restore],
                  "## End of the restore.", ""]
    commands = [["systemctl", "--user", "daemon-reload"], ["sudo", "systemctl", "start", *_FRONTDESK],
                ["systemctl", "--user", "start", *_TIMERS]]
    return lines + [shlex.join(command) for command in commands]


def _warn_of_other_units(places: Places) -> None:
    for name in _FRONTDESK:
        installed, shipped = places.units / name, places.frontdesk / "ops" / "public" / name
        try:
            same = installed.read_bytes() == shipped.read_bytes()
        except OSError:
            same = False
        if not same:
            print(f"warning: {installed} differs from {shipped}; a release does not install units", file=sys.stderr)


def release(commit: str, places: Places, run, sleep, fetch) -> None:
    checkouts = [str(places.newsroom), str(places.frontdesk)]
    newsroom = checkouts[0]
    aiportal = f"{newsroom}/.venv/bin/aiportal"

    try:
        print("checking both checkouts and the commit", flush=True)
        if shutil.which("uv") is None:
            raise StepFailed("uv is not on the PATH")
        for path in checkouts:
            if run(["git", "-C", path, "status", "--porcelain"]):
                raise StepFailed(f"{path} has changes")
        full, other = [run(["git", "-C", path, "rev-parse", "--verify", f"{commit}^{{commit}}"]) for path in checkouts]
        # A branch name may stand elsewhere in each checkout, and only one of the two is checked out below.
        if full != other:
            raise StepFailed(f"{commit} is not the same commit in both checkouts: {full} and {other}; give its id")
        former = [run(["git", "-C", path, "rev-parse", "HEAD"]) for path in checkouts]
        print("checking the operator's details", flush=True)
        # As the front desk's account, which must be able to read it.
        # The bytes as they are: decoded and stripped, a file the front desk refuses could pass.
        check_operator(run(["sudo", "-u", "aiportal-web", "cat", str(places.operator)], raw=True), places.operator)
    except (StepFailed, OSError) as error:  # OSError: progress that cannot be printed
        raise StepFailed(f"{error}\nnothing was stopped") from error
    except KeyboardInterrupt:
        raise Interrupted("interrupted\nnothing was stopped") from None

    unknown = "look at the timers: systemctl --user list-timers 'aiportal*'"
    doing, backup, timers = "stopping the newsroom and backup timers", None, unknown

    def step(arguments: list[str]) -> str:
        nonlocal doing
        doing = shlex.join(arguments)
        return run(arguments)

    def say(line: str) -> None:
        print(line, flush=True)

    try:
        say("stopping the newsroom and backup timers")
        step(["systemctl", "--user", "stop", *_TIMERS])
        timers = "the newsroom and backup timers are stopped"
        for unit in _SERVICES:
            say(f"waiting until {unit} is at rest")
            wait_until_at_rest(unit, step, sleep)
        say("stopping the front desk")
        step(["sudo", "systemctl", "stop", *_FRONTDESK])
        say("backing up the database")
        output = step([aiportal, "db-backup"])
        backup = next((line.partition(_BACKED_UP)[2] for line in output.splitlines() if _BACKED_UP in line), None)
        if not backup:
            raise StepFailed(f"the output names no backup: {output[-500:]}")
        for path in checkouts:
            say(f"checking out {full} in {path}")
            step(_checkout(path, full))
        for path in checkouts:
            say(f"synchronising the environment of {path}")
            step(_sync(path))
        say("upgrading the database")
        step([aiportal, "db-upgrade"])
        say("starting the front desk")
        step(["systemctl", "--user", "daemon-reload"])
        step(["sudo", "systemctl", "start", *_FRONTDESK])
        say("starting the timers")
        timers = unknown  # a start that fails may have started one of them
        step(["systemctl", "--user", "start", *_TIMERS])
        timers = "the newsroom and backup timers were started again"
        say("comparing the commits")
        heads = [step(["git", "-C", path, "rev-parse", "HEAD"]) for path in checkouts]
        doing = "comparing the commits"  # from here a failure is no command's
        if heads != [full, full]:
            raise StepFailed(f"the checkouts are not both at {full}: {heads[0]} and {heads[1]}")
        say(f"fetching {places.page}")
        doing = f"fetching {places.page}"
        status = fetch(places.page)
        if status != 200:
            raise StepFailed(f"{places.page} answered {status}")
        doing = "comparing the installed units"
        # The release stands: that these two cannot be printed must not call it failed.
        with suppress(OSError):
            _warn_of_other_units(places)
        with suppress(OSError):
            say(f"released {full}")
    except (StepFailed, OSError, KeyboardInterrupt) as error:  # OSError: progress that cannot be printed
        stopped_by_hand = isinstance(error, KeyboardInterrupt)
        backup = backup or None  # an empty path names nothing
        lines = [f"failed: {doing}", "interrupted" if stopped_by_hand else str(error), timers,
                 f"former commits: newsroom {former[0]}, front desk {former[1]}"]
        # After a second failure the former commit may be the one that failed first, and the backup one of the
        # upgraded database, which the last good commit refuses. Said always: the script cannot tell.
        lines.append("note: if a release before this one failed too and was not taken back, go back by the report of "
                     "the first that failed: it names the commit that last worked, and its backup is from before the "
                     "upgrade")
        if backup:
            lines.append(f"backup: {backup}")
        message = "\n".join([*lines, *_way_back(checkouts, former, backup)])
        raise (Interrupted if stopped_by_hand else StepFailed)(message) from error


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0].startswith("-"):
        print("usage: python3 -I ops/public/release.py COMMIT", file=sys.stderr)
        return 2
    # They win over the settings file: the backup and the upgrade could work on a scratch database, whose copy
    # the way back would then have the owner put over the live one. Names only: a value may be a secret.
    names = sorted(name for name in os.environ if name.startswith("AIPORTAL_"))
    if names:
        print(f"refused: this shell sets {', '.join(names)}; unset them\nnothing was stopped", file=sys.stderr)
        return 1
    # The front desk's account must be able to read /opt/aiportal, whatever shell this was started from.
    os.umask(0o022)
    places = Places(newsroom=PLACES.newsroom.expanduser(), frontdesk=PLACES.frontdesk.expanduser(),
                    units=PLACES.units, page=PLACES.page, reports=PLACES.reports.expanduser(),
                    operator=PLACES.operator)
    stop_on_hangup()
    try:
        release(argv[0], places, run, time.sleep, fetch)
    except Interrupted as error:
        report(str(error), places.reports, "release")
        return 130
    except StepFailed as error:
        report(str(error), places.reports, "release")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
