"""The newsroom database: its schema, its time format and its transactions."""

import os
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

SCHEMA_VERSION = 7

_LOCK_WAIT_S = 5.0
_LOCK_PAUSE_S = 0.05

_TIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"

# A language is stored by its code: "el", "pt-br", "zh-hans". GLOB tells capitals apart.
_LANGUAGE_CODE = (
    "(language GLOB '[a-z][a-z]' OR language GLOB '[a-z][a-z]-[a-z][a-z]'"
    " OR language GLOB '[a-z][a-z]-[a-z][a-z][a-z][a-z]')"
)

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
    range_v4_bits INTEGER,
    prompt_text_el TEXT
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
    accepted INTEGER,
    interview_id INTEGER REFERENCES interview,
    position INTEGER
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
    created_at TEXT NOT NULL,
    handled_at TEXT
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
    reader_id TEXT,                       -- null once voting has closed
    kind TEXT NOT NULL CHECK (kind IN ('vote', 'skip')),
    entry_id INTEGER,
    range_digest TEXT,                    -- null once voting has closed
    counted INTEGER NOT NULL CHECK (counted IN (0, 1)),
    entry_order TEXT NOT NULL,
    created_at TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'en' CHECK {_LANGUAGE_CODE},
    CHECK ((kind = 'vote') = (entry_id IS NOT NULL)),
    CHECK ((reader_id IS NULL) = (range_digest IS NULL)),
    FOREIGN KEY (matchup_id, entry_id) REFERENCES entry (matchup_id, id)
);
CREATE UNIQUE INDEX IF NOT EXISTS reaction_matchup_reader ON reaction (matchup_id, reader_id);
CREATE UNIQUE INDEX IF NOT EXISTS reaction_counted_range ON reaction (matchup_id, range_digest) WHERE counted = 1;

CREATE TABLE IF NOT EXISTS interview (
    id INTEGER PRIMARY KEY,
    week TEXT NOT NULL UNIQUE,            -- first day of the interview week, local, "2027-01-03"
    group_id TEXT NOT NULL,
    group_title TEXT NOT NULL,
    group_title_el TEXT NOT NULL,
    editor_id TEXT NOT NULL,
    display_name TEXT NOT NULL,
    maker TEXT NOT NULL,
    family TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('open', 'published', 'failed')),
    started_at TEXT NOT NULL,
    deadline_at TEXT NOT NULL,
    wait_until TEXT,                      -- no call before this, after a refusal
    published_at TEXT,
    withdrawn_at TEXT,
    failed_reason TEXT,
    calls_used INTEGER NOT NULL DEFAULT 0,
    CHECK ((state = 'published') = (published_at IS NOT NULL)),
    CHECK ((state = 'failed') = (failed_reason IS NOT NULL)),
    CHECK (withdrawn_at IS NULL OR state = 'published')
);
CREATE UNIQUE INDEX IF NOT EXISTS interview_one_open ON interview (state) WHERE state = 'open';
CREATE UNIQUE INDEX IF NOT EXISTS interview_published_once ON interview (editor_id, group_id)
    WHERE state = 'published';

