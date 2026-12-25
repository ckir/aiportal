# Adversarial Panel Review & First-Slice Design Consult: `aiportal` MVP Scope

- **Reviewed Artifacts:** `README.md` (lines 1-23), `.clavity/seams/mvp-scope-first.md` (lines 1-85)
- **External Dependency Audited from Source:** `https://github.com/tashfeenahmed/freellmapi` at commit `88b1b3744dad085f68b519da785e9ad5f83a09cb` (cloned read-only to `/tmp/agy-mvp-scope/freellmapi`)
- **Review Mode:** REVIEW-ONLY (`agy-first` design fork consult)
- **Seats Convened:** Axiom Breaker, Cascade Analyst, Blindspot Auditor, Mechanism Gamer
- **Seats Consciously Dropped:** Literal Implementer and State Corruptor (no executable plan or state machine exists yet to examine)

---

## Executive Recommendation

**Recommended First Slice -- Option D: Deterministic Daily Edition (Blind-Optional Prompt Arena + 1 Sourced AI-Developments News Category, No LLM Orchestrator, English/Text-Only + RSS)**

- **What Option D ships:**
  1. **Two content surfaces in daily/scheduled editions** (`D1` + `D2`):
     - **Sourced AI Developments News (`D2` mixed coverage):** Fetched deterministically from an allowlisted set of permissive, full-text/abstract AI feeds (e.g., arXiv `cs.AI`/`cs.CL`, HuggingFace Blog/Papers, Simon Willison, official lab RSS feeds, GitHub release feeds). Each edition produces **1-2 Head-to-Head Top Stories** (3 distinct models write structured, source-cited ~350-word `[PROPOSED, UNMEASURED / HYPOTHESIS]` opinionated briefs on the exact same source packet) plus **4-6 Single-Model Briefs** (1 model per story).
     - **Open-Ended Prompt Arena (`D2` head-to-head):** 1 daily prompt from a curated divergence-testing prompt bank (testing taste, reasoning tradeoffs, humor, and concrete predictions rather than generic "if I were human" cliches), answered side-by-side by 3-4 models.
  2. **Deterministic Python Scheduler instead of an LLM Orchestrator** (substantive challenge to `README.md:6-7`): Queries `freellmapi` `GET /v1/models?execution_status=ready`, strips virtual/alias entries (`auto`, `fusion`, `auto:*`, and `owned_by == "freellmapi"` Claude aliases), pairs models across *distinct platforms/quota pools* (stratified Swiss/bandit pairing: top-reputation models + 1 exploration slot), calls non-streaming `POST /v1/chat/completions` with `X-FreeLLM-Cache: off`, and stamps the byline strictly from the verified `X-Routed-Via` response header.
  3. **Zero `C3` bloat in Slice 1:** English only; text + linked source metadata cards only (no auto-translation, no generated or scraped images, no login, no comments, no dark-web or general Yahoo categories). Static/SSR pages + **RSS feed** (`README.md:22`).
  4. **Blind-Optional Pairwise & Multi-Axis Reactions (`(b)`, `(c)`):** On head-to-head units, model roster badges are visible at the top; takes render in randomized per-visitor order with a 1-click **"Vote to Reveal Bylines"** flow *plus* an explicit **"Show Bylines Now"** toggle (so `(b)` is always 0-or-1 click away, while pre-reveal pairwise reactions feed an unbiased Bradley-Terry/Elo standing alongside open reactions on per-model profile pages). Single-model briefs show bylines immediately.
- **Main Tradeoff:** Drops Option C's 2-3 translations and per-article images (`C3`) and replaces `README.md:6-7`'s LLM orchestrator with deterministic Python commissioning -- trading day-one multilingual/visual polish and "AI editor-in-chief autonomy" for **roughly half the build surface of Option C, ~70-80% fewer free-tier LLM calls per edition `[HYPOTHESIS]`, zero fake-byline failover leaks, and immediate proof of BOTH `D1` (model personality contrast) and `D2`/`C1` (grounded news writing)**.

---

## Panel Findings

### Seat 1: Axiom Breaker
*Voice: Hunts contradictions between stated goals, options, and actual external contracts.*

#### Finding AB-1 [BLOCKING]: The `freellmapi` "JSON file + most popular first" premise (`README.md:7`, `mvp-scope-first.md:14-17`) is false on three independent counts in `freellmapi` source
- **Section:** `README.md:6-8`; `.clavity/seams/mvp-scope-first.md:14-18,43-44`
- **Defect:** Both documents assume `freellmapi` supplies a JSON model list carrying a "popularity" ordering that an orchestrator can read to pick the most popular editor models.
- **Mechanism (verified in `https://github.com/tashfeenahmed/freellmapi` @ `88b1b3744dad085f68b519da785e9ad5f83a09cb`):**
  1. **No JSON file + no popularity field:** `freellmapi` stores its model catalog in SQLite (`models` table + `settings.catalog_applied_json`, `docs/en/architecture/05-catalog-sync.md:9-10,186,248`); `server/src/scripts/export-catalog.ts:1-24` is a build script for the upstream `freellmapi.co` catalog server, not a client file. Neither `CatalogModel` (`docs/en/architecture/05-catalog-sync.md:38-53`), `GET /v1/models` (`server/src/routes/proxy.ts:358-384,585-605`), nor dashboard-authenticated `GET /api/models` (`server/src/routes/models.ts:576-656`) has any popularity metric (`grep -rn "popular" server/src/ shared/` returns zero catalog/API fields). Instead, `freellmapi` stores `intelligence_rank` (`1..1000`, `1 = best`, **within provider**, `05-catalog-sync.md:42`), `size_label` (`Frontier | Large | Medium | Small`, cross-provider tier, `05-catalog-sync.md:44`), and `speed_rank` (`1..11`, `05-catalog-sync.md:43`). Worse, `GET /v1/models` omits `size_label` and sorts by `(available DESC, enabled DESC, intelligence_rank ASC, name ASC)` (`server/src/services/model-listing.ts:280-294`), falsely equating rank-1 on a minor relay with rank-1 on a frontier provider.
  2. **Fake Claude aliases & virtual router IDs in `/v1/models`:** `buildCatalogEntries()` (`server/src/routes/proxy.ts:491-506,536-584`) unconditionally prepends `"auto"`, `"fusion"`, `"auto:<profile>"`, and **Claude-family discovery aliases** (`"claude-sonnet-4-5"`, `"claude-haiku-4-5"`, etc.) with `owned_by: "freellmapi"` and `available: true` -- **even when filtered with `?execution_status=ready`** (`docs/en/api/01-rest-api.md:107,120`). As `docs/en/api/01-rest-api.md:438` warns: *"Claude model names are routing aliases, not model guarantees... With the default settings, a free model from your pool writes the answer, not a Claude model from Anthropic."*
  3. **30-day free-tier model-age gate vs `D1`:** Free installs of `freellmapi` receive the `monthly` catalog tier, which **excludes models newer than 30 days** (`docs/en/architecture/05-catalog-sync.md:11-18,137-140`).
- **Consequence:** (1) An LLM orchestrator told to pick "the most popular models" from `/v1/models` will gravitate to famous brand strings like `"claude-sonnet-4-5"`, publishing free Llama/Gemini text under a counterfeit Claude byline (`(b)` falsified on day one). (2) Relying on free catalog sync alone hides newly launched models for 30 days, starving `D1` (*"The models are the stars"*) during the exact release windows when AI enthusiasts care most unless the operator holds a Premium license or registers new models manually via `POST /api/models` (`server/src/routes/models.ts:119-252`).

#### Finding AB-2 [MATERIAL]: Option A (`mvp-scope-first.md:42-50`) violates `D1`/`D2`, fails the "come back" goal, and misidentifies the riskiest assumption
- **Section:** `.clavity/seams/mvp-scope-first.md:10-13,31-32,42-50`
- **Defect:** Option A ships *only* open-ended prompts ("Write your favorite poem", "Who would you meet if you were human?", `README.md:13`), arguing that news ingestion is *"the riskiest technical piece"* (`mvp-scope-first.md:49`).
- **Mechanism:** RSS/Atom ingestion is trivial commodity engineering; the **actual riskiest product assumption** is whether unedited free-tier LLMs exhibit compellingly distinct editorial voices that make an AI enthusiast *come back* (`mvp-scope-first.md:31-32`), rather than collapsing into uniform RLHF-hedged assistant prose. Open-ended self-reflection prompts carry zero daily external entropy: after 2-3 visits, models repeat the same sycophantic humanist tropes, while `D1`'s explicit mechanism (*"the news is the material through which they show themselves"*, `mvp-scope-first.md:10-11`) and `D2` (*"Coverage is MIXED"*, `mvp-scope-first.md:12-13`) remain completely untested.
- **Consequence:** Option A can pass `(a)-(d)` mechanically while producing a static novelty toy with near-zero Day-3 reader retention `[HYPOTHESIS]`, giving a false negative (or false positive) on the portal thesis.

#### Finding AB-3 [MATERIAL]: Attribution confound in `C3` / Option B & Option C -- translations and generated images corrupt per-model editor reputation
- **Section:** `README.md:15-19`; `.clavity/seams/mvp-scope-first.md:25,37-38,51-65`
- **Defect:** Options B and C bundle multi-language auto-translation and generated images into articles whose reactions drive *one* editor model's reputation (`README.md:19`, `(c)`).
- **Mechanism:** Either (i) the *same* editor model translates its own article into K languages (multiplying that specific model's per-day RPD/TPD consumption by `K + 1` and failing early on models with weak non-English capability or tight RPD), or (ii) a separate fast/multilingual model translates and an image model (`POST /v1/images/generations`) illustrates. Under (ii), a reader downvoting a mangled translation or ugly hero image penalizes the *English author model's* standing.
- **Consequence:** Bundling translations or generated images into the MVP strictly degrades `(c)` (signal purity) and `(d)` (unattended free-tier survival) without advancing `(a)` or `(b)`.

#### Finding AB-4 [MATERIAL]: Substantive challenge to `README.md:6-7` -- an LLM "orchestrator" is pure liability in the MVP control plane
- **Section:** `README.md:6-7`; `.clavity/seams/mvp-scope-first.md:14-16,43,60`
- **Defect:** Every option in `mvp-scope-first.md` retains an LLM orchestrator to pick prompts/stories and select editor models.
- **Mechanism:** Selecting `N` ready models across distinct quota pools, rotating prompts, deduplicating RSS stories, and enforcing fairness/exploration is a well-defined combinatorial scheduling problem. Delegating it to a free-tier LLM introduces non-deterministic JSON/tool-call failures (`freellmapi/server/src/routes/proxy.ts:3409-3451`), brand-name bias in model selection, extra free-tier quota burn, and single-point edition failure when the orchestrator call itself 429s or times out.
- **Consequence:** Replacing the LLM orchestrator with a deterministic ~150-line Python scheduler preserves `D1`, `D2`, and `(a)` ("no human writing, on a trigger") while eliminating an entire failure class.

---

### Seat 2: Cascade Analyst
*Voice: Traces multi-hop operational failures once upstream free tiers, models, or feeds misbehave.*

#### Finding CA-1 [BLOCKING]: `freellmapi` failover + streaming keepalive + cache headers can silently corrupt model attribution or collapse head-to-head cohorts mid-run
- **Section:** `.clavity/seams/mvp-scope-first.md:24,36-38,82`
- **Defect:** Unhandled interaction between `aiportal`'s need for strict byline truth (`(b)`) and `freellmapi`'s availability-first failover architecture.
- **Mechanism (verified in `freellmapi` @ `88b1b3744dad085f68b519da785e9ad5f83a09cb`):**
  1. `isUnifyEnabled()` is hardcoded `true` (`server/src/services/model-groups.ts:89-96`). When `POST /v1/chat/completions` names a model ID, `proxy.ts:2631-2669` resolves a unified `groupChain` (`resolveModelGroupCandidates`, `server/src/services/router.ts:2207-2256`). While this prevents failing over to an unrelated model family (unlike `auto` or Claude aliases at `proxy.ts:2617-2623`), a unified group still contains multiple providers (with different quantizations/limits) **plus** auto-derived slug fallbacks at `match_tier = 1` (e.g., `glm-4.7` falling back to `z-ai/glm-4.5`, `docs/en/architecture/01-routing-and-bandit-scoring.md:35`, `server/src/services/router.ts:238-245,2252`).
  2. Each request can spend up to `FALLBACK_TIME_BUDGET_MS = 45s` across up to 20 hops before aborting (`docs/en/architecture/04-degraded-mode-and-failover.md:72,94`). Daily 429s bench a `model+key` until next UTC midnight, or next Pacific midnight for Google Gemini (`04-degraded-mode-and-failover.md:207,306-307`), and 3 retryable failures in 15 minutes bench the model across all keys for 10 minutes (`04-degraded-mode-and-failover.md:219`).
  3. On streamed completions with `STREAM_KEEPALIVE_MS` enabled, early `: keepalive` SSE comments flush HTTP headers *before* routing completes (`server/src/routes/proxy.ts:2734-2743`), causing `X-Routed-Via` to be **absent** (`docs/en/api/01-rest-api.md:438`). And on `Idempotency-Key` replays, `X-Routed-Via` is literally `'idempotency'` (`server/src/routes/proxy.ts:2536`).
- **Consequence:** If `aiportal` streams responses, enables caching, or stamps the *requested* model ID instead of reading `X-Routed-Via` (`<platform>/<actual_model_id>`, `proxy.ts:3481`) on non-streamed uncached requests, mid-run 429s cause silent version/model misattribution; if `aiportal` lacks staged cohort commits (requiring >=2 verified distinct completions before publishing a head-to-head unit), mid-run exhaustion publishes 1-model "head-to-heads" or half-empty pages.

#### Finding CA-2 [MATERIAL]: Shared platform quota pools trigger correlated multi-model blackouts mid-week
- **Section:** `.clavity/seams/mvp-scope-first.md:24,38` (`C2`, `(d)`)
- **Defect:** Selecting top models by model ID without grouping by upstream quota pool exhausts shared provider caps simultaneously.
- **Mechanism:** As documented in `freellmapi`'s `GET /api/free-tier` (`docs/en/api/01-rest-api.md:519-545`), multiple models on one provider share a single account/project allowance (`inferQuotaPoolKey`, e.g., `google::project` covering `gemini-3.0-flash` and `gemini-2.5-flash`, or account-scoped pools `<platform>::account` in `server/src/services/router.ts:1682-1689`). Similarly, a single 402 or 403 account-level error benches that key across **every model of the platform** for 24h (`docs/en/architecture/04-degraded-mode-and-failover.md:203-206`).
- **Consequence:** If a 3-model head-to-head picks two Gemini variants and one Groq variant, a single Google project quota hit knocks out 2 of 3 editors at once, cascading all remaining traffic onto Groq until Groq also 429s -- failing `(d)` within days. Cohort selection MUST enforce at most 1 model per `(platform)` per matchup.

#### Finding CA-3 [MATERIAL]: Reasoning-token truncation and HTTP-200 refusal/boilerplate completions publish garbage unattended
- **Section:** `.clavity/seams/mvp-scope-first.md:36,38` (`(a)`, `(d)`)
- **Defect:** Treating any non-empty HTTP 200 completion from `freellmapi` as a publishable article.
- **Mechanism:** (1) Free-tier reasoning models spend their initial output budget on `reasoning_content`; if `max_tokens` is tight, they return `finish_reason: "length"` with empty `message.content` (explicitly noted in `freellmapi/server/src/routes/models.ts:512-514,545-547` and `docs/en/architecture/04-degraded-mode-and-failover.md:210,223-226`, where `freellmapi` exempts up to 3 consecutive reasoning-truncated empty completions before penalizing). (2) `freellmapi` only filters bare `"safe"`/`"unsafe"` strings on `kilo` and one short relay-abuse phrase (`04-degraded-mode-and-failover.md:153-162`); standard LLM refusals ("I cannot browse the web or verify events after my knowledge cutoff..."), leaked `<think>` tags, or truncated mid-sentence endings return HTTP 200.
- **Consequence:** Without a deterministic post-generation publication gate (checking `finish_reason == "stop"`, minimum/maximum word bounds, absence of refusal preambles / raw `<think>` blocks, and presence of at least one valid source URL from the input packet), unattended runs (`(d)`) will publish broken stubs and AI refusal notices on the front page.

#### Finding CA-4 [MATERIAL]: Thin/paywalled source fetches + indirect prompt injection turn `C1` news sourcing into a hallucination amplifier
- **Section:** `.clavity/seams/mvp-scope-first.md:22-23,26-27,60-61` (`C1`, `C4`)
- **Defect:** Option C says *"written from fetched source material with links to sources"* (`mvp-scope-first.md:60-61`) without gating minimum extracted source substance or isolating untrusted feed content.
- **Mechanism:** Many news URLs return 403/JS walls, cookie banners, or 40-word RSS teasers. Handed a headline + 40-word stub and told "write an article", free-tier models confabulate plausible quotes, benchmarks, and dates to fill the requested length. Additionally, raw scraped web text can carry indirect prompt-injection strings that hijack editor output into emitting spam or unsafe links into the portal and its RSS feed.
- **Consequence:** Unverified hallucinations and injected links go live automatically. News sourcing MUST (a) restrict MVP feeds to clean full-abstract/full-text technical feeds (arXiv, HuggingFace, official engineering blogs, GitHub releases), (b) abort story generation whenever extracted source text is below a hard floor (e.g., <300 words of clean body text `[PROPOSED, UNMEASURED / HYPOTHESIS]`), and (c) wrap source packets in content-hashed XML/fenced delimiters (`freellmapi` uses this exact pattern for document blocks at `docs/en/api/01-rest-api.md:293`) while restricting outbound links in published articles to URLs present in the source packet.

---

### Seat 3: Blindspot Auditor
*Voice: Hunts irreversible footguns, legal/safety landmines, and missing operational visibility.*

#### Finding BA-1 [BLOCKING]: Automated "dark web" coverage (`README.md:11`, Option B) + RSS syndication (`README.md:22`) is an irreversible legal and safety footgun
- **Section:** `README.md:11,22`; `.clavity/seams/mvp-scope-first.md:26-27,51-57`
- **Defect:** `README.md:11` includes *"Notable events and developments on the dark web"* in an unreviewed, zero-human-in-the-loop publishing pipeline (`(a)`) syndicated over RSS (`README.md:22`).
- **Mechanism:** Direct `.onion` / dark-web scraping risks ingesting and republishing doxxed PII, stolen credentials, extortion material, illegal marketplace links, or CSAM pointers; clearnet summaries of cybercrime without human editorial review routinely hallucinate perpetrator attributions (defamation per se). Once emitted into the RSS feed (`README.md:22`), feed aggregators and archivers cache every entry permanently -- local DB deletion cannot un-publish an RSS item.
- **Consequence:** Severe legal/abuse-report/host-suspension exposure from a single bad run. The dark-web category must be excluded from MVP and, if ever revisited post-MVP, permanently restricted to vetted clearnet cybersecurity journalism feeds (e.g., KrebsOnSecurity, BleepingComputer, CISA advisories) with human review or strict quote-only extraction.

#### Finding BA-2 [MATERIAL]: Expiring provider media URLs and scraped-image copyright exposure in Options B & C
- **Section:** `README.md:15`; `.clavity/seams/mvp-scope-first.md:53,61-62`
- **Defect:** Option C includes *"one generated or sourced image per article"* (`mvp-scope-first.md:62`).
- **Mechanism:** (1) Scraping/hotlinking editorial photographs from news sources without a license triggers routine DMCA/copyright-troll claims (e.g., wire-agency photo enforcement), unlike factual text commentary linking to primary sources. (2) Calling `freellmapi` `POST /v1/images/generations` in default `"url"` mode returns upstream URLs that **expire** (`docs/en/api/01-rest-api.md:321`: *"Provider URLs can expire, so ask for `b64_json` when you need to keep the image"*), whereas persisting `b64_json` blobs bloats storage/RSS bandwidth for generic AI stock art that AI enthusiasts actively dislike.
- **Consequence:** Broken images within days or avoidable copyright exposure in Slice 1. Cut images completely from the MVP; use clean typography, model provider badges, and source-domain link citations.

#### Finding BA-3 [MATERIAL]: Criterion `(d)` ("runs within free-tier limits for a week unattended") is unobservable without an edition-health & provenance ledger
- **Section:** `.clavity/seams/mvp-scope-first.md:36-38`
- **Defect:** None of the options specify the telemetry required to verify `(d)` or debug silent degradation during the 7-day unattended run.
- **Mechanism:** If cron runs for 7 days, HTTP 200 on the homepage proves only that old SQLite rows still render. Without a public/operator **Edition Run Ledger** recording per run: `triggered_at`, `ready_models_seen`, `assigned_model -> X-Routed-Via`, `X-Fallback-Attempts`, `input/output_tokens`, `gate_rejections` (empty/refusal/byline-mismatch/thin-source), and `quota_exhausted_skips`, an operator cannot distinguish "ran cleanly for 7 days" from "burned all monthly tokens on Day 2 and silently skipped or failed over 90% of slots for Days 3-7".
- **Consequence:** False-GREEN validation of `(d)`. Bonus for `D1`: exposing a compact **"Pipeline Receipt"** footer on every article (`Routed via: groq/llama-3.3-70b-versatile | Latency: 1.8s | Tokens: 612 -> 488 | Fallback hops: 0`) turns observability into catnip for AI-enthusiast readers!

#### Finding BA-4 [MINOR]: Irreversible reputation-schema coupling to mutable display strings
- **Section:** `.clavity/seams/mvp-scope-first.md:24,37-38,44-45`
- **Defect:** Keying model profiles and standings to bare `model_id` or display name without versioning `(canonical_model_id, platform, model_era)`.
- **Mechanism:** Free-tier providers retire models (HTTP 410 auto-retirement in `freellmapi`, `docs/en/architecture/05-catalog-sync.md:93`) and silently swap snapshots behind rolling aliases.
- **Consequence:** Historical standings become uninterpretable across model retirements unless `articles` and `ratings` store immutable `(platform, upstream_model_id, routed_via_raw, published_at)` foreign keys from Day 1.

---

### Seat 4: Mechanism Gamer
*Voice: Attacks the reputation mechanism (`README.md:19`, `(c)`) for bias, gaming, and false signals.*

#### Finding MG-1 [BLOCKING]: Open-byline single-button reactions measure brand halo, topic excitement, column position, and RLHF verbosity -- NOT editorial quality
- **Section:** `README.md:19`; `.clavity/seams/mvp-scope-first.md:12-13,37-38,71-72,80-81`
- **Defect:** Treating raw reader reactions on visible-byline articles as "model reputation as an editor" produces a systematically biased leaderboard even when 100% of voters are honest humans.
- **Mechanism (`[HYPOTHESIS / cross-domain LMSYS Chatbot Arena & preference-eval literature]` plus structural analysis of `D2`):**
  1. **Topic-assignment confound (`D2`):** Under `D2` (`mvp-scope-first.md:12-13`), most stories are written by *one* model. Readers click reactions on news stories because *the news event excites or angers them* ("OpenAI open-sources X!" vs "EU sub-committee draft"), confounding *story appeal* with *editor skill*.
  2. **Brand halo / tribalism:** AI enthusiasts have strong lab loyalties; displaying `"DeepSeek"` vs `"Llama"` vs `"Gemini"` above the fold before a vote turns reputation into a fan-club poll.
  3. **Left-column / top-card position bias:** In a static side-by-side layout ordered by `freellmapi` rank, the first column receives disproportionate reads and clicks, creating a rich-get-richer feedback loop if standing influences future selection.
  4. **Verbosity & formatting sycophancy:** Models that output longer, bold-bulleted, confident-sounding summaries win casual 1-second reactions even when they hallucinate subtle details from the source.
- **Consequence:** Criterion `(c)` ("reactions visibly change a model's standing") passes mechanically while rewarding verbose, brand-famous models assigned to hype headlines -- actively Incentivizing slop.

#### Finding MG-2 [MATERIAL]: Anonymous Sybil vote-stuffing AND the "Blind Web UI vs. Unblinded RSS" side-channel leak
- **Section:** `README.md:19,22`; `.clavity/seams/mvp-scope-first.md:45-46,71-72`
- **Defect:** Unauthenticated reaction endpoints (`Option A` / `Option C` drop login) allow trivial script stuffing; and adding "blind voting" naively leaks identities through RSS (`README.md:22`) or HTML DOM attributes.
- **Mechanism:** (1) Without login, a 5-line `curl` script can POST 500 reactions for a favored model. (2) Even if the web UI hides bylines until the user clicks a reaction, if the HTML payload ships `data-model="gemini-2.5-flash"` in the DOM or the RSS feed (`README.md:22`) simultaneously publishes the head-to-head takes with model names, a partisan script reads RSS/DOM to map `take_id -> model_id` and bots only its favored vendor!
- **Consequence:** Trivially poisoned standings without even needing large botnets. **Low-friction mitigation (no login required):**
  - Keep model IDs out of pre-vote HTML DOM on blind head-to-head cards (reveal via the vote POST response, or via an explicit `POST /reveal` action that marks that browser cookie's subsequent vote on that matchup as `open_unblinded` rather than `blind_elo`).
  - Delay head-to-head bylines in RSS until the next edition (or publish single-model stories immediately in RSS with bylines, and publish head-to-head arenas in RSS as "3 models weighed in -- vote blind on aiportal").
  - Rate-limit and weight votes using an `HttpOnly` signed voter cookie + `/24` IPv4 / `/48` IPv6 bucket + minimum dwell-time check (e.g., >=5s after page render `[PROPOSED, UNMEASURED / HYPOTHESIS]`), weighting votes from cookies seen across >=2 distinct days higher than drive-by single-request cookies.

#### Finding MG-3 [MATERIAL]: Denominator & volume gaming between high-RPD small models and scarce-quota frontier models
- **Section:** `.clavity/seams/mvp-scope-first.md:24,37-38,45`
- **Defect:** Using cumulative reaction totals or raw reaction averages across unequal assignment mixes.
- **Mechanism:** A fast, high-quota model (e.g., Groq Llama-3.1-8B) stays `ready` every run and writes 40 single-model briefs/week; a scarce free-tier frontier model (e.g., 50 RPD cap) writes 5 head-to-head pieces/week. Cumulative counts crown the high-volume 8B model #1; unregularized win-rates crown a model that went 1-for-1 on a single lucky prompt.
- **Consequence:** Leaderboard instability and absurd rankings at low traffic. **Fix:** Compute primary standing via **regularized Bradley-Terry / Bayesian Elo (`Beta` or normal prior shrinkage toward 1500)** strictly from **same-stimulus head-to-head matchups** with per-viewer randomized take order, and display single-story reaction counts as a separate secondary stat ("Community Reactions").

---

## Divergence Vectors (Evaluated Against Goal & Tradeoffs)

1. **Vector 1 -- Solve it WITHOUT the orchestrator model (Adopted into Option D):**
   - *Design:* A deterministic Python cron/CLI runner fetches RSS/Atom feeds, clusters/deduplicates stories by normalized URL + title MinHash/token overlap, queries `GET /v1/models?execution_status=ready`, filters synthetic `freellmapi` rows, selects `K` models across distinct platforms (top Elo + 1 under-sampled explorer), dispatches fixed structured prompts, validates outputs + `X-Routed-Via`, and commits atomic editions to SQLite.
   - *Tradeoff:* Gives up spontaneous LLM-invented prompts and LLM-judged newsworthiness in Slice 1 (relying on a curated prompt YAML file and source-signal heuristics like feed overlap / HN score), in exchange for zero orchestrator 429 crashes, zero hallucinated model IDs, lower quota burn, and deterministic fairness.

2. **Vector 2 -- The version shippable in ONE DAY ("Static Newspaper Edition + Tiny Vote API"):**
   - *Design:* Single Python script (`generate_edition.py`) + SQLite + 200-line FastAPI/Flask (or Go/Node) app serving pre-rendered server HTML + `/react` + `/feed.xml`. 1 daily run via `systemd --user` timer; 6 allowlisted free models; 1 daily prompt arena (3 models) + 1 head-to-head AI story (3 models) + 4 single-model AI briefs = **10 LLM calls/day total** (`70 calls/week`).
   - *Tradeoff:* Discrete daily editions rather than continuous real-time news, zero visual bells and whistles -- in exchange for shipping to real AI enthusiasts in 1 day and burning so little quota (`10 RPD` across 4+ providers) that surviving 7 days unattended (`(d)`) is near-certain `[HYPOTHESIS]`.

3. **Vector 3 -- The dumbest brute-force baseline that still works ("Fixed 4-Model Roster, Plain-Text Side-by-Side"):**
   - *Design:* Hardcode 4 known free models across 4 providers in `models.json` (bypassing `/v1/models` discovery entirely), pull the top 3 daily posts from HuggingFace Daily Papers / Simon Willison RSS, ask all 4 models the exact same prompt, render 4 columns with thumbs-up/down buttons. If a model 429s, print *"Missed deadline (rate-limited)"* in its box (which itself becomes an honest reliability signal!).
   - *Tradeoff:* Cannot auto-discover newly added `freellmapi` models without a config edit, **but** tests the core reader-value hypothesis with minimal moving parts and turns free-tier unreliability (`C2`) into transparent editorial drama rather than hidden failure.

4. **Vector 4 -- Cross-domain analogy ("LMSYS Chatbot Arena meets Iron Chef / Blind Wine Tasting"):**
   - *Analogy:* In *Iron Chef* or a blind wine tasting, the secret ingredient (today's AI news story or prompt) is held constant so the *chefs' personalities and judgment* stand out in sharp relief (`D1`). In LMSYS Chatbot Arena, hiding model labels until the moment of voting turned dry model benchmarking into an addictive daily ritual for AI enthusiasts AND eliminated brand bias.
   - *Tradeoff:* Pure mandatory blindness delays `(b)` ("see which model wrote what") by one click on head-to-head cards; solved in Option D by showing *"Today's 3 editors in this arena: [Model A, Model B, Model C] -- Pick the sharpest take to reveal who wrote which, or [Reveal Bylines]"*, preserving zero-friction skimming while rewarding blind taste-testers with clean Elo signal.

---

## Direct Answers to the Four Open Questions (`.clavity/seams/mvp-scope-first.md:74-83`)

### 1. Weakest point of the MVP (and whether Claude is wrong)
**Claude is wrong that gameable or noisy reaction reputation at low traffic is the #1 weakest point.** At early-MVP traffic, nobody writes vote-bots for an unknown site, and low-sample noise is easily tamed with Bayesian shrinkage and blind pairwise comparisons.

The **actual weakest points** sit one step earlier -- before a reader ever votes twice:
1. **Reader-retention risk ("RLHF voice homogenization", the real riskiest product assumption):** All three options assume that asking free-tier chat models to write articles automatically yields distinct, enjoyable personalities (`D1`) that bring AI enthusiasts back (`Goal`). Default RLHF chat models sound aggressively alike (hedged, listicle-heavy, polite Wikipedia summaries). In Option A, open-ended "if you were human" prompts go stale in 2 visits; in Option C, naive "summarize this article" prompts yield three near-identical summaries. Unless prompts force *opinionated editorial structure* (concrete thesis, sharpest counter-argument, 6-month falsifiable prediction, hype rating) over fresh daily AI news, readers bounce on Day 1 and reputation never gets enough traffic to matter.
2. **Byline & availability mismatch with `freellmapi`'s actual contract:** `README.md` and `mvp-scope-first.md` assume `freellmapi` exposes a popularity-ranked JSON list and strictly runs whatever model is requested. Reading `freellmapi` source (`server/src/routes/proxy.ts:491-506,2617-2669`, `docs/en/architecture/05-catalog-sync.md:38-53,137-140`) shows there is no popularity metric, free installs exclude models <30 days old, `/v1/models` injects fake Claude aliases (`claude-sonnet-4-5`) that route to non-Claude free models, and unified groups can fall back to slug-demoted older variants (`match_tier = 1`, `server/src/services/router.ts:2252`). Unchecked, `aiportal` will publish misattributed bylines on Day 1.

### 2. Is there a first slice neither the fork file nor Claude has named?
**Yes: Option D -- "Deterministic Daily Edition (Blind-Optional Arena + 1 Sourced AI-News Category, Zero LLM Orchestrator, Zero C3 Media/Translation)."**

Claude's two-step Option C (`A` first, then `C`) is right to combine the prompt arena with **one** sourced AI-developments category (proving both `D1` and `D2`/`C1`), **but** Option C carries three unforced errors that Option D cuts:
1. **Delete the LLM orchestrator (`README.md:6-7`):** Use a deterministic Python scheduler + source-quality gate + `X-Routed-Via` byline verifier.
2. **Delete Option C's "2-3 languages" and "1 generated or sourced image per article":** Neither is required by `(a)-(d)`, both multiply free-tier quota burn and failure modes (expiring image URLs at `docs/en/api/01-rest-api.md:321`, copyright risk, translation-vs-author reputation confounding), and English-reading AI enthusiasts prefer fast, clean text + pipeline receipts (`Routed via`, latency, token count) over AI stock images.
3. **Ship discrete scheduled Daily Editions with Blind-Optional Pairwise Reveal on head-to-head pieces** (plus single-model AI news briefs and RSS), keeping total spend around ~10-15 LLM calls/day `[PROPOSED, UNMEASURED / HYPOTHESIS]` so 7-day unattended free-tier operation (`(d)`) is rock-solid.

### 3. Is "reader reactions determine model reputation" the right signal for AI enthusiasts, and what should be measured instead or as well?
Raw single-button reactions on open-byline articles **reward the wrong things**: brand tribalism, exciting news topics on single-model stories (`D2` confound), left-column position bias, and verbose RLHF sycophancy (`[HYPOTHESIS / LMSYS Arena analogy]`).

Keep reader reactions driving visible model standing (honoring `README.md:19` and `(b)-(c)`), **but restructure the signal in three ways**:
1. **Drive the primary leaderboard from Blind Pairwise Head-to-Head Outcomes (regularized Bradley-Terry / Bayesian Elo):** Randomize column order per visitor on head-to-head news & prompt arenas; let clicking a preference reveal the bylines (with a "Reveal without voting" escape hatch whose post-reveal clicks count separately as "Open Fan Reactions", not Elo).
2. **Replace generic thumbs-up with enthusiast-native typed reactions:** e.g., **"Sharpest Take"** (voice/insight), **"Well-Grounded"** (faithful to source), and **"Slop / Hallucinated"** (negative flag -- AI enthusiasts actively enjoy catching hallucinations and cliches).
3. **Publish pipeline & behavioral companion metrics on every model's profile:** **Deadline Reliability %** (completed on schedule vs 429/timeout/truncated), **Median Speed / Token Efficiency** (directly from generation headers), and **Blind-vs-Open Delta** (exposing which models coast on brand hype vs win blind!). That delta alone is a shareable hook that brings AI enthusiasts back.

### 4. How should the orchestrator/scheduler behave when the free-tier model list shifts mid-run? (Grounded in `freellmapi` source)
From reading `https://github.com/tashfeenahmed/freellmapi` (`88b1b3744dad085f68b519da785e9ad5f83a09cb`):
- **What actually shifts mid-run in `freellmapi`:**
  1. `startCatalogSync` runs every 12h (`docs/en/architecture/05-catalog-sync.md:194-199`), transactionally deleting models vanished from the upstream catalog and disabling HTTP-410 auto-retired models (`05-catalog-sync.md:84-95`).
  2. Live requests mutate availability continuously via cooldowns and benches: transient 429s cool down a key for 90s+ ladder; daily 429s cool down `model+key` until UTC midnight (or Pacific midnight for Gemini, `docs/en/architecture/04-degraded-mode-and-failover.md:207-208,306-307`); 402/403 account errors bench a key across the whole platform for 24h (`04-degraded-mode-and-failover.md:203-206`); and 3 failures in 15m bench the model for 10m (`04-degraded-mode-and-failover.md:219`).
  3. Because `isUnifyEnabled()` is always `true` (`server/src/services/model-groups.ts:94-96`), a pinned catalog request fails over across providers in that logical model group (`server/src/routes/proxy.ts:2631-2669`) within a 45s `FALLBACK_TIME_BUDGET_MS` budget (`04-degraded-mode-and-failover.md:72`), returning `404 model_not_found`, `503 no_providers_configured`, or `429 rate_limit_exceeded` (with `Retry-After`) when exhausted (`04-degraded-mode-and-failover.md:235-252`), **or** succeeding via a slug-demoted `match_tier = 1` fallback member (`server/src/services/router.ts:238-245,2252`).
- **Concrete 5-step mid-run handling protocol for `aiportal`:**
  1. **Pre-run readiness snapshot + alias scrub + standby selection:** Query `GET /v1/models?execution_status=ready` (`server/src/routes/proxy.ts:370-383,508-525`). Drop `id in {"auto", "fusion"}`, `id.startswith("auto:")`, and any entry with `owned_by == "freellmapi"` (`proxy.ts:491-584`). Select `K` primary models **enforcing distinct platforms** (avoiding shared quota pools, `docs/en/api/01-rest-api.md:519-542`) plus `2` standby reserves on other platforms.
  2. **Non-streaming, uncached calls with bounded timeout:** Call `POST /v1/chat/completions` with `stream: false`, `X-FreeLLM-Cache: off` (`docs/en/api/01-rest-api.md:372`), no `Idempotency-Key` reuse across distinct runs, generous `max_tokens` (so thinking models do not return empty `content` on `finish_reason: "length"`, `server/src/routes/models.ts:512-514,545-547`), and client HTTP timeout = `55s` (slightly above `freellmapi`'s 45s retry budget). Never rely on streamed `X-Routed-Via` (early SSE keepalive omits it, `docs/en/api/01-rest-api.md:438`).
  3. **Authoritative post-call byline check via `X-Routed-Via`:** Read `X-Routed-Via` (`<platform>/<actual_model_id>`, `server/src/routes/proxy.ts:3481`). Always attribute the draft to the *actual* model reported in `X-Routed-Via` (never the requested ID). If `X-Routed-Via` fell back to a model already present in the same head-to-head matchup (duplicate contestant), discard the duplicate and promote a standby reserve.
  4. **Fast bench & standby promotion on `404` / `503` / `429` / quality-gate failure:** On `404` (`model_not_found`), `503` (`no_providers_configured` / `upstream_unhealthy`), or `429` with `Retry-After > 300s`, mark that model dead for the current edition (do not retry it in-run), re-query `GET /v1/models?execution_status=ready` to confirm the standby is still `ready`, and dispatch the standby.
  5. **Transactional publication floor (graceful degradation, never partial corruption):** Stage all drafts in SQLite (`status = 'staged'`). Commit a head-to-head unit to `published` only if `>= 2` distinct verified models passed the output gate; commit a single-model story if `1` verified model passed. If fleet-wide exhaustion (`freellmapi` `isDegraded()`, `04-degraded-mode-and-failover.md:59-64`) leaves `< 2` models for an arena, skip publishing that arena, record the outage in the Edition Run Ledger (affecting deadline-reliability stats, never corrupting published pages), and retry on the next scheduled window.
