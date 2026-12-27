# Test Audit: Chief's Suggestions in `aiportal suggestions` (Round 1)

Range: `6c31b8f..013c663` in `/tmp/agy-chief-suggestions` (HEAD `013c663`).

## Seats

- **Mechanism Gamer**: `test_list_suggestions_of_both_kinds` puts only one new (`p2`) and one done (`p1`) daily suggestion (and one done interview suggestion `i1`), so flipping `ORDER BY handled_at IS NOT NULL, id` to `id DESC` (or dropping `, id`) passes the whole suite (MG-1).
- **Lost-Test Detective**: no new findings — every deleted assertion in `6c31b8f..013c663` was either bumped from schema version 3 to 4, intentionally replaced by the new idempotent/prefixed `--done` contract, or moved to `tests/test_interview_admin.py`.
- **State Corruptor**: three gaps in `db.py` upgrade/recovery coverage — `_prepare`'s `in_transaction` rollback guard is never exercised (SC-1), `_upgrade`'s `"database is locked"` re-raise for `_retry_while_locked` has no deterministic test (SC-2), and `test_an_upgraded_file_and_a_new_file_have_the_same_schema` omits `3.db` (`version_3_file`) (SC-3).
- **Protocol Pedant**: `suggestions.add_mutually_exclusive_group()` is untested — passing `--all` and `--done` together has no test in `tests/test_cli.py`, so removing the group would silently ignore `--all`, mutate the DB, and exit 0 (PP-1).

## Answers to Open Questions

### 1. Weakest spot vs. listing order
You are half right, and the weakest spot is elsewhere.
- **Listing order**: "new before done" *is* covered for both kinds in `test_list_suggestions_of_both_kinds` (`i2, i3` before `i1`; `p2` before `p1`). What is actually uncovered is **ascending by number within each group**: for `suggestion` (`p`), there is only one new (`p2`) and one done (`p1`), so `ORDER BY handled_at IS NOT NULL, id DESC` passes; for `question_suggestion` (`i`), there is only one done (`i1`), and `i2, i3` are inserted in ascending order so dropping `, s.id` passes.
- **Weaker spots**:
  1. **Hostile model text on the chief's path** (`suggestion.text`): `chief.read_suggestions` only strips/truncates without removing control characters, yet `test_model_text_cannot_move_the_cursor` only inserts hostile text into `question_suggestion`.
  2. **Upgrade recovery guards in `db.py`**: `_prepare`'s `in_transaction` rollback (L362–363) and `_upgrade`'s `"database is locked"` re-raise (L354–355) have no deterministic red test.
  3. **CLI mutual exclusion** (`--all` with `--done`): no test checks parser rejection (exit 2, stderr, no write).

### 2. Line-by-line mutant cover in `list_suggestions` and `_prepare`

**`list_suggestions` (`src/aiportal/interview_admin.py:100-131`):**
- L105–107 (interview letter `"i"`, heading, `question_suggestion JOIN interview` columns): `test_list_suggestions_of_both_kinds`, `test_interview_commands_read_and_write_the_database`.
- L108 (`ORDER BY s.handled_at IS NOT NULL, s.id`): dropping `s.handled_at IS NOT NULL` or changing `s.id` to `DESC` → `test_list_suggestions_of_both_kinds`; dropping `, s.id` alone (keeping `s.handled_at IS NOT NULL`) → **NONE** (rowid scan matches insertion order `2, 3`; only one done row `i1`).
- L110–111 (daily letter `"p"`, heading, `suggestion` columns): `test_list_suggestions_of_both_kinds`.
- L112 (`ORDER BY handled_at IS NOT NULL, id`): dropping `handled_at IS NOT NULL` → `test_list_suggestions_of_both_kinds`; changing `id` to `id DESC` or dropping `, id` → **NONE** (only one new `p2` and one done `p1`).
- L117–120 (`handled_at is not None`, `done += 1`, `if not with_done: continue`): `test_list_suggestions_of_both_kinds`, `test_list_suggestions_when_all_are_done`.
- L121–122 (`state`, formatted header line with `created_at[:10]`, `editor_id`, `state`): `test_list_suggestions_of_both_kinds`.
- L123–124 (`if row["withdrawn_at"] is not None: line += "  (interview withdrawn)"`): `test_list_suggestions_of_both_kinds`.
- L126 (`section += _indented(row["text"], "  ")`): `test_list_suggestions_of_both_kinds` (margin/multiline) and `test_model_text_cannot_move_the_cursor` (sanitization via shared loop; **NONE** for a `suggestion`-only break).
- L127–128 (`if section: lines += [*([""] if lines else []), heading, *section]`): `test_list_suggestions_of_both_kinds` (separator), `test_list_suggestions_when_all_are_done` & `test_interview_commands_read_and_write_the_database` (omitting empty section).
- L129–130 (`if done and not with_done: lines += ["" if lines else "no new suggestions", f"({done} done; --all shows them)"]`): `test_list_suggestions_of_both_kinds` (separator & count) and `test_list_suggestions_when_all_are_done` (`"no new suggestions"`).
- L131 (`return lines or ["no suggestions yet"]`): `test_no_suggestions`.

