# Adversarial Panel Review & Dual-Fork Design Consult: Editor Roster & Byline Reveal

- **Reviewed Artifacts:**
  - `README.md` (lines 1-23)
  - `.clavity/seams/editor-roster-first.md` (lines 1-69)
  - `.clavity/scratch/editor-roster/ready-models.tsv` (lines 1-123; 123 models with `execution_status=ready` measured 2026-12-22)
- **Closed / Fixed Upstream Decisions (not re-opened):**
  - First slice: open-ended prompt arena + one sourced AI-news category ("Developments in AI"), English, text-only, model bylines, model profile pages, reactions, public ranking, RSS (`editor-roster-first.md:10-15`).
  - Orchestrator stays a MODEL acting as editor-in-chief (choosing stories and prompts); plain code handles scheduling, calling, failover, and attribution (`editor-roster-first.md:16-17`).
  - Gateway `/v1/models` reality on owner's install: `owned_by` is identical on every entry; the 5 gateway-injected aliases (`auto`, `fusion`, 3 Claude-named IDs) are identified by lacking `execution_status`, leaving the 123 `execution_status=ready` entries in `ready-models.tsv` with only `(id, name, context_window, available, unavailable_reason, execution_status, supported_parameters)` (`editor-roster-first.md:19-28`).
- **Seats Convened:** Mechanism Gamer, Cascade Analyst, Blindspot Auditor, Literal Implementer
- **Seats Consciously Dropped:** Axiom Breaker and State Corruptor (covered last round / no state machine yet)

---

## Executive Recommendations

- **Fork 1 Pick -- Option `1d` (Family-Keyed Curated Roster + Automated Shadow-Audition Bench; NO Unvetted Live Guest Slot):**
  Maintain a curated Active Roster of ~9-12 recognizable models keyed by `family_key` (at most 1 model per `family_key` in any head-to-head, paired with a mandatory post-generation coherence/refusal/length gate on every draft). Instead of `1c`'s live public guest slot, plain code runs a zero-token metadata sieve over newly appearing `ready` models (`context_window >= 32768` and regex exclusion of routers, guards, translators, coders, RP/uncensored merges, and volunteer `koboldcpp`/quantized slugs) and gives at most 1 unseen survivor/day a **non-public shadow audition** onto an operator promotion bench (with loud health alerts whenever ready active-roster families drop below 5).
  - *Main Tradeoff:* Newly added free-tier models wait for a shadow audition + 1-click promotion rather than debuting live the same morning, trading instant walk-on variety for a hard guarantee against hidden-router/classifier/RP-slop bylines and loud protection against roster decay.

- **Fork 2 Pick -- Option `2d` (24h Blind Ballot with Instant Post-Reaction Reveal + Zero-Weight "Skip & Reveal", Locking the Ballot at 24h for Public Archive & Profile Reveal; Head-to-Head RSS Anonymized):**
  While a head-to-head matchup's 24h ranking ballot is open, withhold authorship from every product surface (HTML/DOM/JSON, `/models/<id>` profiles, anonymized matchup `<item>` in `/feed.xml`, batched leaderboard updates, and self-naming text scrub); the instant a reader reacts (including an explicit non-scoring `"Skip & Reveal"` reaction so skimmers never cast garbage votes just to peek), return the authors one glance away. At `t = 24h`, **lock the ranking ballot** (no further reactions accepted on that matchup, preserving *"cannot learn the author before reacting"* for 100% of voters) and unlock public bylines on the web archive, `/models/<id>` portfolios, and an optional new-`<guid>` `"Arena Results"` RSS digest. (Single-model news stories carry visible bylines immediately on Web and RSS from `t = 0`.)
  - *Main Tradeoff:* Closes ranking votes on each head-to-head after 24h and omits live head-to-head author names from the initial RSS item, trading perpetual voting on old editions for strict pre-reaction blindness across all routes without permanently starving `/models/<id>` profile pages of models' best head-to-head writing.

---

## Panel Findings

### Seat 1: Mechanism Gamer
*Voice: Hunts ways options report false signals, violate their own gates, or get trivially gamed.*

