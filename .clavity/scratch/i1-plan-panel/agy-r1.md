# Panel review, round 1: plan I1 (interviews, the newsroom side)

Artifact: `docs/superpowers/plans/2026-12-25-aiportal-i1-interviews-newsroom.md` (at HEAD `83d4fd8`, citations in plan taken at `b91ae79`).

## Axiom Breaker

No new findings. Walking `owing`, `interview_group` (forward-only), and `interview_try` (`week < ?` excludes the current week's `not_ready` rows; deleted when an interview starts later in the week) across a changing roster and a year of weeks matches spec 6.2. `state = 'published'` with `withdrawn_at` set still counts as done. `work_interview` checks "every answer accepted" (step 2) before `calls_used >= interview_max_calls` (step 4), so call #14 can publish both immediately and after a kill. `INTERVIEW_INSTRUCTIONS` matches `scripts/interview_trial.py:28-34` verbatim.

## Cascade Analyst

No new findings. `work_interview` runs after the edition's work in `run_once`, makes at most one call (`interview_timeout_s = 240`), and Task 8 ensures a missing or bad `interview.toml` runs with `interview=None` rather than blocking the daily matchup. Step 3 (`now >= deadline_at`) precedes step 5 (`wait_until`), so a refusal retry time past the deadline still fails the interview at the deadline and cannot leave it open forever.

## State Corruptor

No new findings. All CHECK constraints and partial unique indexes on `interview`, `interview_answer`, `question_suggestion`, `interview_try`, and `interview_group` hold for every row state the plan writes. `_upgrade_from_1` returning at version `>= 2` and `_prepare` accepting `(1, 2, SCHEMA_VERSION)` handles `1 -> 2 -> 3` and concurrent openers cleanly under `BEGIN IMMEDIATE` and `_retry_while_locked`. `close_interrupted` (`src/aiportal/newsroom.py:393-403`) leaves `calls_used` and `reasks` unchanged as specified.

## Protocol Pedant

No new findings. `config/interview.toml`'s `[[groups]]` / `[[groups.questions]]` layout works with the private schema dataclass passed to `read_settings` (`src/aiportal/newsroom_config.py:54-73`). DDL checks and indexes are valid SQLite. Command outputs and refusal messages in Task 7 are fully specified.

## Literal Implementer

### Finding 1: Stale `path:line` citations in plan
- **Seat:** Literal Implementer
- **Task/section:** Tasks 1, 6, 7, 8
- **Paths:**
  - `src/aiportal/db.py`: `_prepare` is `198-209` (plan says `191-203` at line 68); `_upgrade_from_1` is `182-195` (plan says `174-188` at line 158); `open_db_readonly` is `226-235` (plan says `:273` at line 503, which is `@contextmanager def transaction`).
  - `src/aiportal/cli.py`: `settings = load_settings()` is `372` (plan says `368` at line 531); `_status_of_database` is `230-282` (plan says `228-281` at line 540); `_newsroom_status` is `285-343` (plan says `284-345` at line 540).
  - `src/aiportal/roster.py`: `authorship_ok` is `114` (plan says `113` at line 412).
- **What goes wrong:** An implementer jumping to `:273` in `db.py` lands on `transaction`, not `open_db_readonly`; the other offsets are off by 1–8 lines.
- **Severity:** minor

### Finding 2: Task 1 Step 1 omits three pinned assertion lines
- **Seat:** Literal Implementer
- **Task/section:** Task 1, Step 1 (plan line 153)
- **Paths:** `tests/test_db.py:216`, `tests/test_db.py:314`, `tests/test_cli.py:509`
- **What goes wrong:** Step 1 lists `:212` and `:311` in `tests/test_db.py` and `:503` in `tests/test_cli.py` to change the unknown version from 3 to 4, but omits the assertion lines immediately below (`"has schema version 3; this program knows 2"`). They must also be updated to `"has schema version 4; this program knows 3"`.
- **Severity:** minor

## Mechanism Gamer

### Finding 3: Task 4 English oracle check accepts truncated questions
- **Seat:** Mechanism Gamer
- **Task/section:** Task 4, Step 4 (plan line 329)
- **Path:** `docs/superpowers/plans/2026-12-25-aiportal-i1-interviews-newsroom.md:329`
- **What goes wrong:** `f"- {q['id']}. {q['text']}" not in appendix` is a substring test. A question whose text was accidentally truncated (e.g., missing the final clause or question mark) is still a substring of the appendix line and passes `not in appendix`.
- **Severity:** minor (compare each line stripped of the trailing `` (`asks_for_questions`)`` marker by equality instead of substring).

## Resource Vampire

No new findings. Worst-case firing time (16 matchup calls × 180s = 48 min + 1 interview call × 240s = 4 min = 52 min, plus model lists) fits comfortably inside `TimeoutStartSec=70min`. Table growth is negligible (~1 `interview`, 6 `interview_answer`, and 6–14 `attempt` rows per week).
