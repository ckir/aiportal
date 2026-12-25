# Roster Re-pick Counter-Turn: `matchup_size` 2 vs 3 (commit `28f8cf7`)

## 1. Trace of both sizes across three kinds of day

Assuming the 3-family roster (`gpt-oss-120b`, `nemotron-3.5-super-vl`, `lfm3-1.7b`), 1 chief call (`gpt-oss-120b` on duty), `deadline_minutes = 180`, `retry_limit_minutes = 15`, `max_calls_per_edition = 16`.

- **All three providers answer**
  - `matchup_size = 2`: **2 entries** (the 2 picked families; standby unasked). **3 calls** (1 chief + 2 answers). Published at **t ≈ 0**.
  - `matchup_size = 3`: **3 entries** (all 3 families). **4 calls** (1 chief + 3 answers). Published at **t ≈ 0**.
- **One provider refuses all day** (either immediate `failed`, or `waiting` with `retry_at <= 15m` then `failed` on retry)
  - `matchup_size = 2`:
    - If refusing provider is standby: **2 entries**, **3 calls**, published at **t ≈ 0**.
    - If refusing provider is assigned: it fails, `appoint_standby` (`newsroom.py:368-390`) appoints the 3rd family, which answers. **2 entries**, **4 calls** (5 if the refusing provider retried once), published at **t ≈ 0** (or **t = retry_at** if it waited).
  - `matchup_size = 3`: All 3 assigned; 2 deliver, 1 fails with no standby left (`eligible == []`). `settle` (`newsroom.py:426`) sees `families == 2` and `unsettled is None`. **2 entries**, **4 calls** (5 if the refusing provider retried once), published at **t ≈ 0** (or **t = retry_at** if it waited).
- **One provider answers only after its retry time** (within `retry_limit_minutes = 15`, so `state = "waiting"`)
  - `matchup_size = 2`:
    - If slow provider is standby: unasked. **2 entries**, **3 calls**, published at **t ≈ 0**.
    - If slow provider is assigned: `appoint_standby` ignores `waiting` rows (`newsroom.py:377`). At `retry_at`, `_work` (`newsroom.py:486-490`) flips it back to `pending`, it retries and delivers. **2 entries**, **4 calls** (1 chief + 2 initial + 1 retry), published at **t = retry_at**.
  - `matchup_size = 3`: All 3 assigned; 2 deliver, 1 waits until `retry_at`, retries and delivers. **3 entries**, **5 calls** (1 chief + 3 initial + 1 retry), published at **t = retry_at**.

## 2. What a reader gets under each size

- Under `matchup_size = 3`, on healthy days the reader gets 3 distinct families answering the same prompt instead of 2, and all 3 families are exercised and measured daily. Under `fallback_choice` (`chief.py:66-71`) combined with `_rank` (`newsroom.py:76-106`), accepted editors sort `(0, -attempt_id)` ahead of untried `(1, 0)`. So with `matchup_size = 2`, on day 1 two families (say A and B) are asked; on day 2 B and A are asked again (reversed order); on day 3 A and B are asked again. The 3rd family is starved indefinitely in fallback mode unless A or B fails or goes off duty.
- Under `matchup_size = 2`, on healthy days the reader gets a 2-way pair and the edition uses 1 fewer answer call (3 vs 4).
- Design section 6.5 (`docs/superpowers/specs/2026-12-22-aiportal-design.md:265-275`) governs **prompt** selection (longest-rested first, excluding the most recently run prompt), not matchup size. Prompt rotation is identical under both sizes.

## 3. Can one size publish when the other does not?

**No.** `settle` (`newsroom.py:426`) publishes whenever `families >= 2 and (past_deadline or unsettled is None)`. Both sizes have access to the exact same 3 families: `size = 3` asks all 3 up front, and `size = 2` asks 2 up front and appoints the 3rd via `appoint_standby` if either fails. Whenever at least 2 of 3 families can answer before `deadline_minutes = 180`, both publish; otherwise both return.

## 4. Call now, what would change it, and what I withdraw

- **Call now**: **`matchup_size = 3`**.
  It has identical publish-vs-return resilience to `size = 2` on a 3-family roster, avoids starving the 3rd family under `_rank` + `fallback_choice`, gives readers 3 voices on healthy days, measures all 3 families daily, and costs at most 1 extra call per edition (4 vs 3, well under `max_calls_per_edition = 16`).
- **What would change it**: Tight gateway quotas/rate limits making 1 extra daily call prohibitive, or growing the roster beyond 3 families (where a standby pool has real value).
- **Withdrawn from my first answer**: I withdraw `matchup_size = 2` and the claim that keeping the 3rd family as a standby improves resilience over `matchup_size = 3`.
