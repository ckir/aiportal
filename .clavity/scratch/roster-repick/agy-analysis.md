# Roster Re-pick After the Sweep — Analysis

## Executive Recommendation

Adopt **B + F**: launch on the **3 distinct families that passed stage 2 with clean, non-embarrassing prose**, lower `matchup_size = 2` (leaving 1 family as standby), and treat `config/roster.toml` as a living file refreshed by scheduled sweeps rather than a one-time pick. Exclude `allam-2-7b` (factual hallucination + boilerplate) and `qwen3.8-27b` (leaked reasoning + `finish_reason=length` on both tries).

Recommended config:
- **Roster (`config/roster.toml`)**:
  1. `gpt-oss-120b` (family `GPT-OSS`, via `groq/openai/gpt-oss-120b`)
  2. `nemotron-3.5-super-vl` (family `Nemotron`, via `kilo/nvidia/nemotron-3.5-super-vl:free`)
  3. `lfm3-1.7b` (family `LFM`, via `openrouter/liquid/lfm-3-1.7b:free`)
- **`matchup_size = 2`** (in `config/newsroom.toml`)
- **`chiefs = ["gpt-oss-120b", "nemotron-3.5-super-vl"]`**

(Each of the 3 chosen models also runs behind a **different** provider: Groq, Kilo, OpenRouter.)

---

## Seats

### Axiom Breaker
Three design assumptions break against this free pool:
1. **One per family (`roster.py:108-109`)** assumes families are abundant and independent. Today only 4 families passed stage 2 (`GPT-OSS`, `Nemotron`, `LFM`, `ALLaM`), and only 3 are safe to publish.
2. **`matchup_size = 4` (`newsroom.toml:8`)** cannot be filled by 3 passing families, so **Option A** silently runs short every single day and leaves zero standby capacity.
3. **Fixed `chiefs` list (`newsroom.toml:27`)** still names `nemotron-3-ultra-550b` (5 consecutive 404s) and `deepseek-v4.1-flash-1017` (on duty 8/80 ticks, 429 on its only ask).
Option **C** hides the problem by stuffing rate-limited/failing stage-1 passers onto the roster to look bigger on paper. Option **D** breaks the invariant in `load_roster` (`duplicate family`) without adding diversity or resilience.

### Cascade Analyst
What happens when a single provider goes down or pauses:
- **Option A** (`matchup_size = 4`, 3 clean families across Groq/Kilo/OpenRouter): losing Groq, Kilo, or OpenRouter leaves 2 families — publishes, but losing any two stops publication. No standby buffer.
- **Option B** (`matchup_size = 2`, 3 clean families across 3 providers): losing any **one** provider still leaves 2 distinct families on 2 different providers, so the edition still publishes normally with zero missing slots.
- **Option C** (adding flaky OVH/429 models): when Groq or Kilo drops, the newsroom wastes calls hitting 429s/502s until `retry_limit_minutes` or `deadline_minutes` expires, delaying settlement without meaningfully improving success rate.
- **Option D** (multiple models per family): losing Groq drops both `gpt-oss-120b` and `gpt-oss-20b` (and `allam-2-7b`) simultaneously. Correlated outage with zero extra resilience.
- **Option E** (wait for more keys/providers): zero outage risk because nothing launches, at the cost of indefinite delay.
- **Option F** (B + scheduled re-sweeps): same daily outage resilience as B today, plus automatic recovery path when new providers/models stabilize or existing ones die (like `nemotron-3-ultra-550b` did on 2026-12-24).

### Mechanism Gamer
Yes — an option can satisfy the letter of the success criterion (`>= 2` distinct families) while publishing worthless matchups:
- Including **`allam-2-7b`** passes `check_codes == []` and adds a 4th family, yet it opens with robotic boilerplate (*"As an AI, I don't have personal preferences or feelings..."*) and hallucinates *"Samuel Johnson... A Voyage to Illyria"*.
- Including **`nemotron-3.5-lightning-30b-a3b`** passes `check_codes == []`, yet produces 187 words of vague filler that never even names a person.
- Allowing **two models of the same family** (Option D) such as `gpt-oss-120b` and `gpt-oss-20b` yields near-identical Ada Lovelace essays.
- **`lfm3-1.7b`** (1.7B parameters) passes `check_codes == []` and writes clean prose, though it hedges across three generic answers (Marie Curie, da Vinci, a kind neighbor); it is acceptable for launch but should be watched closely once better families appear.

