# Panel Review, Round 1: Plan N2a (`docs/superpowers/plans/2026-12-25-aiportal-n2a-news-newsroom.md`)

HEAD: `ed34a39` (branch `n2-news-path`, review-only).

## Axiom Breaker

### Finding 1 — `news_stories = 0` is rejected by `read_settings`
- **Plan:** Task 4 (lines 174, 178), Task 6 (line 258), Task 7 (line 286), Task 8 (line 342).
- **Code:** `src/aiportal/newsroom_config.py:71-72` rejects every `int` field `< 1` with `"must be a whole number, 1 or more"`.
- **What goes wrong:** `news_stories` is shipped as `2` with bounds `0 to 6` and is documented as the off-switch (`news_stories = 0` in Task 6, Task 7, and README in Task 8). Following Task 4's instruction to read it "by the existing `read_settings` machinery" makes `news_stories = 0` raise `ConfigError`. Either `read_settings` must allow `0` for `news_stories` (or designated non-negative int fields), or Task 4 must explicitly state the change to `read_settings`.
- **Severity:** blocks execution.

## Cascade Analyst

### Finding 2 — Exhausted checkers leave a `written` article's story `open` until the deadline
- **Plan:** Task 7, rule 1 (line 295) and `settle_news` (line 301).
- **What goes wrong:** When `news_checkers_per_article` checkers have been asked for a `written` article without producing a readable verdict, rule 1 says "nothing more can be done for this story now" and leaves the story `open` and the article `written`. Unlike rule 3 (which drops a story once writers are exhausted), exhausted checkers keep the edition `open` across every subsequent firing until the 180-minute deadline, when `settle_news` finally marks the story `dropped` and the article `unchecked`.
- **Severity:** minor.

## State Corruptor

No new findings. `close_interrupted` (`src/aiportal/newsroom.py:393-403`) leaves `story_id`/`article_id` rows alone in its first `UPDATE` (because `assignment_id` is NULL) and marks their `attempt` rows `outcome = 'error'`, `check_codes = '["interrupted"]'`, `accepted = 0`, which matches Task 7 lines 292, 296, and 305.

## Boundary Smuggler

### Finding 3 — `parse_feed` rejects DTD/entities by text scan instead of at the parser
- **Plan:** Task 3 (lines 146, 160).
- **What goes wrong:** Checking `document` for `<!DOCTYPE` or `<!ENTITY` (any case) before calling `xml.etree.ElementTree.fromstring` relies on text scanning rather than configuring the XML parser to refuse DTDs and entity declarations. Checking `StartDoctypeDeclHandler` / `EntityDeclHandler` on `expat` (or refusing DTDs in the parser itself) enforces the boundary where the XML is actually parsed.
- **Severity:** wrong behaviour.

## Resource Vampire

### Finding 4 — `gather_news` has no overall wall-clock budget inside a single firing
- **Plan:** Task 4 (lines 182, 199–206), Task 6 (lines 253–257).
- **Code:** `src/aiportal/fetch.py:67,157` (`timeout_s = 15.0`; `socket.getaddrinfo` is unbounded by timeout).
- **What goes wrong:** With 7 feeds and `news_pages_per_edition = 10` at 15 s each, a single firing's `gather_news` call can spend up to 255 s (4.25 minutes) fetching — longer if DNS hangs — before any news call or `settle_news` runs. A total wall-clock budget for `gather` (or a shorter per-fetch timeout) would bound each firing.
- **Severity:** minor.

## Protocol Pedant

No new findings. Schema version 3 upgrade path (`_version_of(connection, path, 1, 2, SCHEMA_VERSION)`), `attempt` columns, `edition.news_state`, `NEWS_CHECKER_FORM`, and `stories=` in `cli.py:179` / `newsroom.py:539` are consistent with the existing code.

## Literal Implementer

Covered under Finding 1 (`src/aiportal/newsroom_config.py:71-72` contradicts Task 4 line 174 for `news_stories = 0`). Verified `scripts/n2_roster_trial.py` exports `embed`, `PLANT`, `CHECK_URL`, `CHECK_WRITER`, and `PLANT_MARK = "3.10"` as Task 5 Step 5 assumes. No other new findings.

## Mechanism Gamer

### Finding 5 — Task 5 Step 6's gate can pass on one pair of texts and a substring match
- **Plan:** Task 5, Steps 5–6 (lines 235–236).
- **Code:** `scripts/n2_roster_trial.py:42-43` (`PLANT`, `PLANT_MARK = "3.10"`).
- **What goes wrong:** The gate runs each checker on only two texts (one planted article and the same article unplanted) and defines `plant_quoted` as "a quote contains `3.10`". A checker that flags unrelated supported sentences alongside `3.10`, or passes on this single source/writer pair by chance, satisfies the gate and receives `checks_news = true` in `config/roster.toml`.
- **Severity:** wrong behaviour.
