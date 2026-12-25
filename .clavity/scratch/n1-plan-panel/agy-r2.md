# N1 Plan Panel Review — Round 2 (agy)

Artifact reviewed: `docs/superpowers/plans/2026-12-24-aiportal-n1-prompt-matchup-newsroom.md` (commit `7c2638b`).

## Seats

### Fold Auditor
no new findings

Checked all six changes (11–16) in the ledger:
- **11 (`unreachable` decrements `calls_used`)**: line 228 explicitly states transaction B takes the 1 back off `edition.calls_used`. If the process is killed between Transaction A and Transaction B, `close_interrupted` closes the attempt as `interrupted` and leaves `calls_used` incremented, which is consistent with a call that may have reached the gateway.
- **12 (chief `unreachable` starts nothing)**: line 222 handles `unreachable` from the chief call by filling in the attempt, writing a `gateway_closed` note, and starting nothing. Matches line 260.
- **13 (`appoint_standby` returns `None` at cap)**: line 230 returns `None` without calling the gateway when `edition.calls_used >= max_calls_per_edition`. Matches line 258.
- **14 (closed-gateway test)**: line 312 expects `calls_used 1` (the chief only) and 20 more firings against the closed gateway leave `calls_used` at 1, because each firing increments in Transaction A and decrements in Transaction B on `unreachable`.
- **15 (`answer_max_tokens 8000`, `chief_max_tokens 6000`)**: lines 39–40 match the ledger and reasoning.
- **16 (chief attempt row outcome filled in edition transaction or its own)**: line 222 matches line 75 and line 260.

### Blindspot Auditor
Two findings: **BS-1 (material)** and **BS-2 (minor)**.

#### BS-1 (material): `newsroom-status` does not surface the `note` table
- **Plan line (line 330):**
  > `aiportal newsroom-status`: makes no model call (the model list only). Prints, one per line: the last edition's day, state and `planned_by`; the last published matchup's prompt id, entry count and `voting_closes_at`; attempts in the last edition by outcome; how many roster models are on duty by the ready flag; how many had an accepted answer in the last 24 hours; whether the gateway answered; the installed gateway version; the last `X-Routed-Via` value stored.
- **What goes wrong:** When no edition starts today (because of `gateway_closed`, `too_few_editors`, or `no_prompts`), the reason is written only to the `note` table. `newsroom-status` prints only *the last edition* (which is yesterday's) and never reads `note`. An unattended owner running `newsroom-status` at noon cannot tell whether today's edition failed to start because of `too_few_editors`, `no_prompts`, a transient `gateway_closed`, or because the timer never fired.
- **What the plan should say instead:** Add today's `note` row(s) (`kind` and `detail`, or `none`) to the output of `aiportal newsroom-status`.

#### BS-2 (minor): No note or status marker when `max_calls_per_edition` is hit
- **Plan line (line 225):**
  > 2. If `edition.calls_used >= max_calls_per_edition`: state `failed`, no call.
- **What goes wrong:** When an edition exhausts `max_calls_per_edition` and is later returned at the deadline (or published with fewer than 4 entries), no `note` row is written and `run_once`'s printed line (`edition=... matchup=... calls=... note=...`) carries `note=none`. Looking only at `newsroom-status` and the `note` table, the owner cannot distinguish "hit the call cap" from "every answer failed its checks".
- **What the plan should say instead:** Either record a `call_cap` note (via `INSERT OR IGNORE` on `(day, 'call_cap')`) when step 2 of `commission` or `appoint_standby` stops due to the cap, or have `newsroom-status` print `calls_used` against `max_calls_per_edition` for the last edition.

### Activation Auditor
no new findings

### Dependency Cynic
no new findings

### Axiom Breaker
no new findings

### Cascade Analyst
no new findings

## Discarded below floor
1. `appoint_standby` on a dead slot after `calls_used >= max_calls_per_edition` with only one delivered entry leaves the edition `open` until the deadline even though no further call can ever be made. Behavior is explicitly defined by `settle` (line 284); it does not lose calls or publish anything forbidden.
2. `run_once` returns `"calls": n` without specifying whether `n` counts calls attempted in this firing or `edition.calls_used`. Minor API ambiguity that does not affect database state or gateway spend.

## Open Questions

1. **Two delivered entries and two dead slots at the cap (before deadline):** `appoint_standby` returns `None` for each dead slot (no gateway call). `settle` sees every slot is done (2 delivered) or dead (2 failed/cancelled) and there are at least two entries of different families, so it publishes immediately at this firing. The next firing sees no open edition and an edition already exists for today, so it does nothing. **With one delivered entry:** `appoint_standby` returns `None` for each dead slot; `settle` sees fewer than two entries before the deadline and returns `"open"`. On every subsequent firing until `deadline_at`, the same happens with zero gateway calls. At `deadline_at`, `settle` returns the prompt. Nothing had to be guessed.
2. **Owner at noon sees no new matchup:** Using only `newsroom-status`, the `note` table, and the run's one printed line:
   - From the `note` table alone: `gateway_closed` and `too_few_editors` are distinguishable.
   - From `newsroom-status` alone (without querying `note` directly): the owner **cannot** tell `gateway_closed`, `too_few_editors`, `no_prompts`, and "the timer never fired" apart (BS-1).
   - Between "every answer failed its checks" and "the call cap was hit": the owner **cannot** tell them apart without inspecting `calls_used` vs `max_calls_per_edition` in SQLite (BS-2).
3. **Ending a day with spent calls, stored entries, nothing published, and no row/line saying why:** No, not silently empty—the `attempt` rows and `entry` rows remain, and the matchup state is `returned`—but no `note` row explains *why* it returned (e.g. call cap hit vs all answers failed checks vs only one model answered).
4. **Examined least this round:** `tests/test_cli.py`, `src/aiportal/checks.py`, `src/aiportal/roster.py`, `src/aiportal/testing/standin.py`, and `docs/measurements/2026-12-24-availability.md`.
