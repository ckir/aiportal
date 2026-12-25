# N1 plan - panel round 4 (review peer)

Artifact: `docs/superpowers/plans/2026-12-24-aiportal-n1-prompt-matchup-newsroom.md` (commit `7fad57a`).
Verdict: `PANEL VERDICT: CLEAN`

## Test Oracle Auditor

Audited all 97 listed tests across all 7 tasks:
- Task 1: 14 tests (`tests/test_db.py`: 12; `tests/test_settings.py`: 2)
- Task 2: 4 tests (`tests/test_newsroom_config.py`)
- Task 3: 10 tests (`tests/test_checks.py`: 7; `tests/test_roster.py`: 3)
- Task 4: 10 tests (`tests/test_chief.py`)
- Task 5: 33 tests (`tests/test_newsroom.py`)
- Task 6: 20 tests (`tests/test_newsroom.py`)
- Task 7: 6 tests (`tests/test_cli.py`)

For every test: (i) a concrete input or state breaks it if the behaviour is wrong; (ii) the expected value follows from that task's Interfaces block with no contradiction across tasks; (iii) unfixed time of day, day of year, environment variables, test order, and machine time zone are controlled by `tmp_path`, the settable clock in `newsroom`, `cli._now` in Task 7, and the three `monkeypatch.delenv` additions in `isolated_settings`.

no new findings

## Scope Checker

Checked every task's **Files** list against its Steps and Interfaces:
- Task 1: creates `src/aiportal/db.py`, modifies `src/aiportal/settings.py`, tests `tests/test_db.py` and `tests/test_settings.py`. Exact match.
- Task 2: creates `config/newsroom.toml`, `config/prompts.toml`, `src/aiportal/newsroom_config.py`, modifies `src/aiportal/settings.py`, tests `tests/test_newsroom_config.py`. Exact match.
- Task 3: modifies `src/aiportal/checks.py`, `src/aiportal/roster.py`, `config/roster.toml`, tests `tests/test_checks.py` and `tests/test_roster.py`. Exact match.
- Task 4: creates `src/aiportal/chief.py`, modifies `src/aiportal/checker.py`, tests `tests/test_chief.py` (`tests/test_checker.py` is run unchanged). Exact match.
- Task 5: creates `src/aiportal/newsroom.py`, tests `tests/test_newsroom.py`. Exact match.
- Task 6: modifies `src/aiportal/newsroom.py`, tests `tests/test_newsroom.py`. Exact match.
- Task 7: modifies `src/aiportal/cli.py`, creates `ops/dev/aiportal-newsroom.service` and `ops/dev/aiportal-newsroom.timer`, tests `tests/test_cli.py`. Steps 6-7 are controller runs outside the implementer's edit scope. Exact match.

no new findings

## Axiom Breaker

no new findings

## Cascade Analyst

no new findings

## Discarded below floor

1. In Task 7 Step 1 (`line 338`), `isolated_settings` clears `AIPORTAL_DB_FILE`, `AIPORTAL_NEWSROOM_FILE`, and `AIPORTAL_PROMPTS_FILE`, while the `newsroom` fixture in Task 5 relies on the committed config files directly and doesn't mention `isolated_settings` — harmless because it passes paths/objects explicitly rather than calling `load_settings`.
2. In Task 6 Step 1 (`line 311`), `test_not_before_is_read_in_the_owners_zone` hardcodes December UTC+2 offsets (`03:59:00Z` / `04:00:00Z`), which is exact for the fixed December 2026 date it uses; it only differs in summer (EEST, UTC+3).

## Open questions

1. **Europe/Athens DST:** `test_not_before_is_read_in_the_owners_zone` (line 311) states:
   > `def test_not_before_is_read_in_the_owners_zone(newsroom, g)   # shipped config (06:00): at 2026-12-25T03:59:00Z nothing starts; at 04:00:00Z an edition starts (Athens is two hours ahead of UTC in December)`
   Those stated UTC times would be one hour off in summer (EEST, UTC+3, where 06:00 local is 03:00Z), but the test pins a December date (`2026-12-25`), so it is accurate as written.
2. **Flaky test risk:** None of the 97 listed tests depend on wall-clock time, randomness, network, or test order once `cli._now` and `newsroom.clock` are pinned as specified.
3. **Tasks not audited one by one:** None — all 97 listed tests across Tasks 1–7 were checked.