CREATE TABLE IF NOT EXISTS interview_answer (
    id INTEGER PRIMARY KEY,
    interview_id INTEGER NOT NULL REFERENCES interview,
    position INTEGER NOT NULL,            -- from 1
    question_id TEXT NOT NULL,
    question TEXT NOT NULL,
    question_el TEXT NOT NULL,
    asks_for_questions INTEGER NOT NULL CHECK (asks_for_questions IN (0, 1)),
    text TEXT,                            -- null until accepted
    routed_via TEXT,
    accepted_at TEXT,
    reasks INTEGER NOT NULL DEFAULT 0,
    CHECK ((text IS NULL) = (accepted_at IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS interview_answer_position ON interview_answer (interview_id, position);

CREATE TABLE IF NOT EXISTS question_suggestion (
    id INTEGER PRIMARY KEY,
    interview_id INTEGER NOT NULL REFERENCES interview,
    question_id TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    handled_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS question_suggestion_once ON question_suggestion (interview_id, question_id);

CREATE TABLE IF NOT EXISTS interview_try (
    id INTEGER PRIMARY KEY,
    editor_id TEXT NOT NULL,
    group_id TEXT NOT NULL,
    week TEXT NOT NULL,
    reason TEXT NOT NULL CHECK (reason IN ('failed', 'not_ready')),
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS interview_try_once ON interview_try (editor_id, group_id, week);

CREATE TABLE IF NOT EXISTS interview_group (
    group_id TEXT PRIMARY KEY,
    passed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS portrait (
    id INTEGER PRIMARY KEY,
    editor_id TEXT NOT NULL,
    display_name TEXT NOT NULL,           -- kept for a model that leaves the roster
    maker TEXT NOT NULL,
    family TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('words', 'public', 'replaced', 'withdrawn')),
    words TEXT NOT NULL,
    routed_via TEXT NOT NULL,             -- who wrote the words
    words_at TEXT NOT NULL,
    painter TEXT,                         -- the short name; null until painted
    picture BLOB,
    small BLOB,
    painted_at TEXT,
    made_by TEXT NOT NULL CHECK (made_by IN ('timer', 'command')),
    changed_at TEXT NOT NULL,             -- when the state last changed
    CHECK ((state = 'words') = (painter IS NULL)),
    CHECK ((state = 'words') = (picture IS NULL)),
    CHECK ((state = 'words') = (small IS NULL)),
    CHECK ((state = 'words') = (painted_at IS NULL))
);

CREATE UNIQUE INDEX IF NOT EXISTS portrait_one_public ON portrait (editor_id) WHERE state = 'public';
CREATE UNIQUE INDEX IF NOT EXISTS portrait_one_words ON portrait (editor_id) WHERE state = 'words';

CREATE TABLE IF NOT EXISTS portrait_failure (
    id INTEGER PRIMARY KEY,
    editor_id TEXT NOT NULL,
    day TEXT NOT NULL,                    -- local, "2026-12-29"
    at TEXT NOT NULL,
    step TEXT NOT NULL CHECK (step IN ('words', 'picture')),
    reason TEXT NOT NULL,                 -- this program's own words
    made_by TEXT NOT NULL CHECK (made_by IN ('timer', 'command'))
);

CREATE TABLE IF NOT EXISTS counted_reader (
    number TEXT PRIMARY KEY,
    end_day TEXT NOT NULL                 -- UTC, "2027-06-28": from this day on it counts nothing
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS counted_day (
    number TEXT NOT NULL REFERENCES counted_reader ON DELETE CASCADE,
    day TEXT NOT NULL,                    -- UTC
    PRIMARY KEY (number, day)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS translation (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('duel', 'interview', 'portrait')),
    piece_id INTEGER NOT NULL,            -- matchup, interview, or the first portrait with these words
    language TEXT NOT NULL CHECK ({_LANGUAGE_CODE} AND language != 'en'),
    translator TEXT NOT NULL,             -- the display name
    state TEXT NOT NULL CHECK (state IN ('making', 'public', 'replaced', 'withdrawn')),
    made_by TEXT NOT NULL CHECK (made_by IN ('timer', 'command')),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    changed_at TEXT NOT NULL,             -- when the state last changed
    CHECK ((state = 'making') = (finished_at IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS translation_one_public ON translation (kind, piece_id, language) WHERE state = 'public';
CREATE UNIQUE INDEX IF NOT EXISTS translation_one_making ON translation (kind, piece_id, language) WHERE state = 'making';
CREATE TABLE IF NOT EXISTS translation_part (
    id INTEGER PRIMARY KEY,
    translation_id INTEGER NOT NULL REFERENCES translation ON DELETE CASCADE,
    text_id INTEGER NOT NULL,             -- entry, interview_answer, or the piece's portrait
    part INTEGER NOT NULL,                -- from 1
    parts INTEGER NOT NULL,
    pairs TEXT NOT NULL,                  -- JSON: [[paragraph, original sentence, Greek line], ...]
    routed_via TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (part BETWEEN 1 AND parts)
);
CREATE UNIQUE INDEX IF NOT EXISTS translation_part_once ON translation_part (translation_id, text_id, part);
CREATE TABLE IF NOT EXISTS translation_failure (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('duel', 'interview', 'portrait')),
    piece_id INTEGER NOT NULL,
    language TEXT NOT NULL CHECK ({_LANGUAGE_CODE} AND language != 'en'),
    translator TEXT NOT NULL,
    at TEXT NOT NULL,
    reason TEXT NOT NULL,                 -- this program's own words
    refusal INTEGER NOT NULL CHECK (refusal IN (0, 1)),   -- too many calls: not counted as a failure
    made_by TEXT NOT NULL CHECK (made_by IN ('timer', 'command'))
);
CREATE TABLE IF NOT EXISTS translator_rest (
    translator TEXT PRIMARY KEY,
    until TEXT NOT NULL                   -- the time it named itself: not asked before
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS painting (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('face', 'answer')),
    language TEXT NOT NULL CHECK {_LANGUAGE_CODE},
    editor_id TEXT NOT NULL,
    portrait_id INTEGER NOT NULL REFERENCES portrait,
    entry_id INTEGER REFERENCES entry,
    way INTEGER NOT NULL,                 -- the engine's version
    made_from TEXT NOT NULL,              -- digest of all it was made from
    small BLOB,                           -- 240 pixels
    middle BLOB,                          -- 640
    large BLOB NOT NULL,                  -- 1120, an answer painting 720
    near BLOB,
    near_place INTEGER CHECK (near_place BETWEEN 0 AND 8),
    strokes TEXT NOT NULL,                -- JSON
    painted_at TEXT NOT NULL,
    CHECK ((kind = 'answer') = (entry_id IS NOT NULL)),
    CHECK ((kind = 'face') = (small IS NOT NULL)),
    CHECK ((small IS NULL) = (middle IS NULL)),
    CHECK ((small IS NULL) = (near IS NULL)),
    CHECK ((small IS NULL) = (near_place IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS painting_one_face ON painting (editor_id, language) WHERE kind = 'face';
CREATE UNIQUE INDEX IF NOT EXISTS painting_one_answer ON painting (entry_id, language) WHERE kind = 'answer';
CREATE TABLE IF NOT EXISTS painting_source (
    painting_id INTEGER NOT NULL REFERENCES painting ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('entry', 'interview', 'translation')),
    source_id INTEGER NOT NULL,
    PRIMARY KEY (painting_id, kind, source_id)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS painting_failure (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('face', 'answer')),
    language TEXT NOT NULL CHECK {_LANGUAGE_CODE},
    editor_id TEXT NOT NULL,
    entry_id INTEGER,
    day TEXT NOT NULL,                    -- local
    at TEXT NOT NULL,
    reason TEXT NOT NULL
);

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

# The additions for a version 2 file, one statement each, as above.
_UPGRADE_FROM_2 = (
    """CREATE TABLE interview (
    id INTEGER PRIMARY KEY,
    week TEXT NOT NULL UNIQUE,            -- first day of the interview week, local, "2027-01-03"
    group_id TEXT NOT NULL,
    group_title TEXT NOT NULL,
    group_title_el TEXT NOT NULL,
    editor_id TEXT NOT NULL,
    display_name TEXT NOT NULL,
    maker TEXT NOT NULL,
    family TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('open', 'published', 'failed')),
    started_at TEXT NOT NULL,
    deadline_at TEXT NOT NULL,
    wait_until TEXT,                      -- no call before this, after a refusal
    published_at TEXT,
    withdrawn_at TEXT,
    failed_reason TEXT,
    calls_used INTEGER NOT NULL DEFAULT 0,
    CHECK ((state = 'published') = (published_at IS NOT NULL)),
    CHECK ((state = 'failed') = (failed_reason IS NOT NULL)),
    CHECK (withdrawn_at IS NULL OR state = 'published')
)""",
    "CREATE UNIQUE INDEX interview_one_open ON interview (state) WHERE state = 'open'",
    "CREATE UNIQUE INDEX interview_published_once ON interview (editor_id, group_id) WHERE state = 'published'",
    """CREATE TABLE interview_answer (
    id INTEGER PRIMARY KEY,
    interview_id INTEGER NOT NULL REFERENCES interview,
    position INTEGER NOT NULL,            -- from 1
    question_id TEXT NOT NULL,
    question TEXT NOT NULL,
    question_el TEXT NOT NULL,
    asks_for_questions INTEGER NOT NULL CHECK (asks_for_questions IN (0, 1)),
    text TEXT,                            -- null until accepted
    routed_via TEXT,
    accepted_at TEXT,
    reasks INTEGER NOT NULL DEFAULT 0,
    CHECK ((text IS NULL) = (accepted_at IS NULL))
)""",
    "CREATE UNIQUE INDEX interview_answer_position ON interview_answer (interview_id, position)",
    """CREATE TABLE question_suggestion (
    id INTEGER PRIMARY KEY,
    interview_id INTEGER NOT NULL REFERENCES interview,
    question_id TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    handled_at TEXT
)""",
    "CREATE UNIQUE INDEX question_suggestion_once ON question_suggestion (interview_id, question_id)",
    """CREATE TABLE interview_try (
    id INTEGER PRIMARY KEY,
    editor_id TEXT NOT NULL,
    group_id TEXT NOT NULL,
    week TEXT NOT NULL,
    reason TEXT NOT NULL CHECK (reason IN ('failed', 'not_ready')),
    created_at TEXT NOT NULL
)""",
    "CREATE UNIQUE INDEX interview_try_once ON interview_try (editor_id, group_id, week)",
    """CREATE TABLE interview_group (
    group_id TEXT PRIMARY KEY,
    passed_at TEXT NOT NULL
)""",
    "ALTER TABLE attempt ADD COLUMN interview_id INTEGER REFERENCES interview",
    "ALTER TABLE attempt ADD COLUMN position INTEGER",
)

# The addition for a version 3 file.
_UPGRADE_FROM_3 = ("ALTER TABLE suggestion ADD COLUMN handled_at TEXT",)

# The additions for a version 4 file, one statement each, as above.
_UPGRADE_FROM_4 = (
    """CREATE TABLE portrait (
    id INTEGER PRIMARY KEY,
    editor_id TEXT NOT NULL,
    display_name TEXT NOT NULL,           -- kept for a model that leaves the roster
    maker TEXT NOT NULL,
    family TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('words', 'public', 'replaced', 'withdrawn')),
    words TEXT NOT NULL,
    routed_via TEXT NOT NULL,             -- who wrote the words
    words_at TEXT NOT NULL,
    painter TEXT,                         -- the short name; null until painted
    picture BLOB,
    small BLOB,
    painted_at TEXT,
    made_by TEXT NOT NULL CHECK (made_by IN ('timer', 'command')),
    changed_at TEXT NOT NULL,             -- when the state last changed
    CHECK ((state = 'words') = (painter IS NULL)),
    CHECK ((state = 'words') = (picture IS NULL)),
    CHECK ((state = 'words') = (small IS NULL)),
    CHECK ((state = 'words') = (painted_at IS NULL))
)""",
    "CREATE UNIQUE INDEX portrait_one_public ON portrait (editor_id) WHERE state = 'public'",
    "CREATE UNIQUE INDEX portrait_one_words ON portrait (editor_id) WHERE state = 'words'",
    """CREATE TABLE portrait_failure (
    id INTEGER PRIMARY KEY,
    editor_id TEXT NOT NULL,
    day TEXT NOT NULL,                    -- local, "2026-12-29"
    at TEXT NOT NULL,
    step TEXT NOT NULL CHECK (step IN ('words', 'picture')),
    reason TEXT NOT NULL,                 -- this program's own words
    made_by TEXT NOT NULL CHECK (made_by IN ('timer', 'command'))
)""",
)

# The change of a version 5 file, one statement each, as above. The first reads the clock, once: a duel it finds
# closed loses its salt, and the copy leaves out the numbers and digests of the duels without one.
_UPGRADE_FROM_5 = (
    "UPDATE matchup SET range_salt = NULL WHERE voting_closes_at <= strftime('%Y-%m-%dT%H:%M:%S.000000Z', 'now')",
    "DROP INDEX reaction_matchup_reader",
    "DROP INDEX reaction_counted_range",
    # The old table is renamed, not the new one: that would leave another text in the schema than a new file has.
    "ALTER TABLE reaction RENAME TO reaction_old",
    """CREATE TABLE reaction (
    id INTEGER PRIMARY KEY,
    matchup_id INTEGER NOT NULL REFERENCES matchup,
    reader_id TEXT,                       -- null once voting has closed
    kind TEXT NOT NULL CHECK (kind IN ('vote', 'skip')),
    entry_id INTEGER,
    range_digest TEXT,                    -- null once voting has closed
    counted INTEGER NOT NULL CHECK (counted IN (0, 1)),
    entry_order TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK ((kind = 'vote') = (entry_id IS NOT NULL)),
    CHECK ((reader_id IS NULL) = (range_digest IS NULL)),
    FOREIGN KEY (matchup_id, entry_id) REFERENCES entry (matchup_id, id)
)""",
    # LEFT JOIN: a reaction without its matchup must stop the upgrade, not be lost without a word.
    """INSERT INTO reaction (id, matchup_id, reader_id, kind, entry_id, range_digest, counted, entry_order, created_at)
SELECT old.id, old.matchup_id, CASE WHEN matchup.range_salt IS NOT NULL THEN old.reader_id END, old.kind, old.entry_id,
       CASE WHEN matchup.range_salt IS NOT NULL THEN old.range_digest END, old.counted, old.entry_order, old.created_at
FROM reaction_old AS old LEFT JOIN matchup ON matchup.id = old.matchup_id ORDER BY old.id""",
    "DROP TABLE reaction_old",
    "CREATE UNIQUE INDEX reaction_matchup_reader ON reaction (matchup_id, reader_id)",
    "CREATE UNIQUE INDEX reaction_counted_range ON reaction (matchup_id, range_digest) WHERE counted = 1",
    "REINDEX reaction",
    """CREATE TABLE counted_reader (
    number TEXT PRIMARY KEY,
    end_day TEXT NOT NULL                 -- UTC, "2027-06-28": from this day on it counts nothing
) WITHOUT ROWID""",
    """CREATE TABLE counted_day (
    number TEXT NOT NULL REFERENCES counted_reader ON DELETE CASCADE,
    day TEXT NOT NULL,                    -- UTC
    PRIMARY KEY (number, day)
) WITHOUT ROWID""",
)

# The additions for a version 6 file, one statement each, as above.
_UPGRADE_FROM_6 = (
    "ALTER TABLE matchup ADD COLUMN prompt_text_el TEXT",
    f"ALTER TABLE reaction ADD COLUMN language TEXT NOT NULL DEFAULT 'en' CHECK {_LANGUAGE_CODE}",
    f"""CREATE TABLE translation (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('duel', 'interview', 'portrait')),
    piece_id INTEGER NOT NULL,            -- matchup, interview, or the first portrait with these words
    language TEXT NOT NULL CHECK ({_LANGUAGE_CODE} AND language != 'en'),
    translator TEXT NOT NULL,             -- the display name
    state TEXT NOT NULL CHECK (state IN ('making', 'public', 'replaced', 'withdrawn')),
    made_by TEXT NOT NULL CHECK (made_by IN ('timer', 'command')),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    changed_at TEXT NOT NULL,             -- when the state last changed
    CHECK ((state = 'making') = (finished_at IS NULL))
)""",
    "CREATE UNIQUE INDEX translation_one_public ON translation (kind, piece_id, language) WHERE state = 'public'",
    "CREATE UNIQUE INDEX translation_one_making ON translation (kind, piece_id, language) WHERE state = 'making'",
    """CREATE TABLE translation_part (
    id INTEGER PRIMARY KEY,
    translation_id INTEGER NOT NULL REFERENCES translation ON DELETE CASCADE,
    text_id INTEGER NOT NULL,             -- entry, interview_answer, or the piece's portrait
    part INTEGER NOT NULL,                -- from 1
    parts INTEGER NOT NULL,
    pairs TEXT NOT NULL,                  -- JSON: [[paragraph, original sentence, Greek line], ...]
    routed_via TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (part BETWEEN 1 AND parts)
)""",
    "CREATE UNIQUE INDEX translation_part_once ON translation_part (translation_id, text_id, part)",
    f"""CREATE TABLE translation_failure (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('duel', 'interview', 'portrait')),
    piece_id INTEGER NOT NULL,
    language TEXT NOT NULL CHECK ({_LANGUAGE_CODE} AND language != 'en'),
    translator TEXT NOT NULL,
    at TEXT NOT NULL,
    reason TEXT NOT NULL,                 -- this program's own words
    refusal INTEGER NOT NULL CHECK (refusal IN (0, 1)),   -- too many calls: not counted as a failure
    made_by TEXT NOT NULL CHECK (made_by IN ('timer', 'command'))
)""",
    """CREATE TABLE translator_rest (
    translator TEXT PRIMARY KEY,
    until TEXT NOT NULL                   -- the time it named itself: not asked before
) WITHOUT ROWID""",
    f"""CREATE TABLE painting (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('face', 'answer')),
    language TEXT NOT NULL CHECK {_LANGUAGE_CODE},
    editor_id TEXT NOT NULL,
    portrait_id INTEGER NOT NULL REFERENCES portrait,
    entry_id INTEGER REFERENCES entry,
    way INTEGER NOT NULL,                 -- the engine's version
    made_from TEXT NOT NULL,              -- digest of all it was made from
    small BLOB,                           -- 240 pixels
    middle BLOB,                          -- 640
    large BLOB NOT NULL,                  -- 1120, an answer painting 720
    near BLOB,
    near_place INTEGER CHECK (near_place BETWEEN 0 AND 8),
    strokes TEXT NOT NULL,                -- JSON
    painted_at TEXT NOT NULL,
    CHECK ((kind = 'answer') = (entry_id IS NOT NULL)),
    CHECK ((kind = 'face') = (small IS NOT NULL)),
    CHECK ((small IS NULL) = (middle IS NULL)),
    CHECK ((small IS NULL) = (near IS NULL)),
    CHECK ((small IS NULL) = (near_place IS NULL))
)""",
    "CREATE UNIQUE INDEX painting_one_face ON painting (editor_id, language) WHERE kind = 'face'",
    "CREATE UNIQUE INDEX painting_one_answer ON painting (entry_id, language) WHERE kind = 'answer'",
    """CREATE TABLE painting_source (
    painting_id INTEGER NOT NULL REFERENCES painting ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('entry', 'interview', 'translation')),
    source_id INTEGER NOT NULL,
    PRIMARY KEY (painting_id, kind, source_id)
) WITHOUT ROWID""",
    f"""CREATE TABLE painting_failure (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('face', 'answer')),
    language TEXT NOT NULL CHECK {_LANGUAGE_CODE},
    editor_id TEXT NOT NULL,
    entry_id INTEGER,
    day TEXT NOT NULL,                    -- local
    at TEXT NOT NULL,
    reason TEXT NOT NULL
)""",
)

# Each step with the version it makes, oldest first.
_UPGRADES = (
    (2, _UPGRADE_FROM_1),
    (3, _UPGRADE_FROM_2),
    (4, _UPGRADE_FROM_3),
    (5, _UPGRADE_FROM_4),
    (6, _UPGRADE_FROM_5),
    (7, _UPGRADE_FROM_6),
)


class DatabaseError(Exception):
    """The database file cannot be used by this program."""


def error_text(error: Exception) -> str:
    """The error's text, unless it would quote what is stored: it is printed or logged."""
    # Python's sqlite3 puts the whole stored value into this message.
    if isinstance(error, UnicodeDecodeError) or (
        isinstance(error, sqlite3.OperationalError) and str(error).startswith("Could not decode to UTF-8 column")
    ):
        return "a stored text is not UTF-8"
    return str(error)


def _version_of(connection: sqlite3.Connection, path: Path, *known: int) -> int:
    """The file's schema version, 0 when it holds nothing yet; refuses any version not in `known`."""
    # One statement, so that another process creating the schema cannot come between the two reads.
    # Raised after the `try`, as for the key file: a decoding error holds the file's bytes.
    failure = None
    try:
        version, objects = connection.execute(
            "SELECT user_version, (SELECT count(*) FROM sqlite_master) FROM pragma_user_version"
        ).fetchone()
    except UnicodeDecodeError:
        failure = f"database {path} is damaged: its schema holds text that is not UTF-8"
    if failure is not None:
        raise DatabaseError(failure)
    if 0 < version < SCHEMA_VERSION and version not in known:
        raise DatabaseError(
            f"database {path} has schema version {version}; this program needs {SCHEMA_VERSION}. On the public server"
            " only ops/public/release.py upgrades it; elsewhere run aiportal db-upgrade"
        )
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


def _upgrade(connection: sqlite3.Connection, path: Path, statements: tuple[str, ...], target: int) -> None:
    try:
        with transaction(connection):
            # Another program may have done it while this one waited for the write lock.
            if connection.execute("PRAGMA user_version").fetchone()[0] >= target:
                return
            for statement in statements:
                connection.execute(statement)
            # The caller's number, not SCHEMA_VERSION: a step makes one version's shape, whatever comes later.
            connection.execute(f"PRAGMA user_version = {target}")
    except sqlite3.Error as error:
        if "database is locked" in str(error):
            raise  # for the caller to try again
        why = error_text(error)
        raise DatabaseError(f"database {path} cannot be moved to schema version {target}: {why}") from error


def checkpoint(connection: sqlite3.Connection) -> None:
    """After an erasure: empties the `-wal`, which still holds pages as they were before it.

    Outside a transaction. While another connection reads, it may be put off: that is no error."""
    connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()


def _move_up(connection: sqlite3.Connection, path: Path) -> None:
    """Upgrades an older file, step by step; leaves a new one and one of this version to `_prepare`."""
    version = _version_of(connection, path, *range(1, SCHEMA_VERSION + 1))
    if version in (0, SCHEMA_VERSION):
        return
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA foreign_keys = ON")
    for target, statements in _UPGRADES:
        if version < target:
            _upgrade(connection, path, statements, target)
    checkpoint(connection)


def _prepare(connection: sqlite3.Connection, path: Path) -> None:
    """Creates the schema of a new file; refuses an older one. Safe to run again after a lock stopped it."""
    if connection.in_transaction:  # a schema script stopped halfway
        connection.execute("ROLLBACK")
    # Look before changing anything: a refused file must stay as it was.
    version = _version_of(connection, path, SCHEMA_VERSION)
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA foreign_keys = ON")
    if version == 0:
        connection.executescript(_SCHEMA)


def open_db(path: Path, *, upgrade: bool = False) -> sqlite3.Connection:
    """For the newsroom, which creates the database, and for `db-upgrade`.

    Only `db-upgrade` passes `upgrade`: a program of a newer checkout, run by mistake against the live
    database, would otherwise move it to a version that the running site refuses.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, isolation_level=None)
    try:
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA secure_delete = ON")  # erased text is overwritten in the file
        if upgrade:
            _retry_while_locked(lambda: _move_up(connection, path))
        _retry_while_locked(lambda: _prepare(connection, path))
        connection.row_factory = sqlite3.Row
    except BaseException:
        connection.close()  # closing rolls back a half-run schema script
        raise
    return connection


def open_db_readonly(path: Path, *, older: bool = False) -> sqlite3.Connection:
    """For reading only: the database is not written, though SQLite may create the `-wal` and `-shm` files
    beside one in WAL mode. An empty file is let through, and with `older` a file of an earlier version."""
    connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, isolation_level=None)
    try:
        _version_of(connection, path, *range(1 if older else SCHEMA_VERSION, SCHEMA_VERSION + 1))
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
        connection.execute("PRAGMA secure_delete = ON")  # erased text is overwritten in the file
        if _version_of(connection, path, SCHEMA_VERSION) == 0:
            raise DatabaseError(f"database {path} has schema version 0; this program knows {SCHEMA_VERSION}")
        connection.execute("PRAGMA foreign_keys = ON")
        connection.row_factory = sqlite3.Row
    except BaseException:
        connection.close()
        raise
    return connection


def refuse_unwritable(path: Path) -> None:
    """For the front desk, at its start: refuses a database that this account may not write, naming what stops it."""
    # Permissions, not a trial write: `BEGIN IMMEDIATE` succeeds on a read-only file, and a real write could
    # wait for the newsroom.
    for needed in (path.parent, path, path.with_name(f"{path.name}-wal"), path.with_name(f"{path.name}-shm")):
        try:
            needed.stat()  # not `Path.exists`, as above
        except FileNotFoundError:
            continue
        if not os.access(needed, os.W_OK):
            raise DatabaseError(f"database {path} cannot be used: no permission to write {needed}")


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
