# Panel round 2: plan I2 (interviews shown on the front desk)

Artifact: `docs/superpowers/plans/2026-12-25-aiportal-i2-interview-pages.md` at commit `b6744fd` (branch `i2-interview-pages`).
Diff reviewed: `bb24f09..b6744fd` (33 insertions, 3 deletions).
Brief: `.clavity/seams/i2-plan-panel-r2.md`.
Review mode: strictly read-only. No source, test, or config files modified; no test suite run; no network or gateway calls.

---

## Axiom Breaker

No new findings.

All round-1 edits stay consistent with the design (sections 6.5–6.7), the schema (`src/aiportal/db.py:128-168`), and Decisions 1–13:

- `load_interview` placing `db.execute("BEGIN")` before `try:` with `finally: ROLLBACK` matches `test_load_reads_in_one_snapshot_and_leaves_none_open` (`plan:177-187`) and the round-1 stand-down (`plan:594`).
- The citation fix (`db.py:146-148, 166`, `plan:136`) matches the actual `CHECK` constraint lines in `src/aiportal/db.py`.
- None of the added tests contradict each other or any owner decision.

---

## Cascade Analyst

No new findings above the floor.

The round-1 fix (placing `db.execute("BEGIN")` outside `try:`, `plan:116`) resolves the realistic failure mode where `BEGIN` itself raises before a transaction exists. One rare edge (SQLite auto-rolling back a transaction on a mid-read I/O error before `finally: db.execute("ROLLBACK")`) is noted below the floor.

---

## State Corruptor

No new findings.

Traced every route plan I2 adds or edits under `open_db_frontdesk` (`isolation_level=None`, `src/aiportal/db.py:380`):

- `GET /interviews` (`list_interviews`), `GET /questions/<id>` (`answers_to`), and the interview portion of `GET /models/<editor_id>` (`interviews_of`) are each a single `SELECT` statement; a concurrent withdraw or newsroom write cannot produce a torn interview row.
- `GET /interviews/<id>` (`load_interview`) runs its `SELECT`s inside `BEGIN ... ROLLBACK`. Although SQLite's deferred `BEGIN` acquires the read snapshot on the first `SELECT`, the subsequent answer and `others` queries share that snapshot, so a concurrent `interview-withdraw` yields either the whole interview or `None` (404).
- `GET /` (`home`) and `GET /feed.xml` (`rss`) run `list_matchups` and `list_interviews` as separate statements, which is fine because matchups and interviews are independent records and neither can half-read the other.

---

## Blindspot Auditor

No new findings above the floor.

The Rollout section (`plan:586-588`) accurately states that there is no schema upgrade or backup requirement, preserves the local edit to `config/interview.toml`, and notes what `/interviews` shows while interviews are switched off. One minor friction in Task 5 Step 2 (`plan:579`) is set aside below the floor.

---

## Resource Vampire

No new findings.

- `list_interviews` is bounded on `/` (`limit=1`) and `/feed.xml` (`limit=20`). On `/interviews` it is unbounded, matching `/arena`'s `list_matchups` (`src/aiportal/frontdesk/app.py:272`), and reads metadata only (no `interview_answer.text`).
- `interviews_of` and `load_interview`'s `others` query also read metadata only.
- `answers_to` reads full answer text for all visible interviews on one `question_id` without a `LIMIT`; at one interview per week and a small roster, growth is bounded in practice (~1 row per model per question).
- `src/aiportal/db.py` is frozen at schema version 3 by the plan's global constraints (`plan:19`), so no index additions are requested.

---

## Literal Implementer

No new findings.

Checked every test added in `bb24f09..b6744fd` line by line against `src/aiportal/db.py:128-168` and `tests/frontdesk_data.py`:

- `test_interviews_of_a_model` (`plan:203-211`): 6 calls to `add_interview`, distinct `week` values, 1 `open` (`people`), distinct `(editor_id, group_id)` for all `published` rows (`(alpha-1, existence)`, `(alpha-1, memory)`, `(beta-2, existence)`, `(alpha-1, truth)`). Test function count is unchanged, so `1168 passed` (`plan:218`) remains exact.
- `test_a_profile_lists_the_models_interviews` (`plan:418-432`): 6 calls, 1 `open` (`future`), distinct `(editor_id, group_id)` for published rows.
- `test_a_departed_model_whose_only_interview_is_not_visible_is_not_found` (`plan:446-454`): 3 distinct `editor_id`s (`old-1`, `old-2`, `old-3`), 1 `open`.
- `test_home_and_feed_leave_out_what_a_reader_may_not_see` (`plan:456-463`): 2 calls per parametrization (`beta-2` published, `alpha-1` open/failed/withdrawn), no conflicts.
- `test_stored_names_are_escaped_on_the_home_page_and_the_profile` (`plan:465-471`): 1 row for departed `old-1` with `bad = '<script>alert("x")</script>'`; `model.html` escapes `display_name`, `maker`, `family`, and `group_title`, so `"Made by &lt;script&gt;"` matches.
- Task 2 Step 1 import note (`plan:245`) now explicitly lists `T0`, `add_interview`, `timedelta`, and `pytest`.

---

## Set aside below the floor

1. **Auto-rollback guard in `load_interview`** (`plan:116`): `db.execute("BEGIN")` is now outside `try:`, which handles a failing `BEGIN`. If a rare mid-read I/O error makes SQLite auto-roll back before `finally:`, `if db.in_transaction: db.execute("ROLLBACK")` avoids masking the original error.
2. **Task 5 fallback note** (`plan:578-579`): Step 2 names `/questions/q01` to `q06` and `/models/gpt-oss-120b`; if Step 1 falls back to `tests/frontdesk_data.add_interview`, default arguments create only `q01`/`q02` and `alpha-1`. (The controller runs Task 5 and would adapt.)

---

## Open questions

1. **Did folding round 1 introduce a broken or contradictory test?** No. Every added test in `bb24f09..b6744fd` satisfies `week`, `interview_one_open`, `interview_published_once`, and the `CHECK` constraints in `src/aiportal/db.py:128-168`, and matches the fixtures and test expectations.
2. **Design 6.5–6.6 requirement with no test in the plan:** There is no automated test directly asserting that the front desk never opens `config/interview.toml` (`docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md:212-213`), though all tests indirectly use synthetic question wording from `tests/frontdesk_data.py`. Everything else in 6.5–6.6 (aside from I1's CLI commands themselves, exercised in Task 5) is covered.
3. **Anything a future public-proxy plan would be forced to undo?** No. No new route sets cookies, reads `request.remote_addr`, relaxes the CSP, or changes schema/config. Feed URLs reuse `config.site_url` identically to matchup items (`feed.py:68`).
4. **Not read or checked:** Did not run `pytest` or `ruff`; did not inspect `tests/test_frontdesk_matchup.py:116-726`, `src/aiportal/frontdesk/templates/{arena,matchup,message,models}.html`, `src/aiportal/frontdesk/{config,identity,rating,server}.py`, `src/aiportal/roster.py`, or the design doc outside lines 150–280 and 345–372. Did not inspect Task 5's scratchpad database.
