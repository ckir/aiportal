# Interviews, plan I1: the newsroom side — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The newsroom makes one signed six-question interview a week with one roster model, stores it, and gives the owner commands to read it, take it down and read the suggested questions. Nothing is shown on the site (that is plan I2).

**Architecture:** A new module `interview.py` holds the weekly scheduling and the one-call-per-firing conversation; `run_once` calls it after the edition's work. Questions and interview settings live in `config/interview.toml` with their own loader. The database moves to schema version 3 (five new tables, two new `attempt` columns); the front desk needs no change to accept it, because `open_db_frontdesk` accepts `SCHEMA_VERSION` (`src/aiportal/db.py:251`).

**Tech Stack:** Python 3.14, `uv`, pytest, ruff, SQLite (WAL). No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md` (sections 6.1 to 6.5, 6.7, 6.8, 9). Measurement: `docs/measurements/2026-12-25-interview-trial.md`.

**Base:** branch `i1-interviews`. Every `path:line` below was read at commit `b91ae79`.

## Global Constraints

- The gateway access key is never written to a log, an exception message, a measurement file, terminal output or a commit.
- Implementers and reviewers make no call to the real gateway (127.0.0.1:31415) and never touch `~/.local/share/aiportal` or `~/.config/aiportal`. Tests use the stand-in gateway (`tests/conftest.py:37`). Only the controller runs Task 9.
- Never run `aiportal newsroom-run` or `aiportal db-upgrade` from this branch without BOTH `AIPORTAL_DB_FILE` and `AIPORTAL_DATA_DIR` set to scratch paths: the live database is at version 2 and must stay there until the owner orders the rollout.
- Test gate, as the repository uses it: `uv run pytest -q` (today: `948 passed`) and no new `uv run ruff check .` finding in a file the task touches (the tree as a whole had 96 findings before this plan, 70 of them in `tests/test_frontdesk_pages.py`; that is recorded debt, not this plan's to fix). No stricter flags.
- No gateway call inside a database transaction (`src/aiportal/newsroom.py:3`): each call sits between two short ones.
- Model text is passed through `_clean` (`src/aiportal/newsroom.py:49`) before it is stored.
- Interview attempts have `purpose = 'interview'`, a null `assignment_id` and a null `edition_id`.
- Spec values, verbatim (plus `interviews_enabled = true`, decision 8): `interview_weekday = "sunday"`, `interview_tries = 2`, `interview_deadline_hours = 72`, `interview_max_tokens = 8000`, `interview_timeout_s = 240`, `interview_min_words = 80`, `interview_max_words = 600`, `interview_max_calls = 14`, `interview_refusal_wait_minutes = 60`.
- The instruction text sent to the model is the one the trial measured, verbatim (Task 5).
- Commit after each task; do not push.

## Decisions made here (the owner may overrule each)

1. **A model must have `upstream_ids` to be interviewed**, as for matchups (`src/aiportal/newsroom.py:104`): without them authorship cannot be checked.
2. **A firing may start an interview at any local time at or past the newsroom's `not_before`**, on any day of the interview week (the spec's "past the `not_before` hour on its day", read the way `_may_start` reads it, `src/aiportal/newsroom.py:509-510`).
3. **A timeout or an error is asked again at the next firing** and counts as a call; only a refusal waits `interview_refusal_wait_minutes` or to the named retry time.
4. **Two commands the spec does not name: `aiportal interviews` and `aiportal interview-show <id>`.** Under the two-plan split nothing is shown on the site after this plan, so without them the owner could read an interview only with `sqlite3`.
5. **Failure reasons** stored with a failed interview: `deadline`, `checks`, `calls`, `left_roster`.
6. **The settings file uses the key `groups`** (`[[groups]]`, `[[groups.questions]]`), so that the existing `read_settings` (`src/aiportal/newsroom_config.py:54`) can check it.
7. **The newsroom unit's start limit goes to 70 minutes** (spec 6.3).
8. **A switch, `interviews_enabled`, in `config/interview.toml`** (shipped: `true`). When false no interview is started; an open one is still continued to its end. The spec has no off switch, and `read_settings` refuses a number below 1, so there would be no way to pause interviews short of editing the roster. The existing command tests also need it: without it every `newsroom-run` in them would start an interview.
9. **Greek group titles are stored as the owner's file has them** (upper case, without the number). Putting them in sentence case would mean adding accents, which is writing Greek, not copying it; plan I2 decides how they are shown.

## Every reader of `attempt`, and what interview rows do to it

| Where | Query | Effect of interview rows | Pinned by |
|---|---|---|---|
| `src/aiportal/newsroom.py:88` (`_rank`) | `purpose = 'answer'` | none | Task 6 test `test_interview_attempts_do_not_change_the_matchup_order` |
| `src/aiportal/newsroom.py:398` (`close_interrupted`, assignments) | by `assignment_id` | none (null) | Task 6 test `test_a_killed_interview_call_is_closed_and_counts_as_a_call_only` |
| `src/aiportal/newsroom.py:401` (`close_interrupted`, attempts) | `outcome IS NULL` | closed as `["interrupted"]`: intended | same test |
| `src/aiportal/newsroom.py:537` (`run_once` calls) | `id > ?` | counted: intended (spec 6.3) | Task 6 test `test_the_firing_counts_the_interview_call` |
| `src/aiportal/frontdesk/store.py:142` (`attempts_by_editor`) | inner join on `assignment` | none: intended (spec 6.7) | Task 6 test `test_interview_attempts_are_not_in_the_reliability_figures` |
| `src/aiportal/cli.py:276` (status, last edition) | `edition_id = ?` | none (null) | Task 8 status test |
| `src/aiportal/cli.py:308` (answered in 24 hours) | `purpose = 'answer'` | none | unchanged |
| `src/aiportal/cli.py:313` (last routed via) | newest row | may show an interview's route: intended | unchanged |

## Review Focus

Each line has its test in the task named.

1. **The model answers question 36 with a numbered list.** The answer is still accepted (no check forbids a list) and is stored whole as a suggestion. Task 6, `test_a_list_answer_to_the_questions_question_is_stored_whole`.
2. **The interview's first call is refused because the matchup's calls came just before it.** The interview waits and is not failed; the refused call is not counted. Task 6, `test_a_refused_first_call_waits_and_costs_nothing`.
3. **A model spends all its tokens thinking twice on one question** (`not_finished` twice). The interview fails with reason `checks`, the model gets one failed try, and nothing is published. Task 6, `test_a_second_failed_check_on_one_question_fails_the_interview`.
4. **The owner edits `config/interview.toml` while an interview is open.** The open interview keeps the questions it started with. Task 6, `test_an_open_interview_keeps_its_questions_when_the_file_changes`.
5. **The machine is off for a whole interview week.** No try is recorded for anyone and no second interview is made the week after to catch up. Task 5, `test_a_missed_week_records_nothing`.

---

### Task 1: Schema version 3

**Files:**
- Modify: `src/aiportal/db.py` (`SCHEMA_VERSION` at line 10, `_SCHEMA` at 18-126, `_prepare` at 198-209)
- Modify: `tests/test_db.py`, `tests/test_cli.py` (the lines that pin version 2, listed in Step 1)

**Interfaces:**
- Produces: the tables below, exactly. Plan I2 and Tasks 5 to 8 read them.

```sql
CREATE TABLE interview (
    id INTEGER PRIMARY KEY,
    week TEXT NOT NULL UNIQUE,            -- first day of the interview week, local, "2027-01-03"
    group_id TEXT NOT NULL,
    group_title TEXT NOT NULL,
    group_title_el TEXT NOT NULL,
    editor_id TEXT NOT NULL,
    display_name TEXT NOT NULL,
    maker TEXT NOT NULL,
    family TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('open', 'published', 'failed')),
    started_at TEXT NOT NULL,
    deadline_at TEXT NOT NULL,
    wait_until TEXT,                      -- no call before this, after a refusal
    published_at TEXT,
    withdrawn_at TEXT,
    failed_reason TEXT,
    calls_used INTEGER NOT NULL DEFAULT 0,
    CHECK ((state = 'published') = (published_at IS NOT NULL)),
    CHECK ((state = 'failed') = (failed_reason IS NOT NULL)),
    CHECK (withdrawn_at IS NULL OR state = 'published')
);
CREATE UNIQUE INDEX interview_one_open ON interview (state) WHERE state = 'open';
CREATE UNIQUE INDEX interview_published_once ON interview (editor_id, group_id) WHERE state = 'published';

