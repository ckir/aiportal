# N1 Test Audit — Round 1 (`09cb5cc..65724f8`)

## Seats

### Mechanism Gamer
One gap (`TA-1`): `settle()` checks `count(DISTINCT family)` in `src/aiportal/newsroom.py:417`, but no test inserts two entries of the same family and calls `settle()` directly. `test_fixture_invariants_catch_a_bad_database` only calls `check_invariants(newsroom.db)`. If `count(DISTINCT family)` were changed to `count(*)`, every test would stay green because standby exclusion and the chief's family rule prevent two same-family entries in normal runs.

### Cascade Analyst
No new findings beyond the `settle()` `pending` check noted under State Corruptor. Failure paths (`gateway_closed`, `refused`, `timeout`, `interrupted`, `cap_reached`, `deadline`) assert both return values and database state (`calls_used`, `attempt.outcome`, `assignment.state`, `note`).

### State Corruptor
One gap (`TA-2`): In `src/aiportal/newsroom.py:421`, `settle()` checks `state IN ('pending', 'waiting')`. Every test that verifies keeping a matchup open before the deadline with >= 2 families uses a `waiting` slot (`test_waiting_slot_keeps_the_matchup_open_until_its_time`), while `test_closed_gateway_never_settles_a_matchup_early` uses only one delivered entry. Changing `IN ('pending', 'waiting')` to `= 'waiting'` would leave the suite green while allowing a matchup with 2 delivered entries and 1 `pending` slot to publish early.

### Time Keeper
Two boundary gaps (`TA-3`, `TA-4`):
- `src/aiportal/newsroom.py:357`: `reply.retry_at <= min(limit, from_db(row["deadline_at"]))` is tested at 10m (waits), 16m (fails), and 175+10m (fails), but not at the exact boundary (`15m` or `deadline_at`). Changing `<=` to `<` survives.
- `src/aiportal/newsroom.py:425`: `past_deadline = now >= from_db(row["deadline_at"])` is tested past the deadline, not at `now == deadline_at`. Changing `>=` to `>` survives.

### Protocol Pedant
No new findings. Status lines, note `detail` JSON, table columns, and exit codes are asserted explicitly in `tests/test_cli.py` and `tests/test_newsroom.py`.

## Discarded below the floor
1. `src/aiportal/newsroom.py:435`: singular vs plural `"entry"`/`"entries"` wording (tested by `test_a_second_return_on_a_day_keeps_the_latest_text`, but wording is below the floor).
2. `src/aiportal/newsroom.py:130`: `len(rested) > 1` guard in `unused_prompts` (covered by `test_yesterdays_prompt_is_not_offered_again`).

## Open questions
1. **Where the suite is weakest**: Your guess is partly right — the weakest spots are `settle()`'s direct invariants (`count(DISTINCT family)`, `pending` in `unsettled`) and exact `<=`/`>=` time boundaries, rather than `run_once` orchestration (which has thorough kill/recovery coverage via `test_a_kill_at_any_commit_is_recovered`).
2. **Multi-firing behaviour**: Line-by-line mutant survival is useful for unit invariants, but it does not pin week-long behaviour such as prompt rotation under alternating published/returned editions or repeated `cap_reached`/`gateway_closed` streaks across DST boundaries. `test_a_prompt_that_keeps_being_returned_does_not_block_the_bank` is the closest multi-day test.
3. **Test that gives false comfort**: `test_closed_gateway_never_settles_a_matchup_early` only has one entry delivered (`one_entry`), so it passes even if `settle()` ignores `pending` slots when `families >= 2`.
4. **Not examined / could not judge**: Tests were not executed (read-only audit); all four findings are `evidence: reasoned`. `tests/test_newsroom.py` lines 109–212, 397–500, 697–800, 998–1060 were truncated in stdout previews; `tests/test_cli.py` lines 117–134, 353–382 were truncated earlier.

## Findings JSON

```json
[
  {
    "seat": "Mechanism Gamer",
    "id": "TA-1",
    "file": "src/aiportal/newsroom.py",
    "line": 417,
    "quoted_line": "            \"SELECT count(*), count(DISTINCT family) FROM entry WHERE matchup_id = ?\", (row[\"id\"],)",
    "claim-type": "defect",
    "evidence": "reasoned",
    "missing_test": "test_settle_refuses_two_entries_of_the_same_family: inserts two entries with the same family for an open matchup and asserts settle() returns 'returned' past the deadline and 'open' before it.",
    "severity": "debt",
    "detail": "Changing count(DISTINCT family) to count(*) leaves the suite green because other guards prevent duplicate families in normal runs."
  },
  {
    "seat": "State Corruptor",
    "id": "TA-2",
    "file": "src/aiportal/newsroom.py",
    "line": 421,
    "quoted_line": "            \"SELECT 1 FROM assignment WHERE state IN ('pending', 'waiting') AND id IN\"",
    "claim-type": "defect",
    "evidence": "reasoned",
    "missing_test": "test_pending_slot_keeps_matchup_open_with_two_entries: delivers two entries, leaves a third assignment in state 'pending' before the deadline, and asserts settle() returns 'open'.",
    "severity": "debt",
    "detail": "Changing IN ('pending', 'waiting') to = 'waiting' survives because the waiting test covers only 'waiting' and the closed-gateway test has only one entry."
  },
  {
    "seat": "Time Keeper",
    "id": "TA-3",
    "file": "src/aiportal/newsroom.py",
    "line": 357,
    "quoted_line": "        if reply.retry_at <= min(limit, from_db(row[\"deadline_at\"])): ",
    "claim-type": "defect",
    "evidence": "reasoned",
    "missing_test": "test_refusal_at_exact_retry_limit_waits: refuses with retry_at exactly 15 minutes ahead (and at exact deadline_at) and asserts commission() returns 'waiting'.",
    "severity": "debt",
    "detail": "Changing <= to < survives because existing tests use 10m (waits), 16m (fails), and 185m (fails)."
  },
  {
    "seat": "Time Keeper",
    "id": "TA-4",
    "file": "src/aiportal/newsroom.py",
    "line": 425,
    "quoted_line": "        past_deadline = now >= from_db(row[\"deadline_at\"])",
    "claim-type": "defect",
    "evidence": "reasoned",
    "missing_test": "test_settle_at_exact_deadline: sets clock equal to deadline_at with an unsettled assignment and asserts settle() closes the matchup ('published' with 2+ families, else 'returned').",
    "severity": "debt",
    "detail": "Changing >= to > survives because existing deadline tests advance past deadline_at."
  }
]
```

[VERIFIED: .clavity/seams/n1-test-audit.md, src/aiportal/newsroom.py:1-535, src/aiportal/cli.py:1-109,128-327, tests/test_newsroom.py:1-108,213-396,501-696,801-997,1061-1160, tests/test_cli.py:1-116,135-352,383-487, tests/test_checks.py:1-178, tests/test_roster.py:1-182]

End of the N1 test audit brief 7c41e9d2.

[VERDICT: GAPS FOUND]
