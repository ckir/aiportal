# N1 Capstone Review — Round 2 (`09cb5cc..ffb979f`)

## Seat Reviews

### Test Skeptic
Reviewed `tests/test_newsroom_config.py`, `tests/test_roster.py`, `tests/test_checks.py`, `tests/test_settings.py`, `tests/test_db.py`, `tests/test_chief.py`, `tests/test_cli.py`, and `tests/test_newsroom.py` alongside `newsroom.py`.
- Key constraints are generally well pinned (e.g. `test_bad_newsroom_file_names_its_key`, `test_same_editor_twice_in_a_matchup_is_refused`, `test_deadline_with_one_entry_returns_the_prompt`, `test_a_kill_at_any_commit_is_recovered`, `test_entries_are_never_added_after_publication`).
- No `blocking` gaps found.

### Operator's Eyes
Walked through `_status_of_database` and `_newsroom_status` in `src/aiportal/cli.py`:
- **Finding R2-2 (`debt`)**: `src/aiportal/cli.py:272` hard-codes `if answering < 5:` for the warning `"WARNING: fewer than five roster models answered in the last 24 hours"`. Because `config/newsroom.toml` sets `matchup_size = 4`, a healthy newsroom that publishes a full 4-entry matchup every day using the same 4 reliable models will trigger this warning every day.
- Discarded below floor: `last published matchup:` prints `voting_closes_at` rather than `published_at` or `day`, so the owner has to infer how old the last published matchup is.

### Config Fuzzer
Walked through `load_newsroom_config`, `load_prompts` (`src/aiportal/newsroom_config.py`), and `load_roster` (`src/aiportal/roster.py`):
- `load_newsroom_config` rejects missing/unknown keys, booleans, `< 1` integers, `matchup_size < 2`, `answer_min_words >= answer_max_words`, bad timezones/times, empty/duplicate/off-roster `chiefs`.
- `load_prompts` rejects unknown top-level and table keys, empty/blank strings, non-`[a-z0-9-]+` ids, >500-char text, and duplicate ids.
- **Finding R2-1 (`debt`)**: Unlike `load_newsroom_config` and `load_prompts`, `load_roster` (`src/aiportal/roster.py:71`) silently ignores unknown keys in `[[editor]]` and at the top level of `roster.toml`. A typo such as `other_name = ["ChatGPT"]` or `ordinary_word = ["Meta"]` loads without error and quietly drops the alias or ordinary-word marker.
- Discarded below floor: `_is_text` in `roster.py:46` checks `value != ""` rather than `value.strip()`, so a whitespace-only string would pass validation.

### State Corruptor
No new findings. `test_a_kill_at_any_commit_is_recovered` and `test_closed_gateway_stops_the_loop_without_spending_the_cap` cover kill/recovery and closed-gateway loops cleanly.

### Boundary Smuggler
No new findings. `cli.py:278` strips non-printable characters from `routed_via`, `newsroom.py:48` replaces lone surrogates via `_clean()`, and `settings.py:46` keeps key errors free of key text and exception context.

## Open Questions

1. **Least trusted test**: Your guess about hand-made rows in `tests/test_newsroom.py` is fair for `test_fixture_invariants_catch_a_bad_database`, which constructs rows directly to verify the test helper rather than exercising production code. Among tests of actual rules, I trust `test_shipped_bank_and_first_chief` in `tests/test_newsroom_config.py:64` the least—it hard-codes `len == 6` and `chiefs[0] == "gpt-oss-120b"` against the owner-editable config rather than testing a behavioral invariant.
2. **Believing the newsroom is healthy while publishing nothing**: `last run:` can be recent (every 15 minutes) and `gateway: answered` with `roster on duty by the ready flag:` positive, while `last published matchup:` shows a matchup from days ago whose `voting_closes_at` has already passed, and `last edition:` is `closed matchup=returned`. Notes from more than 2 days ago are also omitted from `newsroom-status`.
3. **Is "roster models that answered in the last 24 hours" the right signal?**: It is imperfect and can mislead in two ways: (a) with `matchup_size = 4`, a healthy newsroom publishing 4-entry matchups daily with the same 4 reliable models has `answering == 4 < 5` and triggers the warning continuously; (b) a model that answered 23 hours ago and has failed ever since still counts as answering.
4. **What I did NOT examine this round**: `src/aiportal/gateway.py`, `src/aiportal/poll.py`, `src/aiportal/db.py`, `src/aiportal/chief.py`, `ops/dev/aiportal-newsroom.service`, `ops/dev/aiportal-newsroom.timer`, and truncated middle spans of `tests/test_cli.py` and `tests/test_newsroom.py`. I did not run the test suite or contact any gateway.
