# Plan I2 (interviews shown on the site) — forks analysis

Repository: `/home/user/Development/Python/aiportal`, branch `i2-interview-pages`, commit `4bf7abe`.
Review-only; no repository code modified, no gateway or network calls made.

## Seats

### Axiom Breaker
- **Profile page ignores interviews** (`src/aiportal/frontdesk/app.py:281-299`, `src/aiportal/frontdesk/feed.py:20-22`, `src/aiportal/frontdesk/templates/model.html:5`):
  - `profile()` returns 404 when `editor is None` and the model has no matchup entries (`app.py:286`). A model that left the roster with a published, non-withdrawn interview would 404, violating design 6.6 (`docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md:221-222`).
  - `display_name(roster, editor_id)` (`feed.py:20-22`) falls back to raw `editor_id`, not `interview.display_name`. And `model.html:5` renders maker/family only `{% if editor %}`. For a departed model with an interview, the page must fall back to the newest published non-withdrawn interview's stored `display_name`, `maker`, and `family`.
- **Home page ignores interviews** (`src/aiportal/frontdesk/app.py:261`, `src/aiportal/frontdesk/templates/home.html:3-5`):
  - `published=bool(views)` only checks matchups. If there is a published interview and zero matchups, the home page renders `"Nothing has been published yet."` and omits the newest interview link.
- **Model page empty-state notice** (`src/aiportal/frontdesk/templates/model.html:14`):
  - `{% if not entries %}<p class="notice">Nothing published under this byline yet.</p>{% endif %}` would fire even when the model has published interviews. It must check both `entries` and `interviews`.

### Literal Implementer
- **Fork 1c produces misspelled Greek**: `config/interview.toml:18` stores `ΓΙΑ ΤΗΝ ΥΠΑΡΞΗ ΤΟΥ` (all-caps without tonos, which is valid Greek orthography). Lower-casing it by code (`str.lower()` or `str.capitalize()`) produces unaccented lower-case Greek (`για την υπαρξη του`), which is grammatically incorrect.
- **Fork 3a literally produces a doubled preposition**: `config/interview.toml:17` has `title = "On its existence"`. Plugging it into design 6.6's template `Interview: <model> on <group title>` (`docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md:216`) reads `Interview: Qwen 3.6 27B on On its existence`.
- **About page test contract** (`src/aiportal/frontdesk/templates/about.html:5,9`, `tests/test_frontdesk_pages.py:205-213`):
  - Rewriting `about.html` to mention signed interviews must keep all strings asserted by `test_about_states_the_rules` (`"written by an AI model"`, `"or until voting closes"`, `"one counted vote per network"`, `"cookie"`, `min_votes_per_matchup`, `min_matchups_for_rating`, `"To report a problem, write to the site&#39;s operator."`).
- **Question page with no visible answers**: Design 6.6 (`docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md:209-213`) heads `/questions/<question_id>` with the wording of the newest answer. If every interview holding that question is withdrawn (or none is published), the route must return 404 rather than an empty page with no heading.

### Blindspot Auditor
- **Withdrawal filter on every surface**: Every interview query must enforce `state = 'published' AND withdrawn_at IS NULL`: `/interviews`, `/interviews/<id>` (404 when withdrawn), `/questions/<question_id>` (omit withdrawn answer; 404 if none left), "other models on these questions" links on `/interviews/<id>`, `/models/<editor_id>` (omit withdrawn interview and 404 if departed model has no other visible work), `/` (newest interview link), and `/feed.xml`.
- **Feed display names**: `feed.py` uses `display_name(roster, editor_id)` (`feed.py:20-22`) for matchups; interview feed items must use the interview row's stored `display_name` so departed models keep their real name in RSS too.
- **Feed XML escaping**: All dynamic interview strings (title, model name, link) must go through `_add` (`feed.py:44-47`), which strips `_NOT_XML` (`feed.py:15`).
- **Language attribute on Greek text**: `base.html:2` sets `<html lang="en">`. Greek group titles and question translations should carry `lang="el"` on their element for accessibility and proper font/hyphenation selection.
- **Navigation and existing tests**: Adding `/interviews` to `base.html:11-17` should keep `test_no_get_sets_a_cookie`, `test_the_new_pages_are_not_cached`, `test_every_page_says_it_is_written_by_ai`, and `test_a_missing_database_says_the_records_cannot_be_read` (`tests/test_frontdesk_pages.py:294-322`) extended to the new routes.

