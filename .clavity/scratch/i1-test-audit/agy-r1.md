# AGY-TEST-AUDIT — plan I1 (weekly interviews, newsroom side)

Scope: commit `996e07a` (range `fdd6f22..996e07a`; HEAD `8ac7df7` has zero diff from `996e07a` on all scoped files).
Read-only audit; test suite was not run.

## Seat-by-seat analysis

### Mechanism Gamer
Checked assertions across `tests/test_interview.py`, `tests/test_interview_admin.py`, `tests/test_interview_config.py`, `tests/test_cli.py`, `tests/test_db.py`, `tests/test_roster.py`, `tests/test_settings.py`, and `tests/newsroom_data.py`.

Overall the suite pins exact values well: `test_an_interview_starts_with_the_first_group_and_its_questions` asserts exact equality on all 17 `interview` columns; `test_the_firing_counts_the_interview_call` asserts the full result dict and key order; `test_each_call_carries_the_conversation_so_far` asserts exact `messages` arrays and `max_tokens`; `test_interview_admin.py` anchors every refusal message with `^...$`; `test_interview_config.py` pins the shipped `config/interview.toml` item by item against `docs/Questions.txt` and tests every numeric bound at `0`, `bound`, and `bound + 1`.

**Verified non-gaps (mutants checked before discarding):**
- Deleting `AND asks_for_questions = 1` from `_publish` (`src/aiportal/interview.py:312`) IS killed by `test_an_open_interview_keeps_its_questions_when_the_file_changes`, which asserts `rows(changed, "SELECT * FROM question_suggestion") == []` for the `existence` group.
- Changing `week < ?` to `week <= ?` in `owing` (`src/aiportal/interview.py:64`) IS killed by `test_not_ready_rows_of_this_week_do_not_count_yet`.

No new findings above the `medium` floor for Mechanism Gamer.

### State Corruptor
**Finding I1-TA-01 (`medium`) — `work_interview` publish-before-deadline / publish-before-calls ordering (`src/aiportal/interview.py:197`)**
`work_interview` orders its guards as: `left_roster` -> `unanswered is None` (publish) -> `deadline` -> `calls` -> `wait_until` -> `_ask`.
`test_a_model_that_left_the_roster_fails_its_open_interview` explicitly verifies that `left_roster` beats `unanswered is None` even when every answer is filled.
However, `test_an_interview_whose_answers_are_all_in_is_published_at_the_next_firing` runs only 15 minutes after start with `calls_used = 1`, so neither `now >= deadline_at` nor `calls_used >= interview_max_calls` holds.
A mutant that moves `elif unanswered is None:` below `elif now >= from_db(interview["deadline_at"]):` or `elif interview["calls_used"] >= config.interview_max_calls:` survives the entire suite, turning an already-complete interview into `failed (deadline)` or `failed (calls)` instead of `published`.
- **Missing test**: `test_an_interview_whose_answers_are_all_in_publishes_even_past_deadline_and_at_call_limit` — assert that an open interview with all answer rows filled transitions to `published` (setting `published_at`, recording no `interview_try` row, and making zero completions) both when `clock >= deadline_at` and when `calls_used == interview_max_calls`.

Other state-ordering paths checked:
- `test_a_later_start_in_the_same_week_deletes_the_not_ready_rows` checks `DELETE FROM interview_try` scoping on both `week` and `reason = 'not_ready'`.
- `test_the_interview_call_follows_the_editions_with_its_row_written_and_no_transaction` checks `db.in_transaction == False`, `calls_used == 1`, and open attempt row before the gateway call.
- `test_a_killed_interview_call_is_closed_and_counts_as_a_call_only` checks recovery of an interrupted attempt with `calls_used` kept and `reasks == 0`.
- `test_the_deadline_fails_an_unfinished_interview` crosses the week boundary (starts Friday `2026-12-25`, deadline Monday `2026-12-28`) and asserts `interview_try.week` is still `2026-12-20`.

### Cascade Analyst
Each single-call outcome (`answered`, codes once, codes twice, `has_link`, `wrong_author`, `refused` with retry time, `refused` without retry time, `unreachable`, `timeout`, `error`, killed/interrupted) has a dedicated test.

