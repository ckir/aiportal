"""The newsroom database: its schema, its time format and its transactions."""

import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

SCHEMA_VERSION = 2

_LOCK_WAIT_S = 5.0
_LOCK_PAUSE_S = 0.05

_TIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"

# One transaction with the version inside it: a killed run leaves a whole schema or none.
_SCHEMA = f"""
BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS edition (
    id INTEGER PRIMARY KEY,
    day TEXT NOT NULL UNIQUE,
    started_at TEXT NOT NULL,
    deadline_at TEXT NOT NULL,
    closed_at TEXT,
    planned_by TEXT NOT NULL,
    calls_used INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS matchup (
    id INTEGER PRIMARY KEY,
    edition_id INTEGER NOT NULL REFERENCES edition,
    kind TEXT NOT NULL CHECK (kind = 'prompt'),
    prompt_id TEXT NOT NULL,
    prompt_text TEXT NOT NULL,
    instructions TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('open', 'published', 'returned')),
    published_at TEXT,
    voting_closes_at TEXT,
    range_salt TEXT,
    range_v4_bits INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS matchup_edition_kind ON matchup (edition_id, kind);

CREATE TABLE IF NOT EXISTS assignment (
    id INTEGER PRIMARY KEY,
    matchup_id INTEGER NOT NULL REFERENCES matchup,
    slot INTEGER NOT NULL,
    editor_id TEXT NOT NULL,
    family TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('pending', 'waiting', 'delivered', 'failed', 'cancelled')),
    retry_at TEXT,
    repeats INTEGER NOT NULL DEFAULT 0,
    replaces INTEGER REFERENCES assignment
);
CREATE UNIQUE INDEX IF NOT EXISTS assignment_live_slot ON assignment (matchup_id, slot)
    WHERE state NOT IN ('failed', 'cancelled');
CREATE UNIQUE INDEX IF NOT EXISTS assignment_matchup_editor ON assignment (matchup_id, editor_id);

CREATE TABLE IF NOT EXISTS attempt (
    id INTEGER PRIMARY KEY,
    assignment_id INTEGER REFERENCES assignment,
    edition_id INTEGER REFERENCES edition,
    editor_id TEXT NOT NULL,
    purpose TEXT NOT NULL,
    started_at TEXT NOT NULL,
    outcome TEXT,
    status_code INTEGER,
    finish_reason TEXT,
    routed_via TEXT,
    fallback_trail TEXT,
    retry_at TEXT,
    duration_s REAL,
    check_codes TEXT,
    accepted INTEGER
);

CREATE TABLE IF NOT EXISTS entry (
    id INTEGER PRIMARY KEY,
    matchup_id INTEGER NOT NULL REFERENCES matchup,
    assignment_id INTEGER NOT NULL UNIQUE REFERENCES assignment,
    editor_id TEXT NOT NULL,
    family TEXT NOT NULL,
    text TEXT NOT NULL,
    routed_via TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS suggestion (
    id INTEGER PRIMARY KEY,
    edition_id INTEGER NOT NULL REFERENCES edition,
    text TEXT NOT NULL,
    suggested_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS note (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    day TEXT NOT NULL,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS note_day_kind ON note (day, kind);

CREATE UNIQUE INDEX IF NOT EXISTS entry_matchup_family ON entry (matchup_id, family);
CREATE UNIQUE INDEX IF NOT EXISTS entry_matchup_id ON entry (matchup_id, id);

CREATE TABLE IF NOT EXISTS reaction (
    id INTEGER PRIMARY KEY,
    matchup_id INTEGER NOT NULL REFERENCES matchup,
    reader_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('vote', 'skip')),
    entry_id INTEGER,
    range_digest TEXT NOT NULL,
    counted INTEGER NOT NULL CHECK (counted IN (0, 1)),
    entry_order TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK ((kind = 'vote') = (entry_id IS NOT NULL)),
    FOREIGN KEY (matchup_id, entry_id) REFERENCES entry (matchup_id, id)
);
CREATE UNIQUE INDEX IF NOT EXISTS reaction_matchup_reader ON reaction (matchup_id, reader_id);
CREATE UNIQUE INDEX IF NOT EXISTS reaction_counted_range ON reaction (matchup_id, range_digest) WHERE counted = 1;

PRAGMA user_version = {SCHEMA_VERSION};
COMMIT;
"""

# The same additions for a version 1 file. One statement each: the version is read between BEGIN and them.
_UPGRADE_FROM_1 = (
    "CREATE UNIQUE INDEX entry_matchup_family ON entry (matchup_id, family)",
    "CREATE UNIQUE INDEX entry_matchup_id ON entry (matchup_id, id)",
    "ALTER TABLE matchup ADD COLUMN range_salt TEXT",
    "ALTER TABLE matchup ADD COLUMN range_v4_bits INTEGER",
    "UPDATE matchup SET range_salt = lower(hex(randomblob(16))), range_v4_bits = 24 WHERE state = 'published'",
    """CREATE TABLE reaction (
    id INTEGER PRIMARY KEY,
    matchup_id INTEGER NOT NULL REFERENCES matchup,
    reader_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('vote', 'skip')),
    entry_id INTEGER,
    range_digest TEXT NOT NULL,
    counted INTEGER NOT NULL CHECK (counted IN (0, 1)),
    entry_order TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK ((kind = 'vote') = (entry_id IS NOT NULL)),
    FOREIGN KEY (matchup_id, entry_id) REFERENCES entry (matchup_id, id)
)""",
    "CREATE UNIQUE INDEX reaction_matchup_reader ON reaction (matchup_id, reader_id)",
    "CREATE UNIQUE INDEX reaction_counted_range ON reaction (matchup_id, range_digest) WHERE counted = 1",
)


