# Capstone Round 1 Analysis: Plan I2 (Interviews on the Front Desk)

Range reviewed: `8c51264..4a8891d` on branch `i2-interview-pages` (HEAD `4a8891d`).
Mode: Review-only (no test suite run, no mutating commands, no network/gateway calls).

## Per-Seat Analysis

### Axiom Breaker
No new findings.
- Checked `interview.py` and `interview_admin.py` for any path that leaves a published interview with a NULL `interview_answer.text`. In `interview.py`, `_insert_interview` creates rows with `text = NULL` and `state = 'open'`; `work_interview` (`interview.py:191-200`) calls `_publish` only when `unanswered is None`; `_ask` (`interview.py:243-244`) computes `last = all(answer["text"] is not None or answer["id"] == asked["id"] for answer in answers)`; `_take_answer` (`interview.py:290-298`) sets `text = _clean(reply.text or "")` (always non-NULL) before calling `_publish` when `last` is true. `interview_admin.py` never writes `interview_answer` or sets `state = 'published'`.
- `db.py:146-148` guarantees `published_at IS NOT NULL` when `state = 'published'`, `withdrawn_at IS NULL OR state = 'published'`, and `db.py:151-152` guarantees at most one published interview per `(editor_id, group_id)` so `view.others` in `interview.html:19` never includes the same model twice.
- All columns read by `interview_store.py` (`editor_id`, `display_name`, `maker`, `family`, `group_id`, `group_title`, `group_title_el`, `question_id`, `question`, `question_el`) are `NOT NULL` in `db.py:131-160`.

### Boundary Smuggler
No new findings.
- All HTML template outputs in `home.html`, `interviews.html`, `interview.html`, `question.html`, `model.html`, and `about.html` rely on Jinja autoescaping; `answer.text | paragraphs` returns a list of plain strings rendered inside `<p>{{ paragraph }}</p>`.
- URL parameters (`interview_id`, `editor_id`, `question_id`) are generated via `url_for(...)`.
- In `feed.py:47-50, 79-81`, interview titles (`display_name`, `group_title`) pass through `_add` -> `_NOT_XML.sub("", text)` and ElementTree XML serialization. No answer text enters the feed.
- Every query in `interview_store.py` binds parameters via `?`.
- Error logging (`app.py:225-228`) passes `request.path` and `str(error)` through `printable(...)`. No stored text reaches HTTP headers.

### State Corruptor
No new findings.
- `load_interview` (`interview_store.py:65-95`) starts a read transaction with `BEGIN` before `try:`, runs all three SELECTs (`interview`, `interview_answer`, `others`) in one snapshot, and rolls back in `finally:` guarded by `if db.in_transaction:`.
- `/interviews` (`list_interviews`) and `/questions/<question_id>` (`answers_to`) are each a single SQL statement.
- `/` (`home`) and `/feed.xml` (`rss`) run `list_matchups` and `list_interviews` separately; they are independent tables/domains and each query is internally consistent.
- `/models/<editor_id>` (`profile`) runs `list_matchups`, `interviews_of`, `attempts_by_editor`, and `closed_entries_of` as separate reads; a concurrent publish or withdraw changes the interview list atomically at the statement boundary and is reflected on the next request.

### Protocol Pedant
No new findings.
- Feed items use `isPermaLink="false"` with distinct fragment GUIDs (`#open`, `#results`, `#interview`).
- `pubDate` uses `email.utils.format_datetime` on UTC-aware datetimes from `from_db`.
- Items are sorted by `pubDate` descending (`feed.py:83`); Python's Timsort preserves build order for ties (pinned by `test_feed_items_of_one_date_keep_the_order_they_were_built_in`).
- Limits `_MATCHUPS = 50` and `INTERVIEWS = 20` are independent, so neither stream evicts the other.
- All new routes use `@app.get`, return `Cache-Control: no-store`, and set no cookie; `/feed.xml` returns `Content-Type: application/rss+xml; charset=utf-8`. Non-GET methods fall through to 405 with `Allow` preserved (`app.py:238`).
- Missing, non-positive, overflowing (`> _LARGEST_ID`), open, failed, and withdrawn interview ids all return the same 404 `_NOT_FOUND`.

