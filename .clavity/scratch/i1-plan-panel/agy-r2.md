# Panel review, round 2: plan I1 (interviews, the newsroom side)

Artifact: `docs/superpowers/plans/2026-12-25-aiportal-i1-interviews-newsroom.md` (at HEAD `103ea8a`, diffed from `83d4fd8`).

## Blindspot Auditor

### Finding 1: `newsroom-status` does not report `interviews_enabled = false`
- **Seat:** Blindspot Auditor
- **Task/section:** Task 8 (plan lines 547–550)
- **Path:** `docs/superpowers/plans/2026-12-25-aiportal-i1-interviews-newsroom.md:549`
- **What goes wrong:** When the owner pauses interviews by setting `interviews_enabled = false` (Decision 8), `newsroom-status` still prints `next interview: model=<editor id> group=<group id>` (or `this week's is made` / `used up`) with no indication that interviews are switched off.
- **Severity:** minor (e.g., print `next interview: paused (interviews_enabled is false)` when disabled).

### Finding 2: Rollout starts the front desk before upgrading the database
- **Seat:** Blindspot Auditor
- **Task/section:** Rollout (plan line 577)
- **Path:** `docs/superpowers/plans/2026-12-25-aiportal-i1-interviews-newsroom.md:577`
- **What goes wrong:** Step (5) starts `aiportal-newsroom.timer` and `aiportal-frontdesk.service` together and relies on the first timer firing to upgrade the database to schema version 3. Until the timer fires, `open_db_frontdesk` refuses version 2 (`src/aiportal/db.py:251`), so the front desk fails and restarts every 60 seconds. Running `aiportal db-upgrade` between steps (3) and (5) avoids the flap.
- **Severity:** minor

## Boundary Smuggler

No new findings. Task 7 strips all characters where `str.isprintable()` is false (except newline) before printing model text to the terminal (plan line 526). Task 3 validates `config/interview.toml` for printable strings, length `<= 500`, ID regexes, duplicates, unknown keys, and missing keys.

## Axiom Breaker

No new findings. Walking a full year with the frozen two-group file (`existence`, `future`) and three models (A, B, C with C never ready, `interview_tries = 2`): A and B finish `existence` in weeks 1–2; C accumulates `not_ready` in weeks 3–4; in week 5 `owing(existence)` sees two earlier-week rows for C, marks `existence` passed in `interview_group`, and starts `future` with A (oldest `started_at`); B takes week 6; C accumulates `not_ready` in weeks 7–8; week 9 marks `future` passed and writes `interview_questions_used_up`. The rules and tests agree.

## Cascade Analyst

No new findings. With a bad or missing `interview.toml`, Task 8 prints the `ConfigError` to stderr, passes `interview=None`, and runs the daily matchup as usual (`interview=none`, exit 0). If `work_interview` raises inside `run_once`, any edition published earlier in the same firing is already committed, `last_run` is skipped, and any open `attempt` with `outcome IS NULL` is closed as `["interrupted"]` by `close_interrupted` on the next firing.

## Literal Implementer

No new findings. Task order is clean: Task 2 adds `FROZEN_ENV["AIPORTAL_INTERVIEW_FILE"]` before the file exists in Task 3, which is harmless because nothing reads it until Task 8. No existing test fails between tasks.
