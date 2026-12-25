# Panel review, round 3: plan F (front desk)

Artifact: `docs/superpowers/plans/2026-12-25-aiportal-f-front-desk.md` at commit `c4580f5` (branch `f-front-desk`, clean working tree).

## Axiom Breaker
no new findings

Not examined: Flask, Werkzeug, Jinja2, and `itsdangerous` runtime internals; live `~/.local/share/aiportal/aiportal.db` and the frozen timer checkout; `pyproject.toml` and `uv.lock` (outside the brief's file list).

## Cascade Analyst
no new findings

Not examined: `tests/test_newsroom.py` (beyond the plan's description of its helpers and invariants); runtime filesystem permissions and disk-full behavior.

## Activation Auditor
no new findings

Verified no collisions for:
- CLI commands (`cli.py:296-302`): existing `models`, `probe`, `poll-once`, `poll-report`, `newsroom-run`, `newsroom-status`; planned `db-upgrade`, `frontdesk`.
- Settings / env vars (`settings.py:36-42`): existing `AIPORTAL_GATEWAY_URL`, `AIPORTAL_GATEWAY_KEY_FILE`, `AIPORTAL_DATA_DIR`, `AIPORTAL_ROSTER_FILE`, `AIPORTAL_DB_FILE`, `AIPORTAL_NEWSROOM_FILE`, `AIPORTAL_PROMPTS_FILE`; planned `AIPORTAL_FRONTDESK_FILE`, `AIPORTAL_COOKIE_SECRET_FILE`.
- Routes: all under the new Flask app (`/`, `/arena`, `/matchup/<int:matchup_id>`, `/matchup/<int:matchup_id>/react`, `/models`, `/models/<editor_id>`, `/about`, `/feed.xml`).
- Port: `31420` (does not collide with 3000, 3001, or 31415).

Not examined: `config/newsroom.toml`, `config/roster.toml`, `tests/data/*`.

## Protocol Pedant
no new findings

Cross-checked signatures, strings, and test expectations across Tasks 1–7 after folds 1–14:
- `list_matchups` returns empty entry text without reading `text` (Task 4 lines 368, 390); `closed_entries_of` serves the profile page (Task 4 line 369, Task 7 line 684).
- `FormToken` carries `reader` across Task 3 (lines 240–244, 273) and Task 6 (lines 583, 592, 628–630).
- `RateLimiter` signature, /24 keying, idle eviction, and lock agree across Task 6 (lines 566–568, 588, 656–658).
- 503 logging rule agrees between Task 6 line 577 and `test_a_vote_when_the_database_is_gone_tells_the_reader` (lines 648–649).
- Upgrade re-read inside `transaction()` agrees with `test_eight_upgrades_at_once_all_succeed` (Task 1 lines 117, 159).
- `test_a_vote_after_closing_is_refused` fetches at `T0 + 23h` and posts at `T0 + 24h` (Task 6 line 635), keeping the 12-hour token fresh.
- `test_attempts_count_only_closed_matchups_and_reachable_calls` uses fourth editor `"delta-4"` in slot 4 (Task 4 lines 438–442).

Not examined: `tests/test_cli.py`, `tests/test_newsroom.py` in full, and the spec file `docs/superpowers/specs/2026-12-22-aiportal-design.md` (relied on the plan's spec-coverage summary and earlier rounds).

## State Corruptor
no new findings

Checked the three folded state paths:
- Reader id in `FormToken`: generated fresh on `GET` when no valid cookie exists, never set as a cookie on `GET`, used on `POST` when no valid cookie exists, so a double click hits `NOT EXISTS (... reader_id = :reader)` and returns `already` with the same cookie on both 303 responses.
- Upgrade re-read: `open_db` sets `PRAGMA busy_timeout = 5000` before reading, re-reads `PRAGMA user_version` inside `BEGIN IMMEDIATE` (`transaction()`), and skips statements if already version 2; failure rolls back cleanly to version 1.
- Rate limiter lock: guarded by `threading.Lock`, evicts keys idle >60s on every call, keyed by /24 IPv4 network (or address text when non-IPv4).

Not examined: actual concurrent execution under `flask.Flask.run(threaded=True)` (`HYPOTHESIS`: single-process threaded WSGI behaves as expected with `threading.Lock` and per-request SQLite connections).

End of seam f-plan-panel round 3.
PANEL VERDICT: CLEAN
