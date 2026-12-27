# Chief's suggestions in `aiportal suggestions` — analysis (round 1)

Reviewed `/tmp/agy-chief-suggestions` (HEAD `6c31b8f`): `src/aiportal/interview_admin.py`, `src/aiportal/db.py`, `src/aiportal/cli.py`, `src/aiportal/chief.py`, `src/aiportal/newsroom.py`, `ops/public/release.py`, `tests/test_db.py`, `tests/test_interview_admin.py`, `tests/test_cli.py`, `README.md`.

## 1. Option choice and weakest points

**Recommendation: Option B (schema v4: `ALTER TABLE suggestion ADD COLUMN handled_at TEXT`), with three refinements needed to meet the goal:**

1. **Hide `done` rows by default** (`aiportal suggestions` shows only `handled_at IS NULL`, with `--all` to include `done`). Today `list_suggestions` (`src/aiportal/interview_admin.py:100-104`) prints every row forever, `new` first then `done`. That was fine for rare interview suggestions, but at up to 5 chief suggestions/day (~150/month, ~1,800/year), printing `done` rows fails "stays short enough to be useful for months" even when the owner marks them done.
2. **Prefix both kinds (`p<id>` and `i<id>`)** and refuse bare numbers in `--done` with a hint naming both forms.
3. **Accept multiple targets (and ranges like `p1-p7`) in `--done`** so clearing a week's ~35 chief suggestions is one command rather than 35 invocations.

### Why not A, C, or D
- **A (list only):** Grows by up to 5/day forever; fails the "stays short enough to be useful for months" criterion immediately.
- **C (window of last N editions + hide if text in bank):**
  - *Silent loss:* Skip two weeks and good suggestions vanish unseen; make N large enough to prevent loss (e.g. 30 editions) and the list is 150 items (~300+ lines).
  - *Brittle text matching:* Lightly editing a suggested prompt before pasting it into `config/prompts.toml` defeats exact-text hiding, and couples a DB-only command (`_interview_command`) to `load_prompts` and `ConfigError`.
  - *No dismissal:* Rejected prompts linger for N days and keep `newsroom-status`'s count noisy.
- **D (merge into `question_suggestion`):** Requires a full SQLite table rebuild (cannot drop `NOT NULL` on `interview_id` / `question_id` in place), mixes two distinct schemas (`edition_id` + `suggested_by` vs `interview_id` + `question_id` + unique `(interview_id, question_id)`), and carries far higher migration risk than a single nullable `ALTER TABLE`.

### Where Option B (refined) is weakest
- **One-way rollback boundary:** Once `db-upgrade` moves the live DB to v4, older v3 code refuses to open it; rolling back to v3 after the site has served new traffic would lose post-release writes unless done immediately via the pre-release backup.
- **Manual triage still required:** If the owner ignores `aiportal suggestions` for two months, ~300 `new` chief rows accumulate (though a range `--done p1-p300` clears them in one line).

## 2. Telling the two kinds apart on the line and in `--done`

### Grouping and exact output
Group into two labelled sections — rare interview suggestions first so daily chief prompts never bury them, each section naming its target bank file. Omit empty sections; if no `new` rows exist, print `no new suggestions` (or `no suggestions yet` when `--all` is empty). When `done` rows are hidden, append a one-line footer.

```text
interview questions (config/interview.toml):
i2  2027-01-05  editor-2  new  (interview withdrawn)
  From a withdrawn one.
i3  2027-01-04  editor-1  new
  1. A list?
  2. Of questions?

matchup prompts (config/prompts.toml):
p1  2027-01-04  glm-5.3  new
  What is a rule everyone follows without knowing why?
p2  2027-01-04  glm-5.3  new
  Which everyday tool has not improved in fifty years?

(1 done; pass --all to show)
```

With `--all`, `done` rows appear at the bottom of their own section (matching existing `ORDER BY handled_at IS NOT NULL, id`), and the footer is omitted. Both `text` and `suggested_by`/`editor_id` pass through `printable` / `_indented` so hostile model text cannot move the cursor.

### `--done` syntax and output
- Prefix `i<id>` for `question_suggestion` (`config/interview.toml`) and `p<id>` for `suggestion` (`config/prompts.toml`).
- Because there are 0 interview suggestions on the live site today, do **not** default bare integers to `question_suggestion`: typing `--done 7` while looking at prompt 7 would silently target the wrong table. Reject bare numbers with `use p7 (prompt) or i7 (interview)`.
- Allow one or more tokens and inclusive ranges (`nargs="+"`), e.g.:
  - `aiportal suggestions --done p1` -> `suggestion p1 marked done`
  - `aiportal suggestions --done p1-p5 i2` -> marks `p1..p5` (existing unhandled ones, or all named in one transaction, refusing if a single explicit ID is missing/already done; for a range `p1-p5`, marking all unhandled rows with `id BETWEEN 1 AND 5` and reporting `5 prompt suggestions marked done` or refusing if 0 matched).
- In `newsroom-status` (`src/aiportal/cli.py:409-410`):
  - `new suggestions: 7 prompt, 0 interview` — immediately tells the owner if a rare interview suggestion arrived without being drowned out by daily chief prompts.

## 3. Schema change on the live site — step by step

Tracing `ops/public/release.py` and `src/aiportal/db.py`:

