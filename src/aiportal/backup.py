"""Copies of the database, checked before they get their name.

The database holds the readers' votes and the models' texts, which cannot be made again.
"""

import fcntl
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from fnmatch import fnmatchcase
from pathlib import Path

from aiportal.db import error_text, open_db_readonly

# The names this program gives its copies; nothing else in the folder is ever removed.
_COPIES = "aiportal-????????T??????Z.db"
_PARTIAL = ".partial"
# What SQLite may put beside a file it is writing.
_COMPANIONS = ("", "-journal", "-wal", "-shm")
# The most characters of an error of the check.
_MESSAGE_LIMIT = 500


class BackupError(Exception):
    """No backup was made."""


def _problem(copy: sqlite3.Connection, version: int, path: Path) -> str | None:
    """Why the copy cannot be trusted, or None."""
    found = [row[0] for row in copy.execute("PRAGMA integrity_check")]
    if found != ["ok"]:
        # SQLite's report may run over several lines; the error is one.
        return "; ".join(line for row in found for line in row.splitlines())
    copied = copy.execute("PRAGMA user_version").fetchone()[0]
    if copied != version:
        return f"it has schema version {copied}, the database has {version}"
    # `integrity_check` can pass a file cut short in its last page.
    pages = copy.execute("PRAGMA page_count").fetchone()[0]
    size = copy.execute("PRAGMA page_size").fetchone()[0]
    # Not the path SQLite knows: it cannot give one whose folder has a name that is not UTF-8.
    length = os.stat(path).st_size
    if length != pages * size:
        return f"it is {length} bytes long, its {pages} pages of {size} make {pages * size}"
    return None


def _check_failed(detail: str) -> BackupError:
    """One short printable line: what SQLite says of a damaged file may hold any character, at any length."""
    message = f"the copy failed the check: {detail}"
    return BackupError("".join(c if c.isprintable() else " " for c in message)[:_MESSAGE_LIMIT])


def _copied(status: int, remaining: int, total: int) -> None:
    """Called when a step of the copy has run."""


def _remove(partial: Path) -> None:
    for suffix in _COMPANIONS:
        partial.with_name(partial.name + suffix).unlink(missing_ok=True)


def _remove_leftovers(folder: Path) -> None:
    for path in folder.iterdir():
        if any(fnmatchcase(path.name, _COPIES + _PARTIAL + suffix) for suffix in _COMPANIONS):
            path.unlink()


def _copy(source: sqlite3.Connection, partial: Path, version: int) -> None:
    # Made here, not by SQLite: the copy is private from its first byte, whatever the umask.
    descriptor = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.fchmod(descriptor, 0o600)
    finally:
        os.close(descriptor)
    with closing(sqlite3.connect(partial, isolation_level=None)) as copy:
        # In one step: a write between steps starts the copy again, so under steady votes it would never end.
        # In WAL mode the step holds up no writer.
        source.backup(copy, pages=-1, progress=_copied)
        # The copy takes over the source's WAL mode, in which a database is more than one file.
        mode = copy.execute("PRAGMA journal_mode = DELETE").fetchone()[0]
        if mode != "delete":
            raise BackupError(f"the copy stays in journal mode {mode}")
    # A new connection: the one that wrote the copy answers from its memory, and passes a damaged file.
    try:
        with closing(sqlite3.connect(f"{partial.resolve().as_uri()}?mode=ro", uri=True, isolation_level=None)) as copy:
            problem = _problem(copy, version, partial)
    except (sqlite3.Error, UnicodeDecodeError) as error:  # the latter from a damaged schema
        # Said of the copy: SQLite's own words would read as if the database were damaged.
        raise _check_failed(error_text(error)) from error
    if problem is not None:
        raise _check_failed(problem)


def _prune(folder: Path, newest: Path, keep: int) -> None:
    copies = sorted(
        (path for path in folder.iterdir()
         if fnmatchcase(path.name, _COPIES) and path.is_file() and not path.is_symlink()),
        key=lambda path: path.name,
    )
    for path in copies[:-keep]:
        # After the clock has been set back, the copy just made can have the oldest name.
        if path != newest:
            path.unlink()


def run(db_file: Path, folder: Path, now: datetime, keep: int = 14) -> Path:
    """Copies the database into `folder` and returns the copy's path; only the newest `keep` stay."""
    if now.utcoffset() is None:
        raise ValueError("a time without an offset cannot name a backup")
    # A copy needs no table by name. A release that stopped before the upgrade starts again with one.
    with closing(open_db_readonly(db_file, older=True)) as source:
        version = source.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            raise BackupError(f"database {db_file} has schema version 0; there is nothing to back up")
        # A file cut short: `integrity_check` passes it, and the copy fills what is missing with zeros.
        size = source.execute("PRAGMA page_size").fetchone()[0]
        length = os.stat(db_file).st_size
        if length % size:
            raise BackupError(f"database {db_file} is damaged: it is {length} bytes long, not whole pages of {size}")
        try:
            folder.mkdir(mode=0o700, parents=True)
        except FileExistsError:
            pass
        else:
            folder.chmod(0o700)  # the umask may have taken some of it away
        # The folder itself is the lock: it needs no file of its own.
        held = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
        try:
            if os.fstat(held).st_mode & 0o022:
                raise BackupError(f"backup folder {folder} can be written by group or others; run chmod go-w")
            try:
                fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise BackupError("a backup is in progress") from None
            # Only with the lock held: without it, this could be another run's copy being written.
            _remove_leftovers(folder)
            final = folder / f"aiportal-{now.astimezone(UTC):%Y%m%dT%H%M%S}Z.db"
            if os.path.lexists(final):
                raise BackupError(f"backup {final} already exists")
            partial = final.with_name(final.name + _PARTIAL)
            try:
                _copy(source, partial, version)
            except BaseException as error:
                # `_copy` has closed the copy by now.
                source.close()
                _remove(partial)
                if isinstance(error, (OSError, sqlite3.Error)):
                    raise BackupError(f"the copy of {db_file} failed: {error_text(error)}") from error
                raise
            source.close()
            os.rename(partial, final)
            # The new name must be on the disk before an older copy goes.
            os.fsync(held)
            _prune(folder, final, keep)
        finally:
            os.close(held)
    return final
