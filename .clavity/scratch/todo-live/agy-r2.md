# Capstone Round 2 Analysis: `6655e32..19bec66b31e0be829a1d354213417c1eb4af4f45`

REVIEW-ONLY analysis of the committed diff (`src`, `ops`, `tests`, `config`, `pyproject.toml`, excluding `uv.lock`). No files were modified outside this report and the required reply file; no tests, mutating commands, or gateway requests were run.

## Round 1 Fixes (`1af4fc9..19bec66`)

- `ops/public/release.py:219`: `except (StepFailed, OSError)` now catches `OSError` from the opening `print("checking both checkouts and the commit", flush=True)` (line 208) and re-raises `StepFailed(f"{error}\nnothing was stopped")`. `main()` routes that through `report()`, which writes the report file and suppresses `OSError, ValueError` when printing to stderr. No new fault introduced.
- `ops/public/release.py:276-279`: `with suppress(OSError)` wraps `_warn_of_other_units(places)` and `say(f"released {full}")`. If `stderr` fails on the first unit warning, the loop in `_warn_of_other_units` exits early, skipping the second unit check—harmless because `stderr` is already broken and could not print the second warning either.
- `src/aiportal/db.py:299-301`: `error_text` now returns `"a stored text is not UTF-8"` for any `UnicodeDecodeError` in addition to `sqlite3.OperationalError` starting with `"Could not decode to UTF-8 column"`. All callers (`backup.py:90,148`, `cli.py:627`, `db.py:349`, `frontdesk/app.py:350`, `frontdesk/wsgi.py:52`) are database error paths. No regression found.
- `tests/test_newsroom.py:1135-1159`: `BREAKING` is now a list covering both halves of the invariants (including `waiting`, `range_v4_bits`, and `assignment_id = 1` for interview attempts).

## Seat-by-Seat Analysis

### 1. Regression Hunter
No blocking regression found in the round 1 fixes. `release.py:219` cleanly handles a closed stdout before anything is stopped; `release.py:276-279` prevents a closed terminal after HTTP 200 from calling the release failed; `db.py:299` handles `UnicodeDecodeError` consistently across all database error-formatting callers.

### 2. Operator at 3 a.m.
No blocking defect found.
- `src/aiportal/cli.py:453-463`: `newsroom-status` without a usable key now prints explicit `unknown (not asked: no usable key)` and `gateway: not asked (no usable key)` lines instead of silently omitting them, then prints `key_error` to stderr and exits 1.
- `ops/public/README.md` accurately documents the report file path (`~/.local/state/aiportal`), the 10-minute command timeout, and `.left-` backup of the existing cookie secret by `undo.py`.
- `ops/public/release.py:303-306` and `ops/public/undo.py:378-381` refuse `AIPORTAL_*` environment variables before touching state.

### 3. Upgrade Pathologist
No blocking defect found when running the new `release.py` against checkouts at `875f32f`.
- `db-backup` stdout format (`"backed up to "`) is unchanged between `875f32f` and `19bec66`.
- Database schema stays at version 3, so `db-upgrade` is a no-op.
- `pyproject.toml` pins `httpx>=0.29,<0.30`; `uv sync --locked --python /usr/bin/python3.14 --project ...` handles it using `uv.lock`.
- `config/roster.toml` changes (`MISTRAL`, `GEMMA`) and `config/prompts.toml` change (`favourite-writing`) take effect on restart without schema incompatibility.

### 4. Concurrency Clockmaker
No blocking defect found.
- `src/aiportal/newsroom.py:184`: `day` is captured before `_on_duty` and the chief call so a call crossing local midnight cannot claim the next day's edition slot; `_may_start` (`newsroom.py:521-529`) checks `closed_at IS NULL OR day = ?`.
- `src/aiportal/frontdesk/store.py:62-64`: `MatchupView.closed(now)` uses `now >= self.voting_closes_at`, matching the SQL boundary used by voting in `app.py:161,170,464` and `feed.py:77`.
- `ops/public/undo.py:404`: `stop_on_hangup()` is installed after the user confirms `undo`. `move_back()` catches `BaseException` to clean up `.partial` before a link or attach `checked_copy` after (`undo.py:213-229`).

### 5. Contract Lawyer
No blocking defect found.
- `unreachable` (`src/aiportal/gateway.py:266`, now including `httpx.ConnectTimeout`):
  - `newsroom.py:213-217` (`start_edition`): closes the attempt, writes `gateway_closed`, returns `None`.
  - `newsroom.py:368-380` (`_take_no_answer`): returns assignment to `'pending'`, rolls back `calls_used` by 1, returns `"unreachable"`.
  - `newsroom.py:482-483` (`_fill_slots`): returns `True` immediately on `"unreachable"`.
  - `newsroom.py:440-466` (`settle`): closes the edition once `now >= deadline_at`.
  - `interview.py:173-211` (`work_interview`): makes at most one call per firing and checks `now >= deadline_at` before calling `_ask`.
  - `interview.py:247-254` (`_ask`): rolls back `calls_used` by 1 on `unreachable` and does not set `wait_until` (only `refused` sets `wait_until`).
