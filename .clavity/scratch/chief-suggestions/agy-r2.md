# Capstone Review Round 2: Chief's Suggestions (`6c31b8f..013c663`, delta `265e317..013c663`)

Clone reviewed: `/tmp/agy-chief-suggestions` (HEAD `013c663`).
Review-only pass: no repository edits, no git commands in owner's repo, no test suite, no gateway calls.

## 1. Fold Auditor

- **AB-1 (overlapping/duplicate `--done` items refused with false "already done" error):**
  - Folded in `013c663` (`src/aiportal/interview_admin.py:139-165`).
  - `_mark_done` checks `SELECT 1 FROM {table} WHERE id BETWEEN ? AND ?` inside `with transaction(db):` (`BEGIN IMMEDIATE`). If no row exists in the ID/range, it raises `ValueError("no suggestion {item}" | "no suggestions in {item}")` and rolls back the whole transaction. Otherwise it runs `UPDATE {table} SET handled_at = ? WHERE id BETWEEN ? AND ? AND handled_at IS NULL`, preserving earlier `handled_at` timestamps, and reports `"suggestions {item}: {changed} marked done"` for ranges or `"suggestion {item} marked done"` / `"suggestion {item} was already done"` for single IDs.
  - Edge cases checked:
    - Duplicate single (`i1 i1`), overlapping range+single (`p1-p3 p3`), already-done single (`p2`) and range (`p2-p2`) all succeed without overwriting `handled_at`.
    - Nonexistent single (`p9`, `p0`), empty range (`p6-p9`), reversed range (`p4-p1`), and `p1-0` (`found[4] == "0"` is truthy, so `first=1, last=0` -> empty `BETWEEN`) all refuse and roll back prior items in the same call.
    - Concurrency: `BEGIN IMMEDIATE` prevents a newsroom run from interleaving between `SELECT 1` and `UPDATE`, and `AND handled_at IS NULL` protects existing timestamps.
- **PP-1 (repeated `--done` silently dropped earlier IDs):**
  - Folded in `013c663` (`src/aiportal/cli.py:592-593`) with `action="extend", nargs="+"`.
  - Verified with `argparse`: omitting `--done` leaves `args.done is None` (so `writes` stays `False`), `--done i1 --done i2` yields `['i1', 'i2']`, `--done i1 i2 --done p1-p3` yields `['i1', 'i2', 'p1-p3']`, and mutual exclusion with `--all` still holds.
  - Covered by new CLI test `test_every_done_on_the_line_counts` (`tests/test_cli.py:856-865`).
- **RE-1 (stale line on version 4 in `docs/superpowers/specs/2026-12-25-aiportal-serving-design.md:122`):**
  - Folded in `013c663`: now reads `Version 4 stayed free for N2a until \`suggestion.handled_at\` took it on 2026-12-27.` Consistent with line 88 and `README.md:129`.
- **Seat verdict:** no new findings.

## 2. Mechanism Gamer

- **`_SCHEMA_V3` in `tests/test_db.py` vs. what version 3 programs really wrote:**
  - Extracted `_SCHEMA` from `6c31b8f:src/aiportal/db.py` (substituting `{SCHEMA_VERSION}` -> `3`) and compared character-for-character against `_SCHEMA_V3` in `tests/test_db.py:233-412`: **exact match**.
  - Ran a small trial under `/tmp/agy-suggest/v3check` upgrading a `_SCHEMA_V3` database via `open_db` and comparing `schema_of(upgraded)` against `schema_of(new)`: **exact match (`True`)**.
