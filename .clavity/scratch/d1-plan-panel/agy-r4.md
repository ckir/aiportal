# Panel Round 4 Analysis: Plan D1 (`docs/superpowers/plans/2026-12-25-aiportal-d1-serving-code.md`)

HEAD: `3fc88a8` (branch `main`). Review-only; no repository files modified.
Throwaway tests run from `/tmp/agy-d1-plan-panel/` with `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=tests uv run --no-sync pytest -q -p no:cacheprovider -c /dev/null -p conftest <file>`.
All items in the round-4 already-folded ledger were verified against `git diff 33ad70a..3fc88a8` and not re-raised.

---

## Seats

- **Axiom Breaker:** no new findings.
- **Cascade Analyst:** no new findings.
- **Boundary Smuggler:** no new findings.
- **State Corruptor:** no new findings.
- **Protocol Pedant:** no new findings.
- **Dependency Cynic:** no new findings.
- **Literal Implementer:** no new findings.
- **Mechanism Gamer:** no new findings.
- **Blindspot Auditor:** no new findings.
- **Resource Vampire:** no new findings.
- **Activation Auditor:** no new findings.

---

## Axiom Breaker's Plan-versus-Design Trace (Sections 5.1–5.8)

- **5.1 The production server:**
  - gunicorn dep, WSGI entry, refusal of missing/old DB → Task 3.
  - Config file (1 worker, threads + reason, no access log, errors to stderr, timeout, keepalive, limits) → Task 3 (`ops/public/gunicorn.conf.py`, Decision 4).
  - Systemd socket or named path, never network port, fail closed → Task 3.
  - `[to measure, D1]` default bind, slow clients under gthread, 411/413/lengths, Python 3.14 & no headers logged → "What gunicorn 27.0.1 does" header + Tasks 3 & 10.
  - G6 bar (5 s) / measurement file → Task 10.
  - `frontdesk` refuses `host` other than `127.0.0.1` / `::1` → Task 2.
  - **Uncarried sentences:** none.
- **5.2 The reader's address:**
  - Setting, empty default, strict header-only, no fallback, refused before rate limiter, own header name, never logged/stored → Tasks 2, 3, 4 & 9.
  - **Uncarried sentences:** none.
- **5.3 Logs:**
  - `request failed outside the application` limit (tightened to type only), gunicorn silenced, `Exception on <path>` replaced, marker test across error paths → Tasks 3 & 4.
  - **Uncarried sentences:** none.
- **5.4 Defects fixed:**
  - Departed model 404 + stored name + `[to measure]` matchup-only check → Task 5 & Decision 11.
  - Control chars removed at render time → Task 5.
  - Non-ASCII digits 404 on numeric routes → Task 5.
  - Rate limiter bounded & no full scan (Decision 10 documents replacing "at most once a window") → Task 6.
  - Cookie secret wording + empty file healed mode 600 + warning without secret → Task 6.
  - About page voter text `[owner]` → Task 6.
  - **Uncarried sentences:** none.
- **5.5 Counting:**
  - GET 200 by UTC day & 10 kinds, in memory, atomic replace to `page-totals.json` beside DB, read on start, bad/wrong-shape moved aside, unreadable left alone, write failure retried & logged → Task 7.
  - Readers who acted + read-only command + missing-file message → Task 7.
  - About page notes page totals include robots → Task 6.
  - **Uncarried sentences:** none.
- **5.6 Backup:**
  - SQLite backup, UTC name, integrity check, keep 14, temp→final, failure removes only temp copy, folder outside DB dir & refuses group/other-writable → Tasks 1 & 8.
  - Daily user timer unit → Task 9.
  - **Uncarried sentences:** none.
- **5.7 Two accounts, one database:**
  - Companion files inherit DB mode 660 under umask 077 → Task 9 (`test_companion_files_take_the_database_files_mode`).
  - Settings file lookup order, no merge, `AIPORTAL_SETTINGS_FILE` refused inside file, non-empty strings, env wins, bad/missing-named fatal → Task 1.
  - No command creates a DB except newsroom's first run → Tasks 1 (`_db_upgrade`), 7 (`readers`), 8 (`db-backup`).
  - `page-totals.json` created readable by group (mode 640) → Task 7.
  - **Uncarried sentences:** none (old DB rename & two-account check belong to D2 by design).
- **5.8 Files D1 ships for D2:**
  - `ops/public/` templates, fixed paths, `@OWNER@` only placeholder, TOML/path/placeholder tests → Tasks 3 & 9.
  - **Uncarried sentences:** none.

---

## Throwaway Test Results (`/tmp/agy-d1-plan-panel/`)

- `test_sketches.py` (`2 failed, 4 passed in 0.40s`):
  - `test_t1_named_file`: failed as expected (`load_settings` does not read `settings.toml` yet; returned `/env/aiportal.db`).
  - `test_t1_no_file_anywhere`: passed.
  - `test_t1_db_upgrade_missing`: failed as expected (`cli.main(["db-upgrade"])` currently creates the file and returns `0`).
  - `test_t2_helpers_and_client`: passed (all helper imports from `tests/test_frontdesk_matchup.py` and `frontdesk_data.py` resolve; `replace(CONFIG, client_address_header=...)` raises `TypeError` as expected before Task 2).
  - `test_t3_gunicorn_conf_exec`: passed (`bind` and `wsgi_app` defined as specified with `AIPORTAL_SOCKET` set).
  - `test_t8_backup_progress_mid_copy`: passed (5 matchups × 3 × 9,000-char texts exceeded 60 pages; `remaining > 0` on first `progress` callback with `pages=16`; mid-copy `record_reaction` via second connection succeeded; `PRAGMA integrity_check` returned `"ok"`).
- `test_t7_t9.py` (`2 passed in 0.14s`):
  - `test_t7_readers_fixture_data`: passed (`record_reaction` accepts reactions dated 2026-12-24 and 2026-12-25 on `add_matchup` fixtures).
  - `test_t9_companion_files_take_db_mode`: passed (under `os.umask(0o077)`, `-wal` and `-shm` created at mode `0o660` after `chmod 660` on DB file).

---

## Answers to the Four Questions

1. **Sketches run and results:** Ran 8 throwaway tests across Tasks 1, 2, 3, 7, 8, and 9 (`test_sketches.py` and `test_t7_t9.py`). All 6 runnable-today checks passed (including `test_t8_backup_progress_mid_copy` and `test_t9_companion_files_take_db_mode`), and the 2 pre-implementation Task 1 checks failed for the exact expected reason.
2. **Design section 5 sentences with no task:** None. Every sentence in sections 5.1–5.8 is carried by a task (with D2-only items explicitly scoped to D2 in the design).
3. **Ready for an implementer to start today?** Yes. All four rounds of findings are resolved, the round-3 fold diff (`33ad70a..3fc88a8`) is clean, and every runnable test sketch matches today's codebase.
4. **What I did not read or could not determine:** Could not run gunicorn-dependent Task 3 tests (`gunicorn` is not yet installed in the venv) or start a live server / systemd unit (review-only); did not re-read unchanged files (`config.py`, `feed.py`, `identity.py`, `interview_store.py`, `store.py`, `README.md`, `TODO.md`, or gunicorn source) in this round.