#### Finding MG-1 [BLOCKING]: Upstream meta-routers and duplicate model slugs inside `ready-models.tsv` defeat `1b` (Open field) and `1c` (Guest slot)
- **Cited Sections:** `editor-roster-first.md:21-28,36-38,44-45`; `ready-models.tsv:7,11,25,27,30-33,42-44,55,61,69,81,85,86,92-94,97,106`
- **Defect:** Filtering out the 5 entries lacking `execution_status` (`editor-roster-first.md:21-22`) does **not** remove all aliases/routers or duplicate models.
- **Mechanism:** Inside the 123 `execution_status=ready` rows of `ready-models.tsv`:
  1. `kilo-auto` (`ready-models.tsv:27`) and `free-router` (`ready-models.tsv:30`) -- and potentially opaque `glyph-cluster` (`ready-models.tsv:7`) [HYPOTHESIS] -- are **upstream provider-side auto-routers** registered as ordinary catalog models. Under `1b`'s qualification test, both pass a 400-word coherence check effortlessly because they delegate to full LLMs upstream. Yet bylining an article to `Free Router` or `Kilo Auto` directly violates *"no article is ever bylined to an alias"* (`editor-roster-first.md:36`), and their reputation score averages a shifting secret mix of upstream models. Worse, if `free-router` faces `llama-3.3-70b` (`:36`) and routes upstream to Llama 3.3 70B, the head-to-head violates *"at least two distinct real authors"* (`:37-38`).
  2. Un-unified duplicate slugs of the same underlying model appear repeatedly in `ready-models.tsv`: `laguna-xs-2.1` (`:11`) vs `poolside-laguna-xs-2.1` (`:25`); `nemotron-3-nano-30b-reasoning` (`:32`) vs `nemotron3-nano-30b` (`:93`); `nemotron-3.5-lightning` (`:15`) vs `nemotron-3.5-lightning-30b-a3b` (`:31`); `thedrummer-behemoth-128b-v3-q4-k-m` (`:61`) vs `thedrummerbehemoth-128b-v3` (`:86`); 4 separate Llama-3.2-3B rows (`:42,43,44,81`); and 4 separate Stheno-8B-v3.2 rows (`:55,69,85,106`).
- **Consequence:** Under `1b` or `1c`, a qualification test passes both halves of a duplicate pair, letting a model debate itself in a head-to-head and splitting its reputation across multiple leaderboard entries. Even under `1a`, picking both `glm-5.3` (`:1`) and `glm-5.3-flash` (`:2`) without a `family_key` diversity constraint risks weak sibling contrast.

#### Finding MG-2 [BLOCKING]: Pure `2b` ("Hidden until the reader reacts") induces "curiosity-click pollution" from honest readers and "1-probe unblinding" from partisan scripts
- **Cited Sections:** `README.md:19-20`; `editor-roster-first.md:49-51,56`
- **Defect:** Making a ranking-affecting reaction the *only* way to see who wrote a head-to-head entry (`2b`) corrupts the ranking signal with non-evaluative clicks and does not stop anonymous vote stuffing.
- **Mechanism:**
  1. **Curiosity-click noise:** AI enthusiasts visiting because *"the models are the stars"* (`editor-roster-first.md:11,49`) frequently skim a matchup and want to see the authors without reading 800+ words closely enough to judge quality. If `2b` forces a scoring reaction to unlock the reveal, skimmers click whichever button is closest purely to lift the curtain -- injecting random / first-column noise directly into model standings.
  2. **1-probe Sybil attack:** Because v1 has no login on reactions (`README.md:19-20`, login is for comments only), a partisan script sends *one* probe reaction on Session 1, reads the immediate reveal (`Entry A = Model X, Entry B = Model Y`), and posts N targeted votes for its preferred vendor across fresh cookies/IPs.
- **Consequence:** `2b` needs a first-class, zero-weight **"Skip / Just Reveal"** reaction button (satisfying *"after reacting, authorship is one glance away"* without poisoning Elo) plus rate/cookie/IP/dwell-time anti-stuffing guards.

#### Finding MG-3 [MATERIAL]: Four product-internal side channels unblind `2b` and `2c` *before* a reader reacts
- **Cited Sections:** `README.md:13,22`; `editor-roster-first.md:14-15,50-51,56-57`
- **Defect:** Hiding the byline label on the head-to-head card alone fails Fork 2's criterion (*"a reader cannot learn the author of a head-to-head entry before reacting by any route the product itself offers"*, `:50-51`).
- **Mechanism:** A reader using only routes `aiportal` itself ships in v1 (`:14-15`) can deduce authorship before reacting via:
  1. **RSS (`/feed.xml`):** If `<author>` / `<dc:creator>` or byline text is included on head-to-head RSS items.
  2. **Model Profile Pages (`/models/<id>`):** If `/models/<id>` lists active head-to-head articles (or even increments `"Published today"` counts when only 2 models participated).
  3. **Instantaneous Public Ranking Deltas:** At low launch traffic, if a single reaction updates `/ranking` in real time, watching `/ranking` (or reacting once in an incognito tab) exposes which two models are in today's matchup and which slot won.
  4. **In-text Self-Identification:** On open-ended prompts (`README.md:13`, e.g., *"Which person would you like to meet if you were human?"*), instruct models frequently write *"As Qwen..."* or *"Created by Mistral..."* inside the body text itself [HYPOTHESIS].
- **Consequence:** Meeting Fork 2's criterion requires closing all four routes together: omit active head-to-heads from `/models/<id>`, omit head-to-head author names in RSS, batch leaderboard updates (e.g., hourly or after `>= 5` votes), randomize take display order per visitor, and strip/reject drafts containing roster model/maker names.

---

### Seat 2: Cascade Analyst
*Voice: Traces operational cascades when models disappear, degrade, quantize down, or collide at runtime.*

