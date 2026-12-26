"""Take the public installation back: the old Caddyfile, the current database home, the old user service again.

Run as the owner: python3 -I ops/public/undo.py CADDYFILE_BACKUP
It may be run again: what stands in the way is kept under another name, never removed or written over.
Standard library only, so that it needs no environment of its own.
"""

import json
import os
import pwd
import shlex
import sqlite3
import sys
import tempfile
import time
import tomllib
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

# `python3 -I` leaves the script's own folder off the path. No cache folder is written into it either.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from release import (
    Interrupted,
    StepFailed,
    report,
    run,
    stop_on_hangup,
    wait_until_at_rest,
)

_TIMERS = ["aiportal-newsroom.timer", "aiportal-backup.timer"]
_SERVICES = ["aiportal-newsroom.service", "aiportal-backup.service"]
_FRONTDESK = ["aiportal-frontdesk.socket", "aiportal-frontdesk.service"]
# The user's own unit of the same name, which served the site before.
_OLD_FRONTDESK = "aiportal-frontdesk.service"
# What SQLite may put beside a database.
_COMPANIONS = ("-journal", "-wal", "-shm")


@dataclass(frozen=True)
class UndoPlaces:
    caddyfile: Path
    new_db: Path
    old_db: Path
    web_secret: Path
    owner_secret: Path
    owner_settings: Path
    newsroom: Path
    owner: str
    reports: Path


# The old database and the owner's secret are where the application's own defaults put them.
PLACES = UndoPlaces(caddyfile=Path("/etc/caddy/Caddyfile"), new_db=Path("/var/lib/aiportal/aiportal.db"),
                    old_db=Path("~/.local/share/aiportal/aiportal.db"),
                    web_secret=Path("/var/lib/aiportal-web/cookie.secret"),
                    owner_secret=Path("~/.config/aiportal/cookie.secret"),
                    owner_settings=Path("~/.config/aiportal/settings.toml"),
                    newsroom=Path("~/.local/share/aiportal-runtime/newsroom"), owner="",
                    reports=Path("~/.local/state/aiportal"))


def real_places() -> UndoPlaces:
    """The places of the account that runs the script."""
    home = {name: getattr(PLACES, name).expanduser()
            for name in ("old_db", "owner_secret", "owner_settings", "newsroom", "reports")}
    return replace(PLACES, owner=pwd.getpwuid(os.getuid()).pw_name, **home)


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def _left_suffix(path: Path, ends: tuple[str, ...] = ("",)) -> str:
    """A `.left-…` ending under which none of the names `path` + ending + end is taken."""
    stamp = _stamp()
    suffix, number = f".left-{stamp}", 1
    while any(os.path.lexists(f"{path}{suffix}{end}") for end in ends):
        number += 1
        suffix = f".left-{stamp}.{number}"
    return suffix


def _keep(old: Path) -> None:
    """Give the database at `old` and what stands beside it their `.left-…` names, one set that SQLite pairs.

    All links are made before the first name goes: a break leaves either the old names or the kept set whole.
    A link, unlike a rename, never writes over a file."""
    # The companions before the database: one left at the old name would be replayed into the next database there.
    ends = [end for end in (*_COMPANIONS, "") if os.path.lexists(f"{old}{end}")]
    if not ends:
        return
    # All four names must be free, also of files that are not here: SQLite would take such a one for this database's.
    kept = f"{old}{_left_suffix(old, ('', *_COMPANIONS))}"
    for end in ends:
        os.link(f"{old}{end}", f"{kept}{end}", follow_symlinks=False)
        print(f"kept {kept}{end}", flush=True)
    _sync(old.parent)  # the new names are on the disk before an old one goes
    for end in ends:
        Path(f"{old}{end}").unlink()


def _sync(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _read_only(path: Path) -> sqlite3.Connection:
    """It can neither write to the database nor create one."""
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, isolation_level=None)


