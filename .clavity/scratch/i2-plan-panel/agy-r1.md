# Panel round 1: plan I2 (interviews shown on the front desk)

Artifact: `docs/superpowers/plans/2026-12-25-aiportal-i2-interview-pages.md` at commit `bb24f09` (branch `i2-interview-pages`).
Brief: `.clavity/seams/i2-plan-panel-r1.md`.
Review mode: strictly read-only. No source, test, or config files modified; no test suite run; no network or gateway calls.

---

## Axiom Breaker

No new findings.

Checked the plan against `docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md` sections 6.5–6.7 and the front desk code:

- The feed title change (`Interview with <model>: <group title>` replacing the design's `Interview: <model> on <group title>`) is an explicit owner ruling (Decision 3, plan line 37) and Task 4 updates the design sentence (plan line 542).
- `about.html` keeps "Every piece here is written by an AI model. No person writes or edits it." while the new Interviews section states "The questions were written by the site's owner, in Greek." Decision 12 (plan line 49) states that exception plainly.
- Departed models keeping stored `display_name`, `maker`, and `family` on interview pages and falling back from roster to newest visible interview to `editor_id` on `/models/<editor_id>` (Decisions 5–6, plan lines 42–43) is internally consistent and does not contradict `src/aiportal/frontdesk/app.py:285-298` or `src/aiportal/frontdesk/feed.py:20-22`.
- Every `CHECK` and unique index invariant in `src/aiportal/db.py:128-168` (`week` unique, `interview_one_open`, `interview_published_once`, state/timestamp checks, `interview_answer_position`) is respected by every test's `add_interview` calls across Tasks 1–3.

---

## Cascade Analyst

### Finding 3 (MATERIAL): `load_interview`'s `BEGIN ... ROLLBACK` leaves a failing `BEGIN` unhandled

- **Plan:** `docs/superpowers/plans/2026-12-25-aiportal-i2-interview-pages.md:116`
- **Code:** `src/aiportal/db.py:380` (`isolation_level=None` on `open_db_frontdesk`)

The plan specifies: `` `load_interview` runs its statements inside one read snapshot (`BEGIN` ... `ROLLBACK`, ended in a `finally`) ``.

If a task executor places `db.execute("BEGIN")` inside the `try:` block and calls `db.execute("ROLLBACK")` unconditionally in `finally:`, a failure during `BEGIN` itself (database locked beyond `busy_timeout`, file removed, or read error) causes `ROLLBACK` to raise `sqlite3.OperationalError: cannot rollback - no transaction is active`, replacing the original exception. The same happens if SQLite auto-rolls back a mid-read error.

**Fix:** State in Task 1 that `db.execute("BEGIN")` sits before `try:`, or that `finally:` runs `if db.in_transaction: db.execute("ROLLBACK")`.

---

## Literal Implementer

Checked every test in Tasks 1–4 line by line against `src/aiportal/db.py:128-168`, `tests/frontdesk_data.py`, `tests/test_frontdesk_matchup.py:1-110`, and `tests/test_frontdesk_pages.py`.

- `week TEXT NOT NULL UNIQUE` (`db.py:130`): satisfied because `add_interview` sets `week` to `T0` + 7 days per existing row in `interview`.
- `interview_one_open` (`db.py:150`): every test inserts at most one row with `state="open"`.
- `interview_published_once` (`db.py:151-152`): checked every multi-row test; no test inserts two `published` rows with the same `(editor_id, group_id)`.
- `test_the_feed_is_ordered_by_date_newest_first` (plan lines 459–468): dates are `T0` (opened#open), `T0` (same#interview, stable sort keeps matchup first), `T0 - 24h` (closed#results), `T0 - 36h` (between#interview), `T0 - 48h` (closed#open). Exact match.
- `test_about_tells_matchups_and_interviews_apart` (plan lines 510–522) and existing `tests/test_frontdesk_pages.py:205-213`: all required substrings are present in the rewritten `about.html` (plan lines 526–538).
- Task 3 Step 2 (plan line 485) matches `tests/test_frontdesk_pages.py:125,228-232`.
- Minor items set aside below the severity floor (see "Set aside below the floor" below).

---

## Protocol Pedant

No new findings.

- RSS 2.0 `<guid isPermaLink="false">{site_url}/interviews/{id}#interview</guid>` matches the matchup convention (`src/aiportal/frontdesk/feed.py:52`) and stays stable across withdraw/restore.
- `pubDate` uses `email.utils.format_datetime(published_at)` (`feed.py:55`).
- XML 1.0 forbidden characters are stripped by `feed._add` (`feed.py:15,44-47`); `test_the_feed_escapes_and_cleans_stored_names` (plan lines 478–482) verifies `\x00`, `\x0b`, `<`, `>`, and `&`.
- Python's Timsort `sort(key=..., reverse=True)` preserves relative order of equal keys, so matchup items remain before interview items on equal timestamps (Decision 4).
- Required markup (`<p class="greek" lang="el">`, `<time datetime="...">`, `<title>`, `<h1>`) matches between Task 2's spec (lines 237–241) and its tests (lines 246–359).

---

## Boundary Smuggler

Checked odd addresses and stored text escaping:

- Verified with `uv run python -c ...` that Flask decodes `/questions/%ED%A0%80` with `errors="replace"` to U+FFFD replacement characters (`\ufffd\ufffd\ufffd`), not a lone surrogate, so SQLite does not raise `UnicodeEncodeError` when binding it.
- `/questions/%00`, SQL-injection-shaped strings, `<script>`, and 300-character ids all reach `answers_to` and return `[]` -> `abort(404)`.
- One real gap overlaps with Mechanism Gamer: see **Finding 1** below (HTML escaping of interview fields on `/` and `/models/<editor_id>` is untested).

---

## Mechanism Gamer

### Finding 1 (MATERIAL): HTML escaping of interview fields on `/` and `/models/<editor_id>` is never tested

- **Plan:** `docs/superpowers/plans/2026-12-25-aiportal-i2-interview-pages.md:59` (Review Focus 4), `:337-345` (`test_stored_text_is_escaped`), `:478-482` (`test_the_feed_escapes_and_cleans_stored_names`)
- **Existing test:** `tests/test_frontdesk_pages.py:285-291` (`test_model_text_is_escaped`)

Review Focus 4 promises that `<script>` in stored interview text (display name, maker, group title, answer) is escaped "on every page and in the feed." Task 2 tests only `/interviews`, `/interviews/<id>`, and `/questions/q01`. Task 3 tests only `/feed.xml`. The existing `test_model_text_is_escaped` only calls `add_matchup`, never `add_interview`, so it never exercises the new interview sections of `home.html` or `model.html` (including `maker`, `family`, and `group_title`). A `| safe` bug in either template passes the entire suite.

**Fix:** In Task 3's tests, assert that `<script>` is escaped on `/` (via `display_name` and `group_title`) and on `/models/<editor_id>` (via `display_name`, `maker`, `family`, and `group_title` for a departed model).

### Finding 2 (MATERIAL): `interviews_of` and `/models/<editor_id>` never test excluding `state = 'open'` (`interviews_of` also omits `state = 'failed'`)

- **Plan:** `docs/superpowers/plans/2026-12-25-aiportal-i2-interview-pages.md:56` (Review Focus 1), `:203-209` (`test_interviews_of_a_model`), `:416-427` (`test_a_profile_lists_the_models_interviews`), `:441-447` (`test_a_departed_model_whose_only_interview_is_not_visible_is_not_found`)

Review Focus 1 requires open, failed, and withdrawn interviews to be excluded from all seven surfaces, including the profile. `test_interviews_of_a_model` inserts only a `withdrawn=True` row (no `open`, no `failed`). `test_a_profile_lists_the_models_interviews` inserts only `withdrawn=True`. `test_a_departed_model_whose_only_interview_is_not_visible_is_not_found` tests `withdrawn` and `failed`, not `open`. (`home` at plan lines 411–414 also tests only `withdrawn=True`, though it calls `list_interviews`, which Task 1 tests for all three states.) Because `open` and `failed` interviews in `add_interview` have `published_at = NULL`, accidentally letting one through would cause a 500 in `from_db(None)` rather than quietly rendering text — still, the plan's own tests do not prove `state = 'published'` is enforced on `interviews_of` or `/models/<editor_id>`.

**Fix:** Add `state="open"` and `state="failed"` rows to `test_interviews_of_a_model`, and a `state="open"` check to `test_a_departed_model_whose_only_interview_is_not_visible_is_not_found`.

---

## Set aside below the floor

1. **Citation off-by-one in Task 1 Step 1** (`plan:136`): cites `db.py:145-147, 166` for the `CHECK` constraints, but `db.py:145` is `calls_used`; the three `CHECK` constraints are `db.py:146-148` (`148` is `withdrawn_at IS NULL OR state = 'published'`). Also `add_interview`'s docstring (`plan:132`) does not explicitly state `published_at = None` for `state="failed"` (implied by `db.py:146`).
2. **Incomplete import list in Task 2 Step 1** (`plan:243`): names the fixtures from `test_frontdesk_matchup` and `page` from `test_frontdesk_pages`, omitting `add_interview`, `T0`, `timedelta`, and `pytest` that the snippets use.

---

## Open questions

1. **Most fragile test:** `test_load_reads_in_one_snapshot_and_leaves_none_open` (`plan:177-187`), line 183 (`assert statements[0] == "BEGIN" and statements[-1] == "ROLLBACK"`). It pins the exact trace strings rather than the snapshot behavior, so a valid `BEGIN DEFERRED` or savepoint/context-manager pattern fails it despite reading in one snapshot and leaving `db.in_transaction` false.
2. **Possible leak missed by tests:** `/models/<editor_id>` and `interviews_of` never test `state="open"`, and `interviews_of` never tests `state="failed"` (`plan:203-209`, `:416-427`, `:441-447`). `home` tests only `withdrawn=True` (`plan:411-414`), though it delegates to `list_interviews`, which is tested for all three states in Task 1.
3. **Task order / file allowlists:** Workable. Task 1 creates `interview_store.py` and `add_interview` before Tasks 2–3 consume them; Task 2 creates the three endpoints before Task 3's templates link via `url_for`; Task 3 explicitly allows updating lines 125 and 228–232 of `tests/test_frontdesk_pages.py`. Only the two minor Task 1/2 wording gaps noted above add friction.
4. **Not read or checked:** Did not run `pytest` or `ruff`; did not read `tests/test_frontdesk_matchup.py:116-726`, `src/aiportal/frontdesk/templates/{arena,matchup,message,models}.html`, `src/aiportal/frontdesk/{config,identity,rating,server}.py`, `src/aiportal/roster.py`, or the design doc outside lines 150–280 and 345–372. Did not inspect Task 5's scratchpad database.
