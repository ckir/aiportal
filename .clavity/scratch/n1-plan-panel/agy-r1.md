# N1 Plan Panel Review — Round 1

Artifact reviewed: `docs/superpowers/plans/2026-12-24-aiportal-n1-prompt-matchup-newsroom.md` (commit `605e57c`).

## Seats

### Axiom Breaker
no new findings

### Cascade Analyst

**CV-1 (material): `unreachable` permanently spends `edition.calls_used`.**
- Plan line (Task 5, step 3):
  > `3. Transaction A: insert the attempt row with started_at and null outcome, and add 1 to edition.calls_used.`
- Plan line (Task 5, step 5):
  > `unreachable: the assignment stays pending (the gateway is closed; nothing is charged to the editor).`
- What goes wrong: `calls_used` is incremented before the gateway call and never decremented when the call returns `unreachable`. Because `run_once` fires every 15 minutes and retries `pending` assignments, each firing against a closed gateway increments `calls_used` by 1 until it hits `max_calls_per_edition` (16). When the gateway comes back up, step 2 of `commission` (`If edition.calls_used >= max_calls_per_edition: state failed, no call.`) fails every pending assignment without making a single call.
- What the plan should say instead: In Transaction B, when `attempt.outcome == "unreachable"`, decrement `edition.calls_used` by 1 (and note that `calls_used` counts only calls that reached the gateway or were interrupted before returning).

**CA-2 (material): `start_edition` starts an edition even if the chief's call returns `unreachable`.**
- Plan line (Task 5, `start_edition`):
  > `Ask the first chief in config.chiefs that is on duty (one call, purpose="chief", recorded as an attempt as below; its answer is not put to the authorship test, because it is no byline, but its X-Routed-Via is recorded); read_choice; if it yields nothing, fallback_choice.`
- What goes wrong: If `list_models()` succeeds and the gateway closes before `client.complete(..., purpose="chief")`, the chief's `attempt.outcome` is `"unreachable"` and `text` is `None`. `read_choice` yields `None`, so `start_edition` falls through to `fallback_choice` and inserts a new open edition with `calls_used = 1` while the gateway is closed.
- What the plan should say instead: When the chief's attempt has `outcome == "unreachable"`, record a `gateway_closed` note, insert no edition, and return `None`.

### State Corruptor

**SC-1 (material): `appoint_standby` is not gated by `max_calls_per_edition` and burns the entire roster in one loop.**
- Plan line (Task 6, `run_once` step 2):
  > `then repeat until nothing changes: commission each pending assignment in slot order, and appoint_standby for each failed or cancelled one that nothing replaces (also those left from earlier firings, since an editor may have come on duty since); stop the loop early when a commission came back unreachable or appoint_standby raised GatewayClosed (the gateway is closed) or clock() >= deadline_at.`
- What goes wrong: Once `edition.calls_used >= max_calls_per_edition`, `commission` fails a `pending` assignment without calling the gateway (Task 5 step 2). On the same loop iteration, `run_once` sees a `failed` assignment that nothing replaces and calls `appoint_standby`, inserting a new `pending` assignment. The next iteration immediately fails that new assignment too, repeating until every remaining eligible editor on the roster is assigned and marked `failed`. That also permanently bars those editors from being re-tried on that matchup even if the cap were raised later (`assignment(matchup_id, editor_id)` is unique).
- What the plan should say instead: Stop calling `appoint_standby` (and stop the loop in step 2) when `edition.calls_used >= max_calls_per_edition`.

### Protocol Pedant
no new findings

### Literal Implementer
no new findings

### Resource Vampire
(See **CV-1** and **SC-1** above: `calls_used` is burned across firings when the gateway is closed, and `appoint_standby` drains the roster once the cap is hit.)

### Boundary Smuggler
no new findings

### Mechanism Gamer

**MG-1 (minor): `test_closed_gateway_stops_the_loop_without_spending_the_cap` passes with `CV-1` present.**
- Plan line (Task 6, step 1):
  > `def test_closed_gateway_stops_the_loop_without_spending_the_cap(newsroom, g)   # unreachable on the first answer: one attempt, calls_used 2, assignments still pending`
- What goes wrong: The test expects `calls_used == 2` (1 chief + 1 unreachable answer), which confirms the unreachable call incremented the cap. It only verifies that subsequent assignments were not called in the same firing, not that the unreachable call itself left the cap unspent.
- What the plan should say instead: Assert `calls_used == 1` (the chief call only) after the unreachable answer, and add a check across multiple firings while the gateway stays down.

## Discarded below the severity floor
1. `chief.py` wording for `chief_messages` is left to the implementer (only required content is pinned in tests). This is fine and does not risk building the wrong thing.
2. `ANSWER_INSTRUCTIONS` asks for 150-450 words while `check_answer` accepts 80-600 words. Deliberate safety margin, explicitly justified.

## Open questions

1. **Walking an edition from first firing to publication (and killed run):**
   - Clean run: Firing 1 takes lock -> `close_interrupted` (none) -> no open edition -> `not_before` reached -> `start_edition` (`eligible_editors`, chief call, Transaction inserts edition/matchup/assignments/suggestions & updates chief attempt `edition_id`) -> step 2 commissions each `pending` assignment in slot order (Transaction A inserts attempt + increments `calls_used`; gateway call outside tx; Transaction B updates attempt/assignment and inserts `entry`) -> `settle` publishes in one transaction -> prints one line and exits 0.
   - Killed run: Worst moment is between `client.complete` returning an answer and Transaction B, or between `start_edition`'s chief call and its edition transaction. After a kill between `client.complete` and Transaction B, `close_interrupted` closes the attempt as `interrupted` and marks the assignment `failed`, and the next firing appoints a standby. No guessing needed except for the `unreachable` + `calls_used` interaction (`CV-1`) and the chief `unreachable` case (`CA-2`).

2. **Decision most likely to be wrong on first real use:**
   - `answer_max_tokens = 4000` / `chief_max_tokens = 3000`: on reasoning models (S0 already saw up to 6,000 tokens on a check), 3,000-4,000 tokens can finish with `finish_reason="length"` and no usable content, failing every call. What would show it: `attempt.finish_reason == "length"` with empty or truncated `text` in `newsroom-status` / `docs/measurements/<date>-n1-first-edition.md`.

3. **Design rule (6.2, 6.3, 6.5, 6.6) not implemented or explicitly left out:**
   - None found that applies to prompt matchups and is silently omitted; news-only rules (6.3 step 2, 6.6 Sources & Supported by its sources) are explicitly deferred to plan N2.

4. **What I examined least:**
   - Task 3's regex edge cases for `names_found` and `refusal` (beyond checking the ordinary-word rule and fixed code order) and the exact `systemd` unit syntax for `ops/dev/aiportal-newsroom.service` / `.timer`.
