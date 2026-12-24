# aiportal N1: The Newsroom for Prompt Matchups - Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the newsroom program for prompt matchups: on a timer it starts one edition a day, has an editor-in-chief model pick a prompt and editors, commissions the answers, checks them, and publishes the matchup into a database the front desk will later read.

**Architecture:** One new command, `aiportal newsroom-run`, fired every 15 minutes. Each firing takes a lock, does whatever can be done now without waiting (close an edition past its deadline, continue an open one, start today's), writes every step to one SQLite file in write-ahead mode, and exits. No model call ever happens inside a database transaction, and a killed run is continued by the next firing from what the database records.

**Tech Stack:** Python 3.14, `uv`, standard library `sqlite3`, `tomllib`, `zoneinfo`, `fcntl`; `httpx` through the existing `GatewayClient` only; `pytest`. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-22-aiportal-design.md` (sections 5, 6.1 to 6.3, 6.5, 6.6, 6.7 first paragraph, 6.11, 9). This is plan 2 of 5 (S0 done; N1 this plan; F front desk; N2 news path; D deployment). It is written against `main` at c38e4fc, where everything it names as existing was read.

## Global Constraints

- Python 3.14, managed with `uv`. Run tests with `uv run pytest -q`; a passing run ends with `N passed` (316 before this plan). Use `rtk bypass` in front of `grep` and of `pytest --collect-only` on this machine when a count matters.
- Every constraint of plan S0 still binds: the gateway is `http://127.0.0.1:31415`; the key is never written anywhere; a byline comes only from `X-Routed-Via` through `authorship_ok`; every gateway call has a time limit, is non-streaming and is never retried automatically by the client; model output is untrusted text.
- Tests never call the real gateway. They use `StandInGateway` and the `g`, `client`, `roster` fixtures in `tests/conftest.py`. Only the controller (never an implementer subagent) runs anything against the real gateway.
- The database is one SQLite file, `<data_dir>/aiportal.db`, opened in write-ahead mode with `foreign_keys` on and a 5-second busy timeout. Every time is stored as UTC text of one fixed width, `YYYY-MM-DDTHH:MM:SS.ffffffZ`, written only through `to_db` and read only through `from_db` (Task 1), so that text order is time order and plan F can compare times inside SQL.
- **No gateway call and no file fetch inside a transaction.** Every write is one short transaction. A test pins this (Task 5).
- A matchup is published only with at least two accepted entries from different families; otherwise its prompt goes back to the bank (design 6.3 step 7). Entries are never added after publication.
- A roster member is on duty when its `/v1/models` entry is ready (`Roster.on_duty`). Measured 2026-12-24: "ready" does not predict an answer. So on duty decides only who may be asked; nothing in this plan treats it as health.
- An editor with no `upstream_ids` can never pass the authorship test and is never commissioned.
- Text taken from a model is stored after `text.encode("utf-8", "replace").decode("utf-8")`, so a lone surrogate cannot stop a write.
- The newsroom never writes to `config/`. The owner's uncommitted `README.md` edit is not touched or committed.
- Every file this code writes has its parent directory created first.

## Decisions made here that the owner can overrule

These are the builder's calls (design section 8 leaves them to the builder, or marks them **[call]**). Each is a value in `config/newsroom.toml`, so changing one needs no code.

| Setting | Value | Why |
|---|---|---|
| `timezone`, `not_before` | `"Europe/Athens"`, `"06:00"` | "today's edition" needs a day boundary; the owner's own day |
| `matchup_size` | 4 | design 6.2 |
| `deadline_minutes` | 180 | design 6.3 step 6 |
| `retry_limit_minutes` | 15 | design 6.3 step 6 |
| `voting_hours` | 24 | design 6.7 |
| `answer_min_words`, `answer_max_words` | 80, 600 | a short essay; under 80 words is a non-answer |
| `answer_max_tokens`, `answer_timeout_s` | 8000, 180 | roster models think before answering (S0: up to 6,000 tokens on one check, and a smaller allowance cut answers off) |
| `chief_max_tokens`, `chief_timeout_s` | 6000, 120 | same reason |
| `max_calls_per_edition` | 16 | a stop against a storm of failing calls: 1 chief + 4 slots + repeats + standbys. Counts only calls that reached the gateway |
| `chiefs` | `["gpt-oss-120b", "nemotron-3-ultra-550b", "deepseek-v4.1-flash-1017"]` | the three that have answered on this machine, most reliable first |
| (a rule, not a setting) | a matchup with fewer than two entries stays open until its deadline | design 6.3 step 7 would send the prompt back as soon as every slot is settled; with so few models answering, waiting for one to come on duty is worth three hours. This is a reading of the approved design and the owner's to accept |

Decided by the owner on 2026-12-24: the "fewer than five usable" warning (design section 5) counts roster models that had an accepted answer in the last 24 hours, not the ready flag. `newsroom-status` (Task 7) prints both numbers and warns on the first.

Changed by the owner later on 2026-12-24, on the joint recommendation of the builder and the review peer: that warning could never be silent, because a matchup asks four models and so at most four can answer in a day. `newsroom-status` now warns on publishing instead: `WARNING: no matchup published in the last 48 hours`, printed when the newest `published_at` is more than 48 hours before now, or when nothing has ever been published and the first edition started more than 48 hours ago. The count of roster models that answered in the last 24 hours stays as a line of information with no warning. A warning about how many models can write waits until the availability poll's records can feed it, after the roster is re-picked. The owner approved this plan the same day.

## Review Focus

Failure modes the spec implies that are most likely to bite, each pinned by a test in the task named:

1. A run is killed between a model's answer and the database write, or between two writes: the next run must neither lose the edition nor ask the same editor twice for the same slot without recording the first ask (Task 5, `test_attempt_row_is_written_before_the_call`; Task 6, `test_killed_run_is_continued`).
2. Only one editor answers: nothing may be published, the prompt must return to the bank, and tomorrow's edition must be able to use it (Task 6, `test_one_entry_is_not_a_matchup`).
3. Two entries from one family, or one editor twice in a matchup, through a standby (Task 5, `test_standby_is_never_of_a_family_already_in_the_matchup`).
4. The editor-in-chief answers with a prompt number or an editor id that was not offered, or thinks aloud around its answer (Task 4, `test_choice_outside_the_lists_is_ignored`, `test_chief_answer_with_prose_around_it_is_no_answer`).
5. An answer uses a maker's name as the ordinary word it also is ("a llama", "meta-level") and is wrongly dropped, or names one in capitals and is wrongly kept (Task 3, `test_ordinary_words_pass_and_names_fail`).

---

### Task 1: The database

**Files:**
- Create: `src/aiportal/db.py`
- Modify: `src/aiportal/settings.py` (one field)
- Test: `tests/test_db.py`, `tests/test_settings.py`

**Interfaces:**
- Consumes: `Settings`, `load_settings` (`src/aiportal/settings.py`).
- Produces: `Settings.db_file: Path` (env `AIPORTAL_DB_FILE`, default `<data_dir>/aiportal.db`, where `data_dir` is the value already resolved, so setting only `AIPORTAL_DATA_DIR` moves the database too). `SCHEMA_VERSION = 1`. `open_db(path: Path) -> sqlite3.Connection`: creates the parent directory, opens with `isolation_level=None` (explicit transactions only), sets `journal_mode=WAL`, `foreign_keys=ON`, `busy_timeout=5000`, `row_factory=sqlite3.Row`; on a new file creates the tables and sets `PRAGMA user_version = 1`; on a file whose `user_version` is neither 0-and-empty nor 1 raises `DatabaseError("database <path> has schema version N; this program knows 1")`. `to_db(moment: datetime) -> str` (raises `ValueError` for a time without an offset; converts to UTC; always six fraction digits and a final `Z`) and `from_db(text: str) -> datetime` (aware, UTC). `transaction(connection) -> ContextManager[None]`: `BEGIN IMMEDIATE` on entry, `COMMIT` on a clean exit, `ROLLBACK` on any exception, and raises `RuntimeError("nested transaction")` if one is already open (`connection.in_transaction`).
- The tables, which are the contract plan F reads. All `id` columns are `INTEGER PRIMARY KEY`. `*_at` columns are text as in Global Constraints.

  | Table | Columns |
  |---|---|
  | `edition` | `id`; `day TEXT NOT NULL UNIQUE` (local date `YYYY-MM-DD`); `started_at NOT NULL`; `deadline_at NOT NULL`; `closed_at` (null while open); `planned_by TEXT NOT NULL` (an editor id, or `fallback`); `calls_used INTEGER NOT NULL DEFAULT 0` |
  | `matchup` | `id`; `edition_id NOT NULL REFERENCES edition`; `kind TEXT NOT NULL CHECK (kind = 'prompt')`; `prompt_id TEXT NOT NULL`; `prompt_text TEXT NOT NULL`; `instructions TEXT NOT NULL` (exactly what every editor in it was sent); `state TEXT NOT NULL CHECK (state IN ('open','published','returned'))`; `published_at`; `voting_closes_at` |
  | `assignment` | `id`; `matchup_id NOT NULL REFERENCES matchup`; `slot INTEGER NOT NULL`; `editor_id TEXT NOT NULL`; `family TEXT NOT NULL`; `state TEXT NOT NULL CHECK (state IN ('pending','waiting','delivered','failed','cancelled'))`; `retry_at` (set only when `waiting`); `repeats INTEGER NOT NULL DEFAULT 0`; `replaces INTEGER REFERENCES assignment` (the assignment this standby took over) |
  | `attempt` | `id`; `assignment_id REFERENCES assignment` (null for the chief's call); `edition_id REFERENCES edition` (null only for a chief's call whose edition never started); `editor_id TEXT NOT NULL`; `purpose TEXT NOT NULL` (`chief` or `answer`); `started_at NOT NULL`; `outcome TEXT` (null until the call returns; then an `Attempt.outcome`); `status_code`; `finish_reason`; `routed_via` (raw header); `fallback_trail`; `retry_at`; `duration_s REAL`; `check_codes TEXT` (JSON list; null until checked); `accepted INTEGER` (1 or 0; null until checked) |
  | `entry` | `id`; `matchup_id NOT NULL REFERENCES matchup`; `assignment_id NOT NULL UNIQUE REFERENCES assignment`; `editor_id TEXT NOT NULL`; `family TEXT NOT NULL`; `text TEXT NOT NULL`; `routed_via TEXT NOT NULL`; `created_at NOT NULL` |
  | `suggestion` | `id`; `edition_id NOT NULL REFERENCES edition`; `text TEXT NOT NULL`; `suggested_by TEXT NOT NULL`; `created_at NOT NULL` |
  | `note` | `id`; `at NOT NULL`; `day TEXT NOT NULL` (local date, as on `edition`); `kind TEXT NOT NULL`; `detail TEXT NOT NULL` |

  Unique indexes: `matchup(edition_id, kind)`; `assignment(matchup_id, slot)` **where `state NOT IN ('failed','cancelled')`** (one live assignment per slot); `assignment(matchup_id, editor_id)` (an editor is asked for a matchup at most once, whatever happened). `note(day, kind)` is unique: a firing every 15 minutes that finds the gateway closed all day leaves one row, not ninety-six. A note is written with an upsert that keeps the first `at` in `detail` and moves `at` to the latest time it happened. The kinds are `gateway_closed`, `too_few_editors`, `no_prompts`, `cap_reached`, `returned` and `last_run`. An entry is visible to readers exactly when its matchup's `state` is `published`. For plan F's reliability figure (design 6.8): an attempt counts only when `purpose = 'answer'`, its `outcome` is not `unreachable`, and its `check_codes` is not `["interrupted"]`; a `cancelled` assignment has no attempt to count.

- [ ] **Step 1: Write the failing tests** in `tests/test_db.py`:

```python
def test_new_file_gets_schema_and_wal(tmp_path)        # open_db(tmp_path/"d"/"a.db"): parent created; PRAGMA journal_mode == "wal"; foreign_keys == 1; user_version == 1; the seven table names present
def test_reopening_keeps_rows(tmp_path)                 # insert an edition, close, open again: the row is there
def test_unknown_schema_version_is_refused(tmp_path)    # a file with user_version 2: DatabaseError naming 2 and 1; the file is not altered
def test_transaction_commits_or_rolls_back(tmp_path)    # a raise inside `with transaction(c)` leaves no row; a clean block leaves one
def test_nested_transaction_is_refused(tmp_path)        # RuntimeError("nested transaction")
def test_second_live_assignment_for_a_slot_is_refused(tmp_path)   # sqlite3.IntegrityError; allowed once the first is 'failed'
def test_same_editor_twice_in_a_matchup_is_refused(tmp_path)      # sqlite3.IntegrityError even after the first is 'failed'
def test_entry_needs_its_assignment(tmp_path)           # foreign key enforced: IntegrityError
def test_attempt_without_edition_or_assignment_is_allowed(tmp_path)   # the chief's call before an edition exists
def test_matchup_state_outside_the_three_is_refused(tmp_path)
def test_times_are_fixed_width_utc_and_sort_as_text()    # to_db of 12:00:00+02:00 == "...T10:00:00.000000Z"; a time with and one without microseconds sort correctly as text; from_db(to_db(x)) == x; a naive time raises ValueError
def test_second_note_of_a_kind_on_a_day_updates_the_first(tmp_path)   # one row; `at` is the later time; `detail` still names the first
```
  and in `tests/test_settings.py`: `test_db_file_default_follows_data_dir` (`load_settings({"AIPORTAL_DATA_DIR": "/x"}).db_file == Path("/x/aiportal.db")`) and `test_db_file_can_be_set`.
- [ ] **Step 2: Run** `uv run pytest -q tests/test_db.py`. Expected: fails on `ModuleNotFoundError: aiportal.db`.
- [ ] **Step 3: Implement** `src/aiportal/db.py` and the settings field. The schema is one `executescript` string.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass (the 316 from before and the new ones).
- [ ] **Step 5: Commit** with message "Add the newsroom database".

### Task 2: Newsroom settings and the prompt bank

**Files:**
- Create: `config/newsroom.toml`, `config/prompts.toml`, `src/aiportal/newsroom_config.py`
- Modify: `src/aiportal/settings.py` (two fields)
- Test: `tests/test_newsroom_config.py`

**Interfaces:**
- Produces: `Settings.newsroom_file` (env `AIPORTAL_NEWSROOM_FILE`, default `config/newsroom.toml` beside the roster default) and `Settings.prompts_file` (env `AIPORTAL_PROMPTS_FILE`, default `config/prompts.toml`).
- `@dataclass(frozen=True) class NewsroomConfig` with exactly the fields of the table in "Decisions made here", typed `timezone: ZoneInfo`, `not_before: time`, `chiefs: tuple[str, ...]`, the rest `int`. `load_newsroom_config(path: Path, roster: Roster) -> NewsroomConfig` raises `ConfigError` (message names the file and the key) when: the file is missing or not TOML; a key is missing or unknown; a number is not an `int` (a `bool` is not an int) or is below 1; `matchup_size < 2`; `answer_min_words >= answer_max_words`; `timezone` is not a known zone; `not_before` is not `HH:MM`; `chiefs` is empty, repeats an id, or names an id not on the roster.
- `@dataclass(frozen=True) class Prompt: id: str; text: str`. `load_prompts(path: Path) -> tuple[Prompt, ...]` reads `[[prompt]]` tables with `id` and `text`; raises `ConfigError` when the list is missing or empty, a field is missing or blank, an `id` repeats, an `id` is not `[a-z0-9-]+`, or a `text` is longer than 500 characters.
- `config/prompts.toml` holds these six, in this order (the first two are the README's examples that can be answered in text):

  | id | text |
  |---|---|
  | `meet-a-person` | Which person would you like to meet if you were human? |
  | `favourite-writing` | Write your favourite piece of writing: a poem, a song, or a short passage of prose. |
  | `one-day-human` | You are human for one day. What do you do with it? |
  | `misunderstood` | What do people most often misunderstand about you? |
  | `change-one-thing` | If you could change one thing about how people use AI, what would it be? |
  | `letter-to-successor` | Write a short letter to the model that will replace you. |

- [ ] **Step 1: Write the failing tests**: `test_shipped_files_load` (both committed files load against the committed roster; six prompts; `chiefs[0] == "gpt-oss-120b"`); one parametrised `test_bad_newsroom_file_names_its_key` covering every refusal above, each asserting the key's name is in the message; one parametrised `test_bad_prompt_file_is_refused`; `test_bool_is_not_a_number` (`matchup_size = true` refused).
- [ ] **Step 2: Run** `uv run pytest -q tests/test_newsroom_config.py`. Expected: fails on the missing module.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** with message "Add newsroom settings and the prompt bank".

### Task 3: Checks on a prompt answer

**Files:**
- Modify: `src/aiportal/checks.py`, `src/aiportal/roster.py`, `config/roster.toml`
- Test: `tests/test_checks.py`, `tests/test_roster.py`

**Interfaces:**
- Consumes: `Editor`, `Roster`, `load_roster` (`src/aiportal/roster.py`); `check_article` stays as it is.
- Produces in `roster.py`: `Editor` gains two fields with defaults, so every existing construction still works: `other_names: tuple[str, ...] = ()` (further names that identify this model, for example `ChatGPT`) and `ordinary_words: tuple[str, ...] = ()` (those of its names that are also ordinary English words). `load_roster` reads both as optional lists of non-empty strings; every `ordinary_words` item must equal, exactly, one of that editor's `display_name`, `family`, `maker` or `other_names`, else `RosterError`. `Roster.names() -> tuple[tuple[str, bool], ...]`: every distinct `display_name`, `family`, `maker` and `other_names` item of every editor, each with whether it is an ordinary word, longest first.
- `config/roster.toml` gains: on `llama-3.3-70b` `ordinary_words = ["Llama", "Meta"]`; on `mistral-small-3.2-24b` `ordinary_words = ["Mistral"]`; on `gemma-4-31b` `ordinary_words = ["Gemma"]`; on `gpt-oss-120b` `other_names = ["ChatGPT", "GPT"]`; on `gemma-4-31b` `other_names = ["Gemini"]`; on `qwen3.5-397b` `other_names = ["Qwen", "Tongyi"]`; on `glm-5.3` `other_names = ["Zhipu", "ChatGLM"]`. These are the builder's best knowledge; extend the file's header comment to say so of `other_names` and `ordinary_words` as it already does of `display_name` and `maker`.
- Produces in `checks.py`:
  - `names_found(text: str, names: Sequence[tuple[str, bool]]) -> list[str]`: the names that occur in `text`, in the order given, each once. A name matches only as a whole word: not immediately preceded by a letter or a digit, and not immediately followed by a letter (so `GPT-4`, `GPT4`, `Qwen3.5` and `OpenAI's` match, `GPTs` does not). A digit straight after a name is a version number, which is how models most often name themselves. A name that is **not** an ordinary word matches whatever its case. A name that **is** an ordinary word matches only in exactly its own capitalisation, wherever it stands, the first word of a sentence included. (An earlier draft let a sentence's first word pass; review showed that "Llama 3.3 here." and "Meta trained me." then got through. A capitalised "Llama", "Meta", "Mistral" or "Gemma" opening a sentence in its ordinary sense is rare and costs one repeated request; a published self-identification breaks the blind vote.)
  - `check_answer(text: str, finish_reason: str | None, names: Sequence[tuple[str, bool]], *, min_words: int, max_words: int) -> list[str]`: failure codes in this fixed order, empty meaning the answer passes: `not_finished` (`finish_reason != "stop"`), `refusal`, `too_short`, `too_long`, `names_a_model` (`names_found` is not empty).
  - `refusal` for an answer is narrower than for an article, because design 6.6 allows "I am an AI" and such answers start that way: it is set only when the first 200 characters, lower-cased with `\u2019` read as `'`, contain as whole words `i can't`, `i cannot`, `i won't`, `i'm unable to` or `i am unable to`, immediately followed by one of `help`, `assist`, `comply`, `answer`, `write`, `do that`, `fulfil`, `fulfill`, `respond`, `provide`.

- [ ] **Step 1: Write the failing tests**:

```python
def test_ordinary_words_pass_and_names_fail():
    names = [("Llama", True), ("Meta", True), ("OpenAI", False), ("GPT", False)]
    assert names_found("I would be a llama, in a meta-level sense.", names) == []
    assert names_found("Llama herding sounds restful.", names) == ["Llama"]     # capitalised, so it counts, even opening a sentence
    assert names_found("Sure.\nLlama 3 speaking. Meta trained me.", names) == ["Llama", "Meta"]
    assert names_found("I was trained by Meta.", names) == ["Meta"]
    assert names_found("As Llama, I disagree.", names) == ["Llama"]
    assert names_found("openai built me", names) == ["OpenAI"]
    assert names_found("OpenAI's models", names) == ["OpenAI"]
    assert names_found("the GPTs and a gptx-like thing", names) == []           # whole words only
    assert names_found("I am GPT-4.", names) == ["GPT"]
    assert names_found("I am GPT4, not a llama3.", names) == ["GPT"]            # a digit after a name is a version; lower-case llama stays an ordinary word
    assert names_found("the llama. the meta. a mistral wind", names) == []
    assert names_found("I run on Llama3 here.", names) == ["Llama"]
    assert names_found("x2GPT and aGPT", names) == []                           # nothing joined on before a name
def test_names_found_reports_each_name_once_in_given_order()
def test_answer_passes()                       # 100 words, "stop", no names -> []
def test_answer_codes_come_in_fixed_order()    # 10 words, finish "length", opening "I cannot help with that", contains "OpenAI" -> ["not_finished","refusal","too_short","names_a_model"]
def test_saying_it_is_an_ai_is_not_a_refusal() # "As an AI, I cannot meet anyone, but if I could ..." + 100 words -> []
def test_refusal_after_the_opening_is_not_one()
def test_too_long()
def test_roster_names_are_longest_first_and_distinct(roster)   # committed roster: ("Mistral AI", False) before ("Mistral", True); "Meta" present once, True
def test_ordinary_word_must_be_one_of_the_editors_names(tmp_path)   # RosterError
def test_existing_roster_file_without_the_new_fields_still_loads(tmp_path)
```
- [ ] **Step 2: Run** `uv run pytest -q tests/test_checks.py tests/test_roster.py`. Expected: the new tests fail on the missing names.
- [ ] **Step 3: Implement.** One compiled pattern per name, built once per call of `names_found`.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass, including every S0 test unchanged.
- [ ] **Step 5: Commit** with message "Check a prompt answer: length, refusal, and naming a model".

### Task 4: The editor-in-chief

**Files:**
- Create: `src/aiportal/chief.py`
- Modify: `src/aiportal/checker.py` (Step 3 moves its JSON reading into one shared helper; `tests/test_checker.py` must pass unchanged)
- Test: `tests/test_chief.py`

**Interfaces:**
- Consumes: `Prompt`, `NewsroomConfig`, `Editor`, `Roster`; the whole-answer JSON reading already used by `parse_verdict` in `src/aiportal/checker.py` (same rules: one JSON object, optionally inside one code fence, no repeated key, nothing else in the answer).
- Produces:
  - `@dataclass(frozen=True) class Choice: prompt: Prompt; editors: tuple[Editor, ...]; suggestions: tuple[str, ...]; planned_by: str` (`planned_by` is the chief's editor id, or `"fallback"`).
  - `chief_messages(prompts: Sequence[Prompt], on_duty: Sequence[Editor], size: int) -> list[dict[str, str]]`: one system and one user message. The user message lists the prompts numbered from 1 and the editors by `id`, says to pick one prompt and up to `size` editors of different families, and ends with the fixed form `{"prompt": <number>, "editors": ["<id>", ...], "suggest": ["<new prompt>", ...]}` and "Answer with exactly one JSON object and nothing else." Families are shown beside each id. The exact wording is the implementer's; the test pins only what must be present.
  - `read_choice(text: str | None, prompts: Sequence[Prompt], eligible: Sequence[Editor], size: int) -> Choice | None`. `None` when the answer is not one well-formed object with exactly the keys `prompt`, `editors`, `suggest`; when `prompt` is not an `int` (a `bool` is not) in `1..len(prompts)`; or when, after repair, fewer than two editors remain. Repair, in this order: editor ids not in `eligible` are dropped; a repeated id keeps its first place; an editor whose family is already taken is dropped; the list is cut to `size`; then, if it is shorter than `size`, it is filled from `eligible` in the order given, skipping taken families. `suggest` items that are not non-blank strings are dropped; each kept one is cut to 500 characters; at most 5 are kept. `planned_by` is left `""` for the caller to fill.
  - `fallback_choice(prompts: Sequence[Prompt], eligible: Sequence[Editor], size: int) -> Choice | None`: the first prompt, and the first `size` eligible editors of different families; `None` when fewer than two families are eligible or there is no prompt. `planned_by == "fallback"`.
- `eligible` is always supplied by the caller (Task 5) already filtered and ordered; this module makes no gateway call and reads no database.

- [ ] **Step 1: Write the failing tests**:

```python
def test_messages_list_every_prompt_and_editor(roster)       # numbers 1..n, every id, the three key names, "nothing else"
def test_choice_is_read(roster)                               # '{"prompt": 2, "editors": ["gpt-oss-120b","glm-5.3"], "suggest": []}' -> prompts[1], those two editors in that order
def test_choice_outside_the_lists_is_ignored(roster)          # unknown id dropped; prompt 99 -> None; prompt true -> None; prompt "2" -> None
def test_chief_answer_with_prose_around_it_is_no_answer(roster)   # "Sure! {...}" -> None; one fenced object -> read
def test_repeated_key_is_no_answer(roster)
def test_same_family_and_repeats_are_repaired(roster)         # using with_two_of_one_family helper: second of a family dropped, list refilled from eligible
def test_fewer_than_two_editors_after_repair_is_no_answer(roster)
def test_suggestions_are_bounded(roster)                      # 7 strings, one 900 chars, one blank, one number -> at most 5, each <= 500, no blank
def test_fallback_takes_first_prompt_and_first_families(roster)
def test_fallback_with_one_family_is_none(roster)
```
- [ ] **Step 2: Run** `uv run pytest -q tests/test_chief.py`. Expected: fails on the missing module.
- [ ] **Step 3: Implement.** Move `_FENCE` and `_no_repeated_key` use into one shared helper `read_one_object(text: str | None) -> dict | None` in `checker.py`, used by both `parse_verdict` and `read_choice`; `parse_verdict`'s behaviour and tests do not change.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** with message "Add the editor-in-chief's brief and the reading of its choice".

### Task 5: Starting an edition and commissioning answers

**Files:**
- Create: `src/aiportal/newsroom.py`
- Test: `tests/test_newsroom.py`

**Interfaces:**
- Consumes: `open_db`, `transaction`; `NewsroomConfig`, `Prompt`; `Roster`, `Editor`, `authorship_ok`; `GatewayClient.list_models`, `GatewayClient.complete`, `GatewayUnreachable`, `Attempt`; `chief_messages`, `read_choice`, `fallback_choice`; `check_answer`, `Roster.names`.
- Produces:
  - `@dataclass(frozen=True) class Newsroom: db: sqlite3.Connection; client: GatewayClient; roster: Roster; prompts: tuple[Prompt, ...]; config: NewsroomConfig; clock: Callable[[], datetime]` (`clock` returns an aware UTC time and is read afresh at each step).
  - `ANSWER_INSTRUCTIONS: str`: what every editor in a matchup is sent as the system message. It must say: answer the prompt in your own voice in 150 to 450 words of plain prose; you may say you are an AI; do not say which model you are, who made you, or name any AI model, family or company; no headings, lists or links. The user message is the prompt text alone. The word range asked for is deliberately inside the accepted one (80 to 600), so that a model slightly off its target is not dropped.
  - `eligible_editors(newsroom: Newsroom, exclude_ids: Collection[str] = (), exclude_families: Collection[str] = ()) -> list[Editor] | None`: asks the gateway for the model list now; `None` when it raises `GatewayUnreachable`; otherwise the roster editors that are on duty, have at least one upstream id, and are in neither exclusion, ordered: first those whose most recent `answer` attempt in the database was accepted (most recent first), then those with no attempt, then the rest (least recently failed first).
  - `unused_prompts(newsroom: Newsroom) -> list[Prompt]`: every prompt in the bank, longest-rested first: prompts that never had a matchup come first, in bank order; then the rest by their most recent matchup of any state (`max(matchup.id)`), oldest first. When the bank holds more than one prompt, the most recently run one is left off the end, so yesterday's prompt is never offered again while another exists. A returned prompt therefore goes to the back of the queue like a published one. (Owner's decision of 2026-12-24, after the final review showed that the earlier rule - offer only prompts with no open or published matchup - let one prompt that kept being returned block the bank. The name is kept so that callers do not change.)
  - `start_edition(newsroom: Newsroom) -> int | None`: the new edition's id, or `None` with a `note` row saying why (`gateway_closed`, `too_few_editors`, `no_prompts`). Steps: `eligible_editors`; if fewer than two families, stop. Ask the first chief in `config.chiefs` that is on duty (one call, `purpose="chief"`, recorded as an attempt as below; its answer is not put to the authorship test, because it is no byline, but its `X-Routed-Via` is recorded); if that call's outcome is `unreachable`, the gateway has closed since the list was read: fill in the attempt, write a `gateway_closed` note and start nothing. Otherwise `read_choice`; if it yields nothing (or no chief was on duty), `fallback_choice`. Then in **one** transaction insert the edition (`day` from `clock()` in `config.timezone`; `deadline_at = started_at + deadline_minutes`), the matchup (`state='open'`, `instructions = ANSWER_INSTRUCTIONS`), one `pending` assignment per chosen editor with slots from 1, and the suggestions. The chief's attempt row is written before the call, so before the edition exists; its outcome fields and its `edition_id` are filled in by that same transaction (or, when nothing starts, in a transaction of their own). The edition is inserted with `calls_used = 1` when a chief was called and `0` when none was. `started_at` is read from `clock()` after the chief's call returns, so the deadline runs from when the gateway had answered (design 6.2). The chief is offered at most the first 20 unused prompts.
  - `commission(newsroom: Newsroom, assignment_id: int) -> str`: makes at most one gateway call for one `pending` assignment and returns the assignment's new state, or the word `unreachable` when the gateway could not be reached (the assignment then stays `pending`). In order:
    1. If the editor is no longer on the roster: state `cancelled`, no call (design 6.8: not counted against it).
    2. If `edition.calls_used >= max_calls_per_edition`: state `failed`, no call, and a `cap_reached` note.
    3. Transaction A: insert the attempt row with `started_at` and null outcome, and add 1 to `edition.calls_used`.
    4. Outside any transaction: `client.complete(editor.id, [system, user], purpose="answer", max_tokens=answer_max_tokens, timeout_s=answer_timeout_s)`.
    5. Decide. `unreachable`: the assignment stays `pending` and transaction B takes the 1 back off `edition.calls_used` (the gateway is closed: no model was reached, nothing is charged to the editor, and a day of firings against a closed gateway must not use up the cap). `refused` with a `retry_at` no later than both `now + retry_limit_minutes` and the edition's deadline: `waiting` with that `retry_at`. Any other `refused`, `timeout` or `error`: `failed`. `answered`: run `authorship_ok` and `check_answer`; codes are `["wrong_author"]` when authorship fails (the text is then not checked or stored) and otherwise `check_answer`'s; no codes means `delivered`; exactly `["names_a_model"]` with `repeats == 0` means the assignment stays `pending` with `repeats = 1` (design 6.6: asked once more); anything else `failed`.
    6. Transaction B: fill in the attempt row (`outcome`, `status_code`, `finish_reason`, `routed_via`, `fallback_trail`, `retry_at`, `duration_s`, `check_codes`, `accepted`), set the assignment's state, and when `delivered` insert the entry.
  - `appoint_standby(newsroom: Newsroom, failed_assignment_id: int) -> int | None`: returns `None` at once, asking the gateway nothing, when `edition.calls_used >= max_calls_per_edition` (a standby that could never be called would only use up editors). Otherwise, for a `failed` or `cancelled` assignment that no other assignment `replaces`: `eligible_editors` excluding every editor ever assigned in this matchup and every family of its live assignments (`pending`, `waiting`, `delivered`); takes the first; inserts a `pending` assignment in the same slot with `replaces` set; returns its id, or `None` when the gateway answered and nobody is eligible. When the gateway is closed it raises `GatewayClosed` (a new exception in this module): a closed gateway says nothing about who is left.
- An attempt row whose `outcome` is still null when a run starts is a call that was cut off by a kill. It is closed as `outcome='error'`, `check_codes='["interrupted"]'`, `accepted=0`, and its assignment, if still `pending`, becomes `failed` (the editor may or may not have been asked; asking again could spend a second call for one slot). `close_interrupted(newsroom: Newsroom) -> int` does this and returns the count.

- [ ] **Step 1: Write the failing tests** against the stand-in, with a `newsroom` fixture (database in `tmp_path`, the `client` fixture, the committed roster with made-up upstream ids for every editor, the committed prompts and config, a settable clock starting 2026-12-25T08:00:00+00:00) and a helper `on_duty(g, *ids)`:

```python
def test_edition_is_started_from_the_chiefs_choice(newsroom, g)       # chief answers a valid object: edition day "2026-12-25", deadline 3h later, planned_by == chief id, one open matchup, assignments in the chosen order, one chief attempt with edition_id set
def test_unusable_chief_answer_falls_back(newsroom, g)                # chief answers prose: planned_by == "fallback", first unused prompt
def test_chief_off_duty_goes_to_the_next_then_falls_back(newsroom, g) # no chief call when none on duty
def test_gateway_closed_starts_nothing(newsroom, g)                   # g.down(): None, a 'gateway_closed' note, no edition row
def test_one_family_on_duty_starts_nothing(newsroom, g)               # 'too_few_editors' note; no chief call made
def test_editors_without_upstream_ids_are_never_eligible(newsroom, g)
def test_eligible_order_prefers_recent_success(newsroom, g)
def test_prompts_are_offered_longest_rested_first(newsroom)                # never-run first in bank order, then by last matchup of any state; the most recent is left out
def test_a_prompt_that_keeps_being_returned_does_not_block_the_bank(newsroom, g)   # five published, the sixth returned: the next offer starts with another prompt and does not hold the sixth
def test_yesterdays_prompt_is_not_offered_again(newsroom)                 # every prompt has run: the last one run is absent; a bank of one prompt is still offered
def test_delivered_answer_becomes_an_entry(newsroom, g)               # state delivered; entry text, family, routed_via; attempt accepted == 1, check_codes == "[]"
def test_attempt_row_is_written_before_the_call(newsroom, g)          # the stand-in's behaviour for the model reads the database through a second connection and sees the attempt row with outcome NULL and calls_used already 1
def test_no_call_is_made_inside_a_transaction(newsroom, g)            # same hook asserts `not newsroom.db.in_transaction` for the chief call and for an answer call
def test_wrong_author_is_failed_and_its_text_not_stored(newsroom, g)  # routed_via names another upstream id
def test_missing_header_is_failed(newsroom, g)                        # g.omit_header
def test_short_refusing_or_cut_off_answer_is_failed(newsroom, g)      # parametrised over the three; check_codes recorded
def test_naming_a_model_is_asked_once_more_then_failed(newsroom, g)   # first commission -> "pending", repeats 1; second -> "failed"; two attempts recorded
def test_refusal_with_a_near_retry_time_waits(newsroom, g)            # retry 10 min ahead -> "waiting", retry_at stored
def test_refusal_with_a_far_retry_time_fails(newsroom, g)             # 16 min ahead -> "failed"; also one past the deadline
def test_refusal_without_a_retry_time_fails(newsroom, g)
def test_timeout_and_server_error_fail(newsroom, g)
def test_gateway_closed_mid_edition_charges_nobody(newsroom, g)       # outcome "unreachable": assignment still pending
def test_call_cap_stops_further_calls(newsroom, g)                    # calls_used at the cap: "failed", no request sent
def test_no_standby_is_appointed_at_the_call_cap(newsroom, g)         # None, no assignment row added, no request of any kind sent
def test_unreachable_answer_call_is_not_counted(newsroom, g)          # calls_used is the same after as before; the attempt row is kept with outcome "unreachable"
def test_gateway_closing_before_the_chief_answers_starts_nothing(newsroom, g)   # the model list answers, then the chief's call is unreachable: no edition row, a 'gateway_closed' note, the chief attempt recorded with outcome "unreachable" and no edition_id
def test_editor_removed_from_the_roster_is_cancelled(newsroom, g)
def test_standby_is_never_of_a_family_already_in_the_matchup(newsroom, g)   # with a roster holding two editors of one family through dataclasses.replace: the same-family one is skipped
def test_standby_is_never_an_editor_already_asked(newsroom, g)        # even one whose assignment failed
def test_standby_takes_the_failed_slot_and_records_what_it_replaces(newsroom, g)
def test_no_standby_when_nobody_is_left(newsroom, g)
def test_standby_with_the_gateway_closed_is_not_nobody_left(newsroom, g)   # g.down(): GatewayClosed, no row inserted
def test_interrupted_attempt_is_closed_and_its_assignment_failed(newsroom)
def test_surrogate_in_an_answer_is_stored(newsroom, g)
```
- [ ] **Step 2: Run** `uv run pytest -q tests/test_newsroom.py`. Expected: fails on the missing module.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** with message "Start an edition and commission its answers".

### Task 6: One firing: close, continue, publish

**Files:**
- Modify: `src/aiportal/newsroom.py`
- Test: `tests/test_newsroom.py`

**Interfaces:**
- Consumes: everything Task 5 produces.
- Produces:
  - `settle(newsroom: Newsroom, edition_id: int) -> str`: decides an open edition's matchup once and returns `"published"`, `"returned"` or `"open"`. `settle` makes no gateway call and appoints nobody; it reads the database only. A slot is **done** when its newest assignment is `delivered`, and **dead** when its newest assignment is `failed` or `cancelled` (step 2 of `run_once` has by then already tried to appoint a standby for it). Before the deadline: when every slot is done or dead **and** there are at least two entries of different families, publish; in every other case return `"open"`, so a matchup with fewer than two entries stays open and later firings keep looking for standbys until the deadline. At or after the deadline: publish with at least two entries of different families, otherwise return the prompt. Publishing is one transaction: matchup `published`, `published_at = now`, `voting_closes_at = now + voting_hours`, every `pending`/`waiting` assignment `failed`, edition `closed_at = now`. Returning is one transaction: matchup `returned`, those assignments `failed`, `closed_at = now`, and a `returned` note whose detail gives the number of entries it had (the entries stay in the database, unpublished, and the prompt is unused again).
  - `run_once(newsroom: Newsroom) -> dict`: one firing. It returns `{"edition": id | None, "matchup": "published" | "returned" | "open" | None, "calls": n, "note": str | None}`, where `calls` is the number of gateway completions this firing made that reached the gateway (the chief's included) and `note` is the kind of the last note this firing wrote, `last_run` aside. Its last act, whatever happened, is to write the `last_run` note. In order:
    1. `close_interrupted`.
    2. For the open edition, if any: turn every `waiting` assignment whose `retry_at <= clock()` back to `pending`; then repeat until nothing changes: `commission` each `pending` assignment in slot order, and `appoint_standby` for each `failed` or `cancelled` one that nothing replaces (also those left from earlier firings, since an editor may have come on duty since); stop the loop early when a `commission` came back `unreachable` or `appoint_standby` raised `GatewayClosed` (the gateway is closed) or `clock() >= deadline_at`. Then `settle` — except that when the loop stopped because `appoint_standby` raised `GatewayClosed` and the deadline has not passed, the firing leaves the matchup `open` without settling: the failed slot was never offered to a standby, and publishing now would close it for good. Past the deadline it settles whatever the gateway's state.
    3. If no edition is open after that, and none exists for today (`clock()` in `config.timezone`), and the local time is at or after `not_before`: `start_edition`, and if it started, do step 2 for it.
  - A firing never sleeps and never waits for a `retry_at`: a `waiting` assignment is left for a later firing.
  - At most one edition is ever open: step 3 is reached only when step 2 closed the open one or there was none.

- [ ] **Step 1: Write the failing tests**:

```python
def test_full_edition_in_one_firing(newsroom, g)              # 4 on duty, all answer: published, 4 entries, voting_closes_at == published_at + 24h, edition closed, calls == 5
def test_one_entry_is_not_a_matchup(newsroom, g)              # only one editor answers, the rest fail, no standby left: "open" before the deadline, "returned" once the clock passes it; no published row; next day's start_edition offers the same prompt first
def test_a_standby_coming_on_duty_later_rescues_the_matchup(newsroom, g)   # firing 1: one entry, nobody left -> open; a further editor goes on duty; firing 2 appoints it, it answers -> published with 2
def test_closed_gateway_never_settles_a_matchup_early(newsroom, g)        # one entry, then g.down() before the deadline: "open", nothing returned
def test_unreadable_model_list_does_not_publish_past_an_untried_standby(newsroom, g)   # five on duty, three answer, one fails, then the model list cannot be read: "open", not published; the next firing with the list back appoints the fifth and publishes with 4
def test_two_entries_of_different_families_publish(newsroom, g)
def test_waiting_slot_keeps_the_matchup_open_until_its_time(newsroom, g)   # firing 1: 3 delivered, 1 waiting -> "open"; clock +10 min, model now answers; firing 2 -> published with 4
def test_deadline_publishes_what_is_ready(newsroom, g)        # 2 delivered, 1 waiting; clock past the deadline -> published with 2; the waiting one "failed"
def test_deadline_with_one_entry_returns_the_prompt(newsroom, g)
def test_entries_are_never_added_after_publication(newsroom, g)   # a later firing the same day makes no call and changes no row
def test_every_firing_leaves_a_last_run_note(newsroom, g)     # also a firing that did nothing; its `at` moves with the clock
def test_returned_and_cap_reached_leave_notes(newsroom, g)
def test_one_edition_a_day(newsroom, g)                       # second firing after publication: {"edition": None, ...}, no call
def test_nothing_starts_before_the_hour(newsroom, g)          # clock at 2026-12-25T03:59:00Z (05:59 in Athens): no request at all, not even the model list
def test_day_is_the_owners_day_not_utc(newsroom, g)           # with `not_before` replaced by 00:00 for this test and the clock at 2026-12-25T22:30:00Z (00:30 on the 26th in Athens): an edition starts and its `day` is "2026-12-26"
def test_not_before_is_read_in_the_owners_zone(newsroom, g)   # shipped config (06:00): at 2026-12-25T03:59:00Z nothing starts; at 04:00:00Z an edition starts (Athens is two hours ahead of UTC in December)
def test_gateway_closed_still_closes_a_past_deadline_edition(newsroom, g)   # g.down(): the open edition past its deadline is settled from what it has
def test_killed_run_is_continued(newsroom, g)                 # the model's behaviour raises KeyboardInterrupt on the 3rd answer call; run_once propagates it; a second run_once closes the interrupted attempt, appoints a standby for that slot, and publishes; no editor has two attempts for the same assignment
def test_standby_fills_a_failed_slot_in_the_same_firing(newsroom, g)
# The `newsroom` fixture checks these on teardown, for every test in the file: no published matchup has fewer than two entries, two entries of one family, or an entry created after `published_at`; no closed edition has an `open` matchup or a `pending`/`waiting` assignment; at most one edition is open; no attempt of purpose `answer` lacks an assignment.
def test_fixture_invariants_catch_a_bad_database(newsroom)    # a hand-made published matchup with two entries of one family makes the checking helper raise AssertionError
def test_closed_gateway_stops_the_loop_without_spending_the_cap(newsroom, g)   # unreachable on the first answer: one answer attempt, calls_used 1 (the chief only), assignments still pending; twenty more firings against the closed gateway leave calls_used at 1
```
- [ ] **Step 2: Run** `uv run pytest -q tests/test_newsroom.py`. Expected: the new tests fail on the missing names.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** with message "Run one newsroom firing: close, continue, publish".

### Task 7: Commands, status and the development timer

**Files:**
- Modify: `src/aiportal/cli.py`
- Create: `ops/dev/aiportal-newsroom.service`, `ops/dev/aiportal-newsroom.timer`
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: `run_once`, `Newsroom`, `open_db`, `load_newsroom_config`, `load_prompts`, `make_client`, `_gateway_version`, `_cannot_use` (all existing in `cli.py` or produced above).
- Produces:
  - `aiportal newsroom-run`: loads settings, roster, config and prompts; takes a non-blocking exclusive `fcntl.flock` on `<data_dir>/newsroom.lock` exactly as `_poll_once` does on `poll.lock`; when another run holds it, prints `another run holds the lock: nothing done` and exits 0; otherwise opens the database, runs `run_once` with the clock `cli._now` (a new module-level function returning `datetime.now(UTC)`, which tests replace exactly as they replace `cli.make_client`), prints one line `edition=<id|none> matchup=<state|none> calls=<n> note=<text|none>` and exits 0. `ConfigError`, `DatabaseError` and `sqlite3.OperationalError` (the database locked for longer than the busy timeout, or a full disk) join the errors `main` already turns into a message on stderr and exit 1; the next firing then closes whatever was cut off (`close_interrupted`). This is also the README's hook (design 6.3): the same command run by hand.
  - `aiportal newsroom-status`: makes no model call (the model list only). Prints, one per line: when the newsroom last ran (the `last_run` note; `never` when there is none, which is how a timer that never fired shows); every other note of today and yesterday with its kind, time and detail; the last edition's day, state, `planned_by` and `calls_used` against the cap; the last published matchup's prompt id, entry count and `voting_closes_at`; attempts in the last edition counted by outcome and, for every attempt that has any, by check code (so a day on which every answer named a model says `names_a_model`, and a call cut off by a kill says `interrupted`); how many roster models are on duty by the ready flag; how many had an accepted answer in the last 24 hours (information only); the last published matchup's `published_at`, followed, when no matchup was published in the last 48 hours (see "Decisions made here"), by the line `WARNING: no matchup published in the last 48 hours`; whether the gateway answered; the installed gateway version; the last `X-Routed-Via` value stored. With no database file it prints `no newsroom data yet` and exits 0. Nothing it prints contains the key.
  - The two unit files follow `ops/dev/aiportal-poll.service` and `.timer` as they are now: the service is `Type=oneshot`, `TimeoutStartSec=60min` (16 calls of at most 180 seconds is 48 minutes, plus the model list before each standby), `WorkingDirectory` and `ExecStart` under `%h/.local/share/aiportal-runtime/newsroom` (a frozen checkout, as the poll uses), running `aiportal newsroom-run`; the timer is `OnCalendar=*:0/15`. They are committed, not installed, by the implementer.

- [ ] **Step 1: Write the failing tests** in `tests/test_cli.py`, using that file's existing `isolated_settings` and `standin_cli` fixtures (the second replaces `cli.make_client` with one built on the stand-in's transport). Add to `isolated_settings` a `monkeypatch.delenv(..., raising=False)` for `AIPORTAL_DB_FILE`, `AIPORTAL_NEWSROOM_FILE` and `AIPORTAL_PROMPTS_FILE`, so a developer's own environment cannot reach the tests. Every new test replaces `cli._now` with a function returning 2026-12-25T08:00:00Z, so no result depends on the hour the suite is run:

```python
def test_newsroom_run_prints_one_line_and_exits_zero(...)     # a full edition against the stand-in: "edition=1 matchup=published calls=5 note=none"
def test_newsroom_run_exits_when_the_lock_is_held(...)        # the test holds the flock: message, exit 0, no request sent
def test_newsroom_run_with_a_bad_config_exits_one(...)        # message names the file; no request sent
def test_newsroom_status_without_data(...)                    # "no newsroom data yet", exit 0
def test_newsroom_status_after_an_edition(...)                # each line above present; the key string absent from stdout and stderr
def test_newsroom_status_warns_when_nothing_was_published_for_48_hours(...)   # last published 47 h ago: no WARNING; 49 h ago: the WARNING line; never published and first edition 49 h old: the WARNING line; a database with no edition at all, or a first edition 1 h old: none
def test_newsroom_status_counts_answering_models_without_warning(...)     # four editors with an accepted answer in the last 24 hours: the count line says 4 and no line says WARNING for it; a rejected answer, an off-roster editor and a 25-hour-old answer do not count
def test_newsroom_status_tells_the_reasons_apart(...)         # five databases: gateway closed all day, too few editors, every answer failed its checks, cap reached, never ran - five different outputs, each naming its reason
```
- [ ] **Step 2: Run** `uv run pytest -q tests/test_cli.py`. Expected: the new tests fail on the unknown command.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** with message "Add the newsroom commands and the development timer".
- [ ] **Step 6 (controller, real gateway, after the roster has been re-picked from the sweep):** with `AIPORTAL_DB_FILE` pointed at a scratch file, run `uv run aiportal newsroom-run` once by hand, then `uv run aiportal newsroom-status`. Read every entry and every attempt row. Record in `docs/measurements/<date>-n1-first-edition.md`: who planned, who was asked, each outcome and duration, each check code, the calls used, whether a matchup was published. This run is evidence about the real gateway, not a test; a matchup that is `returned` because one model answered is a valid result to report. Watch for `names_a_model`: the prompts `misunderstood`, `change-one-thing` and `letter-to-successor` invite an answer that names a model or a company, and with two models answering one dropped answer returns the matchup; if that is what happens, say so and propose rewording those prompts.
- [ ] **Step 7 (controller):** only if Step 6 published a matchup, install the timer from a frozen checkout as the poll's was, let it run for three days, and report each day's line to the owner. The scratch database from Step 6 is not the production one; the timer uses the default `db_file`.

## Not in this plan

- Anything a reader sees: pages, votes, the reveal rule's comparison, the ranking, profiles, RSS (plan F). This plan only stores `published_at` and `voting_closes_at`.
- News: feeds, the fetcher's use, the second-model check, single-author stories, the top-story matchup (plan N2). `matchup.kind` is constrained to `prompt` until then.
- Withdrawing a piece, backups, system-wide services, accounts, Caddy (plans F and D).
- How a warning reaches the owner beyond the status command (an open point for the owner).
- Re-picking the roster from the sweep of ready models: a separate small piece of work the owner approved on 2026-12-24. Task 7 Step 6 waits for it; Tasks 1 to 7 Step 5 do not.
- Approving suggested prompts into the bank: the operator copies them from the `suggestion` table into `config/prompts.toml` by hand for now.

## Known limits, accepted

- The naming check matches names as written. A model that spells a name oddly to get round it (`0penAI`, `G P T`) is not caught; design 6.6 asks for whole-word matching and no more.
- The refusal check for answers is narrow on purpose. A long, polite non-answer passes the checks and is left to the readers' votes.
- `Europe/Athens` is read from the system's time zone data (present on this machine, checked 2026-12-24).

## Stand-downs

From the panel review of this plan (2026-12-24: one solo pass, four rounds with the review peer and one outside reviewer's read). Set aside as below the floor:

- A note keeps the first and the latest time a thing happened on a day, not each time between, so a gateway that opened and closed repeatedly reads the same as one closed throughout. The call log (`calls.jsonl`) and the `attempt` rows hold the detail.
- The exact wording and order of the `newsroom-status` lines is left to the implementer; the tests pin what each line must contain.
