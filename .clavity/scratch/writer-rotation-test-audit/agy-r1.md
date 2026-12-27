# Test audit: writers by rest and fewest meetings (round 1, `34389bd..6c820c5`)

## Seats

- **Mechanism Gamer:** every `appoint_standby` test runs on an empty turn/attempt history where roster order, `_rank`, and `pick_writers` all agree; mutating `appoint_standby` (`src/aiportal/newsroom.py:418`) to bypass `eligible_editors` (e.g. using `pick_writers` or raw `_on_duty`) leaves the entire suite green (G2).
- **Lost-Test Detective:** deleting `test_chief_is_shown_the_eligible_editors_and_the_matchup_size` removed the ONLY test that verified `start_edition` excludes editors with empty `upstream_ids`; because `pick_writers` re-sorts by `turns`, the only effect of `eligible = _rank(newsroom, on_duty)` at `src/aiportal/newsroom.py:226` is filtering `upstream_ids`, and replacing it with `eligible = on_duty` leaves every test green (G1).
- **State Corruptor:** no test exercises `last_asked` (`src/aiportal/newsroom.py:132`) when the newest matchup is `'returned'` and one of its writers would otherwise win on least-met; mutating line 132 to `WHERE state = 'published'` leaves the entire suite green (G3). Kills and standby chains are otherwise well covered (`test_a_kill_at_any_commit_is_recovered` covers all 14 commits before/after).
- **Protocol Pedant:** no new findings at medium+ (`test_chief.py` covers exact user prompt lines, fenced/raw JSON, truncation/cap, junk elements, extra/duplicate keys, prose wrappers, and deep/oversized JSON).

## Answers to open questions

1. **Weakest spot:** You are right that `appoint_standby` under the new order is a real gap (G2), because every standby test has untried candidates where roster order equals `_rank` order. I think an equally weak spot—and a literal regression in test coverage—is `start_edition` line 226 (`eligible = _rank(newsroom, on_duty)`): deleting `test_chief_is_shown_the_eligible_editors_and_the_matchup_size` left zero tests that `start_edition` excludes editors without `upstream_ids` (G1). And `last_asked` on a `'returned'` newest matchup is untested (G3).

2. **Line-by-line coverage of `_ask_for_suggestions` (`newsroom.py:242-266`) and `_insert_edition` (`newsroom.py:269-285`):**
   - `_ask_for_suggestions`:
     - L244 (`chief = next(...)`): `test_chief_off_duty_goes_to_the_next_then_nobody_is_asked`, `test_edition_is_started_and_the_chief_asked_for_suggestions`
     - L245-246 (`if chief is None: return`): `test_chief_off_duty_goes_to_the_next_then_nobody_is_asked`
     - L247 (`with transaction`): `test_no_call_is_made_inside_a_transaction`, `test_a_kill_at_any_commit_is_recovered`
     - L248 (`_open_attempt`): `test_edition_is_started_and_the_chief_asked_for_suggestions`, `test_a_kill_at_any_commit_is_recovered`
     - L249 (`_add_calls(..., 1)`): `test_edition_is_started_and_the_chief_asked_for_suggestions` (`before == [(4, 1)]`)
     - L250-252 (`client.complete(chief, chief_messages(newsroom.prompts), ...)`): `test_edition_is_started_and_the_chief_asked_for_suggestions`
     - L253 (`purpose="chief"`): **NONE** (only `attempt["purpose"]` from L248 is asserted, not `calls.jsonl`)
     - L254 (`max_tokens=newsroom.config.chief_max_tokens`): **NONE**
     - L255 (`timeout_s=newsroom.config.chief_timeout_s`): **NONE**
     - L258 (`_close_attempt`): `test_an_edition_goes_on_without_the_chiefs_suggestions`
     - L259-261 (`if unreachable: _add_calls(..., -1)`): `test_an_edition_goes_on_without_the_chiefs_suggestions`
     - L262 (`for text in read_suggestions(reply.text)`): `test_edition_is_started_and_the_chief_asked_for_suggestions`, `test_an_edition_goes_on_without_the_chiefs_suggestions`
     - L263-266 (`INSERT INTO suggestion`): `test_edition_is_started_and_the_chief_asked_for_suggestions`, `test_surrogate_in_an_answer_is_stored` (except `created_at` value at L265: **NONE** beyond `NOT NULL`)
   - `_insert_edition`:
     - L271 (`started_at`): `test_edition_is_started_and_the_chief_asked_for_suggestions`, `test_an_edition_is_dated_the_day_its_start_began`
     - L272 (`deadline_at`): `test_edition_is_started_and_the_chief_asked_for_suggestions`, `test_an_edition_is_dated_the_day_its_start_began`
     - L274-277 (`INSERT INTO edition ... 'rotation'`): `test_edition_is_started_and_the_chief_asked_for_suggestions`, `test_newsroom_status_after_an_edition`
     - L278-282 (`INSERT INTO matchup`): `test_edition_is_started_and_the_chief_asked_for_suggestions` (`state`, `prompt_id`, `instructions`), `test_delivered_answer_becomes_an_entry` (`prompt_text`)
     - L283-284 (`for slot, editor ... _insert_assignment`): `test_edition_is_started_and_the_chief_asked_for_suggestions`, `test_an_edition_is_written_by_the_rested_even_after_a_failure`
     - L285 (`return edition_id`): `test_edition_is_started_and_the_chief_asked_for_suggestions`