- `authorship_ok` (`src/aiportal/roster.py:111-116`): all callers (`interview.py:270`, `newsroom.py:332`, `poll.py:34`, `trial.py:267,283,320`) pass `(editor, routed_via)`; ASCII-only lowercasing avoids false matches on non-ASCII letters (`K`, `ß`).
- `load_roster` (`src/aiportal/roster.py:56`): refuses blank `id` and blank `upstream_ids` entries; no caller expects them.
- `MatchupView.closed`: all callers pass aware UTC `now`.
- `_expanded` (`src/aiportal/settings.py:55-56`): rejects `"\0"` with `SettingsError`.

### 6. Test Sceptic
No blocking defect found.
- `db`, `clock`, and `app` fixtures were moved to `tests/conftest.py:67-93`.
- Only `test_frontdesk_interview_store.py:19`, `test_frontdesk_store.py:23`, and `test_interview_admin.py:22` define their own `db` fixture (and `test_frontdesk_served.py:354` defines a WSGI `app` inside a string literal `SOURCE`).
- `test_frontdesk_address.py`, `test_frontdesk_interviews.py`, `test_frontdesk_matchup.py`, and `test_frontdesk_pages.py` all use the shared `conftest.py` fixtures and `frontdesk_app` helpers.

## Findings Left Out as Too Small (Low)

1. `tests/test_page_totals.py:13`: still imports `CONFIG, SECRET, form` via `test_frontdesk_matchup` rather than directly from `frontdesk_app` (works today because `test_frontdesk_matchup.py` re-exports them, but couples the test to a sibling test module).
2. `src/aiportal/newsroom.py:553`: `run_once` still calls `work_interview` in the same firing after `_fill_slots` returned on `unreachable`, so a hanging TCP connect can incur two connect timeouts in one firing (bounded by the timer and `deadline_at`).

## Open Questions

1. **How `unreachable` travels**: Mostly wrong on both fears (infinite loop within a firing, or waiting forever). Within one firing, `start_edition` returns `None`, `_fill_slots` returns `True` immediately on `unreachable` (`newsroom.py:482-483`), and `work_interview` makes at most one call (`interview.py:173-211`). Across firings, both `settle` (`newsroom.py:440-466`) and `work_interview` (`interview.py:201`) terminate at `deadline_at`. Where I would look instead: `interview.py:247-254` sets `wait_until` only on `refused`, not `unreachable`, so a gateway that hangs at TCP connect is retried on every firing until `deadline_at` without backoff; and `run_once` (`newsroom.py:553`) still calls `work_interview` after the edition just saw `unreachable`.
2. **Ctrl-C after fetch printing a way back**: Acceptable as a conservative rule (pinned earlier), though misleading when the release actually succeeded. The outcome neither the code nor the prompt names is a release that is already live and healthy (HTTP 200 already returned) receiving `Ctrl-C`/`SIGHUP`/`SIGTERM` during lines 274–279: `OSError` is suppressed there, but `KeyboardInterrupt` is not, so the script exits 130 and prints `failed: comparing the installed units` plus `_way_back`.
3. **What only the real machine can show**: Real `systemd` + `sudo` + `SIGHUP`/`SIGTERM` behavior during `release.py`/`undo.py` (including whether a child outlives the 10-minute timeout kill); real `os.fsync`/`os.link`/`umask` and group permissions across `/var/lib/aiportal`, `/var/lib/aiportal-web`, and `/opt/aiportal`; live `httpx.ConnectTimeout` and Caddy/gunicorn behavior on `127.0.0.1:31415` and `https://kirgoussios.com/about`; and `dpkg-query` output in `_gateway_version()`.
4. **What cannot be determined from this diff alone**: Whether the live host's installed `/etc/systemd/system/aiportal-frontdesk.{socket,service}` units match `/opt/aiportal/ops/public/...` (need host inspection); whether the live gateway actually hangs on TCP connect versus response read (need journal/gateway logs to know if missing `unreachable` backoff matters in practice); and whether `uv sync --locked` resolves cleanly on the host's Python 3.14 after pinning `httpx>=0.29,<0.30` (need the live sync result).

## Verdict

No blocking defects found in the round 2 diff.

```json
[]
```

End of the brief for round 2 of the todo-live capstone.
[VERDICT: NO DEFECTS]
