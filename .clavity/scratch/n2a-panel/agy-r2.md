# Panel Review, Round 2: Plan N2a (`docs/superpowers/plans/2026-12-25-aiportal-n2a-news-newsroom.md`)

HEAD: `5b0a7b2` (branch `n2-news-path`, review-only).

## Blindspot Auditor

### Finding 1 — Task 9 Step 6 rollout does not stop the newsroom timer
- **Plan:** Task 9, Step 6 (line 359).
- **What goes wrong:** The rollout sequence stops the front desk service, moves the checkout, runs `uv sync`, runs one firing to upgrade the live database to version 3, runs `newsroom-status`, and starts the front desk service — but never stops or pauses the newsroom timer. If a scheduled firing lands while the checkout is moving or `uv sync` is running, it can race the rollout or run the schema upgrade before the operator's backup/check step finishes.
- **Severity:** minor.

### Finding 2 — `last ready story:` prints feed `title` without stripping control characters
- **Plan:** Task 8 (line 343) and Task 3 (line 146).
- **Code:** Compare `src/aiportal/cli.py:336-337`, which strips non-printable characters from `routed_via` before printing.
- **What goes wrong:** Task 3 collapses whitespace in feed titles, which removes `\n` and `\t` but not other control characters (e.g. ANSI escape sequences `\x1b[...`). Task 8 prints `<title, cut to 80 characters>` directly in `newsroom-status`. Filtering with `str.isprintable` (matching `cli.py:337`) prevents terminal escape injection from an untrusted feed.
- **Severity:** minor.

## Dependency Cynic

No new findings. Backup before the version 2→3 upgrade is explicitly ordered in Task 9 Step 6, and `read_settings` sharing between the newsroom and front desk is explicitly acknowledged in Task 4 line 193.

## Axiom Breaker

No new findings. The round-1 folds (`news_stories` 1..6, empty `feeds = []` off-switch, `news_gather_seconds`, and immediate drop on exhausted checkers) introduce no internal contradictions.

## State Corruptor

No new findings. Walking every `(story.state, article.state)` pair in Task 7 (lines 292–303):
- Rules 1, 2, and 3 are mutually exclusive (`written` article exists / no `written` article with writers left / no `written` article with writers exhausted or none available).
- Every non-terminal state has an exit: `supported` → `ready`, exhausted checkers → `unchecked` + `dropped`, exhausted writers → `dropped`, and anything waiting past `deadline_at` → `settle_news` (`dropped` / `unchecked` / `closed`).

## Literal Implementer

No new findings.

## Mechanism Gamer

No new findings. Task 5 Step 6 (lines 236–237) now requires two articles (each planted and unplanted), full planted-sentence match, and `other_claims == 0`. Task 8 Step 1 (line 346) now expects `stories=0` when an edition runs with `feeds = []`.