### Blindspot Auditor
Two runs on one evening (2026-12-24T22:29Z–22:48Z) cannot tell us:
1. **Diurnal/weekly reliability**: OVH's free tier appeared in tiny windows (1–9 of 80 ticks in the availability poll); OpenRouter free quotas reset on provider schedules we did not sample across a full week.
2. **Silent model churn / withdrawal**: `nemotron-3-ultra-550b` went 4/4 answers then 5/5 404s within 39.5 hours.
3. **Prompt diversity**: every stage-2 answer used a single prompt (`meet-a-person`). A model that writes decent personal-reflection prose may leak formatting, fail word bounds, or refuse on factual/argumentative prompts.
4. **Authorship stability**: `routed_via_raw` must match `upstream_ids` on every future call; a single evening does not reveal gateway fallback routing changes.

### Operator's Eyes
- **Option A / B**: one-time edit to `config/roster.toml` and `config/newsroom.toml`, then manual intervention whenever a model dies (as Nemotron Ultra just did).
- **Option C**: frequent noise in notes/logs (`cap_reached`, `429`, `502`) requiring triage.
- **Option D**: requires code changes (`roster.py:108-109` forbids duplicate families), contradicting the success criterion.
- **Option E**: owner blocks launch to procure/configure provider keys (fixing the 6 misfiled OpenRouter keys mentioned in `docs/measurements/2026-12-24-availability.md:50-52` is the highest-leverage manual task here!).
- **Option F**: owner runs the sweep script on a schedule (e.g., weekly) and updates `config/roster.toml` only when a candidate passes consistently; fixing the OpenRouter keys runs in parallel without blocking launch.

---

## Answers to the Four Open Questions

1. **Where is the binding constraint?**
   It is **two things in order**: first, **operational hygiene on the gateway** (6 of 10 OpenRouter keys are misfiled/broken; OVH is rate-limited; dead models stay marked `is_ready`), which artificially shrinks the usable pool from 120 listed models to 31 stage-1 responders to 7 clean stage-2 answers. Second, **independent provider count**, not model quality: with only Groq, Kilo, and OpenRouter actually serving clean answers tonight, one provider outage already drops a 3-provider roster to its minimum of 2 families.

2. **Unnamed option?**
   **Tiered roster / key-fix-in-parallel**: launch immediately with **B + F** on the 3 clean families across 3 independent providers, while fixing the 6 misfiled OpenRouter keys (which immediately unlocks models like `glm-5.3` and `gemma-4-31b` if they work on valid keys) and running a weekly two-prompt sweep.

3. **Is "one acceptable answer on one evening" the right test?**
   **No.** A single evening misses churn (Nemotron Ultra died mid-poll) and single-prompt bias (`meet-a-person`). The cheapest adequate test is **2–3 prompts from different genres**, asked **on 2 separate days**, with both `check_codes == []` AND a 30-second human read for hallucinations, filler, and leaked reasoning.

4. **Which passing models would I NOT put in front of readers?**
   - **`allam-2-7b`**: **EXCLUDE.** Factual hallucination (*"Samuel Johnson... A Voyage to Illyria"*) plus cliché AI-disclaimer opener. Embarrassing on a public site.
   - **`qwen3.8-27b`**: **EXCLUDE.** Leaked its chain-of-thought into `text` and hit `finish_reason="length"` (`codes=['not_finished']`) on **both** attempts.
   - **`nemotron-3.5-lightning-30b-a3b`**: **DO NOT PICK** over `nemotron-3.5-super-vl`. Vague filler that never names a person.
   - **`gpt-oss-20b`**: **DO NOT PICK** over `gpt-oss-120b` (same family; 120B is stronger and equally fast).
   - **`lfm3-1.7b`**: **Borderline / keep for launch.** Grammatically clean, no hallucination, no leaked reasoning, though slightly saccharine and hedged across three generic answers. One text is not enough to prove consistency, so re-test it on a second prompt.
