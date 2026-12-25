# Panel review, round 3: plan I1 (`docs/superpowers/plans/2026-12-25-aiportal-i1-interviews-newsroom.md` at `fdd6f22`)

Base checked: branch `i1-interviews`, HEAD `fdd6f22`, clean working tree. Diff `103ea8a..fdd6f22` touched only the plan and spec.

## Activation Auditor
No new findings.
- Six new subcommands in `src/aiportal/cli.py:346-386` (`interviews`, `interview-show <id>`, `interview-withdraw <id>`, `interview-restore <id>`, `suggestions`, `suggestions --done <id>`) are parsed and dispatched before `settings = load_settings()` at line 372, with `type=int` for IDs, no newsroom lock, and explicit missing-database handling (exit 0 for readers, exit 1 for writers).
- `ops/dev/aiportal-newsroom.service` updates `TimeoutStartSec=70min`, which covers 16 matchup calls at 180s (48m) plus one interview call at 240s (4m) plus model list calls.
- `AIPORTAL_INTERVIEW_FILE` is wired through `Settings.interview_file`, `FROZEN_ENV`, `newsroom-run`, and `newsroom-status`. A missing or bad interview file logs to stderr and falls back to `interview=none` without stopping the daily matchup; `newsroom-status` prints `interview settings: <error>` and returns 0.

## Break-the-suite Auditor
No new findings. Checked tasks 1 through 8 against the committed test files:
- Task 1 (schema v3): every version-2 pin is in Task 1's Files list (`tests/test_db.py:197,212,216,311,314,348,377,439,460,531` and `tests/test_cli.py:503,509,521,524`).
- Task 2 (roster flag, settings path): `Editor.interviews` defaults to `True`, `Settings.interview_file` is added, `tests/test_settings.py:97,105` are in Files, and `FROZEN_ENV["AIPORTAL_INTERVIEW_FILE"]` is unused until Tasks 3/8.
- Task 3 (`interview_config.py`, `tests/data/interview.toml`): new files only.
- Task 4 (`config/interview.toml`): new config file, test added to `tests/test_interview_config.py`.
- Task 5 (`interview.py`, `tests/newsroom_data.py`): `Newsroom.interview` defaults to `None`; helper move from `tests/test_newsroom.py:33-143` lists both files.
- Task 6 (`work_interview`, `run_once` result key): all four exact-dict `run_once` assertions (`tests/test_newsroom.py:803,946,1007,1014`) and `tests/test_cli.py:195` are listed.
- Task 7 (owner commands): new module and subcommands; no existing test assertions change.
- Task 8 (wiring, status, unit, README): `tests/test_cli.py` is in Files; both full-output status tests (`tests/test_cli.py:242,427`) are covered by Step 1; `interview-off.toml` keeps `newsroom-run` outputting `interview=none`.

## Axiom Breaker
No new findings.
- All models switched off (`interviews = false`): eligible list is empty, `interview_nobody_eligible` note is written, and no group is passed.
- One model without `upstream_ids`: if it is the only model with `interviews = true`, eligible is empty so no group is passed; otherwise it is excluded from both eligible and `owing` and cannot block a group.
- Roster changes between weeks: passed groups stay passed (not reopened for newcomers); a departing model with an open interview fails `left_roster`; remaining eligible models who already completed a group allow it to pass cleanly.

## Mechanism Gamer
No new findings. New tests across Tasks 5 to 8 assert concrete DB state, exact message/CLI output, check codes, call counts, gateway requests, and refusal exit codes; none would trivially pass with its behaviour missing.

## Verified files
- `docs/superpowers/plans/2026-12-25-aiportal-i1-interviews-newsroom.md` (full, 1-590)
- `.clavity/seams/i1-plan-panel-r3.md` (full, 1-55)
- `src/aiportal/cli.py` (160-386)
- `ops/dev/aiportal-newsroom.service` (full, 1-11)
- `tests/conftest.py` (full, 1-51)
- `tests/test_settings.py` (full, 1-119)
- `tests/test_roster.py` (full, 1-187)
- `tests/frontdesk_data.py` (full, 1-83)
- `tests/test_db.py` (190-230, 305-475, 476-551)
- `tests/test_cli.py` (1-694, full)
- `tests/test_newsroom.py` (795-820, 935-1030, plus grep for `run_once` dict comparisons)
- `tests/test_frontdesk_*.py` (headers checked via `head -n 30`)

- The parked news plan's schema renumbering is not done here; its file says so at its top.
PANEL VERDICT: CLEAN
