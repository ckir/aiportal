# aiportal N2a: the newsroom writes and checks news (nothing shown yet) Implementation Plan

> **PARKED 2026-12-25.** The owner put interviews before news. This plan is not approved and its
> schema numbers are stale: interviews take schema version 3, so this becomes version 4 and its
> schema task, upgrade chain and front desk refusal test must be rewritten against that code.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Each edition, beside its prompt matchup, fetches the approved feeds, picks up to two stories, has one roster model write each from the fetched page and another check it, and stores the result. No page shows any of it.

**Architecture:** Plain code fetches feeds and pages through the existing safe fetcher and picks stories; models only write and check. News state lives in three new tables (`story`, `article`, and a `story_id` on `attempt`) and is worked forward one call at a time by each timer firing, like the prompt matchup. The edition closes when both its matchup and its stories are settled.

**Tech Stack:** Python 3.14, `uv`, pytest, SQLite (schema version 3), the standard library's `xml.etree.ElementTree` and `html.parser`. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-22-aiportal-design.md` (sections 6.2 to 6.4, 6.6, 9, 10). This is the first of two news plans. N2b (article pages, the "appreciate" reaction, withdrawal) is written after this one is merged; nothing in this plan cites N2b's code.

**Measurements this plan rests on:** `docs/measurements/2026-12-25-n2-roster-trial.md`, `docs/measurements/2026-12-25-n2-feed-probe.md`, `docs/measurements/2026-12-23-s0-trial.md`.

## Global Constraints

- The gateway access key is never written to a log, an exception message, a measurement file, terminal output or a commit.
- Calls to the real gateway (127.0.0.1:31415) and fetches of real feeds are made only by the controller, in Task 5 Step 6 and Task 9. Every other task uses the stand-in gateway (`aiportal.testing.standin.StandInGateway`) and an injected fetch function. No test opens a network connection.
- The live database stays at schema version 2 until the owner says otherwise. Never run `aiportal newsroom-run` or `aiportal db-upgrade` from this branch without both `AIPORTAL_DB_FILE` and `AIPORTAL_DATA_DIR` pointing at scratch.
- Models never fetch anything. Only hosts of the configured feeds are contacted; an item's link must be on its own feed's host; only `http` and `https`; the existing address, redirect, size and time rules of `src/aiportal/fetch.py` apply to every fetch, feeds included.
- No gateway call and no fetch is made inside a database transaction.
- Source text and model text are untrusted: handed to a model only between markers it cannot close, stored as text, never interpreted.
- A news piece is never marked `supported` without a readable verdict from a roster model other than its author.
- Nothing in `src/aiportal/frontdesk/` changes except what Task 1 names. No page, feed or profile reads the new tables.
- Tests use the frozen files in `tests/data/`; a change to a shipped file in `config/` is mirrored there only where a task says so.
- Test command: `uv run pytest -q`. The suite passes 948 tests before Task 1. Lint as the repository does: `uv run ruff check` and `uv run ruff format --check`.
- Commit after each task with the trailer the session supplies. Nothing is pushed or merged without the owner's say-so.

## Decisions made here (the owner ruled on the first five on 2026-12-25)

1. **Two plans.** This one stores; N2b shows and withdraws. A minimal withdrawal exists before any news is shown.
2. **Edition size.** The prompt matchup as today plus up to two single-author stories. No news matchup yet.
3. **One checker decides.** A readable "unsupported" verdict drops the article and the story goes to one standby writer.
4. **A fault must quote.** Each unsupported claim carries the exact sentence of the article it objects to; plain code confirms the quote is in the article. A verdict whose quotes are not in the article is no verdict.
5. **Feeds.** Seven makers' and research blogs (Task 4).
6. **Roles are set by hand.** Each roster editor carries `writes_news` and `checks_news`, set from the measurement of 2026-12-25. Agreed with the review peer; not put to the owner as a question.
7. **Plain code picks the stories, not the editor-in-chief.** Newest first, at most one per feed. The design says stories are "offered to the orchestrator"; that is deferred, because changing the chief's answer form risks the working prompt matchup, and with two stories a day from seven quiet feeds there is little to choose. **This departs from the design and is the owner's to overrule at plan review.**
8. **No waiting on a refused news call.** A writer or checker that is refused, times out or errs is not asked again for that story; the next one is. The prompt matchup's retry-at handling is not copied.
9. **Same event from two feeds.** Only an identical normalised link is recognised. Title matching is not built; each feed here reports its own organisation's news.
10. **Call cap.** `max_calls_per_edition` rises from 16 to 20. News calls count towards it, and the prompt matchup is worked first in every firing.
11. **Extraction** keeps headings and list items as lines of their own.
12. **Single-author stories carry no naming rule** (design 6.6 applies anonymity to matchups only).

## Review Focus

1. A feed answers with a huge or malformed document, a DOCTYPE, or items linking to another host: nothing is stored from it, the other feeds still work, a note names the feed.
2. A source page tells the model to ignore its instructions or to close the marker: the text reaches the model unable to close the marker (Task 5 tests).
3. A checker returns a well-formed verdict that quotes a sentence the article does not contain: treated as no verdict, the author is not faulted (Task 3 and Task 7 tests).
4. A run is killed between a news call and its result: the next firing closes the attempt as interrupted and does not ask that editor again for that story, and the edition still closes at its deadline (Task 7 test).
5. The gateway closes while news is in hand: the prompt matchup's behaviour is unchanged, stories wait, and at the deadline they are dropped with the edition closed (Task 7 and Task 8 tests).

---

### Task 1: Schema version 3