### State Corruptor
- **Multi-statement read tearing under `isolation_level=None`** (`src/aiportal/db.py:380`):
  - `open_db_frontdesk` opens SQLite in autocommit mode. `home()`, `profile()`, and `rss()` already issue multiple SELECTs; adding interview queries means a concurrent `aiportal interview-withdraw` or newsroom publish can land between two statements in one request (for example, `profile()` deciding a departed model exists vs loading its interviews, or `/interviews/<id>` loading the header vs loading answers).
  - Fix in the plan: load an interview and its answers/other-models in a `BEGIN` read snapshot (matching `cli.py`'s snapshot pattern) or single statements.
- **Failed-then-published & withdrawn-then-restored**:
  - Under 2a (`/interviews/<int:interview_id>`), a failed interview's `id` is never linked or fed and always returns 404; a later published retry gets a new `id` and new feed `guid`.
  - Under 2a, withdrawing hides the interview (404) everywhere; restoring brings back the exact same URL and feed `guid`.

## Fork calls and costs

### Fork 1: Greek group title — **1a** (show `group_title_el` as stored)
- **Options & costs**:
  - **1a** (pick): Show `group_title_el` as stored, e.g. muted/small-caps beneath the English title (`static/site.css:59-65` already has a `.label` style). Valid Greek orthography; zero schema, loader, or migration cost. Minor visual cost: all-caps feels slightly heavier than the English title.
  - **1b**: Drop Greek group title. Loses a stored column (`src/aiportal/db.py:133`) and gives Greek readers an English-only heading above Greek questions.
  - **1c**: Lower-case in code. Produces grammatically wrong unaccented lower-case Greek (`για την υπαρξη του`). Reject.
  - **1d**: Add mixed-case Greek title to `config/interview.toml` and schema. Touches loader and stored rows; existing rows stay all-caps unless backfilled (reading config from front desk violates design 6.6:212-213).

### Fork 2: Permanent addresses — **2a** (`/interviews/<int:interview_id>` and `/questions/<question_id>`)
- **Options & costs**:
  - **2a** (pick): Matches `/matchup/<int:matchup_id>` (`src/aiportal/frontdesk/app.py:312`). Immune to `editor_id`/`group_id` renames and week-boundary coupling; uses `_LARGEST_ID` (`app.py:38`) guard like matchups. Failed interviews 404 and never collide with later published retries; withdrawn interviews 404 and return at the same URL if restored. Cost: numeric URLs aren't human-readable.
  - **2b**: `/interviews/<editor_id>/<group_id>`. Readable, and failed rows don't occupy the URL (`interview_published_once` at `db.py:151-152`). Cost: couples permanent URLs to mutable slugs and adds two string path parameters needing escaping/validation.
  - **2c**: `/interviews/<week>`. Opaque (names neither model nor group), couples permanent URLs to `interview_weekday` and local timezone, and `week` is `UNIQUE` across failed rows too (`db.py:130`).

### Fork 3: Feed item title and identifier — **3b** (`Interview with <model>: <group title>`) with `<guid isPermaLink="false">{link}#interview</guid>`
- **Options & costs**:
  - **3a**: `Interview: <model> on <group title>`. Produces `"on On its existence"` with `config/interview.toml:17`. Reject.
  - **3b** (pick): `Interview with <model>: <group title>`. Reads naturally (`Interview with Qwen 3.6 27B: On its existence`), no duplicate preposition. Cost: slight wording departure from design 6.6:216; record it in the plan.
  - **3c**: `Interview: <model>, <group title>`. Also avoids `"on On"`, slightly stiffer than 3b.
  - **GUID**: `{link}#interview` (`isPermaLink="false"`) reuses `_item` (`feed.py:50-56`) directly. Cost: inherits `config.site_url` embedding from `feed.py:68` (changing domain in plan D changes GUIDs for both matchups and interviews).

### Fork 4: Order of feed items — **4a** (sort every item by `pubDate` descending, newest first)
- **Options & costs**:
  - **4a** (pick): Obeys design 6.6:217 ("all ordered by date") and puts a matchup's newer `#results` item above its older `#open` item, matching what RSS readers expect. Cost: requires updating two test assertions that encoded the old loop order (`tests/test_frontdesk_pages.py:125,228-230`).
  - **4b**: Append/prepend interviews as a block. Violates design 6.6:217 ("all ordered by date").
  - **4c**: Interleave interviews with matchup pairs kept together. Preserves the `#open`-before-`#results` quirk unnecessarily and adds special-case sorting logic.

## Open questions

1. **Weakest point**: Your guess is right about `profile()` (`app.py:286`), `display_name()` (`feed.py:20-22`), and `model.html:5`, and there are two close siblings: `home.html:3-5` (`published=bool(views)` at `app.py:261`) hides interviews when there are no matchups, and `model.html:14` (`{% if not entries %}`) prints "Nothing published under this byline yet." even when the model has published interviews. Also worth tightening: multi-statement reads under `isolation_level=None` (`db.py:380`) can tear around a concurrent withdraw.
2. **Unlisted options**: For Fork 1, 1a styled subtly via CSS (like `.label` at `static/site.css:59-65`) avoids shouting without touching data or Greek orthography. For Fork 3, a domain-independent `tag:` URI is an unlisted option for `<guid>` if plan D wants permanent IDs across domain changes, though matchups already embed `config.site_url` (`feed.py:68`).
3. **Is "one page per question id" the right unit for comparison?** Yes. Design 6.1 (`lines 92-94`) intends wording edits under the same id to be corrections, not new questions (new questions get new ids). Showing the newest wording at the top and showing the as-asked wording above any older answer keeps comparisons unified without hiding drift. Just make `/questions/<question_id>` return 404 when no published non-withdrawn answer exists.
4. **What would plan D have to undo or change?**
   - `feed.py:52,68` embeds `config.site_url` in `<link>` and `<guid>`: switching to a public HTTPS domain will change every GUID (matchups and interviews alike) so feed readers will see old items as new.
   - `Cache-Control: no-store` (`app.py:177`) prevents caching; plan D will decide whether to keep that for instant withdrawal or add short caching/purging.
   - Routes using `url_for(...)` and relative links (`base.html:12-16`) require no change for Caddy; interview pages are GET-only with no cookie or `Origin` check (`app.py:349` only protects POST `/react`).
   - Cannot tell from the front desk code how Caddy or the production WSGI server will handle TLS, request-length headers, or concurrency (`TODO.md:98-104`).