def _rows(connection: sqlite3.Connection) -> dict[str, int]:
    names = [row[0] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite!_%' ESCAPE '!'")]
    quoted = {name: '"' + name.replace('"', '""') + '"' for name in names}
    return {name: connection.execute(f"SELECT count(*) FROM {quoted[name]}").fetchone()[0] for name in names}


def _version(connection: sqlite3.Connection) -> int:
    return connection.execute("PRAGMA user_version").fetchone()[0]


def _whole_pages(connection: sqlite3.Connection, path: Path) -> None:
    """`integrity_check` passes a file cut short in its last page, and a copy fills the missing bytes with zeros."""
    size = connection.execute("PRAGMA page_size").fetchone()[0]
    length = os.stat(path).st_size
    if length % size:
        raise StepFailed(f"database {path} is damaged: it is {length} bytes long, not whole pages of {size}")


def _copied(status: int, remaining: int, total: int) -> None:
    """Called when a step of the copy has run."""


def _problem(copy: sqlite3.Connection, version: int, counts: dict[str, int], partial: Path) -> str | None:
    """Why the copy cannot be trusted, or None."""
    found = [row[0] for row in copy.execute("PRAGMA integrity_check")]
    if found != ["ok"]:
        return "; ".join(found)[:500]
    if _version(copy) != version:
        return f"it has schema version {_version(copy)}, the database has {version}"
    # `integrity_check` can pass a file cut short in its last page.
    pages = copy.execute("PRAGMA page_count").fetchone()[0]
    size = copy.execute("PRAGMA page_size").fetchone()[0]
    length = os.stat(partial).st_size
    if length != pages * size:
        return f"it is {length} bytes long, its {pages} pages of {size} make {pages * size}"
    copied = _rows(copy)
    if copied != counts:
        return f"it has these rows per table: {copied}, the database has {counts}"
    return None


def _journal_mode(path: Path, mode: str) -> None:
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        now = db.execute(f"PRAGMA journal_mode = {mode}").fetchone()[0]
    if now != mode.lower():
        raise StepFailed(f"the copy stays in journal mode {now}")


def _copy(new: Path, partial: Path) -> dict[str, int]:
    """Fill `partial` with a checked copy in WAL mode, and give the rows of each table."""
    with closing(_read_only(new)) as source:
        _whole_pages(source, new)
        with closing(sqlite3.connect(partial, isolation_level=None)) as copy:
            # In one step, as in the application's backup: a write between steps would start the copy again.
            source.backup(copy, pages=-1, progress=_copied)
        version, counts = _version(source), _rows(source)
    # Checked as one file, and by a new connection: the one that wrote it answers from its memory.
    _journal_mode(partial, "DELETE")
    with closing(_read_only(partial)) as copy:
        problem = _problem(copy, version, counts, partial)
    if problem is not None:
        raise StepFailed(f"the copy failed the check: {problem}")
    _journal_mode(partial, "WAL")
    # Under its temporary name no companion may be left: its pages would be missing after the rename.
    if any(os.path.lexists(f"{partial}{end}") for end in _COMPANIONS):
        raise StepFailed(f"SQLite left a file beside {partial}")
    _sync(partial)
    return counts


def _remove(partial: Path) -> None:
    for end in ("", *_COMPANIONS):
        partial.with_name(partial.name + end).unlink(missing_ok=True)


def move_back(new: Path, old: Path) -> dict[str, int]:
    """Copy the database at `new` to `old` and give the rows per table. `new` is only read; what stands at
    `old` or beside it is kept under `.left-…` names, and only once the copy has passed the checks.

    What breaks after that carries `checked_copy`, the path of the finished copy, while it is still there."""
    if not new.is_file():
        raise StepFailed(f"there is no database at {new}")
    old.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # A name of its own, so that the file a killed run left does not stand in the way. Mode 600 from the start.
    descriptor, name = tempfile.mkstemp(dir=old.parent, prefix=f"{old.name}.", suffix=".partial")
    partial = Path(name)
    try:
        try:
            os.fchmod(descriptor, 0o600)
        finally:
            os.close(descriptor)
        counts = _copy(new, partial)
    except BaseException as error:
        _remove(partial)
        if isinstance(error, (OSError, sqlite3.Error, ValueError)):
            raise StepFailed(f"the copy of {new} failed: {error}") from error
        raise
    try:
        _keep(old)
        there = [f"{old}{end}" for end in _COMPANIONS if os.path.lexists(f"{old}{end}")]
        if there:
            raise StepFailed(f"{', '.join(there)} appeared again")
        os.link(partial, old)  # it fails if something took the name in the meantime
        partial.unlink()
        _sync(old.parent)
    except BaseException as error:
        if partial.exists():
            error.checked_copy = partial
        raise
    return counts


def _write_settings(path: Path, database: Path) -> None:
    """The owner's settings name `database` outright: without the file the program would use the one in /etc."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.")
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            os.fchmod(file.fileno(), 0o600)
            file.write(f"AIPORTAL_DB_FILE = {json.dumps(str(database), ensure_ascii=False)}\n")
            file.flush()
            os.fsync(file.fileno())
        if tomllib.loads(temporary.read_text(encoding="utf-8")) != {"AIPORTAL_DB_FILE": str(database)}:
            raise StepFailed(f"the new settings file does not name {database} when read back")
        if os.path.lexists(path):
            # Linked, not moved: there is a settings file at the place at every moment.
            kept = path.with_name(path.name + _left_suffix(path))
            os.link(path, kept)
            print(f"kept {kept}", flush=True)
        os.replace(temporary, path)
        _sync(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


def _keep_secret(secret: Path) -> None:
    """A copy and not a link: `install` may write into the same file."""
    try:
        content = secret.read_bytes()
    except FileNotFoundError:  # nothing there, or a link that points nowhere
        return
    kept = f"{secret}{_left_suffix(secret)}"
    descriptor = os.open(kept, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as file:
        os.fchmod(file.fileno(), 0o600)  # whatever the umask says
        file.write(content)
        file.flush()
        os.fsync(file.fileno())
    _sync(secret.parent)  # the new name is on the disk before the secret is written over
    print(f"kept {kept}", flush=True)


def _unit(places: UndoPlaces) -> Path:
    """The old front desk's unit, in the newsroom's checkout."""
    return places.newsroom / "ops" / "dev" / "aiportal-frontdesk.service"


def _check(caddy_backup: Path, places: UndoPlaces, run) -> None:
    """What the later steps need is there, before the first one changes anything."""
    if not places.new_db.is_file():
        raise StepFailed(f"there is no database at {places.new_db}")
    with closing(_read_only(places.new_db)) as db:
        # An empty file opens too: the newsroom would build a new database in it, without a word.
        if _version(db) == 0:
            raise StepFailed(f"database {places.new_db} has schema version 0; there is nothing to move")
        # A file cut short opens too, and the copy would find it out only when everything has stopped.
        found = [row[0] for row in db.execute("PRAGMA integrity_check")]
        if found != ["ok"]:
            raise StepFailed(f"database {places.new_db} is damaged: {'; '.join(found)[:500]}")
        _whole_pages(db, places.new_db)
    if not caddy_backup.is_file():
        raise StepFailed(f"there is no Caddyfile backup at {caddy_backup}")
    if not places.newsroom.is_dir():
        raise StepFailed(f"there is no checkout at {places.newsroom}")
    if not _unit(places).is_file():
        raise StepFailed(f"there is no unit at {_unit(places)}")
    run(["sudo", "test", "-f", str(places.web_secret)])


def _steps(caddy_backup: Path, places: UndoPlaces, run, sleep) -> list:
    """Each step's description and what does it, in order."""

    def command(*arguments: str):
        return shlex.join(arguments), lambda: run(list(arguments))

    def rest(unit: str):
        return f"wait until {unit} is at rest", lambda: wait_until_at_rest(unit, run, sleep)

    def stop_old_frontdesk() -> None:
        # From an earlier run it may be serving the database that is about to be moved away.
        state = run(["systemctl", "--user", "show", _OLD_FRONTDESK, "-p", "ActiveState", "--value"])
        if state not in ("inactive", "failed"):
            run(["systemctl", "--user", "stop", _OLD_FRONTDESK])  # fails for a unit that is not loaded

    def move() -> None:
        counts = move_back(places.new_db, places.old_db)
        print(f"copied, rows per table: {counts}", flush=True)

    unit = _unit(places)
    return [
        ((f"check that {places.new_db} opens and that {caddy_backup}, {places.newsroom}, {unit} and "
          f"{places.web_secret} exist"), lambda: _check(caddy_backup, places, run)),
        command("sudo", "-u", "caddy", "caddy", "validate", "--adapter", "caddyfile", "--config", str(caddy_backup)),
        command("sudo", "install", "-o", "root", "-g", "root", "-m", "644", str(caddy_backup), str(places.caddyfile)),
        command("sudo", "systemctl", "reload", "caddy"),
        command("systemctl", "--user", "stop", *_TIMERS),
        *[rest(service) for service in _SERVICES],
        command("sudo", "systemctl", "disable", "--now", *_FRONTDESK),
        (f"stop {_OLD_FRONTDESK} of the user, if it is running", stop_old_frontdesk),
        (f"copy {places.new_db} to {places.old_db}, keeping what is there under a .left- name", move),
        (f"keep a copy of {places.owner_secret} under a .left- name, if it is there",
         lambda: _keep_secret(places.owner_secret)),
        command("sudo", "install", "-o", places.owner, "-g", places.owner, "-m", "600", str(places.web_secret),
                str(places.owner_secret)),
        (f"write {places.owner_settings} naming {places.old_db}, keeping the present file under a .left- name",
         lambda: _write_settings(places.owner_settings, places.old_db)),
        command("systemctl", "--user", "daemon-reload"),
        # By its path: disabling a linked unit removed the link too.
        command("systemctl", "--user", "enable", "--now", str(unit)),
        command("systemctl", "--user", "start", *_TIMERS),
    ]


def _report(steps: list, at: int, why: str, places: UndoPlaces, error: BaseException) -> str:
    def listed(part: list) -> list[str]:
        return [f"  {description}" for description, _ in part] or ["  nothing"]

    new = (f"the new database is still at {places.new_db}, unchanged" if places.new_db.is_file()
           else f"there is no database at {places.new_db}")
    old = []
    if steps[at][1].__name__ == "move":  # the old place may be between two databases
        old.append(f"now at {places.old_db}: {'a database' if places.old_db.is_file() else 'nothing'}")
        if hasattr(error, "checked_copy"):
            old.append(f"a finished, checked copy lies at {error.checked_copy}")
        old.append(f"do not start {_OLD_FRONTDESK} before this script has run again to its end")
    return "\n".join([f"failed: {steps[at][0]}", why, *old, "done:", *listed(steps[:at]),
                      "not done:", *listed(steps[at + 1:]), new])


def undo(caddy_backup: Path, places: UndoPlaces, run, sleep) -> None:
    steps = _steps(caddy_backup, places, run, sleep)
    for at, (description, action) in enumerate(steps):
        try:
            print(description, flush=True)
            action()
        except KeyboardInterrupt as error:
            raise Interrupted(_report(steps, at, "interrupted", places, error)) from None
        except Exception as error:  # whatever it is, the owner must hear how far this came
            raise StepFailed(_report(steps, at, str(error), places, error)) from error


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0].startswith("-"):
        print("usage: python3 -I ops/public/undo.py CADDYFILE_BACKUP", file=sys.stderr)
        return 2
    # As in a release: a shell set up for a scratch database is not the one to move the live one from.
    names = sorted(name for name in os.environ if name.startswith("AIPORTAL_"))
    if names:
        print(f"refused: this shell sets {', '.join(names)}; unset them\nnothing was changed", file=sys.stderr)
        return 1
    if os.getuid() == 0:
        print("refused: run this as the owner, not as root\nnothing was changed", file=sys.stderr)
        return 1
    caddy_backup = Path(argv[0])
    try:
        places = real_places()
        print("These steps will run, in this order:")
        for number, (description, _) in enumerate(_steps(caddy_backup, places, run, time.sleep), 1):
            print(f"{number:2}. {description}")
        if places.old_db.is_file():
            print(f"{places.old_db} holds a database. It will be kept under a .left- name and replaced by a copy of "
                  f"{places.new_db}.\nVotes given since an earlier undo would be only in the kept file.")
        try:
            answer = input("Type undo to go on: ")
        except EOFError:
            answer = ""
        except KeyboardInterrupt:
            print("\ninterrupted\nnothing was changed", file=sys.stderr)
            return 130
        if answer != "undo":
            print("nothing was changed", file=sys.stderr)
            return 1
        stop_on_hangup()
        undo(caddy_backup, places, run, time.sleep)
    except Interrupted as error:
        report(str(error), places.reports, "undo")
        return 130
    except StepFailed as error:
        report(str(error), places.reports, "undo")
        return 1
    print("undone")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
