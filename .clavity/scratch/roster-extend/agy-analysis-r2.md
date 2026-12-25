# Roster Extension Analysis, Round 2 (agy-first counter-turn)

## 1. Laguna measurement and call
In `~/.local/share/aiportal/roster-sweep-answers-20261225T014719Z.jsonl` (prompt `misunderstood`):
- Line 5 — `laguna-xs-2.1`: `outcome: "answered"`, `check_codes: []`, `routed_via_raw: "ovh/laguna-xs-2.1"`, `fallback_trail: null`, 5.19s, 681 completion tokens, 1462 `reasoning_chars`, 341 words. Clean, on-prompt essay.
- Line 6 — `poolside-laguna-xs-2.1`: `outcome: "answered"`, `check_codes: []`, `routed_via_raw: "nvidia/poolside/laguna-xs-2.1"`, `fallback_trail: null`, 5.65s, 356 completion tokens, `reasoning_chars: null`, 301 words. Clean, on-prompt essay with no reasoning overhead.

**Call:** Add as **`poolside-laguna-xs-2.1`** (do NOT also add `laguna-xs-2.1`, because `src/aiportal/roster.py:108-109` refuses duplicate families). It brings a **fourth non-OVH provider (NVIDIA)** to the bench, avoiding the single OVH key.

**Roster entry fields needed:**
- `id = "poolside-laguna-xs-2.1"`
- `family = "Laguna"`
- `maker = "Poolside"` (builder's best knowledge; owner to confirm display name/maker)
- `upstream_ids = ["poolside/laguna-xs-2.1"]` (matching `nvidia/poolside/laguna-xs-2.1` seen on line 6)

## 2. Do the round-1 three additions change?
No. All three passed `misunderstood` cleanly (`outcome: "answered"`, `check_codes: []`, `fallback_trail: null`):
- `mistral-small-3.2-24b` (line 1): `ovh/Mistral-Small-3.2-24B-Instruct-2506`, 3.00s, 297w. Minor note: it writes "My knowledge cutoff is 2021", which reads stale, though the prose is otherwise clean.
- `gemma-4-26b-a4b` (line 2): `ovh/gemma-4-26b-a4b`, 24.34s, 3538 tokens, 305w. Clean.
- `qwen3.6-27b` (line 3): `ovh/Qwen3.6-27B`, 13.28s, 2739 tokens, 313w. Clean. (`qwen3.6-35b-a3b` on line 4 also passed cleanly in 13.66s / 2387 tokens / 363w — slightly fewer tokens here, so it is a close runner-up, not a reason to flip.)

With `poolside-laguna-xs-2.1` added, the recommended bench is **7 families** (4 non-OVH: `gpt-oss-120b`, `nemotron-3.5-super-vl`, `lfm3-1.7b`, `poolside-laguna-xs-2.1`; 3 OVH: `mistral-small-3.2-24b`, `gemma-4-26b-a4b`, `qwen3.6-27b`), keeping `matchup_size = 3` and `chiefs = ["gpt-oss-120b", "nemotron-3.5-super-vl"]`.

## 3. What happens when the chief names 3 OVH editors and OVH refuses all 3?
- Each refusal goes through `_take_no_answer` (`src/aiportal/newsroom.py:350-365`):
  - **If `retry_at` is `None` or `> min(now + retry_limit_minutes, deadline_at)`** (`lines 355-358`): the assignment becomes `failed` immediately. `appoint_standby` (`src/aiportal/newsroom.py:368-390`) checks `calls_used < max_calls_per_edition` (`line 371`), excludes every `editor_id` already in `asked` (`line 381`) and every `family` currently in `_LIVE_STATES` (`line 382`), and calls `eligible_editors` -> `_rank` (`src/aiportal/newsroom.py:76-106`). `_rank` puts accepted latest `(0, -attempt_id)` first, untried `(1, 0)` second, and failed latest `(2, attempt_id)` last. All 3 failed OVH editors are excluded, so `appoint_standby` immediately appoints the top-ranked non-OVH standbys (filling all 3 slots with non-OVH editors).
  - **If `retry_at <= min(now + retry_limit_minutes, deadline_at)`** (`lines 355-358`): the assignment becomes `waiting`, NOT `failed`. `appoint_standby` returns `None` immediately (`line 377`: `if row["state"] not in ("failed", "cancelled")`). The slot stays on OVH and retries at `retry_at` until either OVH returns a long/missing `retry_at`, `max_calls_per_edition = 16` is reached (`line 371`), or `deadline_minutes = 180` passes (`settle`, `lines 425-437`).

## 4. What I withdraw from round 1
- I **withdraw** the deferral of Laguna. With `roster-sweep-answers-20261225T014719Z.jsonl:6`, `poolside-laguna-xs-2.1` is verified clean on NVIDIA and should be added now.
- Everything else from round 1 (Option B, `matchup_size = 3`, keeping the two non-OVH chiefs, refusing `olala-v1.0-mini-7a1b` and `nemotron3-nano-30b`, holding `qwen3.8-27b`) stands.
