# Plan N2 (the news path): Design Forks Analysis

Repository: `/home/user/Development/Python/aiportal`, branch `n2-news-path`, HEAD `5288c31`.
Review-only analysis; no network, gateway, or test calls were run.

## Fork Picks

- **F1 (Withdrawal and order of plans) — Pick: (b) minimal withdrawal command inside N2.**
  The design accepts prompt injection from untrusted source pages and names withdrawal as the remedy (`docs/superpowers/specs/2026-12-22-aiportal-design.md:259-263`). No withdrawal exists in code today (`src/aiportal/db.py:31-43`, `TODO.md:94-110`). Building a minimal `withdraw`/`restore` operator command (setting a flag/timestamp checked by the front desk queries) inside N2 ensures the remedy exists before plan D exposes the site publicly, without blocking N2 on Caddy/systemd/root setup.

- **F2 (One plan or two) — Pick: (b) two plans: newsroom first, front desk second.**
  The newsroom today only knows `kind = 'prompt'` (`src/aiportal/db.py:34`) and has no feed fetcher, parser, news naming rule, or checker call (`src/aiportal/newsroom.py:285-348`). Building and measuring the newsroom path first (fetch, extract, deduplicate, write, check, store, withdraw) lets real editions run and exposes real-error rates and 429s before committing to article templates, news matchup UI, and appreciate reactions in `src/aiportal/frontdesk/app.py`.

- **F3 (Who may write and who may check) — Pick: (b) explicit per-editor capabilities in `config/roster.toml`, plus per-purpose token/time allowances.**
  The 2026-12-25 trial shows writers and checkers are different sets (`docs/measurements/2026-12-25-n2-roster-trial.md:24-32,46-54`): 4/7 wrote a passing article and 4/7 named the planted sentence, with `poolside-laguna-xs-2.1` passing writing and failing checking in 15 tokens, and `gemma-4-26b-a4b` failing writing (4,000-token cap) and passing checking. Letting every editor do both wastes free-tier calls on known failures. Automatic role gating (c) has no ground truth in production to score checkers. Set `writes_news` and `checks_news` by hand from measurements, and give `news_write` and `check` separate `max_tokens`/`timeout_s` settings (with optional per-editor override).

