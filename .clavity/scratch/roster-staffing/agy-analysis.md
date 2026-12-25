# Roster Staffing Before Plan N1 — Analysis

Date: 2026-12-24
Scope: `docs/measurements/2026-12-24-availability.md`, `docs/superpowers/specs/2026-12-22-aiportal-design.md` (sections 3, 5, 6.4, 6.6, 9, 10), `docs/measurements/2026-12-23-s0-trial.md`, `config/roster.toml`.
Review-only analysis; no gateway calls were made.

## Seats

### Axiom Breaker
Decisions already taken in the design silently assume the roster answers in three places:
1. **The "on duty" definition (`design:187-189`) and the `<5` warning (`design:131`, `design:446-447`)** equate `execution_status == "ready"` with "usable". Over 80 ticks, 5–8 roster models were listed as ready at every tick, so the warning never fired even when only 2 answered and then 1 (`availability.md:65-69`).
2. **The cross-model news checker (`design:294-302`)** requires a *different* roster model to verify every news piece. When only one model answers (`gpt-oss-120b`), news production is dead even if writing works.
3. **The edition shape and retry loop (`design:158-165`, `design:207-222`)** assume 11 writing calls, 7 checking calls, and 1 orchestrator call can be spread across standby roster models within a 3-hour deadline. In reality, standby substitution fails immediately when the pool of answering families is ≤1.
4. **Authorship pinning (`design:275-281`)** assumes `config/roster.toml` already holds verified `upstream_ids`. Only `gpt-oss-120b` and `nemotron-3-ultra-550b` have been verified in real answers; `minimax-m3.1-flash` has `upstream_ids = []` (`roster.toml:33`), and five others were seen only in refusal trails (`roster.toml:10-11,48-49,56-57,64-65,72-73`).

### Cascade Analyst
What happens to an edition, a matchup, and the 24-hour vote when the second writer disappears mid-way, under each direction:
- **Repair first**: If OpenRouter keys fix GLM/Gemma, they add redundancy, though both share OpenRouter as a single provider. If one fails mid-edition, the other likely shares its fate (correlated OpenRouter key/rate-limit failure), leaving the matchup stuck at 1 entry until deadline and returned to the queue (`design:220-222`).
- **Re-pick the roster from measurement**: Broadens the pool to distinct families/providers. Mid-way loss of a second writer triggers standby substitution (`design:211-213`); because the pool is larger and diversified, the edition is more likely to complete. If no standby answers, the matchup returns to the queue; any already-published 24-hour vote is unaffected because entries are never added after publication (`design:218-219`).
- **Change what the roster promises**: Explicitly normalises skipping a slot when <2 families answer. A mid-way disappearance simply causes the matchup to miss the deadline and re-queue with zero alarm. Single-author news articles still stall if no checker exists, unless the checker rule is also relaxed.
- **Relax free-only**: A paid key provides a guaranteed floor for both writing and cross-checking (if paired with a free model or a second paid family). Mid-way loss of a free writer falls back to the paid writer or checker, so editions publish on schedule and 24-hour votes stay populated.
- **Do not wait**: N1 builds against `StandInGateway` and ships into a portal that silently skips every matchup when only one model answers. The 24-hour vote exists only on paper; no edition produces a matchup.

### Blindspot Auditor
What the owner would not find out until the site is public:
- **Real-article capacity vs. short probes**: Even models that answer a short prompt (`max_tokens=512`) may hang, truncate, or fail on a 400–700 word article or an 8,000-token checker call (`s0-trial.md:19-20,310-316`).
- **Unseen `X-Routed-Via` values**: The moment a new model or provider serves a piece live, authorship checks will silently discard it if its upstream ID is not in `config/roster.toml` (`design:279-281`, `s0-trial.md:59`).
- **Zero-output silence**: Because the `<5` warning reads `execution_status == "ready"` (`availability.md:67-69`), the site could go days publishing nothing while reporting 5–8 models on duty.
- **Provider terms / licensing**: Unchecked for public publication (`design:523-524`).
- **Latency budget**: Nemotron needed 22–112 s per check (`s0-trial.md:256`, `316`). A slower model pool could easily blow the 3-hour edition deadline.