**`_prepare` (`src/aiportal/db.py:360-374`):**
- L362–363 (`if connection.in_transaction: connection.execute("ROLLBACK")`): **NONE** (`test_open_tries_again_while_the_database_is_locked` patches `_prepare` before it runs).
- L365 (`version = _version_of(connection, path, *range(1, SCHEMA_VERSION + 1))`): `test_unknown_schema_version_is_refused`, `test_non_empty_file_without_a_version_is_refused`, `test_a_schema_that_is_not_utf_8_is_a_damaged_database`, and the v1/v2/v3 upgrade tests.
- L366 (`PRAGMA journal_mode = WAL`): `test_new_file_gets_schema_and_wal`, `test_companion_files_take_the_database_files_mode`.
- L367 (`PRAGMA foreign_keys = ON`): `test_new_file_gets_schema_and_wal`, `test_entry_needs_its_assignment`.
- L368–369 (`if version == 0: connection.executescript(_SCHEMA)`): `test_new_file_gets_schema_and_wal` (and all `open_db` fixture tests).
- L371–373 (`for target, statements in _UPGRADES: if version < target: _upgrade(...)`): `test_a_version_1_file_is_upgraded_and_keeps_its_rows`, `test_a_version_2_file_is_upgraded_and_keeps_its_rows`, `test_a_version_3_file_is_upgraded_and_its_suggestions_are_new`, `test_a_version_1_file_goes_through_every_version`, `test_an_upgraded_file_and_a_new_file_have_the_same_schema`.

### 3. Chief's text reaching the terminal
`chief.read_suggestions` (`src/aiportal/chief.py:31-32`) only calls `.strip()` and truncates to 500 characters; it does not strip escape or control characters. Today, `list_suggestions` sends both `question_suggestion.text` and `suggestion.text` through the same `_indented(row["text"], "  ")` call, so `test_model_text_cannot_move_the_cursor` (`tests/test_interview_admin.py:290-304`) catches a break in `_indented`/`printable` as long as both tables share that line. However, **no test inserts hostile text into `suggestion`** (`add_prompt_suggestion`): if the daily path were ever formatted separately and stopped calling `_indented`/`printable`, **zero tests** would go red.

### 4. What I read least
Outside the four scoped test files and `tests/test_chief.py`, I only grepped the remaining ~30 files under `tests/` (such as `tests/test_newsroom.py`, `tests/test_interview.py`, `tests/test_frontdesk_*.py`, and `tests/test_release.py`) and did not read lines 1–779 of `tests/test_cli.py` outside the `6c31b8f..013c663` diff hunks.

## Discarded Items (below medium floor)
1. `tests/test_cli.py:856-865` (`test_every_done_on_the_line_counts`): does not assert `captured.err == ""` (low: stream hygiene; exit 0 and exact stdout are checked).
2. `tests/test_db.py:815-830` (`open_db_frontdesk` and `open_db_readonly` refusal tests): test versions 0, 1, 2, and 5, not `version_3_file` (outside the four `db.py` functions in scope, and `_version_of` checks `version not in (SCHEMA_VERSION,)` directly).

## Findings