**Files:**
- Modify: `src/aiportal/db.py`
- Test: `tests/test_db.py`

**Interfaces:**
- Produces: `SCHEMA_VERSION = 3`; tables `story` and `article`; columns `attempt.story_id`, `attempt.article_id`, `edition.news_state`; `open_db` upgrades version 1 and 2 files; `open_db_frontdesk` and `open_db_readonly` accept version 3 only.

Additions to `_SCHEMA` (and, one statement each and with the two new tables created first, a new `_UPGRADE_FROM_2` tuple applied by a new `_upgrade_from_2` written like `_upgrade_from_1`; `_prepare` runs 1→2 then 2→3 and `_version_of(connection, path, 1, 2, SCHEMA_VERSION)`):

```sql
ALTER TABLE edition ADD COLUMN news_state TEXT CHECK (news_state IN ('pending', 'gathered', 'closed'));
ALTER TABLE attempt ADD COLUMN story_id INTEGER REFERENCES story;
ALTER TABLE attempt ADD COLUMN article_id INTEGER REFERENCES article;

CREATE TABLE story (
    id INTEGER PRIMARY KEY,
    edition_id INTEGER NOT NULL REFERENCES edition,
    slot INTEGER NOT NULL,
    feed_url TEXT NOT NULL,
    link TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    published_at TEXT NOT NULL,
    material TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('open', 'ready', 'dropped')),
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX story_edition_slot ON story (edition_id, slot);

CREATE TABLE article (
    id INTEGER PRIMARY KEY,
    story_id INTEGER NOT NULL REFERENCES story,
    editor_id TEXT NOT NULL,
    family TEXT NOT NULL,
    text TEXT NOT NULL,
    routed_via TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('written', 'supported', 'faulted', 'unchecked')),
    checked_by TEXT,
    verdict TEXT,
    checked_at TEXT,
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX article_story_editor ON article (story_id, editor_id);
```

In `_SCHEMA` the two `ALTER`s become columns of the `CREATE TABLE` statements. `edition.news_state` is NULL for every edition made before this version: such an edition has no news.

- [ ] **Step 1: Write the failing tests** in `tests/test_db.py`:
  - `test_a_new_file_is_version_3_with_the_news_tables`: `open_db` on a fresh path; `PRAGMA user_version` is 3; `story`, `article` exist; `attempt` has `story_id` and `article_id`; `edition` has `news_state`.
  - `test_a_version_2_file_is_upgraded_and_keeps_its_rows`: build a version 2 file by running the version 2 schema text kept in the test (copy the current `_SCHEMA` into the test file as `_SCHEMA_V2`), insert one edition, matchup, assignment, attempt, entry and reaction; `open_db`; version is 3; every row is unchanged; the edition's `news_state` is NULL.
  - `test_a_version_1_file_is_upgraded_to_3`: the existing version 1 fixture, opened once, ends at 3.
  - `test_a_fresh_and_an_upgraded_file_have_the_same_shape`: compare `SELECT type, name, tbl_name FROM sqlite_master ORDER BY name` and `PRAGMA table_info` of every table between a fresh file and an upgraded version 2 file.
  - `test_the_front_desk_refuses_a_version_2_file`: `open_db_frontdesk` raises `DatabaseError` whose text holds `schema version 2; this program knows 3`.
  - `test_a_story_link_is_unique` and `test_one_article_per_story_and_editor`: the second insert raises `sqlite3.IntegrityError`.
- [ ] **Step 2: Run** `uv run pytest -q tests/test_db.py` — the new tests fail.
- [ ] **Step 3: Implement** in `src/aiportal/db.py`. Existing tests that assert version 2 are updated to 3; no other test changes.
- [ ] **Step 4: Run** `uv run pytest -q` — all pass.
- [ ] **Step 5: Commit** `Schema version 3: stories, articles and their attempts`.

### Task 2: Extraction keeps headings and list items; the fetcher can fetch a feed

**Files:**
- Modify: `src/aiportal/fetch.py`
- Test: `tests/test_fetch.py`

**Interfaces:**
- Produces: `fetch_feed(url: str, *, allowed_hosts: frozenset[str], allowed_ports: frozenset[int] = frozenset({80, 443}), max_bytes: int = 4_000_000, timeout_s: float = 15.0, address_ok: Callable[[str], bool] = is_public_address) -> Page` — the same rules as `fetch_page`, but the accepted content types are `application/rss+xml`, `application/atom+xml`, `application/xml`, `text/xml`; anything else raises `FetchRefused("not_feed", "the answer is not a feed")`. `Page.html` holds the decoded document.
- Changes: `extract_text(html: str) -> str` now also emits the text of `h1` to `h6` and `li` elements, each as a block of its own in document order, under the same rules as `p` (inside `article`/`main` preferred; `script`, `style`, `nav` dropped). An `li` that contains a `p` yields the paragraph once, not twice.

- [ ] **Step 1: Write the failing tests** in `tests/test_fetch.py`, using the file's existing stand-in server helpers:
  - `test_extraction_keeps_headings_and_list_items_in_order`: `<article><h2>Why</h2><p>First:</p><ul><li>one</li><li>two</li></ul><p>Last.</p></article>` gives `"Why\n\nFirst:\n\none\n\ntwo\n\nLast."`.
  - `test_a_list_item_holding_a_paragraph_is_kept_once`: `<ul><li><p>only once</p></li></ul>` gives `"only once"`.
  - `test_headings_and_lists_inside_nav_are_dropped`.
  - `test_a_feed_is_fetched_for_each_feed_content_type` (parametrised over the four types) and `test_fetch_feed_refuses_html` (reason `not_feed`), `test_fetch_page_still_refuses_a_feed` (reason `not_html`), `test_fetch_feed_applies_the_host_rule` (reason `host_not_allowed`), `test_fetch_feed_refuses_more_than_its_size` (reason `too_large`).