### Mechanism Gamer
How each direction can look fine in a measurement and still fail live:
- **Repair first**: Keys work right after repair, passing a few polls, then hit daily/monthly OpenRouter free-tier limits under real edition load (19 calls/edition).
- **Re-pick the roster from measurement**: A one-line probe (`max_tokens=512`) selects fast, chatty, or reasoning-heavy models that then fail 400–700 word writing, refuse links, omit strict JSON in checking, or hit `finish_reason=length` (as Nemotron did at 2,500 tokens, `s0-trial.md:33-34`).
- **Change what the roster promises**: Skipping slots whenever <2 families answer can mask total starvation for weeks without tripping any alert, making the site look alive only via stale content (`design:424-425`).
- **Relax free-only**: Adding one paid key for a single model solves *writing* but does NOT solve *matchups* or *cross-checking* by itself if all free models are down—you still need a second distinct family.
- **Do not wait**: Passing 100% of `StandInGateway` tests proves nothing about real gateway routing, timeouts, `finish_reason=length`, or provider availability.

### Dependency Cynic
What each direction depends on that the project does not control:
- **Repair first**: Depends on OpenRouter free-tier key health and rate limits, plus the owner's manual key hygiene inside `/opt/FreeLLMAPI`.
- **Re-pick the roster from measurement**: Depends on FreeLLMAPI's free-provider catalogue (~123 ready models), unannounced provider deprecations (like Nemotron's 404s at both `nvidia` and `kilo`), and undocumented upstream routing IDs.
- **Change what the roster promises**: Depends on readers tolerating sparse or empty matchup days, which risks breaking the portal's core promise (`design:20-21`).
- **Relax free-only**: Depends on a paid API provider's billing, uptime, and terms of service—trading zero-cost fragility for a small recurring cost.
- **Do not wait**: Depends on the real gateway magically converging with the stand-in before launch.

## Open Questions

1. **Where is the measurement weakest?**
   Your guess is **partly right, and mostly misses the bigger problem**. Asking once every 4.5 hours only when flagged `ready` definitely starves the 4 OVH models (each got only 1 ask in 80 ticks, `availability.md:31-34,55-61`). However, the poll's bigger weakness is that it **measures the wrong thing on the wrong roster**: (a) it never tested the other ~114 ready models in the gateway; (b) it mixes three completely different failure modes (bad OpenRouter keys, OVH rate limits, dead/hanging models) in one headline "2 of 9" number; and (c) it sends only a trivial probe (`max_tokens=512`), not an article or checker call.

2. **Is there a direction neither this brief nor the design has named?**
   **Yes: a staged "repair + probe-on-article" sweep before N1, plus decoupling the health metric from `execution_status`.** Specifically: fix the OpenRouter keys *first*, sweep the gateway's ready list in two stages (short probe to filter liveness/authorship, then one real 400–700 word write + one checker call on survivors from distinct families), and replace the `<5 ready` warning with a rolling "answered within 24h" count.

3. **Is "how many roster models answer" even the right thing to measure?**
   **No.** N1 and the news path actually depend on: **the number of distinct model families (and ideally distinct providers) that can complete a full writing call *and/or* a strict-JSON checking call with verified `X-Routed-Via` authorship, within the edition deadline, at the same time.** A single model answering 100% of the time is still 0 matchups and 0 checked news articles.

4. **Nemotron's change from answering to 404 at both providers**
   **I cannot explain it from the files.** `availability.md:42-47` states that Nemotron answered its first four turns (2026-12-23 06:00Z to 19:30Z) and then returned 404 `model_not_found` at both `nvidia` and `kilo` from 2026-12-24T00:00Z on, while remaining listed as ready. It explicitly notes that the poll cannot distinguish a withdrawal from a passing fault. I will not speculate on provider free-tier or catalogue reasons.