- **Assertions in new/changed tests across `6c31b8f..013c663`:**
  - `tests/test_db.py`: `test_a_version_3_file_is_upgraded_and_its_suggestions_are_new` checks `user_version == 4` and `(text, handled_at) == ("Why?", None)`; `test_an_upgrade_from_3_that_cannot_finish_leaves_version_3` checks the exact `DatabaseError`, `user_version == 3`, and row preservation.
  - `tests/test_interview_admin.py`: `test_marking_again_does_no_harm_and_keeps_the_first_time` asserts all 6 return lines and exact `handled(suggested)` timestamps (`p2` kept `AT`); `test_a_refused_suggestion_marks_none` asserts exact `ValueError` text and full rollback of `"p1"`.
  - `tests/test_cli.py`: `test_every_done_on_the_line_counts`, `test_interview_commands_read_and_write_the_database`, `test_interview_command_refusals_go_to_standard_error`, and `test_newsroom_status_with_a_withdrawn_interview_and_a_suggestion` assert exit codes and exact stdout/stderr.
  - `tests/test_backup.py`: `test_a_copy_of_another_version_is_refused` asserts both matching (`None`) and mismatching version strings.
- **Seat verdict:** no new findings.

## 3. Reader's Advocate

- Checked `src/aiportal/cli.py` help text (`suggestions`, `--done`, `--all`, `newsroom-status`), `README.md` (lines 95-96, 129), and all user-facing strings in `src/aiportal/interview_admin.py`.
- Headings name the exact config files (`config/interview.toml`, `config/prompts.toml`); `--done` help and error messages give concrete examples (`p7, i2 or p1-p7`); bare numbers get an immediate actionable hint (`say i1 (for interviews) or p1 (for the daily edition)`); success/already-done outputs (`suggestion p2 was already done`, `suggestions p1-p3: 2 marked done`) are plain, short, and unambiguous for a non-native English speaker.
- **Seat verdict:** no new findings.

## 4. Open Questions

1. **Could someone type something after `--done` that marks a suggestion they did not mean?**
   - Syntax guards reject malformed IDs, bare numbers, mixed prefixes (`p1-i3`), and reversed ranges (`p4-p1`) before committing anything.
   - However, three realistic slips can still mark unintended suggestions (with no built-in undo): typing the wrong prefix (`p2` instead of `i2` when both IDs exist), mistyping a wide upper bound in a range (`p1-p15` instead of `p1-p5`, since ranges skip gaps and mark every existing row up to the upper bound), or passing an open-ended range (`p1-p999`) that sweeps up a newly inserted suggestion the owner has not yet read.
2. **What to look at first after the release to know the live database is healthy:**
   - Run `aiportal newsroom-status` (confirms v4 open, last edition/interview intact, and plausible `new suggestions: N for the daily edition, M for interviews` counts).
   - Run `aiportal suggestions` (confirms existing chief's suggestions appear as `new` under `config/prompts.toml` alongside interview suggestions).
   - Check `systemctl status aiportal-frontdesk.service` / live HTTP response from the site (confirms gunicorn restarted cleanly on schema v4 with writable DB/WAL/SHM permissions).
   - Confirm the pre-upgrade v3 backup from `release.py` is present in the backups folder.
3. **What would hold this release back:**
   - Nothing in `6c31b8f..013c663`. Only an operational failure during `release.py` pre-flight (dirty checkout, commit mismatch, failed pre-upgrade backup) or the full `pytest` suite not yet being green on `013c663`.
4. **What was read least, or cannot be explained:**
   - Did not run `pytest` (prohibited by review-only scope), so I cannot independently verify the claim that eight mutants turn tests red.
   - Did not re-read unchanged frontdesk views/templates, newsroom loops, or the unchanged portions of `tests/test_cli.py` and `tests/test_backup.py`.

## 5. Discarded Items

- `tests/test_db.py:856-862` (`test_an_upgraded_file_and_a_new_file_have_the_same_schema`) tests `1.db` and `2.db` against `new.db` without adding `3.db`; discarded because `1.db` and `2.db` both execute `_UPGRADE_FROM_3` to reach v4, and a direct trial confirmed upgraded v3 matches fresh v4 identically.
- `no suggestions in p4-p1` on a reversed range when `p1..p4` exist is slightly terse, but safely refuses with rollback and the help/error text already shows ascending `p1-p7`.

## 6. Findings JSON

```json
[]
```