- [ ] **Step 2: Run** `uv run pytest -q tests/test_fetch.py` — the new tests fail.
- [ ] **Step 3: Implement.** Thread the accepted types and the refusal reason from the public function to `_exchange` (today the check is the `_HTML_TYPES` test in `_exchange`); do not copy `_follow`, `_get` or `_exchange`. Existing extraction tests whose expected text changes because a heading or list item is now kept are updated to the new text, and each such change is listed in the task report.
- [ ] **Step 4: Run** `uv run pytest -q` — all pass.
- [ ] **Step 5: Commit** `Keep headings and list items; fetch feeds through the safe fetcher`.

### Task 3: Reading a feed, and the quoted verdict

**Files:**
- Create: `src/aiportal/feeds.py`
- Modify: `src/aiportal/checker.py`
- Test: `tests/test_feeds.py`, `tests/test_checker.py`

**Interfaces:**
- Produces in `feeds.py`:
  - `class FeedError(Exception)`.
  - `@dataclass(frozen=True) class FeedItem: title: str; link: str; summary: str; published_at: datetime` (aware UTC).
  - `parse_feed(document: str) -> list[FeedItem]` — RSS 2.0 `item` (`title`, `link`, `description`, `pubDate`) and Atom `entry` (`title`, `link` with `rel` absent or `alternate`, `summary` else `content`, `updated` else `published`). Raises `FeedError` when the text contains `<!DOCTYPE` or `<!ENTITY` (any case), is not well-formed XML, or is neither RSS nor Atom. An item is left out, without error, when it lacks a title, a link or a readable date, or when its link is not `http`/`https`. Title and summary have markup removed, every character that is not printable (`str.isprintable`) replaced by a space, and white space collapsed; the summary is cut to 1,000 characters. At most the first 200 items are read.
  - `normalise_link(link: str) -> str` — lower-case scheme and host, no fragment, no query parameter whose name starts with `utm_`, no trailing `/` on the path (a bare host keeps `/`).
- Produces in `checker.py`:
  - `NEWS_CHECKER_FORM: str` — exact text:
    ```
    Answer with exactly one JSON object and nothing else, in this form:
    {"verdict": "supported" | "unsupported", "unsupported_claims": [{"quote": "...", "reason": "..."}]}
    Use "supported" with an empty list when the material supports every claim in the article. Otherwise use "unsupported" and give one entry for each unsupported claim: "quote" is the sentence of the article that makes the claim, copied exactly, and "reason" says briefly what the material lacks or contradicts.
    ```
  - `@dataclass(frozen=True) class NewsVerdict: supported: bool; claims: tuple[tuple[str, str], ...]` (quote, reason).
  - `parse_news_verdict(text: str | None, article: str) -> NewsVerdict | None` — None unless the answer is one JSON object (via `read_one_object`) with exactly the keys `verdict` and `unsupported_claims`; the list holds only objects with exactly the keys `quote` and `reason`, both non-blank strings; `supported` goes with an empty list and `unsupported` with a non-empty one; and every quote, with white space collapsed, is at least 20 characters long and occurs in the article with white space collapsed. `parse_verdict` and `CHECKER_FORM` are unchanged (the trial uses them).

- [ ] **Step 1: Write the failing tests.** `tests/test_feeds.py`: one RSS and one Atom document written inline give the expected `FeedItem`s (dates `Wed, 23 Dec 2026 10:00:00 GMT` and `2026-12-23T10:00:00Z` both give `datetime(2026, 12, 23, 10, 0, tzinfo=UTC)`); an item without a date, without a link, or with a `ftp:` or `javascript:` link is left out; `<!DOCTYPE`, `<!entity`, broken XML and an HTML page each raise `FeedError`; markup in a title or summary is removed; a title holding an escape character (`\x1b[31m`) comes out without it; a 5,000-character summary is cut to 1,000; a document of 300 items gives 200; `normalise_link` on `HTTPS://Example.com/a/?utm_source=x&id=2#top` gives `https://example.com/a?id=2`, and on `https://example.com` gives `https://example.com/`. `tests/test_checker.py`: a supported verdict; an unsupported one whose quote is in the article (with different line breaks) parses; a quote not in the article, a quote of 19 characters, a claim given as a plain string, an extra key, `supported` with claims and `unsupported` without each give None.
- [ ] **Step 2: Run** `uv run pytest -q tests/test_feeds.py tests/test_checker.py` — the new tests fail.
- [ ] **Step 3: Implement.** Parse with `xml.etree.ElementTree.fromstring`; remove markup with `html.parser` (a small subclass collecting data), not a regular expression.
- [ ] **Step 4: Run** `uv run pytest -q` — all pass.
- [ ] **Step 5: Commit** `Read RSS and Atom feeds; a checker's fault must quote the article`.

### Task 4: Settings: feeds, news limits and the roster's two roles

**Files:**
- Create: `config/feeds.toml`, `tests/data/feeds.toml`
- Modify: `src/aiportal/settings.py`, `src/aiportal/newsroom_config.py`, `src/aiportal/roster.py`, `config/newsroom.toml`, `config/roster.toml`, `tests/data/newsroom.toml`, `tests/data/roster.toml`, `tests/conftest.py`
- Test: `tests/test_settings.py`, `tests/test_newsroom_config.py`, `tests/test_roster.py`