**Finding I1-TA-02 (`medium`) — Transport failure after a failed check (`reasks == 1`) is untested (`src/aiportal/interview.py:245`)**
`test_a_failed_check_is_asked_again_once` goes directly from `too_short` (`reasks = 1`) to an accepted `GOOD` answer. `test_a_timeout_counts_and_is_asked_again_at_the_next_firing` runs only with `reasks = 0`.
No test drives a `timeout`, `error`, `refused`, or `unreachable` outcome while `reasks == 1` to assert that the interview stays `open`, `reasks` remains `1` (does not fail as `checks`), and the next accepted answer publishes the interview. A regression in `_ask` that conflates non-`answered` outcomes with a failed reask would pass the suite and prematurely fail an interview with `reason = 'checks'`.
- **Missing test**: `test_a_transport_failure_on_a_reask_does_not_fail_the_interview_as_checks` — parametrize over `timeout`, `error`, `refused`, and `unreachable` after one failed check (`reasks == 1`), and assert the interview stays `open` with `reasks == 1`, no `interview_try` row, and publishes once the next firing returns a good answer.

### Boundary Smuggler
Checked `interview_config.py`, `interview_admin.py`, and `interview.py` validation and escaping boundaries.
- `test_interview_config.py` covers every numeric field at `0`, `bound`, and `bound + 1`, `min_words >= max_words`, bad weekdays, bad/duplicate IDs, unknown keys, missing/blank/non-string fields, boolean type checks, unprintable `\u0007`, and `500`/`501` text length.
- `test_interview_admin.py` covers `\x1b[2J`, `\r`, `\u2028`, `\n`, `\t`, `\u00a0`, `\u200d` in answer and suggestion text, and `2**63` / `-(2**63) - 1` overflow IDs.
- `test_interview.py` covers lone surrogate replacement (with the accepted boundary noted) and `https://example.org/a`.

No new findings above the `medium` floor for Boundary Smuggler.

### Protocol Pedant
Checked stored columns, messages sent, CLI lines, `newsroom-status` lines, and `run_once` output line.
- Exact `interview` row dict checked on insert; exact `messages` list and `max_tokens` checked in `test_each_call_carries_the_conversation_so_far`; exact `newsroom-run` stdout checked in `test_newsroom_run_prints_one_line_and_exits_zero` and `test_newsroom_run_prints_the_interview_state`; all six admin CLI commands and refusals checked verbatim in `test_interview_commands_read_and_write_the_database` and `test_interview_command_refusals_go_to_standard_error`; all branches of `_last_interview_line` and `_next_interview_line` checked in `tests/test_cli.py`.

No new findings above the `medium` floor for Protocol Pedant.

## Discarded below floor (`low`)
1. `src/aiportal/interview.py:250` — `test_a_refusal_without_a_retry_time_waits_sixty_minutes` uses the default `60` from `tests/data/interview.toml`, so hardcoding `timedelta(minutes=60)` instead of reading `interview_refusal_wait_minutes` would pass.
2. `src/aiportal/interview_admin.py:56` — `printable()` is not tested on `display_name`, `maker`, `group_title`, or `question` (only answer and suggestion texts are tested; titles/questions are already checked for `isprintable()` in `interview_config.py`).

## Open questions
1. Your guess is mostly right in spirit, though `owing`'s `week < ?` rule itself IS pinned directly by `test_not_ready_rows_of_this_week_do_not_count_yet`. What lacks combination coverage is (a) `start_interview` when all eligible editors have `interview_tries - 1` prior tries plus a `not_ready` try in the current week, and (b) `work_interview` when two conditions coincide (all answers in + past deadline/call limit, or `reasks == 1` + transport failure). I think the weakest net is actually the two-condition combinations in `work_interview`/`_ask`, not `start_interview` alone.
2. Yes: the suite lacks **state-machine combination / multi-firing sequence tests** (driving two conditions at once, e.g., reask + transport failure, or complete answers + deadline/call limit, or multi-group progression where one group passes via tries while another starts).
3. "One named test per rule, against a stand-in gateway and a real SQLite file" is a strong fit for this codebase because the core logic is small, deterministic, and SQLite-backed — and it kept the suite crisp. What it systematically misses are pairwise interactions between guards that share one function (`work_interview` and `_ask`). Adding a handful of targeted interaction tests (not a full framework rewrite) closes that gap.
4. I cannot tell from static reading alone whether `timeout_s=newsroom.interview.interview_timeout_s` (`src/aiportal/interview.py:239`) is enforced end-to-end against the real HTTP client (the stand-in gateway tests inspect JSON payloads, not client timeout kwargs). Everything else in the scoped files was readable directly.