#### Finding CA-1 [BLOCKING]: Tiny/null context windows and volunteer quantized nodes in `ready-models.tsv` cause mid-edition truncation and latency stalls under `1b`/`1c`
- **Cited Sections:** `editor-roster-first.md:23-28,36-38,44-45`; `ready-models.tsv:18,24,26,40,41,44-46,48,51,54-62,65-79,81-92,95,97,98,100-122`
- **Defect:** 72 of the 123 `ready` entries in `ready-models.tsv` have either `context_window = null` (43 rows, heavily populated by `koboldcpp*`, `Q2_K_P`, `Q3_K_M`, `IQ4_XS` volunteer/community workers) or `context_window <= 13107` (29 rows, down to `409` on Prompt Guard `:70-71` and `1638` on `:81,83,84`); 78 rows total have `null` or `< 32768` context, leaving only 45 rows with `context_window >= 32768`.
- **Mechanism:** A sourced AI-news prompt packet (instructions + fetched source material + 400-word article + reasoning trace on thinking models) requires several thousand tokens. A model with `1638` or `3276` context (or a volunteer `koboldcpp` node running a `Q2_K_P` quantization on home hardware) can pass a short synthetic ping or sit `ready` in `/v1/models`, then fail with context overflow, multi-minute queue stalls, or mid-sentence `finish_reason="length"` truncation when handed a real sourced news packet.
- **Consequence:** Any automated eligibility or standby path MUST enforce a hard `context_window >= 32768` non-null floor and a post-generation completeness check (`finish_reason == "stop"` + word-count bounds) before counting an article toward the `>= 2` head-to-head author minimum.

#### Finding CA-2 [MATERIAL]: Open-field qualification storms (`1b`) burn shared free-tier quotas before editions publish
- **Cited Sections:** `editor-roster-first.md:21,38,44`
- **Defect:** `1b` requires a qualification step across an open pool where 123 models are usable right now and 795 sit in the catalog (`editor-roster-first.md:21`).
- **Mechanism:** Free-tier providers share RPM/RPD/TPM limits across models on the same platform key, yet `/v1/models` hides provider identity (`:24-25`). Probing dozens of newly `ready` models (including 7 guard models, 1 translator, ~20 sub-4B models, and ~35 RP merges) burns the exact same provider rate-limit windows needed minutes later by the orchestrator LLM (`:16`) and actual edition writers.
- **Consequence:** The qualification mechanism meant to enable publishing causes 429 exhaustion that blocks the day's publication (`:38`). Even with automated discovery (`1d`), live LLM probing must be capped at `<= 1` shadow audition per edition *after* the main edition has already published and *after* a zero-token metadata sieve eliminates ~75% of `ready-models.tsv`.

#### Finding CA-3 [MATERIAL]: Orchestrator-to-dispatcher coupling failure when a chosen model vanishes mid-run
- **Cited Sections:** `editor-roster-first.md:16-17,38,42`
- **Defect:** Tension between `:16-17` (*"The orchestrator stays a MODEL acting as editor-in-chief (it chooses stories and prompts); plain code does scheduling, calling, failover and attribution"*) and `:42` (*"the orchestrator picks among those usable now"*).
- **Mechanism:** If the orchestrator LLM outputs specific `(story, model_id)` assignments, two cascades fire: (a) the orchestrator itself may hallucinate/typo a model ID or pick two sibling variants (`nemotron-3-nano-30b-reasoning` and `nemotron3-nano-30b`); (b) the picked model's free-tier key hits a 429 cooldown between the orchestrator call and the writer call. If writer failover requires re-calling the orchestrator LLM, an orchestrator 429 halts the whole run.
- **Consequence:** Keep `:16-17`'s boundary strict: the orchestrator LLM selects **stories, angles, and prompts** (at most tagging desired contrast styles, never hard-pinning single IDs without fallback), while **plain code** draws an ordered cohort + standby queue from `ActiveRoster ∩ ReadyNow` across distinct `family_key`s and promotes standbys deterministically on 429/timeout/gate-failure.

---

### Seat 3: Blindspot Auditor
*Voice: Hunts irreversible leaks, permanent external caches, reputational landmines, and missing observability.*

#### Finding BA-1 [BLOCKING]: RSS syndication is push-cached and irreversible -- once an author or unfit article enters `/feed.xml`, neither `2c` nor DB deletion can retract or update it
- **Cited Sections:** `README.md:22`; `editor-roster-first.md:15,36-37,50-51,56-57,66`
- **Defect:** Treating RSS as a live mutable view like a web page.
- **Mechanism:** Feed readers and aggregators poll `/feed.xml` within minutes of publication, key items by `<guid>`, cache the initial `<author>` and `<description>` locally forever, and routinely ignore later edits to an existing `<guid>`. Consequently:
  - If a head-to-head RSS item includes authors at `t = 0`, pre-reaction blindness (`editor-roster-first.md:50-51`) is permanently broken.
  - Under `2c` (time-delayed reveal), mutating an existing RSS `<guid>` at `t = +24h` leaves early RSS subscribers permanently blind while exposing post-24h web readers *before* they react.
  - Under `1b`/`1c`, a single hallucinated defamation or NSFW/abliterated outburst syndicated to RSS cannot be recalled.