## Recommendation

Do **not** pick a single listed direction as written. Run a short, combined diagnostic before writing plan N1:

- **(a) Smallest set of actions (1–2 days) to learn if free-only can staff the site**:
  1. Owner removes/replaces the 6 misfiled OpenRouter keys in the gateway (no code change).
  2. Run a one-off, bounded sweep over the gateway's `ready` models (excluding `auto`, `fusion`, routers, and entries without `execution_status`): one short probe per model to record liveness + `X-Routed-Via`, then one 400–700 word writing call and one checker call on surviving distinct families.
     *(Suggested command for the driver to run, if agreed, once a sweep script or CLI exists: none exists in the in-scope files yet; measure via a small throwaway script in `/tmp` or a new helper rather than calling `127.0.0.1:31415` manually.)*
  3. Keep the existing poll running to see whether OpenRouter-backed models (GLM, Gemma) actually answer across multiple ticks after key repair.
- **(b) What N1 should assume meanwhile**:
  - Plan N1 for **>=2 distinct families** to publish a matchup (skipping the slot otherwise), not "nine models, warn under five".
  - Treat `execution_status == "ready"` as necessary only to avoid wasted calls, never as proof of usability; base operator warnings on rolling real answers.
  - Keep `StandInGateway` tests for N1 development, including a scenario where only 1 family answers so skipping/re-queuing is exercised.
- **(c) What evidence would change my mind**:
  - **Stay free-only** if the post-repair sweep finds ≥3 distinct families across ≥2 independent providers that each pass a real article write + verified `X-Routed-Via` over 48 hours.
  - **Relax free-only (add 1 paid floor)** if after repairing OpenRouter keys and sweeping the ready list, fewer than 2 distinct families pass reliably over 48 hours—or if only 1 family passes outside the paid key.

## CLAIMS TO CHECK
- Only 2 of 9 roster models ever answered across 80 ticks (39.5 h), and only 1 (`gpt-oss-120b`) in the last 19.5 h: `docs/measurements/2026-12-24-availability.md:22,26-34,71`.
- 5–8 roster models were listed as `ready` on every tick, so the `<5` warning never fired: `docs/measurements/2026-12-24-availability.md:65-69`.
- 6 of 10 OpenRouter keys in the gateway belong to another service, causing `glm-5.3` and `gemma-4-31b` to fail (0/18): `docs/measurements/2026-12-24-availability.md:48-52`.
- `nemotron-3-ultra-550b` answered 4 turns then returned 404 `model_not_found` at both `nvidia` and `kilo` on 5 turns: `docs/measurements/2026-12-24-availability.md:42-47`.
- `minimax-m3.1-flash` timed out 9/9 at 60 s and has `upstream_ids = []`: `docs/measurements/2026-12-24-availability.md:53-54`, `config/roster.toml:33`.
- The 4 OVH models were on duty only 1–9 of 80 ticks and received 1 ask each (all 429): `docs/measurements/2026-12-24-availability.md:31-34,55-61`.
- A matchup requires ≥2 valid entries from different model families; news requires a different roster model as checker: `docs/superpowers/specs/2026-12-22-aiportal-design.md:220-222,294-302`.
- A full edition is ~11 writing calls, 7 checking calls, and 1 orchestrator call: `docs/superpowers/specs/2026-12-22-aiportal-design.md:164-165`.
- Nemotron spent 2,154–8,000 completion tokens (22–112 s) per check; 2,500 tokens cut off 8 of 9 checks: `docs/measurements/2026-12-23-s0-trial.md:19-20,33-34,256,316`.
- A post-repair sweep of the ~123 ready models will find enough distinct families to stay free-only: `GUESS`.