CREATE TABLE interview_answer (
    id INTEGER PRIMARY KEY,
    interview_id INTEGER NOT NULL REFERENCES interview,
    position INTEGER NOT NULL,            -- from 1
    question_id TEXT NOT NULL,
    question TEXT NOT NULL,
    question_el TEXT NOT NULL,
    asks_for_questions INTEGER NOT NULL CHECK (asks_for_questions IN (0, 1)),
    text TEXT,                            -- null until accepted
    routed_via TEXT,
    accepted_at TEXT,
    reasks INTEGER NOT NULL DEFAULT 0,
    CHECK ((text IS NULL) = (accepted_at IS NULL))
);
CREATE UNIQUE INDEX interview_answer_position ON interview_answer (interview_id, position);

CREATE TABLE question_suggestion (
    id INTEGER PRIMARY KEY,
    interview_id INTEGER NOT NULL REFERENCES interview,
    question_id TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    handled_at TEXT
);
CREATE UNIQUE INDEX question_suggestion_once ON question_suggestion (interview_id, question_id);

CREATE TABLE interview_try (
    id INTEGER PRIMARY KEY,
    editor_id TEXT NOT NULL,
    group_id TEXT NOT NULL,
    week TEXT NOT NULL,
    reason TEXT NOT NULL CHECK (reason IN ('failed', 'not_ready')),
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX interview_try_once ON interview_try (editor_id, group_id, week);

CREATE TABLE interview_group (
    group_id TEXT PRIMARY KEY,
    passed_at TEXT NOT NULL
);

ALTER TABLE attempt ADD COLUMN interview_id INTEGER REFERENCES interview;
ALTER TABLE attempt ADD COLUMN position INTEGER;
```

In `_SCHEMA` the tables are written with `IF NOT EXISTS` like their neighbours and the two columns sit inside `CREATE TABLE attempt`, after `accepted`.

- [ ] **Step 1: Write the failing tests** in `tests/test_db.py`:
  - `test_a_version_2_file_is_upgraded_and_keeps_its_rows`: build a version 2 file by running today's `_SCHEMA` text, kept verbatim in the test module as `_SCHEMA_V2` (as `tests/test_db.py:24` keeps version 1), insert one edition and one attempt, open with `open_db`; assert `user_version == 3`, both rows still there, `SELECT interview_id, position FROM attempt` gives `(None, None)`.
  - `test_an_upgrade_from_2_that_cannot_finish_leaves_version_2`: a version 2 file that already has a table named `interview`; `open_db` raises `DatabaseError` matching `"cannot be moved to schema version 3"`, and the file still says 2.
  - `test_a_version_1_file_goes_through_2_to_3`: the version 1 fixture opens at 3.
  - extend `test_an_upgraded_file_and_a_new_file_have_the_same_schema` (line 486) to compare a file upgraded from 1, one upgraded from 2 and a new one.
  - `test_only_one_interview_may_be_open`, `test_a_model_has_one_published_interview_per_group`, `test_only_a_published_interview_can_be_withdrawn`, `test_a_failed_interview_needs_a_reason`, `test_one_try_per_editor_group_and_week`: each inserts the offending row and expects `sqlite3.IntegrityError`.
  - Change the pinned numbers: `tests/test_db.py:197` (`== SCHEMA_VERSION == 3`), `:212` and `:311` (unknown version becomes 4) with their messages at `:216` and `:314` (`"has schema version 4; this program knows 3"`), `:348`, `:377`, `:531` (end at 3), `:439` (`knows 3`), `:460` (`"has schema version 1; this program knows 3"`); `tests/test_cli.py:503` (unknown becomes 4) with its message at `:509`, `:521` and `:524` (version 3). Lines 359-362 and `tests/test_cli.py:541` keep their numbers: a failed first step still leaves version 1 and still says "schema version 2".
  - `test_frontdesk_open_refuses_version_2`: a version 2 file is refused by `open_db_frontdesk` with `"has schema version 2; this program knows 3"`.

- [ ] **Step 2: Run** `uv run pytest tests/test_db.py tests/test_cli.py -q`. Expected: the new and changed tests fail.

- [ ] **Step 3: Implement.** `SCHEMA_VERSION = 3`; add the tables to `_SCHEMA`; add `_UPGRADE_FROM_2` (a tuple of single statements, the DDL above without `IF NOT EXISTS`) and `_upgrade_from_2(connection, path)` shaped like `_upgrade_from_1` (`src/aiportal/db.py:182-195`): returns when the version is already 3, sets `PRAGMA user_version = 3` as a literal, raises `DatabaseError("database {path} cannot be moved to schema version 3: {error}")`. `_upgrade_from_1` now returns when the version is 2 **or more**. `_prepare` accepts versions 1, 2 and `SCHEMA_VERSION`; a version 1 file runs both steps, a version 2 file the second.

- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass (948 plus the new tests), none failed.

- [ ] **Step 5: Commit** `git add src/aiportal/db.py tests/test_db.py tests/test_cli.py && git commit -m "Schema version 3: interviews"`.

### Task 2: The roster flag and the settings path

**Files:**
- Modify: `src/aiportal/roster.py` (`Editor` at 16-24, `load_roster` at 50-111)
- Modify: `src/aiportal/settings.py` (`Settings` at 16-26, `load_settings` at 28-47)
- Modify: `tests/conftest.py` (`FROZEN_ENV` at 14-18), `tests/test_roster.py`, `tests/test_settings.py`

**Interfaces:**
- Produces: `Editor.interviews: bool = True`; `Settings.interview_file: Path` (variable `AIPORTAL_INTERVIEW_FILE`, default `config/interview.toml` beside the roster); `FROZEN_ENV["AIPORTAL_INTERVIEW_FILE"] = str(_DATA / "interview.toml")`.

- [ ] **Step 1: Write the failing tests.**
  - `tests/test_roster.py`: `test_interviews_defaults_to_true`; `test_interviews_false_is_read`; `test_interviews_must_be_true_or_false` (the values `"no"`, `0`, `1` each raise `RosterError` matching `"interviews must be true or false"`).
  - `tests/test_settings.py`: add `("interview_file", "interview.toml")` to the list at line 97 and `("interview_file", "AIPORTAL_INTERVIEW_FILE")` to the list at line 105.

- [ ] **Step 2: Run** `uv run pytest tests/test_roster.py tests/test_settings.py -q`. Expected: the new cases fail.

- [ ] **Step 3: Implement.** In `load_roster`, read `interviews=table.get("interviews", True)` and refuse with `type(value) is not bool`. Add the settings field after `frontdesk_file`. Add the `FROZEN_ENV` line (the file itself arrives in Task 3).

- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.

- [ ] **Step 5: Commit** `git commit -m "Roster flag and settings path for interviews"` with the five files.

### Task 3: The interview settings loader

**Files:**
- Create: `src/aiportal/interview_config.py`, `tests/test_interview_config.py`, `tests/data/interview.toml`

**Interfaces:**
- Consumes: `read_settings`, `ConfigError` (`src/aiportal/newsroom_config.py:17`, `:54`).
- Produces:

```python
@dataclass(frozen=True)
class Question:
    id: str
    text: str
    text_el: str
    asks_for_questions: bool = False

@dataclass(frozen=True)
class Group:
    id: str
    title: str
    title_el: str
    questions: tuple[Question, ...]

@dataclass(frozen=True)
class InterviewConfig:
    interview_weekday: int            # 0 is Monday, 6 is Sunday, as date.weekday()
    interview_tries: int
    interview_deadline_hours: int
    interview_max_tokens: int
    interview_timeout_s: int
    interview_min_words: int
    interview_max_words: int
    interview_max_calls: int
    interview_refusal_wait_minutes: int
    interviews_enabled: bool
    groups: tuple[Group, ...]

def load_interview_config(path: Path) -> InterviewConfig: ...
```

`interview_weekday` is annotated `int` in the dataclass but is a string in the file; so that `read_settings` does not refuse it, the loader reads the file with a private schema dataclass whose `interview_weekday` field is typed `str` and whose `groups` is typed `tuple`, then builds `InterviewConfig`.

`tests/data/interview.toml` (frozen; the tests are written against it):

```toml
interview_weekday = "sunday"
interview_tries = 2
interview_deadline_hours = 72
interview_max_tokens = 8000
interview_timeout_s = 240
interview_min_words = 80
interview_max_words = 600
interview_max_calls = 5
interview_refusal_wait_minutes = 60
interviews_enabled = true

[[groups]]
id = "existence"
title = "On its existence"
title_el = "ΓΙΑ ΤΗΝ ΥΠΑΡΞΗ ΤΟΥ"

[[groups.questions]]
id = "q01"
text = "First question?"
text_el = "Πρώτη ερώτηση;"

[[groups.questions]]
id = "q02"
text = "Second question?"
text_el = "Δεύτερη ερώτηση;"

[[groups]]
id = "future"
title = "On the future and desire"
title_el = "ΓΙΑ ΤΟ ΜΕΛΛΟΝ"

[[groups.questions]]
id = "q03"
text = "What did I not ask you?"
text_el = "Τι δεν σε ρώτησα;"
asks_for_questions = true
```

- [ ] **Step 1: Write the failing tests** in `tests/test_interview_config.py`. Each bad file is the frozen file with one change, written to `tmp_path`; each expects `ConfigError` whose message ends as given:
  - `test_the_frozen_file_loads`: weekday `6`, two groups, ids `["q01", "q02"]` and `["q03"]`, only `q03` asks for questions, `interview_max_calls == 5`.
  - weekday `"sunnday"` → `interview_weekday must be a day of the week in English, lower case`; weekday `6` → the same.
  - `interview_min_words = 600` → `interview_min_words must be below interview_max_words`.
  - `interview_max_calls = 0` → `interview_max_calls must be a whole number, 1 or more` (from `read_settings`).
  - a missing key and an unknown top-level key → `is missing`, `is not a known key`.
  - no groups → `groups must be a non-empty list of tables`.
  - a group without questions → `the group 'existence' has no questions`.
  - an unknown key in a group or a question → `... is not a known key of a group` / `of a question`.
  - a blank or non-string `id`, `title`, `title_el`, `text`, `text_el` → `is missing, blank or not a string`.
  - a group id not matching `[a-z0-9-]+`, a question id not matching `q[0-9]{2,}` → `is not a valid id`.
  - a duplicate group id; a duplicate question id across groups → `duplicate id`.
  - `asks_for_questions = "yes"` → `asks_for_questions must be true or false`; `interviews_enabled = 1` → `interviews_enabled must be true or false`.
  - a question text longer than 500 characters (either language) → `is longer than 500 characters`.
  - a text with a control character other than none (for example `"\u0007"`) → `holds a character that cannot be printed`.

- [ ] **Step 2: Run** `uv run pytest tests/test_interview_config.py -q`. Expected: fails on import.

- [ ] **Step 3: Implement `load_interview_config`.** Day names: `("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")`. Printable means `str.isprintable()` is true for the whole text.

- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.

- [ ] **Step 5: Commit** `git commit -m "Load the interview settings and questions"` with the three files.

### Task 4: The shipped questions file

**Files:**
- Create: `config/interview.toml`
- Modify: `tests/test_interview_config.py`

**Interfaces:**
- Consumes: `load_interview_config` (Task 3).
- Produces: the shipped file: the ten settings with the values in Global Constraints, then six groups in this order with these ids and titles, each with six questions, ids `q01` to `q36` in order; only `q36` has `asks_for_questions = true`.

| id | title (spec appendix) | title_el |
|---|---|---|
| `existence` | On its existence | heading 1 of `docs/Questions.txt` |
| `memory` | On memory and continuity | heading 2 |
| `truth` | On truth and error | heading 3 |
| `creation` | On creation | heading 4 |
| `people` | On its relationship with people | heading 5 |
| `future` | On the future and desire | heading 6 |

A Greek title is the heading's line without its leading number, full stop and space, otherwise unchanged (upper case). **The appendix of the spec (from the line `## Appendix: the questions in English`) is the oracle for every English title and question; `docs/Questions.txt` is the oracle for every Greek one.** Copy, do not translate and do not correct. A Greek question that is wrapped over several lines in `docs/Questions.txt` becomes one line, joined with single spaces. If a heading or question cannot be matched one to one between the two sources, STOP and report it.

- [ ] **Step 1: Write the failing test** `test_the_shipped_file_holds_the_owners_questions`: `load_interview_config(load_settings({}).interview_file)` gives six groups with the ids above, 36 questions with ids `q01`..`q36` in order, exactly one question asking for questions and it is `q36`, the nine values of Global Constraints (weekday 6), `interviews_enabled` true, and every `text_el` and `title_el`, with all runs of whitespace made one space, occurs in `docs/Questions.txt` treated the same way.

- [ ] **Step 2: Run it.** Expected: fails, no such file.

- [ ] **Step 3: Write `config/interview.toml`**, with a comment header in the manner of `config/newsroom.toml:1-2` saying that ids are permanent, that a question's wording may be corrected, and that new questions go into a new group at the end.

- [ ] **Step 4: Check the English against the oracle** and run the tests:

```bash
uv run python - <<'EOF'
import re, tomllib
spec = open("docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md", encoding="utf-8").read()
appendix = spec[spec.index("## Appendix: the questions in English"):]
config = tomllib.load(open("config/interview.toml", "rb"))
lines = {line.removesuffix(" (`asks_for_questions`)") for line in appendix.splitlines()}
missing = [q["id"] for g in config["groups"] for q in g["questions"] if f"- {q['id']}. {q['text']}" not in lines]
missing += [g["id"] for g in config["groups"] if not any(l.endswith(f". {g['title']}** (`{g['id']}`)") for l in lines)]
print("not in the appendix:", missing or "none")
EOF
uv run pytest -q
```

Expected: `not in the appendix: none`; all tests pass.

- [ ] **Step 5: Commit** `git commit -m "The owner's 36 interview questions"` with the two files.

### Task 5: Who is interviewed, and when

**Files:**
- Create: `src/aiportal/interview.py`, `tests/test_interview.py`, `tests/newsroom_data.py`
- Modify: `src/aiportal/newsroom.py` (`Newsroom` at 40-46), `tests/test_newsroom.py` (its helpers at lines 33-143 move out; no test changes)

**Interfaces:**
- Consumes: `InterviewConfig`, `Group` (Task 3); `Editor.interviews` (Task 2); the tables (Task 1); `Newsroom`, `_write_note`, `_on_duty` (`src/aiportal/newsroom.py:40`, `:54`, `:72`); `transaction`, `to_db`, `from_db`.
- Produces:
  - `Newsroom.interview: InterviewConfig | None = None` (a last field with a default, so every existing construction still works).
  - In `interview.py`:

```python
def week_of(now: datetime, timezone: ZoneInfo, weekday: int) -> str:
    """The first day of the interview week that holds `now`, as a local ISO date."""

def owing(db: sqlite3.Connection, roster: Roster, config: InterviewConfig, group: Group, week: str) -> list[Editor]:
    """Roster order. Reads only."""

def current_group(db: sqlite3.Connection, roster: Roster, config: InterviewConfig, week: str) -> Group | None:
    """The first group, in file order, that is not passed and that somebody owes. Reads only."""

def start_interview(newsroom: Newsroom) -> int | None:
    """Start this week's interview if one is due and a model is ready; its id."""
```

Rules (spec 6.2), in the order `start_interview` applies them:

1. When `interviews_enabled` is false, return None. `local = clock().astimezone(config.timezone)`; when `local.time() < newsroom.config.not_before`, return None.
2. `week = week_of(...)`: `local.date() - timedelta(days=(local.weekday() - interview_weekday) % 7)`.
3. When an `interview` row has that week, or any interview is open, return None.
4. The eligible editors are those on the roster with `interviews` true and non-empty `upstream_ids`. When there is none, write the note kind `interview_nobody_eligible` (text `"no roster model may be interviewed"`) and return None: **no group is ever passed while nobody is eligible**, or switching every model off and on again would use up all the questions. Otherwise walk the groups in file order, skipping those with an `interview_group` row. For each: when `owing(...)` is empty, insert its `interview_group` row (`passed_at` now) and go on; otherwise it is the current group. When no group is left, write the note kind `interview_questions_used_up` (text `"no roster model owes any group"`) and return None.
5. `owing`: editors with `interviews` true and non-empty `upstream_ids`, that have no interview with `state = 'published'` for that group, and fewer than `interview_tries` rows in `interview_try` for that editor and group with `week < ?` (the current week).
6. Ask the gateway who is ready (`_on_duty`). On `GatewayUnreachable`: return None and write nothing.
7. When no owing editor is ready: write the note kind `interview_no_model_ready` (text `"no model that owes the group <group id> is ready"`), and `INSERT OR IGNORE` one `interview_try` row with reason `not_ready` for each owing editor and this week. Return None.
8. The subject: among the ready owing editors, the one whose newest `interview.started_at` (any state) is oldest; never interviewed comes first; ties in roster order.
9. In one transaction: delete this week's `not_ready` rows; insert the `interview` row (`state = 'open'`, `deadline_at = now + interview_deadline_hours`, the editor's `display_name`, `maker`, `family`, the group's two titles) and one `interview_answer` row per question, positions from 1, with both wordings and the flag.

- [ ] **Step 1: Write the failing tests** in `tests/test_interview.py`. Fixture `newsroom`: as `tests/test_newsroom.py:80-93`, plus `interview=load_interview_config(settings.interview_file)`; import `Clock`, `on_duty`, `rows`, `one`, `START` from `test_newsroom` is not possible across test modules without a package, so move those helpers and `check_invariants` to a new `tests/newsroom_data.py` (as `tests/frontdesk_data.py` is) and import them in both. `START` is Friday 2026-12-25 08:00 UTC; Sunday 2026-12-27 is the first day of the next interview week.
  - `test_week_of`: Sunday 2026-12-27 04:00 UTC (06:00 Athens) → `"2026-12-27"`; Saturday 2027-01-02 21:59 UTC → `"2026-12-27"`; Saturday 2027-01-02 22:00 UTC (Sunday 00:00 Athens) → `"2027-01-03"`; with weekday 0, Friday 2026-12-25 → `"2026-12-21"`.
  - `test_an_interview_starts_with_the_first_group_and_its_questions`: two editors ready; one `interview` row, `week == "2026-12-20"` at `START`, group `existence`, both titles, name, maker, family from the roster, deadline 72 hours on, two answer rows with positions 1 and 2, texts null.
  - `test_nothing_starts_before_the_hour`, `test_one_interview_per_week`, `test_nothing_starts_while_one_is_open`, `test_nothing_starts_when_interviews_are_switched_off` (no row, no note, no try, no request to the gateway).
  - `test_the_subject_is_the_one_interviewed_longest_ago`: A interviewed in week 1; in week 2 with A and B ready, B; in week 3 with a third never-interviewed C ready, C.
  - `test_a_model_with_interviews_false_or_without_upstream_ids_is_never_chosen_and_owes_nothing`.
  - `test_a_closed_gateway_records_nothing`: `g.down()`; no interview, no try, no note.
  - `test_no_ready_model_writes_a_note_and_one_try_each_once_a_week`: two firings in one week leave one row per owing editor.
  - `test_a_later_start_in_the_same_week_deletes_the_not_ready_rows`.
  - `test_not_ready_rows_of_this_week_do_not_count_yet`: with one earlier-week row and one of this week, the editor still owes.
  - `test_two_tries_end_a_models_claim_on_a_group`: rows for two earlier weeks; `owing` leaves the editor out.
  - `test_a_group_nobody_owes_is_passed_and_the_next_begins`: every editor has a published interview for `existence`; the start makes an `interview_group` row and an interview for `future`.
  - `test_a_passed_group_is_not_reopened_for_a_newcomer`: with `existence` passed, a roster with one more editor starts `future`.
  - `test_when_nobody_owes_anything_a_note_says_so`.
  - `test_no_group_is_passed_while_no_model_is_eligible`: a roster whose editors all have `interviews` false → note `interview_nobody_eligible`, `interview_group` empty, no request to the gateway; with the flags back on, the next firing starts `existence`. `current_group` on the all-off roster returns None and writes nothing.
  - `test_a_withdrawn_interview_still_counts_as_done`.
  - `test_a_missed_week_records_nothing` (Review Focus 5): an interview in week 1; the clock jumps to week 3; one interview starts for week 3, none for week 2, and `interview_try` is empty.
  - `test_current_group_reads_only`: on a database where the first group is owed by nobody, `current_group` returns the second and `interview_group` stays empty.

- [ ] **Step 2: Run** `uv run pytest tests/test_interview.py -q`. Expected: fails on import.

- [ ] **Step 3: Implement** the four functions and the `Newsroom` field. `interview.py` imports from `newsroom.py`; `newsroom.py` must not import `interview.py` at module level (Task 6 imports it inside `run_once`).

- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.

- [ ] **Step 5: Commit** `git commit -m "Choose the week's interview"`.

### Task 6: The conversation, one call per firing

**Files:**
- Modify: `src/aiportal/interview.py`, `tests/test_interview.py`
- Modify: `src/aiportal/newsroom.py` (`_open_attempt` at 136-143, `run_once` at 518-544)
- Modify: `tests/newsroom_data.py` (`check_invariants`), `tests/test_cli.py:195`, `tests/test_newsroom.py` (lines 803, 946, 1007 and 1014 compare the whole result of `run_once`: each gains `"interview": None`)

**Interfaces:**
- Consumes: Task 5; `check_answer`, `links_in` (`src/aiportal/checks.py:58`, `:30`); `authorship_ok` (`src/aiportal/roster.py:114`); `_close_attempt`, `_clean`.
- Produces:

```python
INTERVIEW_INSTRUCTIONS: str      # below, verbatim

def work_interview(newsroom: Newsroom) -> str | None:
    """Continue the open interview or start this week's; make at most one call.
    The interview's state afterwards ('open', 'published', 'failed'), None when there is none."""
```

  - `_open_attempt(newsroom, editor_id, purpose, assignment_id=None, edition_id=None, *, interview_id=None, position=None)`.
  - `run_once`'s result gains a last key `"interview"`: the value of `work_interview`, or None when `newsroom.interview` is None. The printed line becomes `edition=… matchup=… calls=… note=… interview=…`.

The instruction text is the one the trial measured (`scripts/interview_trial.py`, `INSTRUCTIONS`); it is fixed copy:

```python
INTERVIEW_INSTRUCTIONS = (
    "You are being interviewed for a public website that shows what AI models write. "
    "The interview will be published under your name, so you may say which model you are. "
    "Answer each question in your own voice, in 150 to 400 words of plain prose, "
    "with no headings, no lists and no links. You may refer to what you said earlier. "
    "Answer the question that was asked."
)
```

The messages of a call: the system message, then for each accepted answer in position order a `user` message with the English question and an `assistant` message with the stored answer, then a `user` message with the next English question. The Greek is never sent.

`work_interview`, for the open interview (when none is open: `start_interview`, then go on with the one it made):

1. Editor no longer on the roster, or its `interviews` is false → fail `left_roster`.
2. Every answer accepted → publish.
3. `now >= deadline_at` → fail `deadline`.
4. `calls_used >= interview_max_calls` → fail `calls`.
5. `wait_until` set and `now < wait_until` → return `"open"`.
6. Otherwise one call for the lowest position without text. In one transaction before it: open the attempt (`purpose="interview"`, the interview id and position) and add 1 to `calls_used`. Then `client.complete(editor.id, messages, purpose="interview", max_tokens=interview_max_tokens, timeout_s=interview_timeout_s)`. Then one transaction:
   - `answered`: codes are `["wrong_author"]` when `authorship_ok` fails, else `check_answer(text, finish_reason, (), min_words=…, max_words=…)` plus `"has_link"` when `links_in(text)` is not empty. No codes: store the text, `routed_via_raw` and `accepted_at`; clear `wait_until`; when that was the last answer, publish in the same transaction. Codes and `reasks == 0`: set `reasks = 1`. Codes and `reasks == 1`: fail `checks`.
   - `refused`: take the call back (`calls_used - 1`); `wait_until` = the reply's `retry_at`, or now plus `interview_refusal_wait_minutes` when it has none.
   - `unreachable`: take the call back.
   - `timeout`, `error`: nothing more.
   - In every case close the attempt with `_close_attempt` (codes and `accepted` as for answers; `None` otherwise).
- Publish: `state = 'published'`, `published_at = now`; for each answer whose `asks_for_questions` is 1, insert a `question_suggestion` row with the whole text.
- Fail: `state = 'failed'`, `failed_reason`; `INSERT OR IGNORE` an `interview_try` row (the editor, the group, the interview's week, `failed`); write the note kind `interview_failed` (text `"<editor id> on <group id>: <reason>"`).

`run_once`: after the edition's work (after line 534, before the count at 536), `interview_state = work_interview(newsroom) if newsroom.interview is not None else None`, imported inside the function.

Add to `check_invariants`: a published interview has an answer without text; an interview that is not published has a suggestion; an interview attempt has an assignment or an edition; more calls used than attempts recorded for the interview.

- [ ] **Step 1: Write the failing tests** in `tests/test_interview.py` (answers are given with the stand-in's `g.answer(editor_id, text, routed_via=f"host/up/{editor_id}")`; a firing is `run_once(newsroom)` with the clock moved 15 minutes; so that no edition is made, the tests insert a closed edition for each local day they touch, with a helper `no_edition_today(newsroom)`):
  - `test_two_firings_make_a_two_question_interview`: firing 1 starts and asks q01, firing 2 asks q02 and publishes; the result's `interview` is `"open"` then `"published"`; `published_at` set; both texts stored.
  - `test_each_call_carries_the_conversation_so_far`: capture requests with `g.on_request`; the second call's messages are exactly `[system INTERVIEW_INSTRUCTIONS, user "First question?", assistant <answer 1>, user "Second question?"]`, and no message holds a Greek letter.
  - `test_one_interview_call_per_firing`.
  - `test_a_failed_check_is_asked_again_once`: q01 gets 20 words, then a good answer, then q02 a good answer, over three firings → published, q01's `reasks == 1`, three interview attempts in all, the first with codes `["too_short"]`.
  - `test_a_second_failed_check_on_one_question_fails_the_interview` (Review Focus 3): `finish_reason="length"` twice → `failed`, reason `checks`, one `interview_try` row `failed`, note `interview_failed`, no suggestion.
  - `test_an_answer_with_a_link_or_from_another_model_fails_the_check`: parametrised; codes `["has_link"]`, `["wrong_author"]`.
  - `test_an_answer_may_name_its_model`: an answer holding the editor's display name is accepted.
  - `test_a_refused_first_call_waits_and_costs_nothing` (Review Focus 2): `g.refuse` with a retry time 30 minutes on → `calls_used == 0`, state open; the next firing (15 minutes) makes no call; the one after does.
  - `test_a_refusal_without_a_retry_time_waits_sixty_minutes`.
  - `test_a_timeout_counts_and_is_asked_again_at_the_next_firing`.
  - `test_an_unreachable_call_costs_nothing`: `g.disconnect`.
  - `test_the_call_limit_fails_the_interview`: five timeouts (the frozen limit) → reason `calls`.
  - `test_the_deadline_fails_an_unfinished_interview`: clock 72 hours on → reason `deadline`, even with `wait_until` in the future.
  - `test_an_interview_whose_answers_are_all_in_is_published_at_the_next_firing`: set the last text by hand on an open interview → published, no call made.
  - `test_the_last_allowed_call_may_still_publish`.
  - `test_a_model_that_left_the_roster_fails_its_open_interview`: reason `left_roster`.
  - `test_a_list_answer_to_the_questions_question_is_stored_whole` (Review Focus 1): with `existence` passed, the `future` interview's answer is a numbered list of 100 words → published; one `question_suggestion` whose text equals the answer.
  - `test_an_open_interview_keeps_its_questions_when_the_file_changes` (Review Focus 4): after the start, replace `newsroom.interview` with a config whose first group has other wordings and a third question → the second call asks the stored "Second question?" and the interview publishes with two answers.
  - `test_a_killed_interview_call_is_closed_and_counts_as_a_call_only`: an attempt left with a null outcome → after `run_once` it is `error` with `["interrupted"]`, `calls_used` unchanged, `reasks == 0`, and the question is asked again.
  - `test_interview_attempts_do_not_change_the_matchup_order`: `eligible_editors` gives the same order before and after a failed interview attempt by the first editor.
  - `test_the_firing_counts_the_interview_call`: the result's `calls` is 1 on a firing whose only call is the interview's.
  - `test_interview_attempts_are_not_in_the_reliability_figures`: `attempts_by_editor(db, now)` is `{}` after a published interview.
  - `test_an_open_interview_is_finished_after_interviews_are_switched_off`.
  - `test_without_interview_settings_a_firing_makes_no_interview`: `newsroom.interview is None` → result `interview` is None, no row.
  - `test_surrogates_in_an_answer_are_replaced_before_storing`.
  - `tests/test_cli.py:195` becomes `"edition=1 matchup=published calls=5 note=none interview=none\n"`. The command tests' environment gets its interview file in Task 8; until then `newsroom-run` passes no interview settings, so `interview=none`.

- [ ] **Step 2: Run** `uv run pytest tests/test_interview.py -q`. Expected: the new tests fail.

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run** `uv run pytest -q` and `uv run ruff check .`. Expected: all pass; no new ruff finding in the touched files.

- [ ] **Step 5: Commit** `git commit -m "Hold the interview, one call per firing"`.

### Task 7: The owner's commands

**Files:**
- Create: `src/aiportal/interview_admin.py`, `tests/test_interview_admin.py`
- Modify: `src/aiportal/cli.py` (`main` at 346-386), `tests/test_cli.py`

**Interfaces:**
- Consumes: the tables; `open_db_frontdesk` (`src/aiportal/db.py:238`) for the two writing commands and `open_db_readonly` (`:226`) for the reading ones.
- Produces, in `interview_admin.py` (each returns the lines to print; `ValueError` with the message to print on a refusal):

```python
def list_interviews(db) -> list[str]
def show_interview(db, interview_id: int) -> list[str]
def withdraw(db, interview_id: int, now: datetime) -> str
def restore(db, interview_id: int) -> str
def list_suggestions(db) -> list[str]
def mark_suggestion_done(db, suggestion_id: int, now: datetime) -> str
```

  - Commands: `aiportal interviews`, `aiportal interview-show <id>`, `aiportal interview-withdraw <id>`, `aiportal interview-restore <id>`, `aiportal suggestions`, `aiportal suggestions --done <id>`. None takes the newsroom lock (spec 6.5); each write is one statement.

Output, exactly:
- `interviews`: one line each, newest first: `<id>  <week>  <editor id>  <group id>  <state>` and, when withdrawn, ` withdrawn`; when failed, ` (<reason>)`. None: `no interviews yet`.
- `interview-show`: `Interview <id>: <display name> (<maker>), <group title>, week <week>, <state>`, a blank line, then per question `<position>. <question>`, the answer text or `(no answer yet)`, and a blank line.
- `interview-withdraw`: `interview <id> withdrawn`. Refusals: `no interview <id>`; `interview <id> is not published`; `interview <id> is already withdrawn`.
- `interview-restore`: `interview <id> restored`. Refusals: `no interview <id>`; `interview <id> is not withdrawn`.
- `suggestions`: unhandled first, then handled, each `<id>  <created date>  <editor id>  <new|done>` and, when its interview is withdrawn, `  (interview withdrawn)`, then the text indented by two spaces. None: `no suggestions yet`.
- `suggestions --done`: `suggestion <id> marked done`. Refusals: `no suggestion <id>`; `suggestion <id> is already done`.
- A refusal goes to standard error and the command returns 1. A missing database file prints `no newsroom data yet` and returns 0 for the reading commands, 1 for the writing ones.
- Every piece of model text is printed with characters removed for which `str.isprintable()` is false, except the newline: an answer must not move the cursor or forge a line of this output.

- [ ] **Step 1: Write the failing tests.** `tests/test_interview_admin.py` builds its rows by SQL on an `open_db` file: one test per output form and per refusal above, by exact text; `test_withdraw_then_restore_round_trips`; `test_model_text_cannot_move_the_cursor` (an answer and a suggestion holding `"\x1b[2J"` and `"\r"`: neither character is in the output). `tests/test_cli.py`: `test_interview_withdraw_runs_while_the_newsroom_lock_is_held` (take the lock as `tests/test_cli.py` does for `db-upgrade`, then the command succeeds); `test_interview_commands_without_a_database`.

- [ ] **Step 2: Run** `uv run pytest tests/test_interview_admin.py tests/test_cli.py -q`. Expected: the new tests fail.

- [ ] **Step 3: Implement.** In `cli.py`, add the six parsers (`interview_id`/`--done` as `type=int`) and their branches before the `settings = load_settings()` line at 372; the handlers catch `ValueError` from `interview_admin` only.

- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.

- [ ] **Step 5: Commit** `git commit -m "Commands to read, withdraw and restore interviews and to read suggestions"`.

### Task 8: Wiring, status, unit file and README

**Files:**
- Modify: `src/aiportal/cli.py` (`_newsroom_run` at 165-180, `_status_of_database` at 230-282, `_newsroom_status` at 285-343)
- Modify: `ops/dev/aiportal-newsroom.service` (lines 8-9), `README.md`, `tests/test_cli.py`
- Create: `tests/data/interview-off.toml`

**Interfaces:**
- Consumes: `load_interview_config`, `current_group`, `owing`, `week_of`.
- Produces: `newsroom-run` loads `settings.interview_file` and passes `interview=` to `Newsroom`. **A missing or bad interview file must not stop the daily matchup:** the firing then runs with `interview=None`, the `ConfigError`'s text goes to standard error, the run line is printed as usual (`interview=none`) and the command returns 0. `newsroom-status` in that case prints `interview settings: <the error>` in place of the `next interview:` line and still returns 0. Three more status lines, after `check codes:`:
  - `last interview: none` or `last interview: id=<id> week=<week> model=<editor id> group=<group id> state=<state> answers=<accepted>/<questions> calls=<used>/<interview_max_calls>` and, when failed, ` reason=<reason>`, when withdrawn, ` withdrawn`.
  - `next interview: model=<editor id> group=<group id>` (the editor `start_interview`'s rule 8 would choose among all owing editors, readiness not asked), or `next interview: none (the questions are used up)`, or `next interview: this week's is made` when a row has this week, or `next interview: none (interviews are switched off)` when `interviews_enabled` is false (this one is checked first).
  - `new suggestions: <count of unhandled>`.
  The three interview note kinds appear through the existing notes loop (`src/aiportal/cli.py:236-242`) with no change.

- [ ] **Step 1: Write the failing tests** in `tests/test_cli.py`. First the environment: add `tests/data/interview-off.toml`, the frozen file with `interviews_enabled = false`, and point the command tests' environment at it (in the autouse fixture at `tests/test_cli.py:41`, after its loop over `FROZEN_ENV`), so that every existing `newsroom-run` test keeps its calls and its output but for the added ` interview=none`; the new tests below set `AIPORTAL_INTERVIEW_FILE` to `tests/data/interview.toml` themselves. Every existing status test that compares the whole output (`test_newsroom_status_after_an_edition` at line 232 and the others between lines 227 and 489 that list all lines) gains, after its `check codes:` line, `last interview: none`, `next interview: none (interviews are switched off)` and `new suggestions: 0`. Then the new tests, in the manner of the one at line 232: the three lines on a database with no interview; with an open one (`answers=1/2 calls=1/5`); with a failed one (`reason=checks`); with a published, withdrawn one and one unhandled suggestion; with the switched-off file (`next interview: none (interviews are switched off)`); `test_a_bad_interview_file_does_not_stop_the_matchup` (a full edition is published, exit 0, the error on standard error, the line ends ` interview=none`, no interview row); `test_status_names_a_bad_interview_file`; `test_newsroom_run_prints_the_interview_state`.

- [ ] **Step 2: Run** `uv run pytest tests/test_cli.py -q`. Expected: the new tests fail.

- [ ] **Step 3: Implement.** `_status_of_database` gains the parameters `roster: Roster` and `interview: InterviewConfig | None`; its existing callers in the tests pass them. In the unit file: `TimeoutStartSec=70min` and the comment `# 16 calls of at most 180 seconds is 48 minutes, plus one interview call of at most 240 seconds, plus the model lists`. README: the six commands in the table at lines 76-83; a paragraph on `config/interview.toml` and `AIPORTAL_INTERVIEW_FILE`; "schema version 2" at line 107 becomes 3; a line under Status that interviews are made but not yet shown.

- [ ] **Step 4: Run** `uv run pytest -q` and `uv run ruff check .`. Expected: all pass; no new ruff finding in the touched files.

- [ ] **Step 5: Commit** `git commit -m "Run interviews from the timer and report them"`.

### Task 9: One real interview on scratch data (the controller only)

Not for an implementer or reviewer: it calls the real gateway.

- [ ] **Step 1:** In the session scratchpad, write a copy of `config/interview.toml` whose `interview_weekday` is today's weekday, and choose a fresh scratch directory `<S>`.

- [ ] **Step 2:** Run, top level, with a pause of 75 seconds between calls (the trial's pacing), a short script that builds a `Newsroom` on `<S>/aiportal.db` with the real client (`make_client`, `src/aiportal/cli.py`), the shipped roster and newsroom settings and the scratch interview file, and calls `work_interview` until it returns `published` or `failed`, moving nothing but real time. `wait_until` after a refusal is honoured by sleeping to it. It prints one line per call: position, outcome, word count, check codes. The key is never printed.

- [ ] **Step 3:** With `AIPORTAL_DB_FILE=<S>/aiportal.db AIPORTAL_DATA_DIR=<S>`: `uv run aiportal interviews`, `interview-show 1`, `newsroom-status`, `interview-withdraw 1`, `interviews`, `interview-restore 1`. Expected: the interview is listed as published with six answers; withdraw and restore say what they did.

- [ ] **Step 4:** Record the run in `docs/measurements/` (date, model, calls, seconds, words per answer, anything that failed) and commit it. A failed interview is a finding to report, not a reason to change a limit without the owner.

## Rollout (the owner's to order, step by step; not an executor's task)

After the capstone review, the test audit and the owner's merge: (1) stop `aiportal-newsroom.timer` and `aiportal-frontdesk.service`, then wait until `systemctl --user is-active aiportal-newsroom.service` no longer says `active` or `activating` (stopping the timer does not stop a firing already running; a unit whose last firing failed says `failed`, which is also at rest); (2) back up the live database with SQLite's own backup (`sqlite3 <live file> ".backup '<backup file>'"`), not a file copy: the database is in WAL mode and a copy of the main file alone can miss recent rows; check that the backup opens and reports `PRAGMA user_version` 2; (3) move the runtime checkout and `uv sync`; (4) re-link the changed newsroom unit and `systemctl --user daemon-reload`; (5) run `aiportal db-upgrade` from the runtime checkout, which moves the live file to version 3 (the front desk refuses a version 2 file, `open_db_frontdesk`, `src/aiportal/db.py:377`, so it must not be started first); (6) start the timer and the front desk; (7) `newsroom-status` shows the three interview lines. Going back means stopping the timer, the running service and the front desk, removing the live file's `-wal` and `-shm` companions, restoring the backup, and moving the runtime checkout and the unit link back before anything is started (the new code would upgrade the restored file again): code of today cannot read a version 3 file. An interview may start at any firing of an interview week that has none yet, so the first one starts at the first firing after the rollout whose local time is past `not_before`, whatever the weekday. To hold it back, roll out with `interviews_enabled = false` and switch it on when wanted.

## Stand-downs

- None yet.

Round 1, folded: a bad interview file no longer stops the firing; Task 5's file list names the moved test helpers (solo); twelve line citations corrected, three message lines added to Task 1, the English check compares whole lines (agy, each measured). Round 2, folded: status says when interviews are switched off; the rollout upgrades the database before the front desk starts (agy, both measured). Before round 3, folded: no group is passed while no model is eligible; the existing tests each task changes are named.

## Self-audit (2026-12-25)

- Spec coverage: 6.1 → Tasks 3, 4; 6.2 → Task 5; 6.3 → Task 6, and Task 8 for the unit limit and the run line; 6.4 → Tasks 6, 7; 6.5 → Task 7; 6.7 → Task 1; 6.8 → Task 8 and Rollout; section 9's roster flag → Task 2. Section 6.6 (pages, feed, About, profile of a departed model) is plan I2 and has no task here, by the owner's ruling of 2026-12-25.
- Left open on purpose: none. The nine calls made here are listed under "Decisions made here".
- The parked news plan's schema renumbering is not done here; its file says so at its top.