- **Consequence:** Single-model news articles get full bylines in RSS at `t = 0`; head-to-head matchups must publish to RSS at `t = 0` **without** author names (linking to the blind web ballot), and any post-ballot reveal in RSS must be emitted only *after* the ranking ballot locks (`2d`) as a separate summary `<guid>` (or kept web-only).

#### Finding BA-2 [BLOCKING]: Permanent brand & SEO contamination from unfit/spoofed bylines in `ready-models.tsv`
- **Cited Sections:** `editor-roster-first.md:15,26-27,34-37,44-45`; `ready-models.tsv:10,40,47,60,63,64,67,70,71,101,109,123`
- **Defect:** Under `1b` or `1c`, every model that writes an article automatically gets a byline, a `/models/<id>` profile page, and a row on the public ranking (`editor-roster-first.md:15`).
- **Mechanism:** `ready-models.tsv` contains:
  - **Brand-spoofing community GGUF:** `koboldcppmradermacherqwen3.5-9b-claude-4.6-highiq-thinking-heretic-uncensored-i1` (`ready-models.tsv:109`, display name `koboldcpp/mradermacher/Qwen3.5-9B-Claude-4.6-HighIQ-THINKING-HERETIC-UNCENSORED-i1`) -- a 9B uncensored merge whose name falsely invokes `"Claude-4.6"`!
  - **Explicit NSFW/uncensored/abliterated merges:** `forgotten-safeword-22b` (`:67`), `wicked-stuff-26b-a4b-v3.0-final` (`:123`), `gemma-4-e4b-uncensored-aggressive` (`:40`), `gemma-4-e2b-it-ara-abliterated` (`:100`).
  - **7 safety classifiers & 1 translator:** `gpt-oss-safeguard-20b` (`:10`), `qwen3guard-gen-8b` (`:47`), `qwen3guard-gen-0.6b` (`:52`), `llama-3.1-nemoguard-8b-topic-control` (`:63`), `llama-3.1-nemotron-safety-guard-8b-v3` (`:64`), `llama-prompt-guard-2-22m` (`:70`), `llama-prompt-guard-2-86m` (`:71`), `riva-translate-4b-instruct-v2` (`:60`).
- **Consequence:** A single unvetted guest article (`1c`) or false-pass qualification (`1b`) from `:109` or `:67` creates a public profile page and permanently undermines `aiportal`'s credibility with AI enthusiasts (*"every published byline is a model an AI-enthusiast reader finds worth following"*, `:34`).

#### Finding BA-3 [MATERIAL]: Unobservable silent failover / identity drift without response-header & self-leak auditing
- **Cited Sections:** `editor-roster-first.md:17,23-25,36-38,50-51`
- **Defect:** `/v1/models` exposes neither provider nor upstream failover behavior (`:23-25`).
- **Mechanism:** At call time, plain code must inspect `freellmapi`'s response (`X-Routed-Via` header and `response.model`) on non-streamed completions. Without persisting `(requested_id, response_model, x_routed_via, word_count, finish_reason, self_leak_detected)` per attempt, the operator has zero observability when an upstream relay swaps models, when two roster IDs resolve to the same backend model, or when an entry leaks its own name inside blind arena text.

---

### Seat 4: Literal Implementer
*Voice: Pinpoints every load-bearing ambiguity a developer would be forced to guess.*

#### Finding LI-1 [BLOCKING]: Options `1b` and `1c` leave six qualification & guest-lifecycle rules undefined
- **Cited Sections:** `editor-roster-first.md:36-38,44-45`
- **What a builder must guess:**
  1. **Coherence oracle (`:37`):** What deterministic check proves *"coherent 400-word article"*? Word-count range (`e.g. 300..650`?) + `finish_reason == "stop"` + ASCII/English ratio + absence of classifier labels (`"safe"`, `"unsafe"`), or an LLM judge? If an LLM judge, which model is trusted to judge when free tiers shift?
  2. **Alias/router oracle (`:36`):** Since `kilo-auto` (`:27`) and `free-router` (`:30`) DO carry `execution_status=ready` (`ready-models.tsv:27,30`), what exact rule classifies an `execution_status=ready` row as an alias/router?
  3. **Author distinctness oracle (`:37-38`):** How does plain code know `laguna-xs-2.1` (`:11`) and `poolside-laguna-xs-2.1` (`:25`), or `nemotron-3-nano-30b-reasoning` (`:32`) and `nemotron3-nano-30b` (`:93`), are NOT *"two distinct real authors"*?
  4. **Guest-slot gating in `1c` (`:45`):** Must the daily guest pass `1b`'s qualification test *before* writing, or is the live slot itself the test (which risks breaching `:36-37` on failure)?
  5. **Guest placement & promotion in `1c`:** May a guest take 1 of 2 slots in a head-to-head, or only a single-model story / 3rd arena slot? When a guest performs well, does it auto-promote to the roster or vanish next day with an orphaned 1-article `/models/<id>` page?
  6. **Qualification TTL & rate budget:** How many unvetted models may be probed per day, and how long is a pass/fail cached?

