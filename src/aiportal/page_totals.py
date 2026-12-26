"""Page totals: how many pages were answered each UTC day, by kind of page. Days, kinds and numbers,
and nothing about any reader. The server counts; the `readers` command only reads."""

import json
import logging
import os
import threading
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

Totals = dict[str, dict[str, int]]

KINDS = ("home", "arena", "matchup", "interviews", "interview", "question", "models", "model", "about", "feed")
_MODE = 0o640  # the command runs under the owner's account: it reads by the folder's access rule

_LOG = logging.getLogger("aiportal.frontdesk")


def totals_file(db_file: Path) -> Path:
    # The database's folder is the one place the server and the command are both pointed at.
    return db_file.with_name("page-totals.json")


class TotalsError(Exception):
    """The file was read and does not hold page totals."""


def _has_the_shape(totals: object) -> bool:
    if not isinstance(totals, dict):
        return False
    for day, kinds in totals.items():
        # Written one way only: `fromisoformat` also reads "20261225" and "2026-W52-5", second names for a day.
        if date.fromisoformat(day).isoformat() != day or not isinstance(kinds, dict):
            return False  # what is no date at all raises ValueError instead
        # Not `isinstance`: `true` is an int to it.
        if not all(kind in KINDS and type(number) is int and number >= 0 for kind, number in kinds.items()):
            return False
    return True


def read_totals(path: Path) -> Totals:
    """{} when there is no file. An `OSError` other than that is let through."""
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return {}
    try:
        totals = json.loads(data.decode("utf-8"))
        good = _has_the_shape(totals)
    except (ValueError, RecursionError):  # not text, not JSON, nested too deep, no date
        good = False
    if not good:
        raise TotalsError(f"{path} does not hold page totals")
    return totals


def _warn(path: Path, error: Exception) -> None:
    _LOG.warning("%s: %s", path, type(error).__name__)


class PageTotals:
    """The counts in memory, written to `path` at most once an interval and on `flush`.

    A file that cannot be read or written is reported, not raised: counting must not fail a page or stop
    the server."""

    def __init__(self, path: Path, clock: Callable[[], datetime],
                 interval: timedelta = timedelta(seconds=60)) -> None:
        self._path = path
        self._clock = clock
        self._interval = interval
        # Held through a write as well: two writers would share the temporary file's name.
        self._lock = threading.Lock()
        self._counts: Totals = {}
        self._unwritten = False
        self._writable = True  # false once there is a file that must not be replaced
        self._attempted = clock()
        try:
            self._counts = read_totals(path)
        except TotalsError as error:
            self._move_aside(error)
        except OSError as error:
            self._writable = False
            _warn(path, error)

    def _move_aside(self, why: TotalsError) -> None:
        stamp = self._attempted.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
        aside = self._path.with_name(f"{self._path.name}.unreadable-{stamp}")
        try:
            if aside.exists():  # a rename would replace what was kept a moment ago
                raise FileExistsError
            self._path.rename(aside)
        except OSError as error:
            self._writable = False
            _warn(self._path, error)
        else:
            _warn(self._path, why)

    def count(self, kind: str) -> None:
        try:
            with self._lock:
                now = self._clock()
                kinds = self._counts.setdefault(now.astimezone(UTC).date().isoformat(), {})
                kinds[kind] = kinds.get(kind, 0) + 1
                self._unwritten = True
                if now - self._attempted >= self._interval:
                    self._write(now)
        except Exception as error:  # noqa: BLE001 - whatever it is, the reader's page comes first
            _warn(self._path, error)

    def flush(self) -> None:
        with self._lock:
            if self._unwritten:
                self._write(self._clock())

    def snapshot(self) -> Totals:
        with self._lock:
            return {day: dict(kinds) for day, kinds in self._counts.items()}

    def _write(self, now: datetime) -> None:
        """With the lock held. The file is replaced whole, so no one reads half of it."""
        if not self._writable:
            return
        self._attempted = now  # also when it fails: the next attempt is an interval later
        temporary = self._path.with_name(f"{self._path.name}.tmp")
        try:
            descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, _MODE)
            with os.fdopen(descriptor, "w", encoding="utf-8") as file:
                os.fchmod(descriptor, _MODE)  # whatever the umask, or a file left by a crash, says
                json.dump(self._counts, file)
            os.replace(temporary, self._path)
        except (OSError, ValueError) as error:  # ValueError: a number too long to print
            with suppress(OSError):
                temporary.unlink()
            _warn(self._path, error)
        else:
            self._unwritten = False
