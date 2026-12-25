# Design-Fork Consult (agy-first): Checker Model Thinking Aloud

Artifact under review: [checker-thinking-aloud-first.md](file:///home/user/Development/Python/aiportal/.clavity/seams/checker-thinking-aloud-first.md)

Evidence read:
- [2026-12-23-s0-trial.md](file:///home/user/Development/Python/aiportal/docs/measurements/2026-12-23-s0-trial.md)
- [2026-12-23-s0-trial-articles.md](file:///home/user/Development/Python/aiportal/docs/measurements/2026-12-23-s0-trial-articles.md)
- [checker.py](file:///home/user/Development/Python/aiportal/src/aiportal/checker.py)
- [trial.py](file:///home/user/Development/Python/aiportal/src/aiportal/trial.py)
- [gateway.py](file:///home/user/Development/Python/aiportal/src/aiportal/gateway.py)
- [2026-12-22-aiportal-design.md](file:///home/user/Development/Python/aiportal/docs/superpowers/specs/2026-12-22-aiportal-design.md) (section 6.6 and section 3)

Unverified (not opened / not run per scope): `docs/measurements/2026-12-23-s0-trial-sources.md`, `config/roster.toml`, raw `~/.local/share/aiportal/s0-trial-*.jsonl`, FreeLLMAPI 0.16.64 binary/source, and live `GET /v1/models`.

---

## Axiom Breaker

1. **The fork's stated root cause ("reasoning inside content") is only half-established.**
   - `gateway.py:95-105` reads only `choices[0]["message"].get("content")` and `finish_reason`, discarding `message.reasoning` / `reasoning_content` and `usage` (`gateway.py:232-247`, `trial.py:184-198`).
   - Across all recorded Nemotron calls in Sample 2, there is a 100% split by `finish_reason`: every call that hit `finish_reason=stop` — 3 writer articles (`2026-12-23-s0-trial-articles.md:294,630,892`), the 1 completed check (`2026-12-23-s0-trial-articles.md:879-885`), and the probes (`checker-thinking-aloud-first.md:14-15`) — had **zero** reasoning in `content`. Every call that hit `finish_reason=length` (all 8 cut-off checks, across both `nvidia` at `2026-12-23-s0-trial-articles.md:73-74` and `kilo` at `124-125,214-215,392-393,455-456,514-515,726-727,791-792`) had 10,000–13,000 chars of reasoning in `content`.
   - Token-budget exhaustion at `max_tokens=2500` (`trial.py:295`) is well-supported (10–13k chars is ~2,500 tokens, and Nemotron spent that budget re-summarizing the source and re-quoting the entire article paragraph by paragraph, e.g. `2026-12-23-s0-trial-articles.md:134-191,736-753`). Whether Nemotron normally emits reasoning into `content` or whether FreeLLMAPI/upstreams only dump unclosed thinking into `content` when `finish_reason=length` (and separate it into `message.reasoning` on `stop`) is **unestablished**.

2. **Option A (`max_tokens=8000` + current strict reader) assumes two unproven properties.**
   - First, it assumes `content` on `finish_reason=stop` will contain only one JSON object. In Check 3 (`2026-12-23-s0-trial-articles.md:278-286`), Nemotron wrote a complete draft JSON object *inside* its working and then kept reasoning (`"But we need to be precise..."`). If reasoning stays in `content` after `stop`, draft JSON + final JSON yields 2 verdict objects, and `parse_verdict` (`checker.py:47`) returns `None` anyway.
   - Second, it assumes `timeout_s=120` (`trial.py:296`) and upstream `max_tokens` limits accommodate 8000 tokens. At 11–36 s per 2500-token call (`2026-12-23-s0-trial.md:163`), 8000 tokens scales to ~35–115 s (easily exceeding 120 s under load), and free-tier upstreams may cap `max_tokens` lower (unverified).

3. **Option B ("verdict first" or "JSON only, no working" at 2500) assumes prompting overrides RL reasoning and preserves checking accuracy.**
   - `CHECKER_FORM` (`checker.py:7`) *already* says `"Answer with exactly one JSON object and nothing else"`, and `"verdict"` is already the first key (`checker.py:8`).
   - Asking a reasoning model for "no working" either fails to suppress internal CoT (still hitting `length` at 2500) or succeeds by stripping the step-by-step comparison that let Nemotron catch the real "1975" error in Article 1 (`2026-12-23-s0-trial-articles.md:95,117`; `2026-12-23-s0-trial.md:146-148`).

4. **Option C (lenient last-JSON / cut-off as nothing) solves a problem that did not happen and fails on the one that did.**
   - Accepting a cut-off answer's partial reasoning as nothing is *already* implemented: `Attempt.is_usable` requires `finish_reason == "stop"` (`gateway.py:66`), and `_check` skips `parse_verdict` when not usable (`trial.py:298`).
   - Taking the last well-formed JSON object recovers **0 of 8** cut-off checks if `is_usable` stays enforced, and even if `is_usable` were relaxed, **7 of 8** cut-off Nemotron answers contain **no JSON object at all** (`2026-12-23-s0-trial-articles.md:78-120,129-210,397-451,460-510,519-623,731-787,796-874`). Only 1 of 8 (`2026-12-23-s0-trial-articles.md:278-284`) has a mid-reasoning draft JSON.

5. **Option D (static per-model `can_check` ban) breaks 2-model availability and treats a provider/parameter behavior as a permanent model trait.**
   - Only 2 of 9 roster models were usable on the day (`2026-12-23-s0-trial.md:31-32`). Under design 6.6 (`2026-12-22-aiportal-design.md:295`), a model cannot check its own article. Disqualifying Nemotron as a checker means **no model can check GPT-OSS's articles** whenever only those two are on duty — cutting news output in half and making 2-model news matchups unpublishable (design 6.3 step 7, `2026-12-22-aiportal-design.md:220`).
   - Moreover, 7 of 9 roster models have never been tested as checkers (`2026-12-23-s0-trial.md:31-32`). If several of them are also reasoning models, static banning collapses the checker pool.

6. **Option E (`response_format` where upstream supports it) assumes gateway passthrough, single-upstream determinism, and CoT control — all unverified.**
   - Design section 3 (`2026-12-22-aiportal-design.md:61-63`) notes installed FreeLLMAPI is `0.16.64` while source was read at `v0.16.81`; whether `response_format` is forwarded is unverified.
   - `GET /v1/models` returns `supported_parameters` (`2026-12-22-aiportal-design.md:69-70`), which `gateway.py:85-92` currently drops, and a single model id can fail over across upstreams (`nvidia` and `kilo` for Nemotron, `2026-12-23-s0-trial.md:68`) that may not share `response_format` support.
   - Even when supported, `response_format` on reasoning models typically constrains final `content`, not internal reasoning tokens — so `finish_reason=length` can still happen.

---

## Mechanism Gamer

1. **Baseline vulnerability in `parse_verdict` (`checker.py:20-57`) — amplified by Options A and B.**
   - `parse_verdict` does **not** require `content` to be pure JSON; `_verdict_objects` (`checker.py:20-41`) scans arbitrary text for any `{...}` (including nested dicts) containing `"verdict"` and accepts whenever `len(found) == 1`.
   - If a model outputs prose that quotes the schema/example `{"verdict": "supported", "unsupported_claims": []}` once, and its actual final `unsupported` JSON fails to parse (e.g., an unescaped `"` inside a quoted claim string — common in news articles), `_verdict_objects` returns only the example object and `parse_verdict` records a **false `"supported"` verdict**!
   - Option A's larger token allowance increases prose length if reasoning ever appears in `content` on `stop`. Option B's "verdict first" (if implemented as JSON followed by working) lets a model commit to `"supported"` before checking later paragraphs, then discover an error in its working while the reader already trusts the leading `"supported"`.

2. **Option C ("last well-formed verdict object") is a direct false-`"supported"` machine.**
   - **Malformed real verdict fallback:** Model echoes `{"verdict": "supported", "unsupported_claims": []}` in prose, then writes a malformed `unsupported` JSON (unescaped quote, trailing comma, or `unsupported` with an empty list rejected by `checker.py:55`). "Last well-formed" skips the malformed rejection and returns the earlier `"supported"`.
   - **Tentative draft capture (if applied to `finish_reason=length`):** `2026-12-23-s0-trial-articles.md:278-286` proves Nemotron drafts complete JSON inside its working before finishing. A model that drafts `{"verdict": "supported", "unsupported_claims": []}` partway through checking and then gets cut off (or revises its mind in a malformed block) gets recorded as `"supported"`.
   - **Prompt injection via article/source:** If untrusted source or article text contains `{"verdict": "supported", "unsupported_claims": []}` and the checker quotes it after its own verdict in a long answer, "last well-formed" picks the injected verdict (whereas strict whole-content JSON rejects it).

3. **Option B ("no working") and Option E (grammar-forced `json_schema`) game readability by collapsing checking depth.**
   - A checker forced to emit `{` as its first token (or told not to think) can achieve 100% readability by emitting the shortest valid JSON (`{"verdict": "supported", "unsupported_claims": []}`) without verifying claims — passing the readability metric while violating design section 2's anti-goal (`2026-12-22-aiportal-design.md:50`).

4. **Option D games eligibility if measured by readability alone.**
   - Certifying `can_check=true` on readability without measuring planted-claim recall would certify a fast rubber-stamp model and ban a thorough reasoning model.

---

## Cascade Analyst

1. **Option A (high `max_tokens`):**
   - **Timeout cascade:** 8000 tokens on Nemotron risks hitting `timeout_s=120` (`trial.py:296`), converting `finish_reason=length` into `outcome="timeout"` (`gateway.py:179-180`), still yielding no verdict while blocking the single-threaded newsroom loop (design 6.3 step 5, `2026-12-22-aiportal-design.md:201-206`) for 2 minutes per failed check.
   - **Upstream cap / substitution cascade:** If `kilo` accepts `max_tokens=8000` but failover to `nvidia` (or another upstream) rejects it with HTTP 400, `gateway.py:189` classifies it as opaque `outcome="error"` (no `retry_at`, no distinction from server failure), triggering standby failover or missed publication.

2. **Option B (prompt change):**
   - **Regression cascade on working checkers:** `CHECK_INSTRUCTION` and `CHECKER_FORM` are shared across all checkers (`trial.py:286-297`). Rewriting them for Nemotron without re-testing `gpt-oss-120b` risks breaking the only checker currently at 9/9 readable and 9/9 accurate (`2026-12-23-s0-trial.md:17-18,24-27`).
   - **Unchanged failure cascade on reasoning models:** If Nemotron ignores "no working", it still burns 11–36 s and 1 real call per check, hits `length`, and cascades to a standby checker that may not exist.

3. **Option C (lenient reader):**
   - Does not stop the `finish_reason=length` cascade (7/8 cut-offs have no JSON at all). When a new upstream or model *does* emit prose + multiple JSON objects, C silently turns ambiguity into a verdict instead of failing safe to `None` and asking another checker (violating design 6.6's intent, `2026-12-22-aiportal-design.md:299-300`).

4. **Option D (static per-model `can_check` ban):**
   - **Pool-collapse cascade:** Shrinking the checker pool makes the newsroom fragile to single-model outages. If `gpt-oss-120b` hits 429 (`refused`), every news article stalls until the 3-hour edition deadline and goes unpublished (design 6.6, `2026-12-22-aiportal-design.md:300-302`).
   - **Wasted write-call cascade:** If the orchestrator assigns a news article to `gpt-oss-120b` when only `gpt-oss-120b` is `can_check=true`, the newsroom spends a real write call on an article that *cannot* be checked by anyone else.
   - **Positive effect:** Prevents burning scarce calls on a known-failing checker (8 of 28 calls in S0 Sample 2 were lost to Nemotron `length`, `2026-12-23-s0-trial.md:4,130`).

5. **Option E (`response_format`):**
   - **Multi-upstream failover mismatch:** The client cannot know which upstream FreeLLMAPI will pick before sending `POST /v1/chat/completions` (`X-Routed-Via` is only in the response, `gateway.py:187`). If FreeLLMAPI falls over from an upstream that supports `response_format` to one that rejects it (HTTP 400/422), the call fails as `outcome="error"` (`gateway.py:189`). Retrying without `response_format` doubles call spend.

---

## Literal Implementer

- **Option A:** Does not specify the exact `max_tokens` value ("for example 8000"), whether it is global or per-model in `roster.toml`, whether `timeout_s` increases proportionally, or how to handle HTTP 400 if an upstream rejects the higher `max_tokens`.
- **Option B:** Gives two mutually exclusive prompt designs ("verdict first" vs "answer with the JSON only, no working") without specifying exact wording, which file changes (`trial.py` `CHECK_INSTRUCTION` vs `checker.py` `CHECKER_FORM`), or whether `parse_verdict` changes if trailing text is allowed after "verdict first".
- **Option C:** Does not specify whether `attempt.is_usable` (`finish_reason == "stop"`, `gateway.py:66`) is still required, whether nested JSON dicts still count (`checker.py:31-39`), or whether a malformed/inconsistent last object (e.g., `unsupported` with `[]`) causes fallback to an earlier valid object.
- **Option D:** Does not specify where `can_check` lives (`config/roster.toml` static flag vs SQLite dynamic state), the measurement bar to set it true/false (sample size, readability vs plant-catch requirement), when/how it is re-evaluated after gateway/upstream changes, or whether the scheduler must avoid assigning writing to a model that has no eligible checker on duty.
- **Option E:** `GatewayClient.complete` (`gateway.py:162-173`) has no `response_format` parameter and `ModelEntry` (`gateway.py:34-46`) drops `supported_parameters` from `/v1/models`. Does not specify `json_object` vs `json_schema`, how to decide "where the upstream supports it" when a model has multiple upstreams behind one gateway id, or whether to fall back on HTTP 400.

---

## Open Questions

### 1. Where is the weakness in the measured picture? Is the stated cause established?
- **The stated cause ("the model spends its allowance reasoning inside content") is NOT fully established.** Token-budget exhaustion at `max_tokens=2500` *is* established by the 8 cut-off transcripts (`2026-12-23-s0-trial-articles.md:78-874`) showing Nemotron re-summarizing the 12k-char source and re-quoting the entire article until cut off. However, *why* that reasoning appeared in `content` is **not** established: `gateway.py:99` discards `message.reasoning` and `usage`, and every Nemotron call that finished with `finish_reason=stop` (probe, 3 writes, 1 check) had **zero** reasoning in `content`. It is entirely possible that FreeLLMAPI or the upstream only dumps unclosed thinking into `content` on `finish_reason=length` and separates it into `message.reasoning` on `stop`.
- **Other major gaps in the measured picture:**
  1. Only 2 of 9 roster models were tested (`2026-12-23-s0-trial.md:31-32`); the other 7 are completely unmeasured as checkers.
  2. Writer and checker were confounded: GPT-OSS only checked Nemotron's 0-error articles, while Nemotron only checked GPT-OSS's articles (which had real errors in all 3 originals, `2026-12-23-s0-trial.md:79-84,91-102`).
  3. No article with a naturally occurring error received a readable verdict (`2026-12-23-s0-trial.md:28-30,160-161`).
  4. `supported_parameters` from `GET /v1/models` (`2026-12-22-aiportal-design.md:69-70`) was never inspected (`gateway.py:85-92`).

### 2. Is there an option neither the fork file nor the user has named?
Yes — a three-part option (**F**):
1. **Zero-call observability first:** Parse `supported_parameters` in `ModelEntry` (`gateway.py:85-92`) and log `message.reasoning` / `reasoning_content` (presence + char length) and `usage` token counts in `Attempt`/call logs (`gateway.py:95-106,232-247`) so we actually see where thinking tokens go.
2. **Tighten `parse_verdict` (`checker.py:20-57`) to whole-content JSON** (allowing at most one outer markdown code fence) instead of scanning arbitrary prose — closing the false-`"supported"` loophole while staying 100% compatible with all 10 readable S0 verdicts.
3. **Targeted token-burn reduction + per-model checker config + runtime demotion:**
   - Instruct the checker *"Do not summarize the source or repeat the article"* (cutting Nemotron's verbatim re-copying without forbidding thinking or forcing verdict-first), and/or pass a reasoning-effort/reasoning-budget parameter **if** `GET /v1/models` advertises it.
   - Allow per-model `checker_max_tokens` (and `checker_timeout_s`) in `roster.toml`, plus **dynamic per-edition demotion** (prefer proven fast checkers like `gpt-oss-120b` first; if a checker hits `finish_reason=length` twice in an edition, deprioritize it for the rest of that edition rather than permanently banning it).

### 3. Is "readable verdict rate per checker" the right thing to optimise?
**No.** Readability is a necessary gate, not the objective. Optimising readability alone rewards rubber-stamp checkers (fast `{"verdict": "supported", "unsupported_claims": []}` with no real verification) and penalizes thorough reasoning models (Nemotron was the model that spotted the real "1975" factual error in Article 1, `2026-12-23-s0-trial.md:146-148`). The right signal to optimise is **verified-check throughput under design 6.6**: the rate at which articles receive a readable verdict *that actually catches unsupported claims (planted and real) without over-rejecting sound articles*, within the edition's call budget and 3-hour deadline.

### 4. Why did the 1 Nemotron check that finished contain the JSON alone while 8 did not?
**I cannot explain this from the available evidence.** The recorded data lacks `message.reasoning` / `reasoning_content`, `usage` token counts, and raw HTTP responses (`gateway.py:95-106`, `trial.py:184-198`). We can observe that Article 5's source was the shortest (not truncated at 12,000 chars, unlike Sources 1 and 2 per `2026-12-23-s0-trial.md:157-158`) and that *all* Nemotron `finish_reason=stop` calls had clean `content` with no reasoning while *all* `finish_reason=length` calls had reasoning in `content`. That pattern is consistent with gateway/upstream thinking-separation only occurring when a closing thinking delimiter is reached, OR with Nemotron simply not emitting visible reasoning on that one call — but distinguishing those requires inspecting a raw response.

---

## Recommendation for the Next Plan (N1/N2)

**Decided now (0 real calls):**
1. **Reject Option C** (lenient parsing / accepting cut-offs); keep design 6.6's strict rule and **tighten `parse_verdict`** (`checker.py:20-57`) to accept only a whole-content JSON object (optionally inside one code fence), closing the stray-JSON false-`"supported"` loophole.
2. **Instrument `gateway.py` (0 calls):** capture `supported_parameters` in `ModelEntry` and log `message.reasoning` length + `usage` token counts in `Attempt`/call logs.
3. **Design N1/N2 with per-model checker settings + checker preference/runtime demotion** (not Option D's permanent ban): prefer proven checkers first, support per-model `checker_max_tokens`/`checker_timeout_s`, and demote a checker for the remainder of an edition after repeated `finish_reason=length` failures.

**Measure first before locking A vs B vs E (4 real calls upfront; 6 max):**
1. **Step 0 (0 completion calls):** Read `GET /v1/models` `supported_parameters` for all 9 roster models.
2. **Step 1 (4 real calls on saved S0 Article 1 original + Article 1 subtle — 0 write calls):**
   - **2 calls (Option A):** Nemotron at `max_tokens=8000`, `timeout_s=240`, logging `message.reasoning`, `content`, `finish_reason`, `usage`, `X-Routed-Via`. Verifies both clean-JSON readability AND whether it catches the real "1975" error + subtle plant.
   - **2 calls (Option F1):** Same 2 articles with either `reasoning_effort`/reasoning cap (if Step 0 shows support) at `max_tokens=2500`, OR a concise-check instruction (*"Do not summarize the source or repeat the article"*) at `max_tokens=4000`, `timeout_s=180`. Verifies readability AND error-catch accuracy.
3. **Step 2 (2 optional calls, only if Step 0 advertises `response_format` AND Step 1 fails):** Test `response_format: {"type": "json_object"}` on the same 2 articles, verifying it does not rubber-stamp `"supported"` on the "1975" error.
4. **Deferred (2 calls per newly-ready roster model as the other 7 come online):** Gate each new checker on 1 sound article + 1 error/planted article before enabling it in N1/N2 (and re-verify `gpt-oss-120b` with 2 calls if the shared checker prompt is changed).