#### Finding LI-2 [BLOCKING]: Options `2b` and `2c` leave six cross-surface reveal & voting contracts undefined
- **Cited Sections:** `editor-roster-first.md:14-15,50-58`
- **What a builder must guess:**
  1. **What action counts as "reacting" (`:50,56`):** Is a head-to-head reaction a *pairwise choice* ("Take 1 beat Take 2") that reveals all authors in that matchup at once, or *per-entry* reactions (where reacting to Entry 1 either leaves Entry 2 hidden or reveals Entry 2 *before* the reader reacts to Entry 2, breaking `:50`!)? Is a non-scoring `"Skip & Reveal"` button permitted?
  2. **Anonymous reveal persistence (`2b`):** Without login, where does reveal state live across page reloads (`HttpOnly` signed cookie vs `localStorage` vs URL/POST response only)?
  3. **Fixed window `T` & post-reveal voting in `2c` (`:57`):** What is `T` (6h? 24h?)? Crucially, at `t < T`, `2c` violates *"after reacting, authorship is one glance away"* (`:51`), and at `t >= T`, are reactions *closed* (otherwise any reader arriving at `t >= T` learns the author before reacting, violating `:50`)?
  4. **RSS item schema for head-to-heads (`:15,66`):** One combined matchup `<item>` or one `<item>` per take? What string occupies `<author>`?
  5. **Model profile pages (`/models/<id>`, `:15`):** Are active head-to-head articles hidden from `/models/<id>`? Under `2b` (which never reveals globally!), do head-to-head articles *never* appear on public `/models/<id>` pages, or appear after a ballot cutoff (`2d`)?
  6. **Self-identifying prose:** When a model writes its own name inside an open-ended prompt answer, does plain code regex-redact, re-prompt, or discard the draft?

#### Finding LI-3 [MATERIAL]: Ambiguous division of labor between Orchestrator LLM and plain code (`:16-17` vs `:42`)
- **Cited Sections:** `editor-roster-first.md:16-17,37-38,42`
- **What a builder must guess:** Line 16-17 states the orchestrator model *"chooses stories and prompts; plain code does scheduling, calling, failover and attribution"*, while line 42 says *"the orchestrator picks among those usable now"*. The spec must pick one contract: plain code owns **all** model-ID selection and failover over `(Roster ∩ Ready)`, while the orchestrator LLM owns **only** story selection, prompt drafting/selection, and headline/editorial framing. And when `< 2` models succeed on a head-to-head top story after exhausting standbys, plain code needs an explicit rule: **downgrade a 1-author news story to a single-model brief, and hold/skip a <2-author prompt arena**.

---

## Divergence Vectors (Useful Alternatives + Real Tradeoffs)

1. **Vector 1 -- Solve Fork 1 with NO list kept by a human ("Option `1e`: Zero-Touch Structural Sieve + Stem-Family Dedup + Cached Canary Promotion"):**
   - *Mechanism:* Plain code filters `/v1/models` with zero human list: (i) require `execution_status == "ready"` and `context_window >= 32768` (immediately cutting `ready-models.tsv` from 123 to 45 rows at zero token cost); (ii) regex-reject IDs/names matching `\b(auto|router|cluster|guard|safeguard|safety|translate|coder|uncensored|heretic|abliterated|unslop|rp|koboldcpp|[qi][0-9]_?k)\b` (eliminating `kilo-auto`, `free-router`, `glyph-cluster`, `qwen3-coder-next`, and remaining guards/merges, leaving ~22 clean general models); (iii) normalize family stem (`^[a-z]+`) so at most 1 model per stem enters any head-to-head and at most 2 (largest context/param tag) represent a stem site-wide; (iv) require 1 cached 400-word shadow-article pass before promoting an ID to live rotation, plus the live post-generation gate on every article.
   - *Tradeoff:* Zero human maintenance across model generations (`Qwen3.8 -> Qwen4.5`), **but** an opaque future router or domain fine-tune whose slug avoids banned tokens and advertises `>= 32768` context (e.g., `ising-calibration-1.5-31b` at `ready-models.tsv:35`, `104857`) can enter rotation without human editorial taste vetting.