class DatabaseError(Exception):
    """The database file cannot be used by this program."""


def _version_of(connection: sqlite3.Connection, path: Path, *known: int) -> int:
    """The file's schema version, 0 when it holds nothing yet; refuses any version not in `known`."""
    # One statement, so that another process creating the schema cannot come between the two reads.
    version, objects = connection.execute(
        "SELECT user_version, (SELECT count(*) FROM sqlite_master) FROM pragma_user_version"
    ).fetchone()
    if not (version == 0 and objects == 0) and version not in known:
        raise DatabaseError(f"database {path} has schema version {version}; this program knows {SCHEMA_VERSION}")
    return version


def _retry_while_locked(step: Callable[[], None]) -> None:
    # The busy timeout does not cover every lock: a change of journal mode fails at once.
    give_up = time.monotonic() + _LOCK_WAIT_S
    while True:
        try:
            return step()
        except sqlite3.OperationalError as error:
            if "database is locked" not in str(error) or time.monotonic() >= give_up:
                raise
        time.sleep(_LOCK_PAUSE_S)


def _upgrade_from_1(connection: sqlite3.Connection, path: Path) -> None:
    try:
        with transaction(connection):
            # Another program may have done it while this one waited for the write lock.
            if connection.execute("PRAGMA user_version").fetchone()[0] == 2:
                return
            for statement in _UPGRADE_FROM_1:
                connection.execute(statement)
            # A literal: this step makes the version 2 shape, whatever later versions there are.
            connection.execute("PRAGMA user_version = 2")
    except sqlite3.Error as error:
        if "database is locked" in str(error):
            raise  # for the caller to try again
        raise DatabaseError(f"database {path} cannot be moved to schema version 2: {error}") from error


def _prepare(connection: sqlite3.Connection, path: Path) -> None:
    """Creates or upgrades the schema. Safe to run again after a lock stopped it."""
    if connection.in_transaction:  # a schema script stopped halfway
        connection.execute("ROLLBACK")
    # Look before changing anything: a refused file must stay as it was.
    version = _version_of(connection, path, 1, SCHEMA_VERSION)
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA foreign_keys = ON")
    if version == 0:
        connection.executescript(_SCHEMA)
    elif version == 1:
        _upgrade_from_1(connection, path)


def open_db(path: Path) -> sqlite3.Connection:
    """For the newsroom, the only program that creates or upgrades the database."""
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, isolation_level=None)
    try:
        connection.execute("PRAGMA busy_timeout = 5000")
        _retry_while_locked(lambda: _prepare(connection, path))
        connection.row_factory = sqlite3.Row
    except BaseException:
        connection.close()  # closing rolls back a half-run schema script
        raise
    return connection


def open_db_readonly(path: Path) -> sqlite3.Connection:
    """For reading only: nothing is created or written. An empty file is let through."""
    connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, isolation_level=None)
    try:
        _version_of(connection, path, SCHEMA_VERSION)
        connection.row_factory = sqlite3.Row
    except BaseException:
        connection.close()
        raise
    return connection


def open_db_frontdesk(path: Path) -> sqlite3.Connection:
    """For reading and writing an existing database of this version; never creates or changes its schema."""
    try:
        connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=rw", uri=True, isolation_level=None)
    except sqlite3.OperationalError:
        # Not `Path.exists`: it calls a file that cannot be looked at absent.
        try:
            path.stat()
        except FileNotFoundError:
            raise DatabaseError(f"database {path} does not exist; the newsroom creates it") from None
        raise
    try:
        connection.execute("PRAGMA busy_timeout = 5000")
        if _version_of(connection, path, SCHEMA_VERSION) == 0:
            raise DatabaseError(f"database {path} has schema version 0; this program knows {SCHEMA_VERSION}")
        connection.execute("PRAGMA foreign_keys = ON")
        connection.row_factory = sqlite3.Row
    except BaseException:
        connection.close()
        raise
    return connection


def to_db(moment: datetime) -> str:
    """UTC text of one fixed width, so that text order is time order."""
    if moment.utcoffset() is None:
        raise ValueError("a time without an offset cannot be stored")
    # Not strftime: its %Y does not pad years before 1000.
    return moment.astimezone(UTC).replace(tzinfo=None).isoformat(timespec="microseconds") + "Z"


def from_db(text: str) -> datetime:
    return datetime.strptime(text, _TIME_FORMAT).replace(tzinfo=UTC)


@contextmanager
def transaction(connection: sqlite3.Connection) -> Iterator[None]:
    if connection.in_transaction:
        raise RuntimeError("nested transaction")
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield
        connection.execute("COMMIT")
    except BaseException:
        # SQLite has already rolled back after some errors.
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise
