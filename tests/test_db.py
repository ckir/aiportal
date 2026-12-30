import ast
import hashlib
import os
import re
import sqlite3
import threading
from contextlib import closing
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from aiportal import db as db_module
from aiportal.db import (
    SCHEMA_VERSION,
    DatabaseError,
    error_text,
    from_db,
    open_db,
    open_db_frontdesk,
    open_db_readonly,
    refuse_unwritable,
    to_db,
    transaction,
)

NOW = "2026-12-24T10:00:00.000000Z"
LATER = "2026-12-24T10:15:00.000000Z"

# The schema as version 1 programs wrote it, kept verbatim: the upgrade is tested against it.
_SCHEMA_V1 = """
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

PRAGMA user_version = 1;
COMMIT;
"""

# The same for version 2.
_SCHEMA_V2 = """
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

PRAGMA user_version = 2;
COMMIT;
"""

# The same for version 3.
_SCHEMA_V3 = """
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

PRAGMA user_version = 3;
COMMIT;
"""

# The schema as version 4 programs wrote it, kept verbatim: the upgrade is tested against it.
_SCHEMA_V4 = """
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

PRAGMA user_version = 4;
COMMIT;
"""

# The schema as version 5 programs wrote it, kept verbatim: the upgrade is tested against it.
_SCHEMA_V5 = """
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

PRAGMA user_version = 5;
COMMIT;
"""

# The schema as version 6 programs wrote it, kept verbatim, like the one above.
_SCHEMA_V6 = """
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

PRAGMA user_version = 6;
COMMIT;
"""


@pytest.fixture
def c(tmp_path):
    with closing(open_db(tmp_path / "a.db")) as connection:
        yield connection


def insert(connection, table, **values):
    columns = ", ".join(values)
    marks = ", ".join("?" * len(values))
    return connection.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", tuple(values.values())).lastrowid


def edition(connection, day="2026-12-24"):
    return insert(connection, "edition", day=day, started_at=NOW, deadline_at=LATER, planned_by="fallback")


def matchup(connection, edition_id, state="open"):
    return insert(connection, "matchup", edition_id=edition_id, kind="prompt", prompt_id="p", prompt_text="t",
                  instructions="i", state=state)


def assignment(connection, matchup_id, slot, editor_id):
    return insert(connection, "assignment", matchup_id=matchup_id, slot=slot, editor_id=editor_id, family="f",
                  state="pending")


def fail(connection, assignment_id):
    connection.execute("UPDATE assignment SET state = 'failed' WHERE id = ?", (assignment_id,))


def count(connection, table):
    return connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def entry(connection, matchup_id, slot, editor_id, family):
    assignment_id = assignment(connection, matchup_id, slot, editor_id)
    return insert(connection, "entry", matchup_id=matchup_id, assignment_id=assignment_id, editor_id=editor_id,
                  family=family, text="x", routed_via="r", created_at=NOW)


def reaction(connection, matchup_id, entry_id, **changed):
    values = {"matchup_id": matchup_id, "reader_id": "reader", "kind": "vote", "entry_id": entry_id,
              "range_digest": "range", "counted": 1, "entry_order": str(entry_id), "created_at": NOW}
    return insert(connection, "reaction", **(values | changed))


def version_1_file(path, same_family_twice=False):
    """A version 1 file: a published matchup with two entries, then an open matchup."""
    with closing(sqlite3.connect(path, isolation_level=None)) as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(_SCHEMA_V1)
        published = matchup(connection, edition(connection), state="published")
        entry(connection, published, 0, "a", "f")
        entry(connection, published, 1, "b", "f" if same_family_twice else "g")
        matchup(connection, edition(connection, "2026-12-25"))


def version_2_file(path):
    """A version 2 file with one edition and one attempt."""
    with closing(sqlite3.connect(path, isolation_level=None)) as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(_SCHEMA_V2)
        insert(connection, "attempt", edition_id=edition(connection), editor_id="a", purpose="chief", started_at=NOW)


def version_3_file(path):
    """A version 3 file with one edition and the chief's suggestion for it."""
    with closing(sqlite3.connect(path, isolation_level=None)) as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(_SCHEMA_V3)
        insert(connection, "suggestion", edition_id=edition(connection), text="Why?", suggested_by="a", created_at=NOW)


def version_4_file(path):
    """A version 4 file with one edition and one attempt."""
    with closing(sqlite3.connect(path, isolation_level=None)) as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(_SCHEMA_V4)
        insert(connection, "attempt", edition_id=edition(connection), editor_id="a", purpose="chief", started_at=NOW)


# Far from today on both sides: the upgrade asks SQLite's own clock.
CLOSED, OPEN = "2020-01-02T10:00:00.000000Z", "2999-01-02T10:00:00.000000Z"


def made_up(what, number, length=64):
    """A text as random as a reader's number, a digest or a salt, the same in every run and found nowhere else."""
    return hashlib.sha256(f"{what} {number}".encode()).hexdigest()[:length]


def duel(connection, day, closes, salt):
    """A published matchup with two entries; returns its id and theirs."""
    number = insert(connection, "matchup", edition_id=edition(connection, day), kind="prompt", prompt_id="p",
                    prompt_text="t", instructions="i", state="published", published_at=NOW, voting_closes_at=closes,
                    range_salt=salt, range_v4_bits=24)
    return number, entry(connection, number, 0, "a", "f"), entry(connection, number, 1, "b", "g")


def version_5_file(path, reactions=2, secure="ON"):
    """A version 5 file with a closed duel (1) and an open one (2), and in each this many reactions."""
    with closing(sqlite3.connect(path, isolation_level=None)) as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute(f"PRAGMA secure_delete = {secure}")
        connection.executescript(_SCHEMA_V5)
        duels = [duel(connection, "2026-12-24", CLOSED, made_up("salt", 1, 32)),
                 duel(connection, "2026-12-25", OPEN, made_up("salt", 2, 32))]
        with transaction(connection):
            for number in range(reactions):
                for matchup_id, first, second in duels:
                    skips = number % 2
                    reaction(connection, matchup_id, None if skips else second, kind="skip" if skips else "vote",
                             reader_id=made_up(f"reader of {matchup_id}", number, 32),
                             range_digest=made_up(f"range of {matchup_id}", number),
                             counted=int(number % 3 == 0), entry_order=f"{second},{first}",
                             created_at=f"2026-12-24T10:00:00.{number:06}Z")