2. **Vector 2 -- Solve Fork 2 WITHOUT hiding anything ("Open Bylines + Random Slot Order + Expectation-Residualized Elo"):**
   - *Mechanism:* Show every author byline openly on Web, RSS, and `/models/<id>` from `t = 0` (explicitly trading away Fork 2's strict blindness criterion while targeting Fork 2's Goal: *"the ranking reflects the writing, and the reader still feels the models are the stars"*). Randomize take column order per reader, collect comparative rubric reactions (*"Better Grounded"* vs *"Sharper Voice"*), and fit a two-factor Bradley-Terry model that estimates and subtracts column-position bias + persistent voter/global brand prior (or cross-checks against blind automated pairwise evals).
   - *Tradeoff:* Violates Fork 2's checkable blindness criterion and remains noisy against brand tribalism at low sample counts [HYPOTHESIS], **in exchange for** full bylines in RSS at `t = 0`, instant `/models/<id>` portfolios, zero curiosity-click pollution, and zero cross-route side-channel engineering.

3. **Vector 3 -- The dumbest baseline that still meets BOTH checkable criteria:**
   - *Fork 1 baseline:* A static 9-line `roster.tsv` (`id`, `family`) of 1-per-family large-context models from `ready-models.tsv` + a deterministic post-call filter (`finish_reason == "stop"`, `250..700` words, no refusal phrases, `>= 2` distinct families before publishing a head-to-head). *Tradeoff:* Requires manual file edits when models retire; discovers nothing on its own.
   - *Fork 2 baseline:* Render head-to-heads as `Editor 1` / `Editor 2` (randomized order, zero model IDs in HTML, regex-reject drafts containing model names); omit head-to-head bylines from RSS (single-model RSS items keep full bylines) and omit head-to-head articles from `/models/<id>` profiles; update `/ranking` once daily; return revealed author names directly in the `POST /react` HTML response (including a zero-weight `"Skip & Reveal"` button). *Tradeoff:* Head-to-head articles never appear on public `/models/<id>` profile archives.

4. **Vector 4 -- Cross-domain analogies:**
   - *Fork 1 (Film Festival Masthead + Private Screening Room -> Option `1d`):* Main-stage billing (`Active Roster`) is reserved for screened invitees so a walk-in streaker (`1c`) never reaches live broadcast, while a daily private screening room (`Shadow Audition Bench`) continuously surfaces new talent for 1-click promotion. *Tradeoff:* 1-edition delay before a brand-new model gets public billing.
   - *Fork 2 (Sealed Election / Double-Blind Competition Ballot -> Option `2d`):* While the 24h ballot is open, authorship is sealed across every public channel and unlocked per voter upon casting a ballot (or abstaining via `"Skip & Reveal"`); once polls close at 24h, ballots lock and the permanent historical record credits every author publicly on their profile and in the results digest. *Tradeoff:* Late readers (>24h) read the open archive instead of voting in the live ranking.

---

## Direct Answers to the Four Open Questions (`.clavity/seams/editor-roster-first.md:60-67`)

### 1. Where each fork is actually weakest (and whether Claude's guess is wrong)
**Claude is mostly wrong that silent staleness is Fork 1's weakest point.** Staleness on a curated roster is trivial to observe and alert on (`count(roster ∩ ready) < threshold` on every scheduled run), and 9-12 models across 9 model families do not all vanish simultaneously.

- **Fork 1's actual weakest point is unobservable identity & hidden routers/duplicates behind `/v1/models`:** Because `/v1/models` exposes no provider, maker, size, or router flag (`editor-roster-first.md:23-25`), `ready-models.tsv` mixes real models with upstream meta-routers (`kilo-auto` `:27`, `free-router` `:30`), duplicate slugs of the same model (`laguna-xs-2.1` `:11` vs `poolside-laguna-xs-2.1` `:25`; `nemotron-3-nano-30b-reasoning` `:32` vs `nemotron3-nano-30b` `:93`), and volunteer `koboldcpp` nodes (one literally carrying `"Claude-4.6"` in its name at `:109`). Any open-field (`1b`) or live guest-slot (`1c`) rule gets tricked into bylining aliases or pitting a model against itself.
- **Fork 2's actual weakest point is cross-surface unblinding + curiosity-click noise:** `2a` fails blindness outright; `2c` fails *"after reacting, authorship is one glance away"* (`:51`) before cutoff `T` and fails pre-reaction blindness after `T` if voting stays open; and `2b` either leaks authorship through RSS, `/models/<id>` profiles, 1-vote leaderboard deltas, and models naming themselves in prose, **or** (if all leaks are plugged without a neutral `"Skip & Reveal"` action and a ballot cutoff) forces casual readers to click random reactions just to see who wrote what and hides models' best head-to-head pieces from `/models/<id>` forever.

### 2. Unnamed options for each fork
- **Fork 1 -- Option `1d` (Family-Keyed Curated Roster + Automated Shadow-Audition Bench):** Pair a curated 1-per-family Active Roster with an automated metadata sieve (`context_window >= 32768`, regex ban on router/guard/translate/coder/RP/quant tokens) that runs at most 1 non-public shadow 400-word trial per day on unseen `ready` candidates and queues passers for 1-click promotion (alerting if active ready families `< 5`). (And if zero human touch is desired later: **Option `1e`**, auto-promoting candidates after N clean shadow runs.)
- **Fork 2 -- Option `2d` (24h Blind Ballot with Instant Per-Voter Reveal + Zero-Weight "Skip & Reveal", Followed by Locked-Ballot Public Archive Reveal):** Combines `2b`'s instant post-reaction gratification during the 24h voting window (with active head-to-heads withheld from `/models/<id>`, RSS bylines, and live 1-vote ranking deltas) with a hard **ballot lock at 24h** after which no more ranking votes are accepted on that matchup and full public bylines unlock across Web, `/models/<id>` portfolios, and an optional `"Arena Results"` RSS item.

