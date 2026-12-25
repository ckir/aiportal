# Prompt Rotation Fork Analysis (agy-first)

## Reviewer Measurements Reproduced

Both measurements in the brief reproduce directly from `src/aiportal/newsroom.py` at commit `9ae3c97`:

1. **Returned prompt starvation loop**: `unused_prompts` queries `WHERE state IN ('open', 'published') GROUP BY prompt_id`. A matchup in `state = 'returned'` is invisible to this query. When 5 of 6 prompts have a published/open matchup and the 6th is returned every time it runs, `unused` is `[prompt_6]`, so `unused or sorted(...)` returns `[prompt_6]` day after day.
2. **Whole-bank reset allows repeating yesterday**: When every prompt has a published or open matchup, `unused` is empty and `unused_prompts` returns `sorted(newsroom.prompts, key=lambda prompt: used[prompt.id])` — the **entire** bank. `start_edition` passes `unused_prompts(newsroom)[:_CHIEF_PROMPT_LIMIT]` (up to 20 prompts) to the chief model. Although yesterday's prompt is last in the list, the chief can still pick it, and `read_choice` accepts any prompt in the offered slice.

---

## Seats

### Axiom Breaker
- The unstated invariant in the current code is that "every prompt eventually produces a published matchup." Unattended operation over weeks violates that invariant whenever a prompt is consistently hard, produces short/refused answers, or hits transient gateway failures.
- A second unstated invariant is that "the list returned by `unused_prompts` is safe for the chief to pick freely from." Because `start_edition` only slices to `[:_CHIEF_PROMPT_LIMIT]` (20), any bank with `n <= 20` offers the entire bank on reset, including yesterday's prompt.
- Note on the success criterion: for `n >= 2` and any pattern of returns, **Option A** (ordering by last outing of any kind, never-run first, and slicing the offer to strictly less than `n`) guarantees both clauses: no single prompt is offered day after day while other prompts exist, and yesterday's prompt is excluded whenever `offer_size < n`.

### State Corruptor
- Option C introduces new implicit state ("returned k times in a row -> dropped until the operator edits the bank"). If a prompt gets returned `k` times due to a transient gateway outage rather than a bad prompt, Option C silently and permanently drops it from the bank with no automatic recovery.
- Option A uses only existing `matchup` rows (`id` or `edition.started_at`). It cannot get stuck in a stale state or drop a prompt permanently; a transient outage simply moves that prompt to the back of the queue for one cycle.
- Stale `open` matchups (if a run crashes before closing) still appear as the most recent outing under Option A, pushing them to the back of the queue safely.

### Literal Implementer
- For **Option A**, the implementer must be told two exact numbers/rules:
  1. Which timestamp defines "last outing": `max(matchup.id)` is strictly monotonic and handles same-day or clock-skew cases without needing `published_at` (which is NULL for `returned` and `open` matchups).
  2. How large the offered slice should be when `n` is small: e.g., `min(_CHIEF_PROMPT_LIMIT, max(1, n - 1))` — or a smaller window like `min(_CHIEF_PROMPT_LIMIT, (n + 1) // 2)` so the chief actually picks from the least-recently-run portion rather than almost the whole bank.
- For **Option B**, the implementer would have to guess whether "returned" means `latest matchup state == 'returned'` or `has any returned matchup`, and whether resetting when only returned prompts remain immediately re-offers yesterday's returned prompt.
- For **Option C**, the implementer would have to guess `k` and how "operator edits the bank" is detected (hash of `text`? `prompts.toml` mtime? a new DB column?).

### Mechanism Gamer
- A test suite checking `unused_prompts` only by asserting that a returned prompt is included (`test_used_and_open_prompts_are_not_offered_and_returned_ones_are`) passes while completely missing the multi-day starvation loop.
- Similarly, `test_bank_starts_over_when_every_prompt_is_used` only checks the **order** of the returned list, not that `start_edition` excludes yesterday's prompt from the slice offered to the chief.

---

## Answers to Questions

1. **Weakness of each option in a bank of 6 vs. 60 (and your guess):**
   - Your guess is right about **D** and the current code (a tiny bank where most prompts get returned loops immediately), but wrong about **A** and **C** in a bank of 60:
     - **A** has no starvation or repeat weakness in a bank of 6 (if the slice is `< n`, e.g. `max(1, n - 1)` or the older half) or 60 (slice capped at 20, so the chief always picks from the 20 least-recently-run prompts). Its only weakness is that a prompt that fails once waits a full cycle before retrying — in a bank of 6 that is 5 days (fine), in a bank of 60 that is ~40–60 days (slow retry for a prompt hit by a one-off gateway blip).
     - **B** works in a bank of 60 for normal cases, but in a bank of 6 where 5 prompts are published and 1 is returned, skipping the returned prompt leaves no other unused prompt, so the bank starts over immediately and offers all 6 (still risking repeating yesterday unless the slice is `< n`).
     - **C** in a bank of 6 can shrink the effective bank rapidly during a bad gateway week (dropping prompts after `k` consecutive returns until the operator edits the bank, potentially hitting `n < 2` or `0`). In a bank of 60 it quietly shrinks the bank over weeks with no self-healing.
     - **D** fails unattended in both 6 and 60 whenever even one prompt repeatedly returns.

2. **An option not named here:**
   - **Cooldown / order-by-last-outing with a short retry window**, or simply **Option A with `max(matchup.id)`** as the ordering key and `offer_size = min(_CHIEF_PROMPT_LIMIT, max(1, n - 1))` (or `max(1, n // 2)` for `n >= 4`). That satisfies both clauses of the success criterion with zero new tables, zero new config keys, and zero permanent drops.

3. **Is "which prompts are unused" the right thing to compute?**
   - **No.** It conflates two separate questions: "which prompt deserves a turn next?" and "how should the bank reset?" Stating the rule purely as an **ordering by last outing of any kind** (never-run first in bank order, then oldest `max(matchup.id)` first) plus a **bounded offer slice** (`< n` when `n >= 2`) eliminates the reset cliff entirely.

4. **Which option best meets the success criterion with the least new state and least that can go wrong unattended?**
   - **Option A** (with `max(matchup.id)` and a slice strictly smaller than `n`, e.g. `min(_CHIEF_PROMPT_LIMIT, max(1, n - 1))` or `n // 2`). It needs no new DB schema, no new config, no drop-tracking state, and cannot either starve on a single returned prompt or offer yesterday's prompt when `n >= 2`.