def version_6_file(path):
    """A version 6 file with an open duel that holds a vote and a skip."""
    with closing(sqlite3.connect(path, isolation_level=None)) as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(_SCHEMA_V6)
        matchup_id, first, second = duel(connection, "2026-12-25", OPEN, made_up("salt", 1, 32))
        reaction(connection, matchup_id, second, reader_id="one", range_digest="near", entry_order=f"{second},{first}")
        reaction(connection, matchup_id, None, kind="skip", reader_id="two", range_digest="far", counted=0)


@pytest.fixture
def sqlite_leaves_deleted_text(monkeypatch):
    """Every new connection begins with `secure_delete` off: some builds of SQLite, not all, begin with it on."""
    connect = sqlite3.connect

    def connect_with_it_off(*arguments, **options):
        connection = connect(*arguments, **options)
        connection.execute("PRAGMA secure_delete = OFF")
        return connection

    monkeypatch.setattr(sqlite3, "connect", connect_with_it_off)


def stored_bytes(path):
    """The database and its `-wal`, as somebody with the files could read them."""
    wal = path.with_name(f"{path.name}-wal")
    return path.read_bytes() + (wal.read_bytes() if wal.exists() else b"")


def found_in(data, texts):
    return [text for text in texts if text.encode() in data]


def open_eight_at_once(path, **options):
    errors = []

    def opener():
        try:
            open_db(path, **options).close()
        except Exception as error:  # noqa: BLE001 - the test reports whatever it was
            errors.append(repr(error))

    threads = [threading.Thread(target=opener) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return errors


def test_new_file_gets_schema_and_wal(tmp_path):
    with closing(open_db(tmp_path / "d" / "a.db")) as connection:
        assert (tmp_path / "d").is_dir()
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert connection.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        names = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert names >= {"edition", "matchup", "assignment", "attempt", "entry", "suggestion", "note", "reaction"}


def test_reopening_keeps_rows(tmp_path):
    with closing(open_db(tmp_path / "a.db")) as connection:
        edition(connection)
    with closing(open_db(tmp_path / "a.db")) as connection:
        assert [row["day"] for row in connection.execute("SELECT day FROM edition")] == ["2026-12-24"]


def test_unknown_schema_version_is_refused(tmp_path):
    path = tmp_path / "a.db"
    with closing(sqlite3.connect(path)) as connection:
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    before = path.read_bytes()
    with pytest.raises(DatabaseError) as e:
        open_db(path)
    assert str(e.value) == f"database {path} has schema version {SCHEMA_VERSION + 1}; this program knows {SCHEMA_VERSION}"
    assert path.read_bytes() == before


def test_transaction_commits_or_rolls_back(c):
    with pytest.raises(KeyError), transaction(c):
        edition(c)
        raise KeyError
    assert count(c, "edition") == 0 and not c.in_transaction
    with transaction(c):
        edition(c)
    assert count(c, "edition") == 1 and not c.in_transaction


def test_nested_transaction_is_refused(c):
    with transaction(c), pytest.raises(RuntimeError, match="^nested transaction$"), transaction(c):
        pass


def test_second_live_assignment_for_a_slot_is_refused(c):
    m = matchup(c, edition(c))
    first = assignment(c, m, 0, "a")
    with pytest.raises(sqlite3.IntegrityError):
        assignment(c, m, 0, "b")
    fail(c, first)
    assignment(c, m, 0, "b")


def test_same_editor_twice_in_a_matchup_is_refused(c):
    m = matchup(c, edition(c))
    first = assignment(c, m, 0, "a")
    fail(c, first)
    with pytest.raises(sqlite3.IntegrityError):
        assignment(c, m, 1, "a")


def test_entry_needs_its_assignment(c):
    m = matchup(c, edition(c))
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        insert(c, "entry", matchup_id=m, assignment_id=999, editor_id="a", family="f", text="x", routed_via="r",
               created_at=NOW)


def test_attempt_without_edition_or_assignment_is_allowed(c):
    insert(c, "attempt", editor_id="a", purpose="chief", started_at=NOW)
    row = c.execute("SELECT * FROM attempt").fetchone()
    assert row["edition_id"] is None and row["assignment_id"] is None


def test_matchup_state_outside_the_three_is_refused(c):
    e = edition(c)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        matchup(c, e, state="closed")


def test_times_are_fixed_width_utc_and_sort_as_text():
    noon = datetime(2026, 12, 24, 12, 0, 0, tzinfo=timezone(timedelta(hours=2)))
    assert to_db(noon) == "2026-12-24T10:00:00.000000Z"
    later = noon + timedelta(microseconds=1)
    assert to_db(noon) < to_db(later) < to_db(noon + timedelta(seconds=1))
    for moment in (noon, later):
        assert from_db(to_db(moment)) == moment
        assert from_db(to_db(moment)).tzinfo == UTC
    with pytest.raises(ValueError):
        to_db(datetime(2026, 12, 24, 12, 0, 0))


def test_readonly_open_never_creates_a_file(tmp_path):
    path = tmp_path / "d" / "a.db"
    with pytest.raises(sqlite3.OperationalError):
        open_db_readonly(path)
    assert not path.parent.exists()
    path = tmp_path / "a.db"
    with pytest.raises(sqlite3.OperationalError):
        open_db_readonly(path)
    assert not path.exists()


def test_readonly_open_refuses_a_wrong_version(tmp_path):
    path = tmp_path / "a.db"
    with closing(sqlite3.connect(path)) as connection:
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    with pytest.raises(DatabaseError) as e:
        open_db_readonly(path)
    assert str(e.value) == f"database {path} has schema version {SCHEMA_VERSION + 1}; this program knows {SCHEMA_VERSION}"


def test_readonly_connection_cannot_write(tmp_path):
    path = tmp_path / "a.db"
    with closing(open_db(path)) as connection:
        edition(connection)
    with closing(open_db_readonly(path)) as connection:
        assert [row["day"] for row in connection.execute("SELECT day FROM edition")] == ["2026-12-24"]
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            edition(connection, "2026-12-25")


def test_transaction_takes_the_write_lock_at_once(c, tmp_path):
    with (
        closing(sqlite3.connect(tmp_path / "a.db", timeout=0, isolation_level=None)) as second,
        transaction(c),
        pytest.raises(sqlite3.OperationalError, match="locked"),
    ):
        second.execute("BEGIN IMMEDIATE")


def test_non_empty_file_without_a_version_is_refused(tmp_path):
    path = tmp_path / "a.db"
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("CREATE TABLE somebody_elses (x)")
    before = path.read_bytes()
    with pytest.raises(DatabaseError):
        open_db(path)
    assert path.read_bytes() == before


def test_a_version_1_file_is_upgraded_and_keeps_its_rows(tmp_path):
    path = tmp_path / "a.db"
    version_1_file(path)  # holds one published matchup with two entries, one open matchup
    with closing(open_db(path, upgrade=True)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        salts = connection.execute("SELECT state, range_salt, range_v4_bits FROM matchup ORDER BY id").fetchall()
        assert [tuple(row) for row in salts][1] == ("open", None, None)
        assert salts[0]["state"] == "published" and len(salts[0]["range_salt"]) == 32
        assert salts[0]["range_v4_bits"] == 24
        assert count(connection, "entry") == 2


def test_an_upgrade_that_cannot_finish_leaves_version_1(tmp_path):
    path = tmp_path / "a.db"
    version_1_file(path, same_family_twice=True)
    with pytest.raises(DatabaseError, match="cannot be moved to schema version 2"):
        open_db(path, upgrade=True)
    with closing(sqlite3.connect(path)) as raw:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 1
        assert raw.execute("SELECT count(*) FROM sqlite_master WHERE name = 'reaction'").fetchone()[0] == 0


def test_a_version_2_file_is_upgraded_and_keeps_its_rows(tmp_path):
    path = tmp_path / "a.db"
    version_2_file(path)
    with closing(open_db(path, upgrade=True)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert [row["day"] for row in connection.execute("SELECT day FROM edition")] == ["2026-12-24"]
        rows = connection.execute("SELECT interview_id, position FROM attempt").fetchall()
        assert [tuple(row) for row in rows] == [(None, None)]


def test_an_upgrade_from_2_that_cannot_finish_leaves_version_2(tmp_path):
    path = tmp_path / "a.db"
    version_2_file(path)

    def shape(raw):
        tables = raw.execute("SELECT type, name FROM sqlite_master ORDER BY type, name").fetchall()
        return tables, [column[1] for column in raw.execute("PRAGMA table_info(attempt)")]

    with closing(sqlite3.connect(path, isolation_level=None)) as raw:
        # The upgrade's last statement adds this column, so everything before it has run when it fails.
        raw.execute("ALTER TABLE attempt ADD COLUMN position INTEGER")
        before = shape(raw)
    with pytest.raises(DatabaseError, match="cannot be moved to schema version 3: duplicate column name: position"):
        open_db(path, upgrade=True)
    with closing(sqlite3.connect(path)) as raw:
        assert shape(raw) == before
        assert ("table", "interview") not in before[0] and "interview_id" not in before[1]
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 2


def test_a_version_3_file_is_upgraded_and_its_suggestions_are_new(tmp_path):
    path = tmp_path / "a.db"
    version_3_file(path)
    with closing(open_db(path, upgrade=True)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert [tuple(row) for row in connection.execute("SELECT text, handled_at FROM suggestion")] == [("Why?", None)]


def test_an_upgrade_from_3_that_cannot_finish_leaves_version_3(tmp_path):
    path = tmp_path / "a.db"
    version_3_file(path)
    with closing(sqlite3.connect(path, isolation_level=None)) as raw:
        raw.execute("ALTER TABLE suggestion ADD COLUMN handled_at TEXT")
    with pytest.raises(DatabaseError, match="cannot be moved to schema version 4: duplicate column name: handled_at"):
        open_db(path, upgrade=True)
    with closing(sqlite3.connect(path)) as raw:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 3
        assert raw.execute("SELECT count(*) FROM suggestion").fetchone()[0] == 1


def test_a_version_4_file_is_upgraded_and_keeps_its_rows(tmp_path):
    version_4_file(tmp_path / "a.db")
    with closing(open_db(tmp_path / "a.db", upgrade=True)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert count(connection, "attempt") == 1 and count(connection, "portrait") == 0


def test_an_upgrade_from_4_that_cannot_finish_leaves_version_4(tmp_path):
    path = tmp_path / "a.db"
    version_4_file(path)

    def shape(raw):
        return raw.execute("SELECT type, name, sql FROM sqlite_master ORDER BY type, name").fetchall()

    with closing(sqlite3.connect(path, isolation_level=None)) as raw:
        # The last table of the step: the statements before it run and have to be taken back.
        raw.execute("CREATE TABLE portrait_failure (id INTEGER PRIMARY KEY)")
        before = shape(raw)
    with pytest.raises(
        DatabaseError, match="cannot be moved to schema version 5: table portrait_failure already exists"
    ):
        open_db(path, upgrade=True)
    with closing(sqlite3.connect(path)) as raw:
        assert shape(raw) == before
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 4
        assert raw.execute("SELECT count(*) FROM attempt").fetchone()[0] == 1


def test_a_version_5_file_is_upgraded_and_erases_the_closed_duels(tmp_path):
    path = tmp_path / "a.db"
    version_5_file(path)
    kept = "SELECT id, matchup_id, kind, entry_id, counted, entry_order, created_at FROM reaction ORDER BY id"
    numbers = "SELECT reader_id, range_digest FROM reaction WHERE matchup_id = ? ORDER BY id"
    with closing(sqlite3.connect(path)) as raw:
        before, open_before = raw.execute(kept).fetchall(), raw.execute(numbers, (2,)).fetchall()
    assert len(before) == 4 and len(set(open_before)) == 2

    with closing(open_db(path, upgrade=True)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert [tuple(row) for row in connection.execute(kept)] == before
        assert [tuple(row) for row in connection.execute(numbers, (1,))] == [(None, None)] * 2
        assert [tuple(row) for row in connection.execute(numbers, (2,))] == open_before
        salts = connection.execute("SELECT range_salt, range_v4_bits, voting_closes_at FROM matchup ORDER BY id")
        assert [tuple(row) for row in salts] == [(None, 24, CLOSED), (made_up("salt", 2, 32), 24, OPEN)]
        assert count(connection, "counted_reader") == count(connection, "counted_day") == 0
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_an_upgrade_from_5_that_cannot_finish_leaves_version_5(tmp_path):
    path = tmp_path / "a.db"
    version_5_file(path)

    def everything(raw):
        return (raw.execute("SELECT type, name, sql FROM sqlite_master ORDER BY type, name").fetchall(),
                raw.execute("SELECT * FROM matchup").fetchall(), raw.execute("SELECT * FROM reaction").fetchall())

    with closing(sqlite3.connect(path, isolation_level=None)) as raw:
        # Made by the step's last statements: the erasing and the rebuilding before it have to be taken back.
        raw.execute("CREATE TABLE counted_reader (id INTEGER PRIMARY KEY)")
        before = everything(raw)
    with pytest.raises(
        DatabaseError, match="cannot be moved to schema version 6: table counted_reader already exists"
    ):
        open_db(path, upgrade=True)
    with closing(sqlite3.connect(path)) as raw:
        assert everything(raw) == before
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 5


@pytest.mark.parametrize("to, make, at", [
    (to, make, at)
    for to, make, step in ((6, version_5_file, db_module._UPGRADE_FROM_5), (7, version_6_file, db_module._UPGRADE_FROM_6))
    for at in range(len(step) + 1)
])
def test_an_upgrade_that_fails_at_any_statement_changes_nothing(tmp_path, monkeypatch, to, make, at):
    path = tmp_path / "a.db"
    make(path)

    def everything():
        with closing(sqlite3.connect(path)) as raw:
            return raw.execute("PRAGMA user_version").fetchone()[0], list(raw.iterdump())

    before = everything()
    statements = dict(db_module._UPGRADES)[to]
    with monkeypatch.context() as patched:
        failing = (*statements[:at], "no such statement", *statements[at:])
        patched.setattr(db_module, "_UPGRADES",
                        tuple((made, failing if made == to else step) for made, step in db_module._UPGRADES))
        with pytest.raises(DatabaseError, match=f"cannot be moved to schema version {to}: .*syntax error"):
            open_db(path, upgrade=True)
    assert before[0] == to - 1 and everything() == before

    open_db(path, upgrade=True).close()
    assert everything()[0] == SCHEMA_VERSION


def test_the_upgrade_from_5_rebuilds_the_indexes_inside_its_transaction(tmp_path, monkeypatch):
    # As for `erase`: the copies that split index pages keep show in the bytes only by chance, so the statement itself.
    path = tmp_path / "a.db"
    version_5_file(path)
    connect, said = sqlite3.connect, []

    def traced(*arguments, **options):
        connection = connect(*arguments, **options)
        connection.set_trace_callback(said.append)
        return connection

    monkeypatch.setattr(sqlite3, "connect", traced)
    open_db(path, upgrade=True).close()
    assert said.count("REINDEX reaction") == 1
    assert said.index("BEGIN IMMEDIATE") < said.index("REINDEX reaction") < said.index("COMMIT")


@pytest.mark.parametrize("built", ["ON", "OFF"])
def test_an_erased_number_is_not_in_the_files_bytes(tmp_path, sqlite_leaves_deleted_text, built):
    path = tmp_path / "a.db"
    version_5_file(path, reactions=400, secure=built)
    erased = [made_up("salt", 1, 32), *(made_up("reader of 1", number, 32) for number in range(400)),
              *(made_up("range of 1", number) for number in range(400))]
    kept = [made_up("salt", 2, 32), *(made_up("reader of 2", number, 32) for number in range(400))]
    assert found_in(stored_bytes(path), erased) == erased

    # A second connection, so that closing the first does not empty the `-wal`: that is the upgrade's own work.
    with closing(sqlite3.connect(path)) as other:
        other.execute("SELECT count(*) FROM matchup").fetchall()
        open_db(path, upgrade=True).close()
        data = stored_bytes(path)

    assert found_in(data, erased) == []
    assert found_in(data, kept) == kept


def test_a_version_6_file_is_upgraded_and_keeps_its_rows(tmp_path):
    path = tmp_path / "a.db"
    version_6_file(path)
    assert SCHEMA_VERSION == 7
    votes = ("SELECT id, matchup_id, reader_id, kind, entry_id, range_digest, counted, entry_order, created_at"
             " FROM reaction ORDER BY id")
    duels = ("SELECT id, edition_id, kind, prompt_id, prompt_text, instructions, state, published_at,"
             " voting_closes_at, range_salt, range_v4_bits FROM matchup ORDER BY id")
    with closing(sqlite3.connect(path)) as raw:
        before = raw.execute(votes).fetchall(), raw.execute(duels).fetchall()
    assert [row[3] for row in before[0]] == ["vote", "skip"]

    with closing(open_db(path, upgrade=True)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        after = tuple([tuple(row) for row in connection.execute(query)] for query in (votes, duels))
        assert after == before
        assert [row[0] for row in connection.execute("SELECT language FROM reaction ORDER BY id")] == ["en", "en"]
        assert [row[0] for row in connection.execute("SELECT prompt_text_el FROM matchup")] == [None]
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        with closing(open_db(tmp_path / "new.db")) as new:
            assert schema_of(connection) == schema_of(new)


def test_an_upgrade_from_6_that_cannot_finish_leaves_version_6(tmp_path):
    path = tmp_path / "a.db"
    version_6_file(path)

    def everything(raw):
        return (raw.execute("SELECT type, name, sql FROM sqlite_master ORDER BY type, name").fetchall(),
                raw.execute("SELECT * FROM matchup").fetchall(), raw.execute("SELECT * FROM reaction").fetchall())

    with closing(sqlite3.connect(path, isolation_level=None)) as raw:
        # The last table of the step: the statements before it run and have to be taken back.
        raw.execute("CREATE TABLE painting_failure (id INTEGER PRIMARY KEY)")
        before = everything(raw)
    with pytest.raises(
        DatabaseError, match="cannot be moved to schema version 7: table painting_failure already exists"
    ):
        open_db(path, upgrade=True)
    with closing(sqlite3.connect(path)) as raw:
        assert everything(raw) == before
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 6


@pytest.mark.parametrize("opener", [open_db, open_db_frontdesk])
def test_what_is_deleted_is_overwritten_on_every_writing_connection(tmp_path, sqlite_leaves_deleted_text, opener):
    open_db(tmp_path / "a.db").close()
    with closing(opener(tmp_path / "a.db")) as connection:
        assert connection.execute("PRAGMA secure_delete").fetchone()[0] == 1


def test_a_version_1_file_goes_through_every_version(tmp_path):
    path = tmp_path / "a.db"
    version_1_file(path)
    with closing(open_db(path, upgrade=True)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert count(connection, "reaction") == 0 and count(connection, "interview") == 0


def test_eight_first_opens_at_once_all_succeed(tmp_path):
    for round_number in range(20):
        assert open_eight_at_once(tmp_path / f"{round_number}.db") == []


def test_eight_upgrades_at_once_all_succeed(tmp_path):
    for round_number in range(20):
        path = tmp_path / f"{round_number}.db"
        version_1_file(path)
        assert open_eight_at_once(path, upgrade=True) == []
        with closing(sqlite3.connect(path)) as raw:
            assert raw.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION


def older_refused(path, version):
    return (f"database {path} has schema version {version}; this program needs {SCHEMA_VERSION}. On the public server only"
            " ops/public/release.py upgrades it; elsewhere run aiportal db-upgrade")


@pytest.mark.parametrize("version, make", [(1, version_1_file), (2, version_2_file), (3, version_3_file),
                                           (4, version_4_file), (5, version_5_file),
                                           (6, version_6_file)])
def test_an_older_file_is_refused_and_left_as_it_was(tmp_path, version, make):
    path = tmp_path / "a.db"
    make(path)
    with closing(sqlite3.connect(path, isolation_level=None)) as raw:
        raw.execute("PRAGMA journal_mode = DELETE")  # so that a change to WAL would show in the file
    before = path.read_bytes()
    with pytest.raises(DatabaseError) as refused:
        open_db(path)
    assert str(refused.value) == older_refused(path, version)
    assert path.read_bytes() == before


def test_only_db_upgrade_asks_open_db_to_upgrade():
    source = Path(__file__).resolve().parents[1] / "src"
    found = []
    for file in source.rglob("*.py"):
        for outer in ast.parse(file.read_text(encoding="utf-8")).body:
            for node in ast.walk(outer):
                if isinstance(node, ast.Call) and any(keyword.arg == "upgrade" for keyword in node.keywords):
                    found.append((file.relative_to(source).as_posix(), getattr(outer, "name", None)))
    assert found == [("aiportal/cli.py", "_db_upgrade")]


def test_two_entries_of_one_family_in_a_matchup_are_refused(c):
    m = matchup(c, edition(c))
    entry(c, m, 0, "a", "f")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        entry(c, m, 1, "b", "f")


def test_a_vote_must_name_an_entry_of_its_own_matchup(c):
    own = matchup(c, edition(c))
    other = matchup(c, edition(c, "2026-12-25"))
    elsewhere = entry(c, other, 0, "a", "f")
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        reaction(c, own, elsewhere)


def test_a_vote_needs_an_entry_and_a_skip_must_have_none(c):
    m = matchup(c, edition(c))
    named = entry(c, m, 0, "a", "f")
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        reaction(c, m, None)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        reaction(c, m, named, kind="skip")
    reaction(c, m, None, kind="skip")


def test_one_reaction_per_reader_per_matchup(c):
    m = matchup(c, edition(c))
    named = entry(c, m, 0, "a", "f")
    reaction(c, m, named)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        reaction(c, m, named, range_digest="elsewhere")


def test_one_counted_reaction_per_range_per_matchup(c):
    m = matchup(c, edition(c))
    named = entry(c, m, 0, "a", "f")
    reaction(c, m, named)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        reaction(c, m, named, reader_id="second")
    reaction(c, m, named, reader_id="second", counted=0)
    assert count(c, "reaction") == 2


@pytest.mark.parametrize("half", ["reader_id", "range_digest"])
def test_a_reaction_loses_number_and_digest_together_or_not_at_all(c, half):
    m = matchup(c, edition(c))
    reaction(c, m, entry(c, m, 0, "a", "f"))
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        c.execute(f"UPDATE reaction SET {half} = NULL")
    c.execute("UPDATE reaction SET reader_id = NULL, range_digest = NULL")


def test_a_counted_day_needs_its_number_and_goes_with_it(c):
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        insert(c, "counted_day", number="n", day="2026-12-30")
    insert(c, "counted_reader", number="n", end_day="2027-06-28")
    insert(c, "counted_day", number="n", day="2026-12-30")
    c.execute("DELETE FROM counted_reader")
    assert count(c, "counted_day") == 0


def test_frontdesk_open_refuses_a_missing_file(tmp_path):
    path = tmp_path / "a.db"
    with pytest.raises(DatabaseError) as e:
        open_db_frontdesk(path)
    assert str(e.value) == f"database {path} does not exist; the newsroom creates it"
    assert not path.exists()


def test_frontdesk_open_refuses_version_1_and_an_empty_file(tmp_path):
    old, empty = tmp_path / "old.db", tmp_path / "empty.db"
    version_1_file(old)
    empty.touch()
    for path, version in ((old, 1), (empty, 0)):
        before = path.read_bytes()
        with pytest.raises(DatabaseError) as e:
            open_db_frontdesk(path)
        said = older_refused(path, 1) if version else f"database {path} has schema version 0; this program knows {SCHEMA_VERSION}"
        assert str(e.value) == said
        assert path.read_bytes() == before


def test_frontdesk_open_can_write_and_enforces_foreign_keys(tmp_path):
    path = tmp_path / "a.db"
    open_db(path).close()
    with closing(open_db_frontdesk(path)) as connection:
        assert connection.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        with transaction(connection):
            edition(connection)
        assert [row["day"] for row in connection.execute("SELECT day FROM edition")] == ["2026-12-24"]
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            matchup(connection, 999)


def test_frontdesk_open_refuses_version_2(tmp_path):
    path = tmp_path / "a.db"
    version_2_file(path)
    before = path.read_bytes()
    with pytest.raises(DatabaseError) as e:
        open_db_frontdesk(path)
    assert str(e.value) == older_refused(path, 2)
    assert path.read_bytes() == before


def test_readonly_open_refuses_version_1(tmp_path):
    path = tmp_path / "a.db"
    version_1_file(path)
    with pytest.raises(DatabaseError) as e:
        open_db_readonly(path)
    assert str(e.value) == older_refused(path, 1)


@pytest.mark.parametrize("version, make", [(1, version_1_file), (2, version_2_file), (3, version_3_file),
                                           (4, version_4_file), (5, version_5_file),
                                           (6, version_6_file)])
def test_readonly_open_takes_an_older_file_when_asked(tmp_path, version, make):
    path = tmp_path / "a.db"
    make(path)
    with closing(open_db_readonly(path, older=True)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == version


def test_readonly_open_never_takes_a_newer_file(tmp_path):
    path = tmp_path / "a.db"
    open_db(path).close()
    with closing(sqlite3.connect(path)) as raw:
        raw.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    with pytest.raises(DatabaseError, match=f"has schema version {SCHEMA_VERSION + 1}; this program knows {SCHEMA_VERSION}"):
        open_db_readonly(path, older=True)


def schema_of(connection):
    """Everything SQLite says about each table and index, written so that only real differences show."""

    def pragma(name, of):
        return [tuple(row) for row in connection.execute(f"PRAGMA {name}({of})")]

    found = {}
    for kind, name, sql in connection.execute("SELECT type, name, sql FROM sqlite_master").fetchall():
        if sql is not None:  # an automatic index has no text
            sql = " ".join(sql.replace("IF NOT EXISTS ", "").split())
            sql = re.sub(r" ?([(),]) ?", r"\1", sql)  # ALTER TABLE leaves its own spacing around a new column
        facts = {"sql": sql}
        if kind == "table":
            facts["columns"] = pragma("table_xinfo", name)
            facts["foreign keys"] = pragma("foreign_key_list", name)
            # Without the leading sequence number, which follows the order of creation.
            indexes = sorted(row[1:] for row in pragma("index_list", name))
            facts["indexes"] = indexes
            facts["index columns"] = [pragma("index_xinfo", index[0]) for index in indexes]
        found[kind, name] = facts
    return found


def test_an_upgraded_file_and_a_new_file_have_the_same_schema(tmp_path):
    version_1_file(tmp_path / "1.db")
    version_2_file(tmp_path / "2.db")
    version_3_file(tmp_path / "3.db")
    version_4_file(tmp_path / "4.db")
    version_5_file(tmp_path / "5.db")
    with closing(open_db(tmp_path / "new.db")) as new:
        for name in ("1.db", "2.db", "3.db", "4.db", "5.db"):
            with closing(open_db(tmp_path / name, upgrade=True)) as upgraded:
                assert schema_of(upgraded) == schema_of(new), name


def portrait(connection, **changed):
    values = {"editor_id": "a", "display_name": "A", "maker": "m", "family": "f", "state": "public", "words": "w",
              "routed_via": "h/u", "words_at": NOW, "painter": "p", "picture": b"1", "small": b"2",
              "painted_at": NOW, "made_by": "timer", "changed_at": NOW}
    return insert(connection, "portrait", **(values | changed))


def test_a_model_has_one_public_portrait_and_one_set_of_kept_words(c):
    unpainted = {"state": "words", "painter": None, "picture": None, "small": None, "painted_at": None}
    portrait(c)
    portrait(c, state="replaced")
    portrait(c, state="withdrawn")
    portrait(c, editor_id="b")
    portrait(c, **unpainted)
    for again in ({}, unpainted):
        with pytest.raises(sqlite3.IntegrityError, match="UNIQUE constraint failed: portrait.editor_id"):
            portrait(c, **again)


@pytest.mark.parametrize("changed", [{"picture": None}, {"small": None}, {"painter": None}, {"painted_at": None},
                                     {"state": "words"}, {"state": "draft"}, {"made_by": "nobody"}])
def test_a_portrait_is_whole_or_only_words(c, changed):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
        portrait(c, **changed)


@pytest.mark.parametrize("changed", [{"step": "other"}, {"made_by": "nobody"}])
def test_a_portraits_failure_names_a_known_step_and_maker(c, changed):
    values = {"editor_id": "a", "day": "2026-12-29", "at": NOW, "step": "words", "reason": "r", "made_by": "timer"}
    insert(c, "portrait_failure", **values)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
        insert(c, "portrait_failure", **(values | changed))


def interview(connection, **changed):
    values = {"week": "2027-01-03", "group_id": "g", "group_title": "G", "group_title_el": "G", "editor_id": "a",
              "display_name": "A", "maker": "m", "family": "f", "state": "open", "started_at": NOW,
              "deadline_at": LATER}
    return insert(connection, "interview", **(values | changed))


def test_only_one_interview_may_be_open(c):
    interview(c)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE constraint failed: interview.state"):
        interview(c, week="2027-01-10", editor_id="b")


def test_a_model_has_one_published_interview_per_group(c):
    interview(c, state="published", published_at=LATER)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE constraint failed: interview.editor_id"):
        interview(c, week="2027-01-10", state="published", published_at=LATER)
    interview(c, week="2027-01-17", group_id="other", state="published", published_at=LATER)


def test_only_a_published_interview_can_be_withdrawn(c):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        interview(c, withdrawn_at=LATER)
    interview(c, state="published", published_at=LATER, withdrawn_at=LATER)


def test_a_failed_interview_needs_a_reason(c):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        interview(c, state="failed")
    interview(c, state="failed", failed_reason="deadline")


def test_one_try_per_editor_group_and_week(c):
    values = {"editor_id": "a", "group_id": "g", "week": "2027-01-03", "created_at": NOW}
    insert(c, "interview_try", reason="failed", **values)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        insert(c, "interview_try", reason="not_ready", **values)


def test_a_vote_is_in_english_or_greek(c):
    m = matchup(c, edition(c))
    named = entry(c, m, 0, "a", "f")
    reaction(c, m, named)
    reaction(c, m, named, reader_id="second", counted=0, language="el")
    assert [row[0] for row in c.execute("SELECT language FROM reaction ORDER BY id")] == ["en", "el"]
    with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
        reaction(c, m, named, reader_id="third", counted=0, language="greek")


def translation(connection, **changed):
    values = {"kind": "duel", "piece_id": 1, "language": "el", "translator": "T", "state": "public",
              "made_by": "timer", "started_at": NOW, "finished_at": LATER, "changed_at": LATER}
    return insert(connection, "translation", **(values | changed))


def translation_part(connection, translation_id, **changed):
    values = {"translation_id": translation_id, "text_id": 1, "part": 1, "parts": 2, "pairs": "[]",
              "routed_via": "h/u", "created_at": NOW}
    return insert(connection, "translation_part", **(values | changed))


def test_a_piece_has_one_public_and_one_unfinished_translation(c):
    making = {"state": "making", "finished_at": None}
    translation(c)
    translation(c, state="replaced")
    translation(c, state="withdrawn")
    translation(c, piece_id=2)
    translation(c, kind="interview")
    translation(c, **making)
    translation(c, language="fr")  # each language has its own
    translation(c, language="fr", **making)
    for again in ({}, making):
        with pytest.raises(sqlite3.IntegrityError, match="UNIQUE constraint failed: translation.kind"):
            translation(c, **again)
    for changed in ({"finished_at": None}, {"state": "making"}):  # finished is the same as not being made
        with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
            translation(c, piece_id=3, **changed)


def translation_failure(connection, **changed):
    values = {"kind": "duel", "piece_id": 1, "language": "el", "translator": "T", "at": NOW, "reason": "timeout",
              "refusal": 0, "made_by": "timer"}
    return insert(connection, "translation_failure", **(values | changed))


def rows_of_every_table_with_a_language(connection):
    """A function for each, taking the code: it stores one row that is wrong in nothing else."""
    named = entry(connection, matchup(connection, edition(connection)), 0, "a", "f")
    made = portrait(connection)
    number = iter(range(1000))
    return {
        "reaction": lambda code: reaction(
            connection, connection.execute("SELECT matchup_id FROM entry WHERE id = ?", (named,)).fetchone()[0],
            named, reader_id=f"reader {next(number)}", counted=0, language=code),
        "painting": lambda code: painting(connection, portrait_id=made, editor_id=f"e{next(number)}", language=code),
        "painting_failure": lambda code: insert(
            connection, "painting_failure", kind="face", language=code, editor_id="a", day="2026-12-24", at=NOW,
            reason="timeout"),
        "translation": lambda code: translation(connection, piece_id=next(number), language=code),
        "translation_failure": lambda code: translation_failure(connection, language=code),
    }


@pytest.mark.parametrize("upgraded", [False, True])
def test_a_language_is_named_by_its_code(tmp_path, upgraded):
    path = tmp_path / "a.db"
    if upgraded:
        version_6_file(path)
    with closing(open_db(path, upgrade=upgraded)) as connection:
        for table, store in rows_of_every_table_with_a_language(connection).items():
            taken = ["el", "pt-br", "zh-hans", "fr"]
            refused = ["EL", "e", "greek", "", "el-", "pt_br", "zh-hant1"]
            # What is translated is English: a translation into it is none.
            (refused if table.startswith("translation") else taken).append("en")
            for code in taken:
                store(code)
            for code in refused:
                with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
                    store(code)


def test_a_translation_and_its_failure_name_their_language(c):
    with pytest.raises(sqlite3.IntegrityError, match="NOT NULL constraint failed: translation.language"):
        insert(c, "translation", kind="duel", piece_id=1, translator="T", state="public", made_by="timer",
               started_at=NOW, finished_at=LATER, changed_at=LATER)
    with pytest.raises(sqlite3.IntegrityError, match="NOT NULL constraint failed: translation_failure.language"):
        insert(c, "translation_failure", kind="duel", piece_id=1, translator="T", at=NOW, reason="timeout",
               refusal=0, made_by="timer")


def painting(connection, **changed):
    """A whole face; `changed` makes it something else."""
    values = {"kind": "face", "language": "en", "editor_id": "a", "way": 1, "made_from": "d", "small": b"1",
              "middle": b"2", "large": b"3", "near": b"4", "near_place": 0, "strokes": "[]", "painted_at": NOW}
    return insert(connection, "painting", **(values | changed))


def test_a_face_is_whole_and_an_answer_painting_has_its_entry(c):
    made = portrait(c)
    named = entry(c, matchup(c, edition(c)), 0, "a", "f")
    no_small = {"small": None, "middle": None, "near": None, "near_place": None}
    face = {"portrait_id": made}
    answer = {"portrait_id": made, "kind": "answer", "entry_id": named} | no_small
    painting(c, **face)
    painting(c, **answer)
    painting(c, language="el", **face)
    painting(c, language="el", **answer)
    for again in (face, answer):
        with pytest.raises(sqlite3.IntegrityError, match="UNIQUE constraint failed"):
            painting(c, **again)
    c.execute("DELETE FROM painting")
    whole = {"small": b"1", "middle": b"2", "near": b"4", "near_place": 8}
    # One thing wrong at a time: the three columns, then the five rules of the table.
    wrong = [
        face | {"kind": "other", "small": None, "middle": None, "near": None, "near_place": None},
        face | {"language": "greek"},
        face | {"near_place": 9},
        face | {"entry_id": named},
        answer | {"entry_id": None},
        face | no_small,
        answer | whole,
        face | {"middle": None},
        face | {"near": None},
        face | {"near_place": None},
    ]
    for values in wrong:
        with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
            painting(c, **values)
    assert count(c, "painting") == 0


def test_deleting_a_painting_or_a_translation_takes_its_parts(c):
    first, second = translation(c), translation(c, piece_id=2)
    for of in (first, second):
        translation_part(c, of)
        translation_part(c, of, part=2)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE constraint failed: translation_part"):
        translation_part(c, first)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
        translation_part(c, first, text_id=2, part=3)
    c.execute("DELETE FROM translation WHERE id = ?", (first,))
    assert [row[0] for row in c.execute("SELECT translation_id FROM translation_part")] == [second, second]

    made = portrait(c)
    kept, gone = (painting(c, portrait_id=made, language=language) for language in ("en", "el"))
    for of in (kept, gone):
        insert(c, "painting_source", painting_id=of, kind="interview", source_id=1)
    c.execute("DELETE FROM painting WHERE id = ?", (gone,))
    assert [row[0] for row in c.execute("SELECT painting_id FROM painting_source")] == [kept]


class FakeTime:
    """Stands in for the `time` module: sleeping only moves the clock."""

    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def fake_time(monkeypatch):
    fake = FakeTime()
    monkeypatch.setattr(db_module, "time", fake)
    return fake


def failing_prepare(monkeypatch, error, times):
    """Makes the step `open_db` retries raise `error` the first `times` tries; returns the list of tries."""
    real, tries = db_module._prepare, []

    def prepare(connection, path):
        tries.append(path)
        if len(tries) <= times:
            raise error
        real(connection, path)

    monkeypatch.setattr(db_module, "_prepare", prepare)
    return tries


def test_open_tries_again_while_the_database_is_locked(tmp_path, monkeypatch, fake_time):
    tries = failing_prepare(monkeypatch, sqlite3.OperationalError("database is locked"), times=2)
    with closing(open_db(tmp_path / "a.db")) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    assert len(tries) == 3
    assert fake_time.sleeps == [0.05, 0.05]


def test_a_second_try_drops_what_the_first_left_half_done(tmp_path):
    with closing(sqlite3.connect(tmp_path / "a.db", isolation_level=None)) as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("CREATE TABLE half_done (x)")
        db_module._prepare(connection, tmp_path / "a.db")
        assert not connection.in_transaction
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert connection.execute("SELECT count(*) FROM sqlite_master WHERE name = 'half_done'").fetchone()[0] == 0


def test_an_upgrade_that_meets_a_lock_is_tried_again(tmp_path, monkeypatch, fake_time):
    version_4_file(tmp_path / "a.db")
    real, tries = db_module.transaction, []

    def locked_once(connection):
        tries.append(1)
        if len(tries) == 1:
            raise sqlite3.OperationalError("database is locked")
        return real(connection)

    monkeypatch.setattr(db_module, "transaction", locked_once)
    with closing(open_db(tmp_path / "a.db", upgrade=True)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    assert len(tries) == 4  # the refused one, then one for each version from 4 to 7


def test_open_gives_up_after_5_seconds_and_retries_nothing_else(tmp_path, monkeypatch, fake_time):
    locked = sqlite3.OperationalError("database is locked")
    failing_prepare(monkeypatch, locked, times=1000)  # far more than 5 seconds hold
    with pytest.raises(sqlite3.OperationalError) as e:
        open_db(tmp_path / "a.db")
    assert e.value is locked
    assert set(fake_time.sleeps) == {0.05}
    assert 5.0 <= fake_time.now < 5.1

    fake_time.sleeps.clear()
    other = sqlite3.OperationalError("disk I/O error")
    tries = failing_prepare(monkeypatch, other, times=1000)
    with pytest.raises(sqlite3.OperationalError) as e:
        open_db(tmp_path / "a.db")
    assert e.value is other
    assert len(tries) == 1 and fake_time.sleeps == []


def test_companion_files_take_the_database_files_mode(tmp_path):
    """Two accounts in one group share the database; the umask of either must not shut the other out."""
    path = tmp_path / "a.db"
    companions = [tmp_path / "a.db-wal", tmp_path / "a.db-shm"]
    previous = os.umask(0o077)
    try:
        open_db(path).close()
        path.chmod(0o660)
        for companion in companions:
            companion.unlink(missing_ok=True)
        with closing(open_db(path)) as connection:
            connection.execute("CREATE TABLE written (x)")
            assert [companion.stat().st_mode & 0o777 for companion in companions] == [0o660, 0o660]
    finally:
        os.umask(previous)


@pytest.mark.parametrize("case", ["folder", "file", "wal", "shm"])
def test_a_database_without_permission_to_write_is_refused(tmp_path, case):
    path = tmp_path / "own" / "a.db"
    connection = open_db(path)
    if case in ("folder", "file"):
        connection.close()  # the other two need the companion files, which go with the last connection
    unwritable = {"folder": path.parent, "file": path,
                  "wal": path.with_name("a.db-wal"), "shm": path.with_name("a.db-shm")}[case]
    mode = unwritable.stat().st_mode
    try:
        unwritable.chmod(0o500 if case == "folder" else 0o440)
        with pytest.raises(DatabaseError) as e:
            refuse_unwritable(path)
        assert str(e.value) == f"database {path} cannot be used: no permission to write {unwritable}"
    finally:
        unwritable.chmod(mode)
        connection.close()


def test_a_database_in_a_folder_that_cannot_be_entered_is_not_taken_for_missing(tmp_path):
    path = tmp_path / "shut" / "own" / "a.db"
    open_db(path).close()
    shut = tmp_path / "shut"
    mode = shut.stat().st_mode
    try:
        shut.chmod(0o600)  # `Path.exists` says False here
        with pytest.raises(PermissionError):
            refuse_unwritable(path)
    finally:
        shut.chmod(mode)


def test_a_writable_database_without_companion_files_is_let_through(tmp_path):
    path = tmp_path / "a.db"
    open_db(path).close()
    assert [file.name for file in tmp_path.iterdir()] == ["a.db"]
    assert refuse_unwritable(path) is None


def test_a_missing_database_in_a_writable_folder_is_left_to_the_opening(tmp_path):
    assert refuse_unwritable(tmp_path / "a.db") is None


STORED = "zq9marker"


def stored_text_not_utf_8(*_args, **_kwargs):
    """Raises what Python's sqlite3 raises for a stored text that is not UTF-8: it quotes the text."""
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.execute(f"SELECT CAST(x'{STORED.encode().hex()}ff' AS TEXT) AS x").fetchone()


def schema_not_utf_8(path):
    """A database of this version whose schema holds a byte that is not UTF-8."""
    open_db(path).close()
    content = path.read_bytes()
    assert b"CREATE TABLE" in content
    path.write_bytes(content.replace(b"CREATE TABLE", b"CREATE TABL\xff"))


@pytest.mark.parametrize("opener", [open_db, open_db_readonly, open_db_frontdesk])
def test_a_schema_that_is_not_utf_8_is_a_damaged_database(tmp_path, opener):
    path = tmp_path / "a.db"
    schema_not_utf_8(path)

    with pytest.raises(DatabaseError) as refused:
        opener(path)

    assert str(refused.value) == f"database {path} is damaged: its schema holds text that is not UTF-8"
    # The decoding error holds the file's bytes.
    assert refused.value.__cause__ is None and refused.value.__context__ is None


def test_the_text_of_an_error_quotes_nothing_stored():
    with pytest.raises(sqlite3.OperationalError) as raised:
        stored_text_not_utf_8()
    assert STORED in str(raised.value)  # or this test would show nothing

    assert error_text(raised.value) == "a stored text is not UTF-8"
    assert error_text(sqlite3.OperationalError("disk I/O error")) == "disk I/O error"
    with pytest.raises(UnicodeDecodeError) as damaged:
        b"\xff".decode()
    assert error_text(damaged.value) == "a stored text is not UTF-8"


def test_an_upgrade_that_meets_a_stored_text_that_is_not_utf_8_does_not_quote_it(tmp_path):
    class Stops(sqlite3.Connection):
        def execute(self, sql, *args):
            if sql == "STOP":
                stored_text_not_utf_8()
            return super().execute(sql, *args)

    opened = sqlite3.connect(tmp_path / "a.db", isolation_level=None, factory=Stops)
    with closing(opened) as connection, pytest.raises(DatabaseError) as refused:
        db_module._upgrade(connection, tmp_path / "a.db", ("STOP",), 2)

    assert str(refused.value) == (
        f"database {tmp_path / 'a.db'} cannot be moved to schema version 2: a stored text is not UTF-8"
    )