- **F4 (Checker's answer and effect) — Pick: Form (b) require an exact quoted span from the article per unsupported claim; Effect (a) one checker, a fault drops the piece.**
  Current `parse_verdict` (`src/aiportal/checker.py:44-57`) accepts any non-blank string in `unsupported_claims`. Requiring an exact substring quote of the article lets plain code reject hallucinated or unlocatable faults. One checker per piece keeps call volume within free-tier reality; a second-checker confirmation doubles the cost of every fault and should be revisited only if sound-article false-fault rates prove high once measured.

- **F5 (Calls per edition) — Pick: (b)/(c) hybrid: keep `max_calls_per_edition` modest (16–18) and start with 1 prompt matchup + 2 single-author news stories, configurable in `config/newsroom.toml`.**
  `max_calls_per_edition = 16` today (`config/newsroom.toml:26`), while the full design edition (prompt matchup + news matchup of 3 + 4 single stories, each news piece checked) is ~19+ calls (`docs/superpowers/specs/2026-12-22-aiportal-design.md:160-165`). Three of seven editors share one OVH key (`config/roster.toml:37-39`), and sustained edition-sized call volume has never been measured (`docs/measurements/2026-12-25-n2-roster-trial.md:71-73`). Starting small with config-driven counts lets the full edition turn on with a settings change once back-to-back throughput is measured.

- **F6 (One event from two feeds) — Pick: (b) plain-code merging (normalised link, then title word overlap).**
  No code or measurement exists (`s0-digest.md:65-67`). Plain-code merging is deterministic, costs zero gateway calls, and satisfies `SPEC:251-253` without handing untrusted feed titles to a model just to cluster them.

- **F7 (Feeds and hosts) — Pick: 4–6 primary/official feeds already named or tested in S0, parsed with stdlib `xml.etree.ElementTree` refusing DTD/entities.**
  Start with makers' own blogs/research feeds (`huggingface.co`, `openai.com`, `www.anthropic.com`, plus candidates like `arxiv.org`, `deepmind.google`, `blog.google` from `s0-digest.md:13-14`). Measure each feed with a no-model script first: HTTP status, content type, redirects, size, XML format, date/summary fields, allowed-host link yield, and extracted page length >= 3,000 chars (`s0-digest.md:126`). Using stdlib XML with explicit size/time limits and rejecting `<!DOCTYPE`/`<!ENTITY` avoids a new dependency and blocks entity-expansion attacks.

- **F8 (Extraction) — Pick: (b) add headings and list items as plain lines.**
  `extract_text` keeps `<p>` only (`src/aiportal/fetch.py:293-350`), dropping headings and lists (`TODO.md:52`). In saved S0 material a lead-in ending in a colon loses its following list (`s0-digest.md:18`), which hides facts and invites the writer to invent them. Adding `h1`–`h6` and `li` as plain lines (and closing open `<p>` on block tags if clean, `TODO.md:51`) is low-risk and directly improves source fidelity.

## Lenses

### Axiom Breaker
The plan assumes `poolside-laguna-xs-2.1` or `mistral-small-3.2-24b` failing once in the roster trial is noise, or conversely that the 4 passing checkers will rarely fault a sound article. Neither false-fault rate nor natural-error catch rate has been measured on the current roster (`docs/measurements/2026-12-25-n2-roster-trial.md:71-73`). Also, the design's `19+` call edition assumes free tiers behave like 14 spaced calls; three editors share one OVH key (`config/roster.toml:37-39`), so back-to-back calls may hit 429s immediately.

### Cascade Analyst
Splitting N2 into two plans (F2) isolates the schema bump (`matchup.kind` currently checks `kind = 'prompt'` at `src/aiportal/db.py:34`) and newsroom state machine from `src/aiportal/frontdesk/store.py` and `app.py`. If withdrawal (F1) adds a nullable `withdrawn_at` column now, both plans share one clean filter rule instead of retrofitting queries later.

### Literal Implementer
`src/aiportal/fetch.py:24` restricts `_HTML_TYPES` to `text/html` and `application/xhtml+xml`, so a separate `fetch_feed` (or content-type parameter) is needed. `src/aiportal/newsroom.py:87-91` ranks editors on `purpose = 'answer'` only; news writing and checking need explicit `purpose` values so checker calls do not distort writer standing. `src/aiportal/checks.py:58-75` refuses any roster name, which blocks articles about OpenAI (`docs/measurements/2026-12-25-n2-roster-trial.md:39-40`); news needs a self-attribution-only check.

### Mechanism Gamer
With `parse_verdict` (`src/aiportal/checker.py:44-57`) accepting arbitrary strings, a lazy or confused checker can fault an article for anything (as `mistral-small-3.2-24b` did on two supported sentences at `docs/measurements/2026-12-25-n2-roster-trial.md:58-59`). Requiring an exact quoted span from the article forces the checker to point at real text, though it still cannot prevent a checker from rubber-stamping `"supported"` in 15 tokens like `poolside-laguna-xs-2.1`.

### Blindspot Auditor
What is unmeasured and cannot be guessed from the files:
1. False-fault rate of the 4 passing checkers on sound articles.
2. Natural-error catch rate (swapped figures, wrong attributions) on the current roster (`nemotron-3-ultra-550b` left the gateway).
3. Sustained 429/rate-limit behaviour for an edition-sized batch, especially across the three OVH-only editors sharing one key.
4. Feed yield and extraction rate for any proposed feed list.
5. Whether the 4 passing articles from the 2026-12-25 roster trial actually contain unsupported claims (nobody has read them against the source yet, `docs/measurements/2026-12-25-n2-roster-trial.md:42`).

## Open Questions

1. **Weakest point:** I agree the checker is the weakest point, specifically **unmeasured false-fault and natural-error catch rates on the current roster** (`nemotron-3-ultra-550b` is gone). Even before that, **feed yield** and **OVH shared-key rate limits** are completely unmeasured, so the pipeline could fail to supply or complete an edition before the checker even runs.
2. **Other dispositions for F1 or F5:** For **F1**, N2 could store news articles with `state = 'draft'` / unpublished by default (a soft launch you inspect locally before flipping a publish flag) alongside the minimal withdrawal command. For **F5**, news calls could run on a **staggered / lower cadence** (e.g., 1–2 single stories per day, or alternating prompt vs. news days) so daily free-tier limits are never pressed in one burst.
3. **Is a second model checking the article the right mechanism?** It is a **reasonable but leaky filter**, not a guarantee. Combined with plain code (allowed-host link check, exact quoted span in checker output, `<p>`/`<li>`/`<h*>` extraction, and minimal withdrawal), it catches obvious fabrications at acceptable cost — provided the prompt asks for smaller, tighter articles (e.g. 250–450 words) where fewer claims can drift.
4. **What cannot be told from the files:** Whether the free tiers (especially the shared OVH key) can carry a full 19+ call edition back-to-back, whether the 4 passing checkers will accept sound articles without excessive false faults, whether any candidate feed yields >= 3,000 characters consistently, and whether the 4 passing articles from the 2026-12-25 trial are actually accurate.
