"""The newsroom database: its schema, its time format and its transactions."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

SCHEMA_VERSION = 1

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
    voting_closes_at TEXT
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

PRAGMA user_version = {SCHEMA_VERSION};
COMMIT;
"""


class DatabaseError(Exception):
    """The database file cannot be used by this program."""


def _is_new(connection: sqlite3.Connection, path: Path) -> bool:
    """True when the file holds nothing yet; refuses one of another version."""
    # One statement, so that another process creating the schema cannot come between the two reads.
    version, objects = connection.execute(
        "SELECT user_version, (SELECT count(*) FROM sqlite_master) FROM pragma_user_version"
    ).fetchone()
    new = version == 0 and objects == 0
    if not new and version != SCHEMA_VERSION:
        raise DatabaseError(f"database {path} has schema version {version}; this program knows {SCHEMA_VERSION}")
    return new


def open_db(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, isolation_level=None)
    try:
        # Look before changing anything: a refused file must stay as it was.
        new = _is_new(connection, path)
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA foreign_keys = ON")
        connection.row_factory = sqlite3.Row
        if new:
            connection.executescript(_SCHEMA)
    except BaseException:
        connection.close()  # closing rolls back a half-run schema script
        raise
    return connection


def open_db_readonly(path: Path) -> sqlite3.Connection:
    """For reading only: nothing is created or written. An empty file is let through."""
    connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, isolation_level=None)
    try:
        _is_new(connection, path)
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
