# N1 Plan Panel — Round 3 Analysis

Artifact reviewed: `docs/superpowers/plans/2026-12-24-aiportal-n1-prompt-matchup-newsroom.md` (commit `28a5d66`).

## Fold Auditor (changes 17–20 only)

- **Change 17 (`newsroom-status` prints `last_run` and every other note of today and yesterday)** — line 332: "Prints, one per line: when the newsroom last ran (the `last_run` note; `never` when there is none, which is how a timer that never fired shows); every other note of today and yesterday with its kind, time and detail;". Complete, consistent with line 80 and line 343 (`test_newsroom_status_tells_the_reasons_apart`). No new edge opened.
- **Change 18 (`cap_reached` and `returned` notes)** — line 80: "The kinds are `gateway_closed`, `too_few_editors`, `no_prompts`, `cap_reached`, `returned` and `last_run`." Line 225: "If `edition.calls_used >= max_calls_per_edition`: state `failed`, no call, and a `cap_reached` note." Line 284: "a `returned` note whose detail gives the number of entries it had". Line 305 adds `test_returned_and_cap_reached_leave_notes`. Complete, no contradiction.
- **Change 19 (every firing ends with `last_run`; same-day upsert keeps first `at` in `detail` and moves `at`)** — line 80: "A note is written with an upsert that keeps the first `at` in `detail` and moves `at` to the latest time it happened." Line 285: "Its last act, whatever happened, is to write the `last_run` note." Lines 96 and 304 pin both behaviours. Complete, no contradiction.
- **Change 20 (`run_once`'s `"calls"` defined)** — line 285: "where `calls` is the number of gateway completions this firing made that reached the gateway (the chief's included)". Consistent with line 295 (`calls == 5`). Complete, no contradiction.

no new findings

## Outage Rehearser

### (a) Gateway closed 06:00–14:00, then opened
- 06:00–13:45 firings hit `eligible_editors() -> None`, write/upsert `gateway_closed` (`detail` keeps first `at` 06:00, `at` moves to 13:45), and update `last_run`.
- 14:00 firing sees the gateway open, runs `start_edition`, commissions answers, and publishes (or keeps open/returns depending on answers).
- At 15:00 `newsroom-status` prints: `last_run` (15:00), today's `gateway_closed` (kind, `at=13:45`, `detail` containing 06:00), any other notes from today and yesterday, the last edition's day/state/`planned_by`/`calls_used` against cap, last published matchup, attempts in the last edition by outcome, ready count, 24h accepted count, gateway answered (yes), installed gateway version, last `X-Routed-Via`.
- Not specified by plan: exact line formatting and exact `detail` phrasing for `gateway_closed`.

### (b) Every editor answers, every answer names a model
- At 06:00 `start_edition` starts the edition (`calls_used = 1` for chief).
- Each editor fails `names_a_model` once (`pending`, `repeats = 1`), then fails again (`failed`); standbys are appointed until `max_calls_per_edition = 16` (writing `cap_reached`) or nobody is left.
- At deadline (09:00), `settle` returns the matchup and writes `returned` (`detail` gives `0` entries).
- At 15:00 `newsroom-status` prints: `last_run` (15:00), `returned` (0 entries), `cap_reached` (if hit), yesterday's notes, last edition's day/state/`planned_by`/`calls_used`, prior published matchup (if any), attempts by outcome (`answered`), ready count, 24h accepted count (`0`), gateway answered (yes), installed gateway version, last `X-Routed-Via`.
- Not specified by plan: `newsroom-status` groups attempts by `outcome`, not `check_codes`, so `names_a_model` itself is only visible in the database.

### (c) Machine off all day
- No firing ran today. If no DB file exists, `newsroom-status` prints `no newsroom data yet` and exits 0.
- Otherwise at 15:00 it prints: `last_run` from yesterday (or `never`), yesterday's other notes, yesterday's edition and published matchup, attempts by outcome, live ready count, 24h accepted count, live gateway status, installed gateway version, last `X-Routed-Via`.
- Not specified by plan: exact line formatting and whether the edition's "state" means `open`/`closed` or the matchup's `state`.

## Axiom Breaker
no new findings

## Cascade Analyst
no new findings

## Discarded below floor
1. `newsroom-status` (line 332) prints attempts by `outcome` without `check_codes`, so a day where every answer fails `names_a_model` shows `answered` attempts and a `returned` note with 0 entries rather than naming `names_a_model`.
2. `newsroom-status` (line 332) leaves exact line formatting and whether edition "state" means `open`/`closed` vs matchup `state` to the implementer.

## Open questions
1. **Does change 19's upsert lose anything an operator would need?** Yes, slightly: it loses the middle timestamps (so you cannot tell whether a `gateway_closed` or `cap_reached` outage was continuous between the first `at` and the latest `at`, or whether it flapped). For a daily newsroom check, keeping first `at` in `detail` and latest `at` in `at` is a reasonable trade-off against 96 rows/day.
2. **Any line still describing notes, cap, or status as before changes 17–20?** None found.
3. **What was NOT re-read this round?** I did not re-read `src/aiportal/settings.py`, `roster.py`, `gateway.py`, `checks.py`, `checker.py`, `cli.py`, `testing/standin.py`, `tests/conftest.py`, `tests/test_cli.py`, `config/roster.toml`, `ops/dev/aiportal-poll.service`/`.timer`, `docs/superpowers/specs/2026-12-22-aiportal-design.md`, or `docs/measurements/2026-12-24-availability.md`, since this round only audited changes 17–20 and the three outage rehearsals in the plan text.