3. **Behaviour only the running newsroom would show:** (a) Whether thinking chief models stay inside `chief_max_tokens=6000` and `chief_timeout_s=120` as the prompt bank grows (the stand-in gateway ignores both); (b) whether the chief repeats earlier stored `suggestion` rows (since `chief_messages` shows only `config/prompts.toml`); (c) long-run turn skew under real correlated outages (e.g. OVH downtime or frequent standby promotions).

4. **Read least:** `tests/test_trial.py`, `tests/test_poll.py`, `tests/test_roster.py`, `tests/test_db.py`, and `tests/test_frontdesk_*.py` (grepped across all of `tests/` rather than reading them line by line).

## Discarded items (below medium)

1. **`_ask_for_suggestions` call arguments (`newsroom.py:253-255`) and `suggestion.created_at` (`newsroom.py:265`):** `purpose="chief"`, `chief_max_tokens`, `chief_timeout_s`, and `created_at` are not asserted (unlike `answer_max_tokens` in `test_delivered_answer_becomes_an_entry`). Discarded as low-risk config/timestamp plumbing.
2. **`chief_messages` system text (`chief.py:13`) and dropped `attempt["started_at"] == START` assertion (`test_newsroom.py`):** Discarded as low (wording / timestamp).

```json
[
  {
    "seat": "Lost-Test Detective",
    "id": "G1",
    "file": "src/aiportal/newsroom.py",
    "line": 226,
    "quoted_line": "    eligible = _rank(newsroom, on_duty)",
    "claim-type": "lost-test-coverage",
    "evidence": "test_chief_is_shown_the_eligible_editors_and_the_matchup_size was deleted in 34389bd..6c820c5. Grep for upstream_ids across tests/ shows only test_editors_without_upstream_ids_are_never_eligible (which calls eligible_editors, not start_edition). Because pick_writers re-sorts by turns, replacing line 226 with `eligible = on_duty` passes the entire suite.",
    "missing_test": "test_start_edition_skips_editors_without_upstream_ids: put one editor with upstream_ids=() and two with upstream_ids on duty, call start_edition, and assert the blank-upstream editor gets no assignment (and with only one usable family plus a blank-upstream editor, start_edition returns None with note too_few_editors).",
    "severity": "medium",
    "detail": "A refactor removing the seemingly redundant _rank call in start_edition would silently assign editors that can never pass authorship_ok."
  },
  {
    "seat": "Mechanism Gamer",
    "id": "G2",
    "file": "src/aiportal/newsroom.py",
    "line": 418,
    "quoted_line": "    eligible = eligible_editors(",
    "claim-type": "unasserted-wiring",
    "evidence": "All appoint_standby tests in tests/test_newsroom.py:632-702 and run_once standby tests use untried candidates with zero prior turns/attempts, where roster order == _rank order == pick_writers order.",
    "missing_test": "test_appoint_standby_picks_longest_rested_before_last_failed: seed prior attempts/turns so the roster-first candidate failed its last answer and a later candidate is rested, fail slot 1, call appoint_standby, and assert it picks the rested candidate (and falls back to the failed one only when nobody else is left).",
    "severity": "medium",
    "detail": "Swapping eligible_editors for pick_writers or raw _on_duty in appoint_standby would break standby priority without turning any test red."
  },
  {
    "seat": "State Corruptor",
    "id": "G3",
    "file": "src/aiportal/newsroom.py",
    "line": 132,
    "quoted_line": "            \"SELECT editor_id FROM assignment WHERE matchup_id = (SELECT max(id) FROM matchup)\"",
    "claim-type": "untested-state-branch",
    "evidence": "Every pick_writers test of last_asked (test_the_last_writers_sit_out_even_when_they_were_met_least, test_everyone_asked_in_the_last_edition_sits_out_when_it_had_a_standby, test_with_few_on_duty_the_last_place_still_goes_to_the_least_met) has a published newest matchup. Mutating line 132 to filter WHERE state = 'published' leaves every test green.",
    "missing_test": "test_writers_of_a_returned_last_edition_still_sit_out: publish meetings among a,b,c,d,e, then add a newest 'returned' matchup with assignments for f,g,h (who have zero published meetings), call pick_writers(..., 3), and assert none of f,g,h is picked.",
    "severity": "medium",
    "detail": "Ensures a returned edition's failing cohort still sits out the next day even though it produced no published meetings."
  }
]
```

[VERIFIED: /tmp/agy-writer-rotation/src/aiportal/chief.py, src/aiportal/newsroom.py, tests/test_chief.py, tests/newsroom_data.py, tests/test_newsroom.py, tests/test_cli.py, tests/test_interview.py; grepped all of tests/]

End of seam writer-rotation-test-audit round 1 range 34389bd..6c820c5.
[VERDICT: GAPS FOUND]
