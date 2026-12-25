# Interviews design panel review — round 2

Artifact: `docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md` (HEAD `212eac5`)

## Resource Vampire

1. **60-minute unit margin shrinks (minor)** — Section 6.3 (lines 143–144), `ops/dev/aiportal-newsroom.service:8-9`.
   The unit comment budgets `16 calls of at most 180 seconds is 48 minutes, plus the model list before each standby` under `TimeoutStartSec=60min`. Adding one interview call per firing at `interview_timeout_s = 240` raises the worst-case call time to 52 minutes (leaving 8 minutes for `list_models` and SQLite overhead). The comment and margin in `ops/dev/aiportal-newsroom.service` will need updating when this is planned.

2. **Unbounded refused calls inside the 72-hour deadline (wrong behaviour)** — Section 6.3 (lines 150–155).
   Because provider refusals (`outcome == 'refused'`) and unreachable calls are not counted against `interview_max_calls = 14`, a model that repeatedly returns HTTP 429 without a `retry_at` (or with a short `retry_at`) will be called once every 15-minute firing until `interview_deadline_hours = 72` — up to ~288 calls for a single interview. Only the deadline bounds them, not a call cap or backoff.

## Mechanism Gamer

3. **Weekly "no ready model" rule can burn tries on a transient outage (wrong behaviour)** — Section 6.2 (lines 120–122).
   The design says a week in which no model that owes the current group is ready starts nothing and counts as one failed try for each of them, without saying whether that decision is made on the *first* firing of the week or only after the week ends. If evaluated on the first firing at/after `interview_weekday` + `not_before`, a single 15-minute gateway outage on Sunday morning burns 1 of 2 `interview_tries` for every model owing the group, and after two such Sundays the whole group is skipped.

## Axiom Breaker

No new findings.

## State Corruptor

4. **Killed-between-last-answer-and-publish recovery not stated (minor)** — Section 6.3 (lines 156–158).
   If the run is killed after accepting the last `interview_answer` row but before setting `interview.state = 'published'`, the next firing will find an `open` interview with zero unanswered questions. The design should state that an `open` interview whose questions are all accepted is published immediately on the next firing (and that an accepted final answer on call #14 publishes rather than failing on `interview_max_calls`).

## Literal Implementer

5. **RSS feed limit wording does not match `feed.py` (minor)** — Section 6.6 (lines 199–201), `src/aiportal/frontdesk/feed.py:67`.
   The design says interviews appear "within the feed's existing limit of items." In `src/aiportal/frontdesk/feed.py:67`, `_MATCHUPS = 50` caps the number of *matchups* (emitting up to 100 items, since each closed matchup produces both `#open` and `#results`), not total items across types. A planner needs to know how many interviews go in `/feed.xml` and how they are ordered with matchup items.

6. **`run_once` returned `calls` count includes interview attempts unless filtered (minor)** — Section 6.3 (lines 162–163), `src/aiportal/newsroom.py:536-538`.
   `newsroom-status` filters `attempt WHERE edition_id = ?`, so interview attempts (null `edition_id`) stay out of `attempts in the last edition`. However, `run_once` counts `SELECT count(*) FROM attempt WHERE id > ? AND outcome != 'unreachable'`, which will include the interview call unless filtered. A planner should be told whether `run_once`'s `calls` line counts both or only edition calls.

7. **Refusal `retry_at` past the interview deadline (minor)** — Section 6.3 (lines 150–152).
   Does a provider refusal whose `retry_at` is after `deadline_at` fail the interview immediately (mirroring `newsroom.py:358`) or leave it `open` until the deadline passes?

[VERIFIED: docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md, ops/dev/aiportal-newsroom.service, src/aiportal/db.py, src/aiportal/newsroom.py, src/aiportal/checks.py, src/aiportal/roster.py, src/aiportal/cli.py, src/aiportal/newsroom_config.py, src/aiportal/frontdesk/app.py, src/aiportal/frontdesk/store.py, src/aiportal/frontdesk/feed.py]
