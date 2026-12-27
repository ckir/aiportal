- Mechanism Gamer: G1 (medium): nothing asserts what `start_edition` hands to `chief_messages`.
- State Corruptor: no new findings (order and returned/open states are pinned: test_prompts_are_offered_longest_rested_first, test_a_prompt_that_keeps_being_returned_does_not_block_the_bank, test_chief_is_offered_only_the_longest_rested_prompt).
- Protocol Pedant: no new findings above the floor. The `"prompt": 1` leftover key (F3) is still unpinned, but it is low.
- Cascade Analyst: no new findings (timeout/refused: test_chief_that_times_out_or_is_refused_falls_back; closed: test_gateway_closing_before_the_chief_answers_starts_nothing; unusable: test_unusable_chief_answer_falls_back; late: the deadline assert in test_edition_is_started_from_the_chiefs_choice).

**1. Weakest spot.** I think you are partly wrong. A chief that answers cannot change the rotation: the prompt is fixed by `unused_prompts` (newsroom.py:195) before the chief is called, and `read_choice` copies that same `prompt` into the `Choice`. The multi-day test uses no chief, but the chief's answer cannot enter the prompt order, so a multi-day run with a chief would add little. The weakest spot is the wiring between `start_edition` and `chief_messages`: tests/test_chief.py checks the message for literal arguments, and the newsroom tests only check that the prompt text is in it.

**2. Lines in `start_edition`, and the test that goes red.**
- `prompt = next(iter(unused_prompts(...)), None)` -> first of bank, last of list, `[:2]`: test_chief_is_offered_only_the_longest_rested_prompt, `assert [prompt for prompt in bank if prompt.text in offered] == [longest_rested]`.
- `if prompt is None` / the note: test_an_empty_bank_starts_nothing, `assert note_kinds(newsroom) == ["no_prompts"]`. A changed note text: NONE (only the kind is asserted).
- `chief = next(... in ready)`: test_chief_off_duty_goes_to_the_next_then_falls_back, `planned_by == SECOND_CHIEF`.
- `chief_messages(prompt, eligible, matchup_size)`: the prompt argument is caught as above. Passing `on_duty` for `eligible`, or a different size: NONE. `read_choice` repairs the list, and the newsroom tests do not read the "Editors on duty" lines or "up to N editors".
- `reply.outcome == "unreachable"` branch: test_gateway_closing_before_the_chief_answers_starts_nothing, `rows(...) == []`.
- `read_choice(reply.text, prompt, eligible, size)`: test_edition_is_started_from_the_chiefs_choice, `made == [(id, slot, "pending") ...]` with four editors (matchup_size 4 in tests/data/newsroom.toml).
- `planned_by=chief`: same test, `planned_by == CHIEF`; the fallback value: test_unusable_chief_answer_falls_back.
- `fallback_choice(prompt, eligible, size)`: a hard-coded size of 2 goes red at tests/test_newsroom.py:768 (three writers); a size of 3 or 5 where the bank is 4: NONE (low, no test starts a fallback edition with four writers).
- `calls_used=0 if chief is None else 1`: `calls_used(newsroom) == 1` in test_unusable_chief_answer_falls_back and `(planned_by, calls_used) == ("fallback", 0)` in test_chief_off_duty_goes_to_the_next_then_falls_back.
- `_close_attempt` and the `UPDATE attempt SET edition_id`: `attempt["edition_id"] == edition_id`.

**3. Only the running newsroom would show:** whether a real chief model follows the new two-key form or still sends `"prompt"` (then every edition is "fallback"); real latency against `chief_timeout_s`; the rotation across real days, restarts and the local-midnight clock; and the gateway's real answers.

**4. Read least:** tests/test_cli.py beyond `full_edition`, and the rest of tests/test_newsroom.py after line 345 (I grepped it for wiring only).

**Discarded:** (a) the unchanged `"prompt": 1` key (F3), low; (b) fallback size 3 versus 4, low.

```json
[
 {
  "seat": "Mechanism Gamer",
  "id": "G1",
  "file": "src/aiportal/newsroom.py",
  "line": 208,
  "quoted_line": "            chief_messages(prompt, eligible, newsroom.config.matchup_size),",
  "claim-type": "missing-assertion",
  "evidence": "newsroom tests assert only that the prompt text is in the chief message; test_chief.py tests chief_messages with literal arguments",
  "missing_test": "a start_edition test with one editor excluded (no upstream ids) and matchup_size 2 that asserts the chief message lists only the eligible editors and says up to 2",
  "severity": "medium",
  "detail": "passing on_duty or another size to chief_messages leaves every test green; read_choice repairs the answer, so the chief just sees wrong data"
 }
]
```

[VERIFIED: /tmp/agy-prompt-rotation: src/aiportal/chief.py, newsroom.py (unused_prompts, start_edition), tests/test_chief.py, tests/newsroom_data.py, tests/test_newsroom.py (lines 85-345 in full, the rest by grep), tests/test_cli.py (grep), tests/data/newsroom.toml]