```json
[
  {
    "seat": "Mechanism Gamer",
    "id": "MG-1",
    "file": "src/aiportal/interview_admin.py",
    "line": 112,
    "quoted_line": "            \" FROM suggestion ORDER BY handled_at IS NOT NULL, id\"",
    "claim-type": "missing-test",
    "evidence": "test_list_suggestions_of_both_kinds (tests/test_interview_admin.py:198-219) inserts only one done (p1) and one new (p2) daily suggestion, and only one done interview suggestion (i1); mutating id to id DESC on line 112 leaves the suite green.",
    "missing_test": "test_list_suggestions_orders_by_id_within_new_and_done: insert at least two new and two done rows in both suggestion and question_suggestion (with non-monotonic created_at) and assert list_suggestions(db, with_done=True) orders new before done and ascending by id inside each group.",
    "severity": "medium",
    "detail": "While new-before-done is asserted for both tables, the ascending id tiebreaker is completely untested for the daily suggestion table and for done rows of both tables."
  },
  {
    "seat": "State Corruptor",
    "id": "SC-1",
    "file": "src/aiportal/db.py",
    "line": 362,
    "quoted_line": "    if connection.in_transaction:  # a schema script stopped halfway",
    "claim-type": "missing-test",
    "evidence": "test_open_tries_again_while_the_database_is_locked (tests/test_db.py:940-945) monkeypatches _prepare before it runs, so no test ever calls _prepare with connection.in_transaction == True.",
    "missing_test": "test_prepare_rolls_back_a_leftover_transaction_before_retrying: start a transaction on a fresh connection, call _prepare(connection, path), and assert it rolls back, creates schema version 4, and leaves connection.in_transaction False.",
    "severity": "medium",
    "detail": "Deleting lines 362-363 leaves the entire test suite green; a retry after an interrupted schema script would fail with a nested-transaction error."
  },
  {
    "seat": "State Corruptor",
    "id": "SC-2",
    "file": "src/aiportal/db.py",
    "line": 354,
    "quoted_line": "        if \"database is locked\" in str(error):",
    "claim-type": "missing-test",
    "evidence": "test_open_tries_again_while_the_database_is_locked patches _prepare rather than _upgrade, and test_eight_upgrades_at_once_all_succeed uses busy_timeout=5000; no deterministic test raises OperationalError('database is locked') inside _upgrade.",
    "missing_test": "test_upgrade_reraises_locked_error_for_retry: inject sqlite3.OperationalError('database is locked') once during _upgrade on a version_3_file and assert open_db retries via _retry_while_locked and finishes at schema version 4 rather than raising DatabaseError.",
    "severity": "medium",
    "detail": "Deleting the lock re-raise in _upgrade would wrap lock contention in DatabaseError and abort upgrades instead of retrying, without failing any deterministic test."
  },
  {
    "seat": "State Corruptor",
    "id": "SC-3",
    "file": "tests/test_db.py",
    "line": 860,
    "quoted_line": "        for name in (\"1.db\", \"2.db\"):",
    "claim-type": "missing-test",
    "evidence": "test_an_upgraded_file_and_a_new_file_have_the_same_schema (tests/test_db.py:856-862) checks upgraded 1.db and 2.db against new.db via schema_of, omitting 3.db (version_3_file).",
    "missing_test": "Add version_3_file(tmp_path / '3.db') and include '3.db' in test_an_upgraded_file_and_a_new_file_have_the_same_schema so schema_of(upgraded) == schema_of(new) is asserted for every starting version.",
    "severity": "medium",
    "detail": "Starting from version 3 is the live production upgrade path; omitting 3.db from the full schema_of comparison means a v3-specific schema drift in this or a future migration would go unnoticed."
  },
  {
    "seat": "Protocol Pedant",
    "id": "PP-1",
    "file": "src/aiportal/cli.py",
    "line": 591,
    "quoted_line": "    which = suggestions.add_mutually_exclusive_group()",
    "claim-type": "missing-test",
    "evidence": "tests/test_cli.py never invokes suggestions with both --all and --done; removing add_mutually_exclusive_group() leaves the suite green while letting --all --done i1 silently mutate the DB and exit 0.",
    "missing_test": "test_suggestions_all_and_done_are_mutually_exclusive: invoke cli.main(['suggestions', '--all', '--done', 'i1']) against interview_file, assert SystemExit(2), non-empty stderr naming the conflict, empty stdout, and that i1 remains unhandled in the database.",
    "severity": "medium",
    "detail": "The parser's mutual exclusion between --all and --done has zero test coverage, so a refactor that drops the group would silently turn a refused command into a write."
  }
]
```

[VERIFIED: src/aiportal/db.py, src/aiportal/interview_admin.py, src/aiportal/cli.py, src/aiportal/chief.py, tests/test_db.py, tests/test_interview_admin.py, tests/test_cli.py, tests/test_backup.py, tests/test_chief.py]