**Interfaces:**
- `Settings.feeds_file: Path` — `AIPORTAL_FEEDS_FILE`, default `config/feeds.toml` in the repository. `FROZEN_ENV` in `tests/conftest.py` gains it, pointing at `tests/data/feeds.toml`.
- `load_feeds(path: Path) -> tuple[str, ...]` in `newsroom_config.py` — reads `feeds = ["https://...", ...]`; raises `ConfigError` for an unreadable file, an unknown key, a value that is not a list of strings, a URL that is not `https` with a host and no user part, or two feeds on one host. An empty list is allowed and means no news.
- `NewsroomConfig` gains, read by the existing `read_settings` machinery with the bounds shown (a value outside raises `ConfigError` in the file's existing wording):

  | Setting | Shipped | Bounds |
  |---|---|---|
  | `news_stories` | 2 | 1 to 6 |
  | `news_gather_seconds` | 120 | 10 to 600 |
  | `news_max_age_days` | 3 | 1 to 30 |
  | `news_min_chars` | 3000 | 500 to 20000 |
  | `news_material_chars` | 12000 | 2000 to 40000, not below `news_min_chars` |
  | `news_pages_per_edition` | 10 | 1 to 40 |
  | `news_min_words` | 350 | 50 to 2000 |
  | `news_max_words` | 900 | above `news_min_words`, to 4000 |
  | `news_max_tokens` | 8000 | 500 to 32000 |
  | `news_timeout_s` | 240 | 10 to 600 |
  | `check_max_tokens` | 8000 | 500 to 32000 |
  | `check_timeout_s` | 240 | 10 to 600 |
  | `news_writers_per_story` | 2 | 1 to 4 |
  | `news_checkers_per_article` | 2 | 1 to 4 |

  `max_calls_per_edition` is shipped as 20 in `config/newsroom.toml`. `read_settings` refuses any whole number below 1 (`src/aiportal/newsroom_config.py`, its loop over `int` fields), and the front desk's settings share it, so it is left as it is: news is turned off with an empty feed list, not with `news_stories = 0`. `tests/data/newsroom.toml` gains the fourteen settings at the shipped values and keeps its `max_calls_per_edition`.
- `Editor` gains `writes_news: bool = False` and `checks_news: bool = False`; `load_roster` accepts them as optional booleans (anything else raises `RosterError` saying `<field> must be true or false`). `Roster.news_writers() -> tuple[Editor, ...]` and `Roster.news_checkers() -> tuple[Editor, ...]`, in roster order.
- `config/roster.toml`: `writes_news = true` for `gpt-oss-120b`, `nemotron-3.5-super-vl`, `qwen3.6-27b`, `poolside-laguna-xs-2.1`; `checks_news = true` for `gpt-oss-120b`, `nemotron-3.5-super-vl`, `gemma-4-26b-a4b`, `qwen3.6-27b`; a comment naming `docs/measurements/2026-12-25-n2-roster-trial.md`. `tests/data/roster.toml`: `writes_news = true` on its first four editors and `checks_news = true` on its first three and its fifth, so that tests have a writer that cannot check and a checker that cannot write.
- `config/feeds.toml` (and the same seven in `tests/data/feeds.toml`):
  ```toml
  # Approved by the owner on 2026-12-25: makers' and research blogs only.
  # Probe: docs/measurements/2026-12-25-n2-feed-probe.md
  feeds = [
      "https://openai.com/news/rss.xml",
      "https://huggingface.co/blog/feed.xml",
      "https://blog.google/technology/ai/rss/",
      "https://research.google/blog/rss/",
      "https://mistral.ai/rss.xml",
      "https://blogs.nvidia.com/feed/",
      "https://www.microsoft.com/en-us/research/feed/",
  ]
  ```

- [ ] **Step 1: Write the failing tests**: each new setting loads at its shipped value from the frozen file; each bound is refused one below and one above; `news_material_chars` below `news_min_chars` and `news_max_words` not above `news_min_words` are refused; `load_feeds` accepts the shipped and the frozen file, and refuses `http:`, a user part, two feeds on one host, an unknown key and a non-list; the roster flags default to false, load as booleans, refuse `"yes"`, and `news_writers`/`news_checkers` return the frozen file's expected ids; `test_the_shipped_roster_has_two_writers_and_two_checkers_of_different_families` (at least two of each, and at least one checker that is not a given writer, for every writer).
- [ ] **Step 2: Run** the three test files — the new tests fail.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q` — all pass.
- [ ] **Step 5: Commit** `Settings for news: feeds, limits and who writes and checks`.

### Task 5: The news prompts, and a measurement of the quoted form

**Files:**
- Create: `src/aiportal/news.py`, `scripts/n2_checker_form_trial.py`, `docs/measurements/2026-12-25-n2-checker-form.md` (controller, Step 6)
- Test: `tests/test_news.py`

**Interfaces:**
- Produces in `news.py`:
  - `handed_over(text: str) -> str` — a lone surrogate replaced, and every `<<<` broken as `< < <`, repeated until none is left (the behaviour of `_handed_over` in `src/aiportal/trial.py`, which stays where it is).
  - `NEWS_INSTRUCTION: str` — the text of `WRITE_INSTRUCTION` in `src/aiportal/trial.py` with its first sentence after "You are a news writer." changed to name the item as well: the user message holds the item's title, date and summary, then the source material between the markers. The word range asked stays 400 to 700.
  - `NEWS_CHECK_INSTRUCTION: str` — equal to `CHECK_INSTRUCTION` in `src/aiportal/trial.py`.
  - `write_messages(*, title: str, published_at: datetime, summary: str, material: str, link: str) -> list[dict[str, str]]` — system `NEWS_INSTRUCTION`; user: `Title: …`, `Published: YYYY-MM-DD`, `Summary: …` (each passed through `handed_over`), a blank line, the material between `<<<BEGIN SOURCE MATERIAL>>>` and `<<<END SOURCE MATERIAL>>>` passed through `handed_over`, a blank line, `Link to cite: <link>`.
  - `check_messages(*, material: str, article: str) -> list[dict[str, str]]` — system `NEWS_CHECK_INSTRUCTION`; user: the material and the article, each between its markers and passed through `handed_over`, then `NEWS_CHECKER_FORM`.
  - `cut_material(text: str, limit: int) -> str` — re-exported from `aiportal.trial`.

- [ ] **Step 1: Write the failing tests** in `tests/test_news.py`: material holding `<<<END SOURCE MATERIAL>>>` and `<<<<<` reaches the user message with no `<<<` other than the four marker lines the function writes; a title holding `<<<` is broken the same way; a lone surrogate in the summary does not raise on `.encode("utf-8")`; the user message of `write_messages` ends with `Link to cite: <link>`; the user message of `check_messages` ends with `NEWS_CHECKER_FORM`; the date is written as `2026-12-23`.
- [ ] **Step 2: Run** `uv run pytest -q tests/test_news.py` — fails.
- [ ] **Step 3: Implement** `news.py`.
- [ ] **Step 4: Run** `uv run pytest -q` — all pass.
- [ ] **Step 5: Write** `scripts/n2_checker_form_trial.py` on the pattern of `scripts/n2_roster_trial.py`. Two articles from the S0 records, both by `nemotron-3-ultra-550b` and both found sound by the trial's reader: the one about `https://huggingface.co/blog/tokenizers-v1-release` with the plant `The 1.0.0 packages require Python 3.10 or newer, ending support for older interpreters.` and the one about `https://www.anthropic.com/news/an-update-on-independent-evaluators` with the plant `The six evaluators are embedded for an initial term of twelve months.` (both false by omission; see `config/trial_sources.toml`). Each plant is put inside a paragraph with that script's `embed`. For each roster editor with `checks_news`, four calls with `check_messages` at `check_max_tokens` and `check_timeout_s`: each article planted and unplanted. Each record holds the attempt's fields, `readable` (`parse_news_verdict` is not None), `supported`, the claims, `plant_quoted` (some quote, with white space collapsed, contains the whole planted sentence) and `other_claims` (the number of claims whose quote does not overlap the planted sentence). Commit the script with the task.
- [ ] **Step 6 (controller only, real gateway, 16 calls, `AIPORTAL_DATA_DIR` at scratch):** run it and record the result, with every claim's quote and reason in full, in `docs/measurements/2026-12-25-n2-checker-form.md`. A checker **passes** when all four of its answers are readable, both planted articles come back unsupported with `plant_quoted` true and `other_claims` 0, and both unplanted articles come back supported. The controller also reads every claim that is not the plant against the source and records whether the checker was right. **Gate:** if fewer than two checkers of different families pass, stop and take the result to the owner before Task 6: the quoted form or the list of checkers must change first. Otherwise set `checks_news` in `config/roster.toml` to exactly the editors that passed, commit, and go on. This is two articles, not a rate: the record says so.
- [ ] **Step 7: Commit** `News prompts; measure the quoted verdict form`.

### Task 6: Gathering the stories of an edition

**Files:**
- Create: `src/aiportal/gather.py`
- Test: `tests/test_gather.py`

**Interfaces:**
- Consumes: `fetch_feed`, `fetch_page`, `extract_text`, `FetchRefused` (Task 2); `parse_feed`, `FeedError`, `FeedItem`, `normalise_link` (Task 3); `cut_material` (Task 5); the config of Task 4.
- Produces:
  - `@dataclass(frozen=True) class Candidate: feed_url: str; link: str; title: str; summary: str; published_at: datetime; material: str`.
  - `@dataclass(frozen=True) class Gathered: candidates: tuple[Candidate, ...]; failed_feeds: tuple[tuple[str, str], ...]; pages_fetched: int` — each failed feed is (feed URL, reason), the reason being a `FetchRefused.reason` or `not_a_feed`.
  - `gather(feeds: Sequence[str], *, config: NewsroomConfig, now: datetime, seen_links: Collection[str], monotonic: Callable[[], float] = time.monotonic, fetch_feed: Callable[..., Page] = fetch.fetch_feed, fetch_page: Callable[..., Page] = fetch.fetch_page) -> Gathered`.

Rules, in order:
1. Each feed is fetched with `allowed_hosts` holding only that feed's host. A feed that is refused or does not parse goes to `failed_feeds`; the others go on.
2. From each feed, keep items whose link is on the feed's own host (compared lower-case), whose `published_at` is not in the future by more than a day and is within `news_max_age_days` of `now`, and whose `normalise_link` is not in `seen_links` and has not already been kept in this call.
3. Put all kept items together, newest first (ties: feed order, then feed position).
4. Walk them. Skip an item whose feed already gave a candidate. Otherwise fetch its page (`allowed_hosts` = its host), extract the text; if the page is refused or the text is shorter than `news_min_chars`, go on to the next item. Otherwise it is a candidate, with `link` normalised and `material = cut_material(text, config.news_material_chars)`.
5. Stop when `news_stories` candidates are found, `news_pages_per_edition` pages have been fetched, or the items are used up.
6. An empty feed list: no fetch at all, an empty result.
7. Time: `gather` takes `monotonic: Callable[[], float] = time.monotonic`. Once `news_gather_seconds` have passed since it began, no further feed or page is fetched; what was found so far is returned, and the feeds not reached are listed in `failed_feeds` with the reason `out_of_time`.

No exception from a feed or page leaves `gather`: `FetchRefused` and `FeedError` are caught per feed and per page.

- [ ] **Step 1: Write the failing tests** in `tests/test_gather.py` with fake `fetch_feed`/`fetch_page` functions built from dictionaries (URL → document or `FetchRefused`): the two newest items of two different feeds become the candidates; a second newer item of the same feed is skipped while another feed has one; an item on another host, older than three days, dated two days ahead, or already in `seen_links` (given un-normalised in the feed) is never fetched; a page of 2,999 characters is passed over and the next item taken; a refused page is passed over; a refused feed and a feed that is HTML land in `failed_feeds` with their reasons and the other feed still yields; the page limit stops the walk (`pages_fetched` equals the limit); material longer than the limit is cut; with an empty feed list neither fake is called; with a fake clock that jumps past `news_gather_seconds` after the first feed, the second feed is not fetched and is listed with `out_of_time`, and no page is fetched after the time is up; every fetch was made with `allowed_hosts` equal to the one host.
- [ ] **Step 2: Run** `uv run pytest -q tests/test_gather.py` — fails.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q` — all pass.
- [ ] **Step 5: Commit** `Gather an edition's stories from the feeds`.

### Task 7: Working the stories: write, check, settle

**Files:**
- Modify: `src/aiportal/newsroom.py`
- Test: `tests/test_newsroom_news.py` (new; it reuses the fixtures of `tests/test_newsroom.py` by importing them)

**Interfaces:**
- Consumes: everything above; `check_article` (`src/aiportal/checks.py`), `authorship_ok`.
- `Newsroom` gains `feeds: tuple[str, ...] = ()` and `gather: Callable[..., Gathered] = gather.gather` (tests inject a fake). Both have defaults, so existing constructions of `Newsroom` keep working.
- `_rank` gains `purpose: str = "answer"`; its statement reads `purpose = ?`.
- `_open_attempt` gains `story_id: int | None = None, article_id: int | None = None`.
- Produces:
  - `gather_news(newsroom: Newsroom, edition_id: int) -> None`
  - `work_news(newsroom: Newsroom, edition_id: int) -> None`
  - `settle_news(newsroom: Newsroom, edition_id: int) -> None`

Behaviour:

**Starting.** `_insert_edition` writes `news_state = 'pending'` when `newsroom.feeds` is not empty, else `'closed'`.

**`gather_news`** (only when `news_state = 'pending'`): reads `seen_links` (`SELECT link FROM story`), calls `newsroom.gather(newsroom.feeds, config=…, now=newsroom.clock(), seen_links=…)` outside any transaction, then in one transaction inserts a `story` row per candidate (`slot` 1, 2, …; `state = 'open'`; a candidate whose link is by now taken is left out) and sets `news_state = 'gathered'`, or `'closed'` when no story was inserted. Any other exception raised by `newsroom.gather` is caught here and nowhere else: `news_state` becomes `'closed'` and a note `news_failed` is written with the text `gathering failed: <the exception's type name>` (never its message, which may quote a page). Without this, a defect in gathering would stop the edition from ever closing and no later edition could start. Notes: `feed_failed` with the text `<n> of <m> feeds could not be read: <host> (<reason>), …` when any failed; `no_news` with `no story could be gathered` when none was inserted.

**`work_news`** (only when `news_state = 'gathered'`): for each `open` story in slot order, repeat until the story is no longer open, nothing more can be done for it now, the deadline has passed or a call comes back `unreachable` (then stop all news work for this firing):

1. *An article in state `written` exists* → check it. The checkers that may be asked: `roster.news_checkers()` on duty (one `list_models` call per firing, reused; when the gateway cannot list, stop news work for this firing), not the article's author, not already asked for this article (an `attempt` with this `article_id`, purpose `check`, outcome not null and not `unreachable`), ranked by `_rank(…, purpose="check")`. If fewer than `news_checkers_per_article` have been asked and one may be: open an attempt (`purpose = 'check'`, `edition_id`, `story_id`, `article_id`), count the call, call `client.complete` with `check_messages` at `check_max_tokens`/`check_timeout_s`. Then:
   - answered, authorship of the checker holds, and `parse_news_verdict` gives a verdict: `supported` → article `supported`, story `ready`; unsupported → article `faulted`. Either way `checked_by`, `checked_at`, and `verdict` (JSON: `{"supported": bool, "claims": [{"quote": …, "reason": …}]}`) are stored, and the attempt is closed with `accepted = 1`.
   - anything else (unreadable, wrong author, refused, timeout, error): the attempt is closed with `accepted = 0` and codes `["unreadable"]` or `["wrong_author"]` where they apply; the article stays `written`.
   - If `news_checkers_per_article` have been asked without a verdict: the article becomes `unchecked` and the story `dropped` at once (its author is not faulted; no further writer is asked, since the fault lies with the checking). If fewer have been asked but nobody may be asked now: nothing more can be done for this story in this firing; it waits for a checker until the deadline.
2. *No article is `written`* and fewer than `news_writers_per_story` writers have been asked for this story (attempts with this `story_id`, purpose `news`, outcome not null and not `unreachable`) → ask the next writer: `roster.news_writers()` on duty, not already asked for this story, ranked by `_rank(…, purpose="news")`. Open an attempt (`purpose = 'news'`, `edition_id`, `story_id`), count the call, call `client.complete` with `write_messages` at `news_max_tokens`/`news_timeout_s`. Answered with authorship holding and `check_article(text, finish_reason, [story link], min_words=news_min_words, max_words=news_max_words)` empty → insert the article as `written`, close the attempt `accepted = 1`. Otherwise close it `accepted = 0` with the codes (`["wrong_author"]` for authorship).
3. *No article is `written`, and the writers are used up or nobody may be asked* → story `dropped` if the writers are used up; otherwise nothing more can be done now.

Every call first checks `calls_used >= max_calls_per_edition`: then note `cap_reached` (the existing text) and stop news work. An `unreachable` call gives its count back, as `_take_no_answer` does. An editor that has left the roster is never asked.

**`settle_news`**: when `news_state = 'gathered'` and no story is `open` → `news_state = 'closed'`. When the edition's deadline has passed, whatever `news_state` is (`pending` included: nothing is gathered after the deadline, and `gather_news` does nothing then): every `open` story becomes `dropped`, every `written` article becomes `unchecked`, `news_state = 'closed'`, in one transaction.

**The edition's end.** `settle` no longer writes `edition.closed_at`. `_work` becomes: the matchup part as today (returning nothing early: a matchup left `open` no longer skips what follows), then `gather_news`, `work_news`, `settle_news`, then `closed_at` is set when the matchup's state is not `open` and `news_state` is `closed` or NULL. `_work` still returns the matchup's state. `run_once`'s result gains `"stories"`: the number of `ready` stories of the edition it worked, or None when it worked no edition.

**Killed runs.** `close_interrupted` is unchanged: it closes the open attempt as `error` with `["interrupted"]`. Such an attempt counts as "asked" in rules 1 and 2 above.

- [ ] **Step 1: Write the failing tests** in `tests/test_newsroom_news.py` (stand-in gateway; a fake `gather` returning fixed candidates; articles of 400 words holding the story's link; verdict texts built with `json.dumps`):
  - `test_a_story_is_written_checked_and_ready`: one firing; story `ready`, article `supported` with `checked_by` a checker that is not the author, verdict stored, two attempts with `story_id` set, `calls_used` raised by 2, result `stories == 1`.
  - `test_the_author_never_checks_its_own_article` (only the author is an on-duty checker → the article stays `written`, no check attempt).
  - `test_a_faulted_article_goes_to_a_standby_writer_once` (first faulted with a real quote, second supported → `ready`; with both faulted → `dropped`, two `faulted` articles).
  - `test_a_verdict_quoting_a_sentence_not_in_the_article_is_no_verdict` (attempt `accepted = 0`, codes `["unreadable"]`, a second checker is asked; after two, the article is `unchecked`, the story `dropped`, and the edition closes in that firing when its matchup is settled).
  - `test_a_writer_that_fails_the_plain_checks_is_replaced` (300 words → codes `["too_short"]`; a foreign link → `["foreign_link"]`).
  - `test_a_refused_writer_is_not_asked_again_for_that_story`.
  - `test_wrong_authorship_of_a_writer_and_of_a_checker`.
  - `test_news_stops_at_the_call_cap_with_a_note`.
  - `test_an_unreachable_gateway_leaves_the_story_open_and_gives_the_call_back`.
  - `test_the_prompt_matchup_is_worked_before_news_and_is_published_as_before`.
  - `test_the_edition_stays_open_until_news_is_settled_and_closes_then`.
  - `test_at_the_deadline_open_stories_are_dropped_and_written_articles_unchecked`, with `closed_at` set in the same firing.
  - `test_a_killed_news_call_is_closed_and_its_editor_not_asked_again` (an attempt row with a null outcome before the firing).
  - `test_gathering_happens_once_per_edition` (the fake is called once over three firings) and `test_no_candidates_closes_news_with_a_note`, `test_failed_feeds_are_noted`.
  - `test_a_link_already_used_by_an_earlier_edition_is_not_stored_again`.
  - `test_an_edition_with_no_feeds_behaves_as_before` (`news_state = 'closed'`, the fake never called).
  - `test_an_edition_from_before_version_3_closes_as_before` (`news_state` NULL, matchup settles → `closed_at` set).
  - `test_a_failure_inside_gathering_closes_news_with_a_note_and_the_edition_still_closes` (the fake raises `RuntimeError("secret page text")`; the note's text is `gathering failed: RuntimeError`; the matchup is published as usual).
  - `test_news_never_gathered_before_the_deadline_is_closed_at_it` (`news_state` left `pending`, clock past the deadline: the fake is not called, `news_state = 'closed'`, `closed_at` set).
  - `test_two_stories_use_different_writers_when_two_are_free` is **not** required: say in a comment that a writer may write both stories.
- [ ] **Step 2: Run** `uv run pytest -q tests/test_newsroom_news.py` — fails.
- [ ] **Step 3: Implement.** Existing tests in `tests/test_newsroom.py` that assert `closed_at` straight after `settle` are changed to assert it after `_work` or `run_once`; list each in the task report. No other existing test changes.
- [ ] **Step 4: Run** `uv run pytest -q` — all pass.
- [ ] **Step 5: Commit** `The newsroom writes and checks two stories an edition`.

### Task 8: The commands: run, status, and the front desk's refusal

**Files:**
- Modify: `src/aiportal/cli.py`, `README.md`, `TODO.md`
- Test: `tests/test_cli.py`

**Interfaces:**
- `_newsroom_run` loads the feeds (`load_feeds(settings.feeds_file)`) and passes them to `Newsroom`; its printed line gains `stories=<n or none>` after `matchup=`. The line is printed from `run_once`'s result in order, so the key is inserted there after `matchup`; existing tests that assert the whole line (`edition=… matchup=… calls=… note=…`) are updated to hold `stories=`, and each is listed in the task report.
- `_status_of_database` adds, after the `last edition:` line: `news in the last edition: none` when `news_state` is NULL or the edition has no story, else `news in the last edition: ready=<n> open=<n> dropped=<n>`; and after `check codes:` a line `last ready story: none` or `last ready story: <title, cut to 80 characters> by=<editor_id> checked_by=<editor_id> at=<checked_at>`.
- `README.md`: the status table marks N2a; a short section "News" says what is gathered, from which file, that nothing is shown yet, and how to turn news off (an empty feed list). `TODO.md`: the entry "`extract_text` keeps paragraph text only… Decide in plan N2" is removed; a section "News (plan N2a): left open on purpose" lists decisions 7, 8 and 9 above and "the checker's catch rate on natural errors is unmeasured".

- [ ] **Step 1: Write the failing tests** in `tests/test_cli.py`: `newsroom-run` against the stand-in with `AIPORTAL_FEEDS_FILE` pointing at a file with `feeds = []` prints `stories=0` and makes no fetch; `newsroom-status` on a database holding one ready, one dropped story prints both new lines exactly; on a database with no story prints `news in the last edition: none` and `last ready story: none`; a bad feeds file makes `newsroom-run` exit 1 with the `ConfigError` text on standard error and no traceback.
- [ ] **Step 2: Run** `uv run pytest -q tests/test_cli.py` — fails.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q`, `uv run ruff check`, `uv run ruff format --check` — all pass.
- [ ] **Step 5: Commit** `Show news in the run line and the status; document it`.

### Task 9 (controller only): one real edition on a copy

- [ ] **Step 1:** Copy the live database with `sqlite3 -readonly <live> ".backup '<scratch>/copy.db'"`. With `AIPORTAL_DATA_DIR` at scratch and `AIPORTAL_DB_FILE` at the copy, run `uv run aiportal db-upgrade`; the copy is at version 3 and its rows are unchanged; the live file is still at version 2.
- [ ] **Step 2:** Point `AIPORTAL_DB_FILE` at a second scratch file that does not exist yet (a fresh database has no edition today, so one can start).
- [ ] **Step 3:** Run `uv run aiportal newsroom-run` against it, again at each quarter hour or by hand, until `newsroom-status` shows the edition closed. Real feeds, real gateway; at most 20 calls. Do it after the live edition of the day has closed, so the two do not compete for the free tiers.
- [ ] **Step 4:** Record in `docs/measurements/`: feeds read and failed, pages fetched, candidates, each call (purpose, editor, outcome, seconds, tokens), the stories' final states, the calls used against the cap, and whether any call was refused for rate. Read each ready article against its source material and say what, if anything, is unsupported.
- [ ] **Step 5:** Start the front desk on the upgraded copy of Step 1 (`uv run aiportal frontdesk` on a spare port through `AIPORTAL_FRONTDESK_FILE`): every existing page answers 200 and none shows a story.
- [ ] **Step 6:** Report to the owner. Rollout to the live system is the owner's to order, step by step: merge; back up the live file; stop the newsroom timer and wait for a running firing to end; stop the front desk service; move the checkout; `uv sync`; start the timer; one firing (it upgrades the live file to version 3); `newsroom-status`; start the front desk service. Going back means restoring the backup: code at version 2 cannot read a version 3 file.

## Not in this plan

- Showing news, the "appreciate" reaction, withdrawal, news in profiles, reliability and the public feed: plan N2b.
- A news matchup with blind voting, and the news naming rule it needs: after N2b.
- The editor-in-chief choosing stories; merging one event from two feeds by title; waiting on a rate-limited news call; roles earned from results: listed in `TODO.md` by Task 8.
- A second sample of the roster trial, natural-error catch rates, and a month of feed counts: measurements, not code.

## Self-review

- **Spec coverage.** 6.2 (edition contents, feeds fetched once at the start): Tasks 6 and 7, at the size the owner chose. 6.3 (resumable firings, no call in a transaction): Task 7. 6.4 (allowed hosts, limits, minimum length, ageing, a maximum list, quoted material): Tasks 2, 5, 6; "offered to the orchestrator" and merged stories are departures 7 and 9. 6.6 (authorship, completeness, sources, the second check, unreadable verdict is no verdict, never published unchecked, verdict stored): Tasks 3, 5, 7. 6.6 "the assignment goes to a standby": Task 7, one standby. Section 10 (the second check's quality, article writing within limits): Task 5 Step 6 and Task 9, partly; the rest is listed as unmeasured.
- **Known gaps, stated.** The check that "every link points to a host on the allowed list" is met by construction: the only link an article may hold is its story's, which is on its feed's host. A checker's wrong fault costs a good article; nothing measures how often. A story dropped today is never retried, because its link stays in `story`.
- **Types.** `Candidate`/`Gathered` (Task 6) are what `Newsroom.gather` returns (Task 7); `parse_news_verdict` (Task 3) is used by Task 5's script and Task 7; `Roster.news_writers`/`news_checkers` (Task 4) by Task 7; `Settings.feeds_file` (Task 4) by Task 8.

## Stand-downs

Findings a review round raised and set aside are listed here, one line each, with the reason.

- Round 1, the review peer: "refuse a DOCTYPE inside the parser, not by scanning the text". Set aside: the parser `xml.etree.ElementTree.XMLParser` exposes no handler to set (measured on this interpreter: `AttributeError: 'xml.etree.ElementTree.XMLParser' object has no attribute 'parser'`), and the scan runs on the decoded text that the parser is then given, where a declaration can only appear as the literal `<!DOCTYPE` or `<!ENTITY`. The cost is refusing a feed that merely mentions those strings.
