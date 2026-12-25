# Panel Round 3 Analysis: Plan D1 (`docs/superpowers/plans/2026-12-25-aiportal-d1-serving-code.md`)

HEAD: `33ad70a` (branch `main`). Review-only; no repository files modified.
All items in the round-3 already-folded ledger were verified against the diff (`757081b..33ad70a`) and not re-raised.

---

## Axiom Breaker
no new findings

## Cascade Analyst
no new findings

## Boundary Smuggler
no new findings

## State Corruptor
no new findings

## Protocol Pedant
no new findings

## Dependency Cynic
no new findings

## Literal Implementer

### LI-1 (Task 2, lines 336–339 & 386): `tests/test_frontdesk_address.py` omits `app` from imported fixtures
- **What is wrong:** Line 336–337 says `In tests/test_frontdesk_address.py (fixtures db, clock, roster and the helpers of tests/test_frontdesk_matchup.py; ...)`. It omits `app`.
- **Evidence:** READ plan line 386: `def test_with_no_header_named_the_connection_is_the_address(app, db):` uses both the `app` fixture and `browser()` (which reads `_APPS["app"]`, set by `app` in `tests/test_frontdesk_matchup.py:70-84`, READ).
- **Concrete consequence:** An implementer importing only `db, clock` from `tests/test_frontdesk_matchup.py` hits `fixture 'app' not found` at test run.
- **What settles it:** Add `app` to the fixture list in line 337 (matching the Global Constraints line 42–43).

## Mechanism Gamer
no new findings

## Blindspot Auditor
no new findings

## Resource Vampire
no new findings

## Activation Auditor

### AA-1 (Task 9, lines 958–960 & 983): `aiportal-backup.timer` omits `WantedBy=timers.target`
- **What is wrong:** Task 9 specifies `aiportal-backup.socket`/`service` `WantedBy=` lines explicitly (lines 950, 956), but for `aiportal-backup.timer` (line 960) lists only `OnCalendar=*-*-* 03:20:00`, `Persistent=true` — omitting `[Install]\nWantedBy=timers.target`.
- **Evidence:** READ `ops/dev/aiportal-newsroom.timer:9-10`: `[Install]\nWantedBy=timers.target`. READ plan line 983: `tests/test_ops_public.py` checks only "each directive listed above exactly once", so it would not catch the missing `WantedBy=timers.target`.
- **Concrete consequence:** Without `[Install]\nWantedBy=timers.target`, `systemctl --user enable aiportal-backup.timer` fails and the daily backup timer will not fire automatically.
- **What settles it:** Add `WantedBy=timers.target` to the `aiportal-backup.timer` directive list (line 960) so both the unit template and `tests/test_ops_public.py` require it.

---

## Trace of Tasks 3, 4, and 5

- **Task 3:** `test_every_page_is_served` hits all 11 routes (200). `test_a_vote_with_the_production_origin_and_header` matches `app.py:387-436`. `test_nothing_an_ordinary_request_carries_reaches_the_log` reaches `failed()` (500, `RuntimeError`) and `database_failed()` (503, `DatabaseError`). `xfail(strict=True, reason="Task 4")` hand-over to Task 4 is clean. `systemd-socket-activate` matches `ops/public/gunicorn.conf.py:455-459`. `test_every_name_in_the_configuration_is_gunicorn_s` matches `gunicorn.config.Config().settings`.
- **Task 4:** Every new/changed test reaches its target line (detailed in Question 1 below).
- **Task 5:** `test_a_departed_model_goes_by_its_stored_name` now uses distinct `group_id` values (`g2`, `g3`), avoiding `interview_published_once`. `test_control_characters_are_not_sent` renders `bad` on all 7 paths and checks `A&lt;&gt;B\tC` with no forbidden control chars. `test_only_the_digits_0_to_9_make_a_number` matches the `[0-9]+` converter override.

---

## Answers to the Four Questions

1. **Task 4 test reachability (every new or changed test):**
   - `test_an_unexpected_error_is_a_plain_page_and_is_logged` (`tests/test_frontdesk_matchup.py:652`): `load_matchup` raises -> `failed()` (`app.py:241-246`) -> `log_failure()`. Reaches.
   - `test_a_path_cannot_forge_a_log_line` (`tests/test_frontdesk_matchup.py:695`): removed DB -> `profile` (`app.py:289-290`) -> `database()` -> `database_failed()` (`app.py:248-252`) -> `log_failure()`. Endpoint is `profile`. Reaches.
   - `test_an_unexpected_error_s_text_cannot_forge_a_log_line` (`tests/test_frontdesk_matchup.py:704`): `load_matchup` raises -> `failed()` -> `log_failure()`. Reaches.
   - `test_an_unexpected_error_is_logged_with_where_it_was_raised` (`tests/test_frontdesk_matchup.py:716`): `load_matchup` raises -> `failed()` -> `log_failure()`. Reaches.
   - `tests/test_cli.py::test_the_server_logs_no_address` (`tests/test_cli.py:679-707`): `GET http://[` -> `SilentRequestHandler.handle()` (`server.py:27-35`). Reaches.
   - `test_a_database_error_s_text_is_cut`: `load_matchup` raises `sqlite3.OperationalError` -> `database_failed()` (`app.py:249`) -> `log_failure()`. Reaches.
   - `test_a_failure_outside_the_handlers_names_no_path`: `render_template` raises inside `matchup` (`app.py:368`) -> `failed()` calls `_message()` (`app.py:246`) -> `render_template` (`app.py:187`) raises again inside the error handler -> Flask `handle_exception` calls overridden `Flask.log_exception` (`PROPAGATE_EXCEPTIONS = False`). Reaches.
   - `test_an_unknown_method_is_not_logged_as_sent`: `before_request` runs before `dispatch_request` raises `MethodNotAllowed`; `request.endpoint` is `None` (`-`), so `failed()` logs `OTHER -: `. Reaches.
2. **Did any round-2 fold edit create a new problem?** No. All round-2 fold edits (`git diff 757081b..33ad70a`) are clean and internally consistent. (`fcntl.flock` on a directory fd in Task 8 works on Linux; `aiportal-web` home at `/var/lib/aiportal-web` resolves the `ProtectHome=yes` conflict; `## Stand-downs` clearly records the `os.replace` race.)
3. **What whole-branch review will likely find first:** Small test/wiring omissions like `aiportal-backup.timer`'s `WantedBy=timers.target` (AA-1) or `tests/test_frontdesk_address.py` missing the `app` import (LI-1), plus any minor edge case in `QuietLogger` formatting or `PageTotals` `atexit` ordering when run against real gunicorn.
4. **What I did not read or could not determine:** Did not re-read `src/aiportal/frontdesk/{config,feed,identity,interview_store,store}.py`, `src/aiportal/db.py`, `src/aiportal/settings.py`, `ops/dev/aiportal-poll.{service,timer}`, or gunicorn source files in this round (relied on unchanged code verified in rounds 1–2); did not run pytest, ruff, systemd, or gunicorn (review-only).