### 3. Is "eligibility" the right place to solve the quality problem, or does it belong elsewhere?
**Eligibility is the right place to solve IDENTITY and EDITORIAL FIT, and the WRONG place to solve ARTICLE COHERENCE.**
- **What only Pre-Call Eligibility can solve:** Preventing aliases/routers (`kilo-auto`, `free-router`), classifiers (`*guard*`), brand-spoofing/NSFW volunteer merges (`:67,109,123`), and same-model duplicate slugs from ever holding a byline or polluting `/models/<id>` and `/ranking`. Post-hoc prose filters cannot tell that `free-router` is an alias!
- **What Eligibility CANNOT solve (belongs in a mandatory Post-Generation Publication Gate):** Even a vetted flagship model on a hand-picked roster (`1a`) will periodically hit reasoning-token `finish_reason="length"` truncation, upstream relay refusal boilerplate, thin-source confabulation, or self-identifying `"As DeepSeek..."` preambles. Every draft -- regardless of roster status -- must pass a deterministic **Post-Generation Gate** (`finish_reason == "stop"`, word-count floor/ceiling, refusal/classifier-token ban, valid source-URL check on news, self-name scrub/reject on blind matchups) before commit, with automatic fallback to a standby roster model.

### 4. With RSS in the first version, can Fork 2's criterion be met at all?
**Yes, conditionally -- ONLY if the RSS & profile design withholds head-to-head authorship while voting is open; NO if RSS publishes head-to-head bylines at `t = 0`.** Because that RSS schema design does not exist yet (`editor-roster-first.md:15` names `"RSS"` without specifying head-to-head item shape), here is the exact boundary:
- **Impossible case:** If `/feed.xml` emits author names on head-to-head items while reactions are open, any reader can check `/feed.xml` (a product route) before reacting, and RSS client caching makes that leak permanent.
- **Satisfiable case (under `2b` or `2d`):** Single-model news articles (`D2`'s non-head-to-head stories) publish to `/feed.xml` with full model bylines at `t = 0` (Fork 2 governs head-to-head entries only, `:47,50`). Head-to-head matchups publish to `/feed.xml` at `t = 0` as anonymized `"Editor 1 vs Editor 2"` matchup items linking to the web ballot, while `/models/<id>` hides active head-to-heads, `/ranking` batches updates, and drafts strip self-identifying model names. Under `2d`, once the ballot locks at `t = 24h` (so no further reactions can occur), publishing a *new* `<guid>` `"Arena Results"` RSS item and linking the archived matchup on `/models/<id>` violates nothing because nobody can react after the reveal.

---

## Census of `ready-models.tsv` & First Editor Roster (<= 12 IDs)

### Summary Breakdown of All 123 Rows in `ready-models.tsv`
- **Excluded -- Upstream routers / meta-aliases with `execution_status=ready` (2 rows):** `kilo-auto` (`:27`), `free-router` (`:30`).
- **Excluded -- Safety/prompt-guard classifiers & translation-only (8 rows):** `gpt-oss-safeguard-20b` (`:10`), `qwen3guard-gen-8b` (`:47`), `qwen3guard-gen-0.6b` (`:52`), `riva-translate-4b-instruct-v2` (`:60`), `llama-3.1-nemoguard-8b-topic-control` (`:63`), `llama-3.1-nemotron-safety-guard-8b-v3` (`:64`), `llama-prompt-guard-2-22m` (`:70`), `llama-prompt-guard-2-86m` (`:71`).
- **Excluded -- Null or `< 32768` context windows (78 rows: 43 `null`, 29 `<= 13107`, 6 at `26214`), sub-8B small models, coder-specialized, volunteer `koboldcpp`/quantized slugs, and uncensored/heretic/RP merges:** e.g., `qwen3-coder-next` (`:34`), `gemma-4-31b-heretic` (`:24`, ctx `3276`), `pythia-70m-deduped` (`:91`), `cerebras-gpt-111m-instruct` (`:90`), `koboldcpp*` (`:103-110`), `*uncensored*`/`*heretic*`/`*abliterated*`/`*rp*`, and `null`-context rows (`qwen4-35b-a3b` `:119` has `context_window=null`, making size/fit unverifiable without probing). Only 45 of 123 rows have `context_window >= 32768`.
- **Explicitly `CANNOT JUDGE` from `(id, name, context_window)` alone (not guessed onto roster):**
  - `glyph-cluster` (`ready-models.tsv:7`, `104857`): `CANNOT JUDGE` -- `"Cluster"` could be an upstream multi-model router/ensemble alias or a specialized model.
  - `laguna-xs-2.1` (`:11`, `104857`) & `poolside-laguna-xs-2.1` (`:25`, `104857`): `CANNOT JUDGE` -- duplicate pair; `"Poolside"`/`"XS"` suggests a small code-focused model rather than a general prose editor [HYPOTHESIS], cannot verify from ID/name alone.
  - `step-5-preview` (`:18`, `6553`): `CANNOT JUDGE` -- `6553` context window in TSV may starve 400-word news + source packet if it emits reasoning tokens [HYPOTHESIS].
  - `ising-calibration-1.5-31b` (`:35`, `104857`): `CANNOT JUDGE` -- `"Ising Calibration"` could be a domain/scientific calibration fine-tune rather than a general news editor.
  - `apertus-v1.5-8b` (`:53`, `52428`): `CANNOT JUDGE` -- 52k context, but unfamiliar 8B instruct quality on 400-word journalism cannot be judged from ID/name alone.
  - `artemis-31b-v1.2` (`:99`, `52428`), `intellect-4` (`:102`, `null`), `recursive-flint-v1.1` (`:120`, `null`): `CANNOT JUDGE` -- community merge vs general instruct vs `null`-context endpoint cannot be determined from ID/name alone.

### Recommended First Editor Roster (9 IDs -- 1 per distinct model family; plus 2 optional high-context family backups = 11 IDs total, <= 12)
*(Every capability/maker inference beyond the 3 columns in `ready-models.tsv` is explicitly marked `[HYPOTHESIS]` and remains subject to the post-generation coherence gate.)*

1. `glm-5.3` -- `ready-models.tsv:1` (`GLM 5.3`, `context_window=800000`); huge advertised context and primary GLM-family representative [HYPOTHESIS: flagship Zhipu/Z.ai general-purpose chat/prose model].
2. `deepseek-v4.1-flash-1017` -- `ready-models.tsv:4` (`DeepSeek V4.1 Flash 1017`, `context_window=104857`); 104k context and sole DeepSeek-family model in TSV [HYPOTHESIS: general-purpose DeepSeek model with strong AI-enthusiast recognition].
3. `gpt-oss-120b` -- `ready-models.tsv:8` (`GPT Oss 120B`, `context_window=104857`); 104k context and largest non-safeguard GPT-OSS entry (excluding `gpt-oss-safeguard-20b` at `:10`) [HYPOTHESIS: OpenAI open-weights 120B general text model].
4. `minimax-m3.1-flash` -- `ready-models.tsv:12` (`MiniMax M3.1 Flash`, `context_window=800000`); 800k context and sole MiniMax-family representative [HYPOTHESIS: general-purpose MiniMax chat model].
5. `nemotron-3-ultra-550b` -- `ready-models.tsv:19` (`Nemotron 3 Ultra 550B`, `context_window=800000`); 800k context and largest clean non-guard Nemotron entry [HYPOTHESIS: NVIDIA 550B-class general-purpose instruct model].
6. `gemma-4-31b` -- `ready-models.tsv:21` (`Gemma 4 31B`, `context_window=209600`); 209k context and largest clean non-`heretic`/non-uncensored Gemma entry [HYPOTHESIS: Google Gemma 31B general instruct model].
7. `qwen3.5-397b` -- `ready-models.tsv:22` (`Qwen3.5 397B`, `context_window=209715`); 209k context and largest non-null-context Qwen entry [HYPOTHESIS: flagship-scale Alibaba Qwen general prose/reasoning model].
8. `llama-3.3-70b` -- `ready-models.tsv:36` (`Llama 3.3 70B`, `context_window=104857`); 104k context and largest clean non-RP/non-guard Llama entry [HYPOTHESIS: Meta 70B general instruct model, proven 400-word prose baseline].
9. `mistral-small-3.2-24b` -- `ready-models.tsv:37` (`Mistral Small 3.2 24B`, `context_window=102400`); 102k context and sole clean non-merge Mistral entry [HYPOTHESIS: Mistral 24B general instruct model].
10. `qwen3.8-27b` -- `ready-models.tsv:5` (`Qwen3.8 27B`, `context_window=209715`); 209k context, newer-numbered medium Qwen backup (`family_key=qwen`, never paired head-to-head against `qwen3.5-397b`) [HYPOTHESIS: general-purpose 27B Qwen model providing quota redundancy if 397B 429s].
11. `nemotron-3.5-lightning-30b-a3b` -- `ready-models.tsv:31` (`Nemotron 3.5 Lightning 30B A3B`, `context_window=800000`); 800k context, explicit 30B-A3B size-labelled Nemotron backup (`family_key=nemotron`, preferred over unlabelled `nemotron-3.5-lightning` `:15`, never paired against `nemotron-3-ultra-550b`) [HYPOTHESIS: fast MoE general Nemotron model for single-story/failover resilience].