### Mechanism Gamer
No new findings.
- Every test in `tests/test_frontdesk_interview_store.py` and `tests/test_frontdesk_interviews.py` asserts behavior directly tied to the implementation.
- Visibility exclusion for `open`, `failed`, and `withdrawn` is killed on `/interviews`, `/interviews/<id>`, `/questions/<id>` (`test_what_a_reader_may_not_see_is_not_found_and_not_listed`), `/` and `/feed.xml` (`test_home_and_feed_leave_out_what_a_reader_may_not_see`), `/models/<id>` (`test_a_profile_lists_the_models_interviews`, `test_a_departed_model_whose_only_interview_is_not_visible_is_not_found`), and the 20-item feed cap test (`test_the_feed_holds_the_twenty_newest_interviews_and_none_a_reader_may_not_see`, where hidden rows have the newest timestamp `T0` and highest ids).
- Date-vs-id ordering is killed across `list_interviews`, `load_interview(...).others`, `answers_to`, and `interviews_of` by `test_newest_first_goes_by_date_not_by_id`.
- Tie ordering is killed by `test_two_published_at_the_same_instant_are_ordered_by_id` and `test_feed_items_of_one_date_keep_the_order_they_were_built_in`.

### Cascade Analyst
No new findings.
- On `/interviews`, `/interviews/<id>`, and `/questions/<id>`, `database()` (`app.py:200-204`) sets `g.used_database = True` and calls `open_db_frontdesk(db_file)`.
- Missing database (`DatabaseError`, `db.py:386`), wrong schema version (`DatabaseError`, `db.py:391`), locked database (`sqlite3.OperationalError` after 5s `busy_timeout`), and `OSError` on the database file (`file_system_failed` checks `g.get("used_database")`) all return HTTP 503 with `_CANNOT_READ` and `Cache-Control: no-store`.
- `close_database` closes `g.db` on teardown; `open_db_frontdesk` closes partially initialized connections on `BaseException`.

## Set Aside Below the Floor
1. `src/aiportal/frontdesk/app.py:306` — `editor=editor or newest` duck-types `Editor` and `InterviewLine` (both carry `maker` and `family`). Not a defect today, just a comment-enforced coupling.
2. `src/aiportal/frontdesk/app.py:319` — `list_interviews(database())` has no `LIMIT`, unlike the feed (`feed.INTERVIEWS = 20`). Fine at weekly cadence (~52/year).
3. `tests/test_frontdesk_interview_store.py:72-84` — `test_answers_to_a_question_newest_first_each_with_its_own_wording` does not include a `state="open"` row, though `tests/test_frontdesk_interviews.py:58-66` kills that mutant via `/questions/q01`.

## Open Questions

1. **Weakest point**: Your guess (`profile`, `app.py:290-311`) is right as the most complex seam because it reconciles roster metadata, matchup entries, and interview snapshots (`editor = editor or newest`, plus the already-known departed-model name discrepancy). Aside from that, the next softest spot is `list_interviews` having no limit on `/interviews` (`app.py:319`), which is only a long-term scale concern.
2. **Hidden-interview leaks**: No response body, header, status code, or feed item leaks a hidden interview's model, group, wording, timing, or text. The one structural signal outside the ledger is sequential autoincrement `interview.id` (`db.py:129`) exposed in `/interviews/<id>` and feed GUIDs: a gap between two published IDs lets a reader infer that an interview row existed (open, failed, or withdrawn), just like `matchup.id` already does.
3. **Feed ordering**: "Ordered by date, ties in build order" is the right contract for RSS 2.0. Readers expect `pubDate` descending and deduplicate by `guid`; `#results` now precedes `#open` for closed matchups, and build order makes exact-timestamp ties deterministic.
4. **What I did not read**: I did not read `src/aiportal/interview_config.py` (so I did not verify whether duplicate `question_id` values within one group are prevented at config load), `src/aiportal/frontdesk/config.py`, `src/aiportal/frontdesk/server.py`, or the three non-code doc files excluded by the brief (`README.md`, `docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md`, and `docs/superpowers/measurements/2026-12-25-i2-pages-on-a-real-interview.md`). I also did not run the test suite.

```json
[]
```