1. **Pre-flight (`release.py:207-220`):** Clean checkouts, commit verified in both repos, `AIPORTAL_*` env vars refused. Nothing stopped yet; failure is harmless.
2. **Stop & backup (`release.py:236-248`):** Stops user timers, waits up to 75 min for running newsroom/backup services, stops frontdesk socket/service, runs `aiportal db-backup`. If backup fails, DB is still v3 and `_way_back` restarts services with no DB restore.
3. **Checkout & sync (`release.py:249-254`):** Moves both checkouts to new commit and runs `uv sync --locked`. DB still v3.
4. **Upgrade (`release.py:255-256`, `cli.py:234-254`, `db.py:336-368`):**
   - `db-upgrade` takes `newsroom.lock` non-blocking, then `open_db` runs `_upgrade` inside `BEGIN IMMEDIATE ... COMMIT`.
   - `ALTER TABLE suggestion ADD COLUMN handled_at TEXT` (nullable, no default, no index/constraint) is O(1) metadata-only in SQLite — no table rewrite, no row validation failure possible.
   - What can fail here: a stray interactive `aiportal` command holding a write lock > 5s (`_LOCK_WAIT_S`), disk full, or unwritable DB/WAL. On failure, SQLite rolls back, `user_version` remains 3, and `_way_back` restarts v3 without restoring the backup.
5. **Post-upgrade start & verify (`release.py:257-273`):** `daemon-reload`, start frontdesk, start timers, `fetch("https://kirgoussios.com/about")`.
   - **Real failure window #1:** If frontdesk fails to start or `/about` returns non-200 *after* `db-upgrade` committed v4, v3 code refuses the v4 DB (`_version_of` rejects `4 != 3`). Rolling back requires manually running the `#`-commented restore block in `_way_back` (`mv -i` DB + `-wal`/`-shm`, `cp` backup, `chmod 660`, `PRAGMA journal_mode = WAL`) while services are stopped.
   - **Real failure window #2:** If a bug surfaces hours/days later, new votes/editions/interviews are in the v4 DB; restoring the pre-release backup would lose them, so you must roll forward instead of rolling back.
   - **Real failure window #3:** Any second checkout (e.g. working repo) still at v3 will refuse the live v4 DB until pulled/updated.

**Is it worth it?** Yes for Option B. `release.py` was built specifically for this, v2->v3 already did the exact same nullable `ALTER TABLE ... ADD COLUMN`, and the alternative (Option C) leaves a permanently leaky UX (brittle text matching, silent drop on vacation, un-dismissible clutter). Not worth it for Option D.

## 4. Should the chief stop suggesting or be shown unread ones?

**Beyond what was asked — keep `chief.py` and `newsroom.py` unchanged for now.**
- **Pausing when N unread wait:** Good idea as a separate follow-up (e.g. skip `_ask_for_suggestions` when unhandled count >= 25), and Option B's `handled_at` makes it a 5-line change later without another schema bump. Don't bundle it now because it changes newsroom call behavior, `calls_used`, and tests outside the owner's ask.
- **Showing unread suggestions to the chief:** Avoid. It feeds untrusted model output back into future prompts (drift/injection risk), grows the prompt token count when untriaged, and still doesn't prevent repeating *rejected* (`done`) suggestions unless you feed an unbounded history.

## Seat findings

- **Axiom Breaker:** Option B *as written* still fails the goal because `list_suggestions` (`interview_admin.py:103`) never filters out `done` rows — at 5/day it dumps hundreds of `done` lines within months — and single-ID `--done` turns weekly triage of ~35 chief prompts into 35 CLI calls. Both must be fixed alongside the schema column.
- **State Corruptor (the upgrade):** Look closely at `db.py:358-367`:
  ```python
  version = _version_of(connection, path, 1, 2, SCHEMA_VERSION)
  ...
  if version == 1:
      _upgrade(connection, path, _UPGRADE_FROM_1, 2)
  if version < SCHEMA_VERSION:
      _upgrade(connection, path, _UPGRADE_FROM_2, 3)
  ```
  When adding v4, `_version_of` must accept `(1, 2, 3, SCHEMA_VERSION)` AND the upgrade chain must use `< 2`, `< 3`, `< 4` (not `< SCHEMA_VERSION` on step 2->3). Otherwise a v3 DB hits `_upgrade(..., _UPGRADE_FROM_2, 3)` first (currently masked by the `>= target` check inside `_upgrade`, which is fragile). Also remember `db-upgrade` runs `newsroom.lock`, while `_interview_command` does not (`cli.py:519`), so an open interactive write during release could trigger the 5s lock timeout (safely rolled back, but noisy).
- **Operator (weekly reader):** 35 chief suggestions/week vs 0–1 interview suggestions/week means: (1) interview suggestions must be visually separated above chief prompts so they aren't buried; (2) default listing must show `new` only; (3) `--done` needs multi-ID / range support; (4) `newsroom-status` should split the count (`7 prompt, 0 interview`) so the owner knows when an interview suggestion arrived.
- **Literal Implementer:** `suggestion` uses `suggested_by` (not `editor_id`) and has no `withdrawn_at`; `list_suggestions` must still run `printable`/`_indented` on `suggestion.text` and `suggested_by`. Existing tests in `tests/test_interview_admin.py`, `tests/test_cli.py`, and `tests/test_db.py` (including `_SCHEMA_V3` and `schema_of(upgraded) == schema_of(new)`) will need updates, plus `README.md` lines 95–96.
