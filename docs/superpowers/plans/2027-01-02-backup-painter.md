# Backup Painter Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** From the second day the usual painter fails on a model's first portrait, a painter on the owner's private Hugging Face Space paints it; the owner can also choose the Space's two painters by command.

**Architecture:** A painter in `config/portraits.toml` may name a `space`. A new module `src/aiportal/space.py` is the only code that talks to the Space and returns the same `Painting` as the gateway's client, so checks and storing stay as they are. The timer gets a second, guarded part that runs only when the usual part found nothing due; the commands wake the Space before they take the newsroom's lock.

**Tech Stack:** Python 3.14, httpx 0.29, SQLite (schema 7, unchanged), pytest, uv, ruff.

**Spec:** `docs/superpowers/specs/2027-01-02-backup-painter-design.md`. Read it with this plan; where they differ the spec wins, and the difference is reported.

## Global Constraints

- No new dependency, no schema change, no change of a template, a page text or the privacy page.
- The token is in no log, message, exception, note or repository file; it goes only to `https://huggingface.co` and the Space's own host.
- Every HTTP client: `trust_env=False`, redirects not followed, certificates checked, `Accept-Encoding: identity`.
- Bounds: three painting steps share `painter_timeout_s` (120); silence at most 60 s; stage question 20 s; waking call 10 s; body 8 MB; command waits at most 5 minutes, asking every 5 s.
- Failure reasons of a painter on a Space begin with `backup: `.
- Tests make no network request and never read the owner's files. Outside pytest never run the `aiportal` program. Never touch `/var/lib/aiportal`, `/etc/aiportal`, `/opt/aiportal`, `~/.local/share/aiportal*`, `~/.config/aiportal`.
- Comments and messages in the repository's plain English style; a comment says why, not what.
- Gate of every task: its own test files and `uv run ruff check src tests ops scripts` (`All checks passed!`).
- Commit messages end with `Co-Authored-By:` and the true name of the model that wrote the code.

## Review Focus

1. The token file ends with a newline or a Windows line end: it works as if it had none. (Task 2, client made from `read_gateway_key`)
2. The owner runs a command while the timer's firing is painting: after the wake the command says that a run is in progress, and stores nothing. (Task 4)
3. The Space answers `complete` with data in another form (empty list, no `url`, not JSON, `null`): one failure of the day, never a traceback. (Task 2)
4. The portrait is withdrawn or remade by the owner while the backup paints: the owner's later word stands, as with the usual painter. (Task 3)
5. The same face waits for days with the Space paused: one failure a day, one short question, and the log does not fill at every firing. (Task 3)

## Files

| File | Responsibility |
|---|---|
| `src/aiportal/portrait_config.py` | `space` and `credit` of a painter; which is the backup |
| `src/aiportal/settings.py` | where the token file is |
| `src/aiportal/gateway.py` | lends its bounded reading and its call log |
| `src/aiportal/space.py` (new) | all talk with the Space; waking it for a command |
| `src/aiportal/portraits.py`, `newsroom.py` | the timer's backup part |
| `src/aiportal/cli.py`, `portrait_admin.py` | commands and list |
| `tests/space_standin.py` (new) | a false Space for all tests |

---

### Task 1: The settings

**Files:**
- Modify: `src/aiportal/portrait_config.py`, `src/aiportal/settings.py:19-54,125-139`, `config/portraits.toml` (end), `tests/conftest.py` (`no_settings_file`), `README.md` (settings table, after `AIPORTAL_GATEWAY_KEY_FILE`)
- Test: `tests/test_portrait_config.py`, `tests/test_settings.py`

**Interfaces — Produces:**

```python
@dataclass(frozen=True)
class Painter:
    name: str
    id: str
    space: str | None = None   # "owner/name": on that Space, not behind the gateway
    credit: str | None = None  # as written in the file; None when the file has none

    @property
    def credited(self) -> str: ...  # credit, else name: what is stored and shown

def backup_of(painters: Sequence[Painter]) -> Painter | None: ...  # the first with a space

class PortraitConfig:
    @property
    def backup(self) -> Painter | None: ...

Settings.space_token_file: Path   # AIPORTAL_SPACE_TOKEN_FILE, default ~/.config/aiportal/hf.token
```

- [ ] **Step 1: Write the failing tests.** In `test_portrait_config.py` (`GOOD`, `_refusal` are there; `_with(table)` appends a `[[painters]]` table to `GOOD`):

```python
SPACE = 'name = "space-x"\nid = "x-4b"\nspace = "ckir/portrait-painter"\n'

def test_a_painter_on_a_space_is_the_backup(tmp_path):
    config = load(tmp_path, _with(SPACE + 'credit = "x-4b"\n') + _table(SPACE.replace("space-x", "space-y")))
    assert config.backup == Painter("space-x", "x-4b", "ckir/portrait-painter", "x-4b")
    assert config.backup.credited == "x-4b"
    assert config.painter("space-y").credited == "space-y"
    assert config.painter(None).space is None and config.painter(None).credited == "flux-2-klein-9b"

def test_without_a_space_there_is_no_backup():
    assert load_portrait_config(Path(FROZEN_ENV["AIPORTAL_PORTRAIT_FILE"])).backup is None

@pytest.mark.parametrize("space", ["", "ckir", "ckir/", "/x", "a/b/c", "Ckir/x", "-a/x", "a-/x", "a/-x", "a/x-", "a.b/x", "a/x\\n", "a/x y"])
def test_a_space_that_is_no_space_name_is_refused(tmp_path, space): ...   # "the space of space-x is not a valid space name"

@pytest.mark.parametrize("value", ["1", "true", '["a/b"]'])
def test_a_space_or_credit_that_is_no_string_is_refused(tmp_path, key, value): ...   # for key in ("space", "credit")

@pytest.mark.parametrize("credit", ["", "a b", "A", "a/b"])
def test_a_credit_of_other_characters_is_refused(tmp_path, credit): ...   # "the credit of space-x is not a valid name"

def test_the_first_painter_may_not_be_on_a_space(tmp_path): ...   # "the first painter may not have a space"
```

  and the shipped file: `backup == Painter("space-flux-2-klein-4b", "flux-2-klein-4b", "ckir/portrait-painter", "flux-2-klein-4b")`, `painter("space-z-image-turbo") == Painter("space-z-image-turbo", "z-image-turbo", "ckir/portrait-painter", "z-image-turbo")`, and these two are the last two of its `painters`.
  In `test_settings.py`: the default is `Path.home() / ".config/aiportal/hf.token"`; `{"AIPORTAL_SPACE_TOKEN_FILE": "~/t"}` expands; the name joins `test_the_setting_names` and the list of `test_an_empty_variable_is_unset`.
- [ ] **Step 2:** `uv run pytest -q tests/test_portrait_config.py tests/test_settings.py` → FAIL (`Painter` takes 2 arguments; no `space_token_file`).
- [ ] **Step 3: Implement.** Match with `re.fullmatch`; a Space name is `[a-z0-9]([a-z0-9-]*[a-z0-9])?/[a-z0-9]([a-z0-9-]*[a-z0-9])?`. The `auto` refusal stays for every painter. `config/portraits.toml` gets the spec's two tables word for word, with a comment: a painter on the owner's private Hugging Face Space; the first of them is the backup, which steps in from the second day the default fails; `credit` is the name the site shows.
- [ ] **Step 4:** In `no_settings_file` add `monkeypatch.setenv("AIPORTAL_SPACE_TOKEN_FILE", str(nowhere / "hf.token"))`, so that no test can read the owner's token. README row: `` `AIPORTAL_SPACE_TOKEN_FILE` | `~/.config/aiportal/hf.token` ``.
- [ ] **Step 5:** Run Step 2's command → all pass; then `uv run pytest -q tests/test_portraits.py tests/test_cli.py tests/test_portrait_admin.py` → all pass; ruff.
- [ ] **Step 6: Commit** `Portraits: a painter may be on a Space, and the first such is the backup`.

---

### Task 2: The client of the Space

**Files:**
- Create: `src/aiportal/space.py`, `tests/space_standin.py`, `tests/test_space.py`
- Modify: `src/aiportal/gateway.py:248-310,367-471`

**Interfaces — Consumes:** `gateway.Attempt`, `Painting`, `RoutedVia`, `_TRANSPORT_ERRORS`; the clock always as `gateway._monotonic()`, through the module, so that one patch holds for both files.
**Produces:**

```python
# gateway.py
def send_bounded(http: httpx.Client, request: httpx.Request, deadline: float) -> httpx.Response: ...
    # lines 293-310 as they are: deadline, 8 MB, a compressed body dropped unread
class LoggedCalls:            # base of GatewayClient and SpaceClient; holds self._call_log
    def _open_log(self): ...                        # moved as it is
    def _log(self, file: TextIO, attempt: Attempt) -> None: ...   # moved as it is
    def _logged[T](self, call: Callable[[], tuple[Attempt, T]]) -> tuple[Attempt, T]: ...
        # opens the log before `call`, writes one line after it; a log that fails after the call is a warning

# space.py
class SpaceUnreached(Exception): ...                 # nothing is known of the Space now
class SpaceRefused(Exception):                       # an answer that says no, or says nothing
    status_code: int | None                          # None: a 200 without a readable stage
ASLEEP: frozenset[str] = {"SLEEPING"}
STARTING: frozenset[str] = {"APP_STARTING", "BUILDING"}
PAINTS: frozenset[str] = {"RUNNING", "RUNNING_BUILDING", "RUNNING_APP_STARTING"}

class SpaceClient(LoggedCalls):
    def __init__(self, space: str, token: str, *, transport: httpx.BaseTransport | None = None,
                 call_log: Path | None = None, clock: Callable[[], datetime] = _utc_now) -> None: ...
    # context manager with close(), as GatewayClient
    def stage(self) -> str: ...      # raises SpaceUnreached, SpaceRefused
    def wake(self) -> None: ...      # raises SpaceUnreached
    def paint(self, painter_id: str, prompt: str, *, purpose: str, timeout_s: float) -> Painting: ...

def wait_until_awake(client: SpaceClient, say: Callable[[str], None]) -> str | None: ...
    # None when it may paint, else the end of the sentence "no portrait made: ..."
_sleep = time.sleep                  # patched by tests

# tests/space_standin.py
class StandInSpace:
    transport: httpx.MockTransport
    requests: list[httpx.Request]    # every request, whatever its host
    stages: list[str | Callable[[httpx.Request], httpx.Response]]   # the last one repeats
    def paint(self, picture: bytes) -> None: ...            # the recorded good answers
    def on(self, step: str, behave: Callable[[httpx.Request], httpx.Response]) -> None: ...
        # step: "wake", "call", "events", "picture"
    def asked(self) -> list[str]: ...                       # the steps in order: "stage", "wake", "call", "events", "picture"
```

The false Space answers 404 to any request without `Authorization: Bearer <TOKEN>` and fails the test on a host other than `huggingface.co` and `ckir-portrait-painter.hf.space`. Its event stream is, with real line ends, `event: heartbeat\ndata: null\n\nevent: complete\ndata: [{"path": "/tmp/gradio/a/image.png", "url": "https://ckir-portrait-painter.hf.space/gradio_api/file=/tmp/gradio/a/image.png", "orig_name": "image.png"}]\n\n`.

- [ ] **Step 1: Refactor the gateway's client alone.** Move, do not rewrite: `send_bounded`, `LoggedCalls`. `_call` keeps its behaviour by passing its inner part to `_logged`. `uv run pytest -q tests/test_gateway.py` → all pass, with that test file unchanged. Commit `Gateway: the bounded reading and the call log can be lent`.
- [ ] **Step 2: Write the false Space and the failing tests** in `tests/test_space.py`. `TOKEN = "hf_test-secret-777"`, `HOST = "https://ckir-portrait-painter.hf.space"`; fixture `space` gives `(standin, client)` with a call log in `tmp_path`. After each test a fixture asserts that `TOKEN` is in neither the call log nor `caplog.text` (at DEBUG).

| Test | Asserts |
|---|---|
| `test_the_stage_is_asked_of_hugging_face` | `GET https://huggingface.co/api/spaces/ckir/portrait-painter/runtime`, bearer token, returns `"RUNNING"`; asks for `identity`; all four timeouts 20 |
| `test_a_lost_stage_question_is_unreached` | `ConnectError`, `ConnectTimeout`, `ReadTimeout`, `ReadError`, `RemoteProtocolError`, status 429, 500, 503 → `SpaceUnreached`; its `str`, `__cause__` and `__context__` hold no transport text |
| `test_a_refused_stage_question` | 404, 401, 302 → `SpaceRefused` with that `status_code`; the redirect is not followed |
| `test_an_answer_without_a_stage` | `[]`, `{}`, `{"stage": 1}`, `{"stage": "sleeping now"}`, `{"stage": "A" * 41}`, text that is no JSON, a gzip body → `SpaceRefused`, `status_code is None` |
| `test_waking_paints_nothing` | `POST HOST/gradio_api/call/paint` with body `{"data": []}`; all four timeouts 10 |
| `test_waking_needs_no_answer` | `ReadTimeout`, `WriteTimeout`, `PoolTimeout`, `ReadError`, `RemoteProtocolError`, `LocalProtocolError`, 404, 500, 200, a compressed body → returns None; `ConnectError`, `ConnectTimeout` → `SpaceUnreached` |
| `test_a_picture_is_painted` | `Painting(picture=b"png", painted_by="flux-2-klein-4b")`; `attempt`: `answered`, 200, purpose `painting`, `routed_via_raw == "huggingface/ckir/portrait-painter/flux-2-klein-4b"`; the call's `data == [prompt, "flux-2-klein-4b", seed]`, `type(seed) is int and 0 <= seed <= 2147483647`; `asked() == ["call", "events", "picture"]`; each with the token; one log line |
| `test_the_seed_changes` | 5 paintings, more than one seed |
| `test_the_event_id_is_checked` | `""`, `"a/b"`, `".."`, `"a?b"`, `"a#b"`, `"a" * 101`, `"é"`, `"a\n"`, `7`, missing, `[]` as the body → `error`; `asked() == ["call"]` |
| `test_other_events_and_comments_are_passed_over` | heartbeats, `: comment`, `event: generating` with data, CRLF line ends → painted |
| `test_the_first_end_decides` | `error` before `complete` → `error`; `complete` before `error` → painted |
| `test_half_a_stream_is_an_error` | empty; only heartbeats; `event: complete` without a data line; cut in the middle of the data → `error`, no picture asked |
| `test_data_in_another_form_is_an_error` | `null`, `[]`, `[null]`, `[{}]`, `[{"url": 1}]`, `{"url": "x"}`, no JSON, deeply nested JSON (`"[" * 100000`) → `error`, no exception, no picture asked |
| `test_the_address_of_the_picture_is_judged` | each of the bad addresses below → `error`, no picture asked |
| `test_the_address_is_read_as_the_library_reads_it` | host in capitals and `:443` → fetched from the lower-case host; a space in the file name → fetched as `%20` |
| `test_a_fault_of_a_step` | for each of `call`, `events`, `picture`: 404 and 500 → `error` with that `status_code`; 429 → `refused`; 302 to another host → `error`, not followed; `ReadTimeout` → `timeout` |
| `test_only_a_first_call_without_a_connection_is_unreached` | `ConnectError`, `ConnectTimeout` in `call` → `unreachable`; in `events` and `picture` → `error` and `timeout`, `status_code is None` in all |
| `test_the_three_steps_share_one_deadline` | `gateway._monotonic` patched; each step takes 50 of 120 s: the steps' read timeouts are 60, 60, 20; a step that leaves nothing → `timeout` and the next is not asked |
| `test_a_body_too_long_or_compressed` | for each step, with `gateway._MAX_BODY_BYTES` small, and with `Content-Encoding: gzip` → `error` |
| `test_an_empty_picture_is_an_error` | `b""` → `error`, `picture is None` |
| `test_an_error_that_quotes_the_token_is_not_repeated` | `LocalProtocolError(f"... {TOKEN}")` in `stage`, `wake` and each step of `paint`: the token in no result, exception, `__context__`, `__cause__`, log line or log message |
| `test_no_proxy_of_the_environment_is_used` | as `test_client_ignores_proxy_environment` in `test_gateway.py` |
| `test_the_line_end_of_a_token_file_does_no_harm` | a 0600 file `TOKEN + "\r\n"` read by `read_gateway_key` gives a client whose header is exactly `Bearer TOKEN` |

Bad addresses: `http://…` on the host; another host; `HOST + ":444/…"`; `https://u@ckir-portrait-painter.hf.space/…`; `https://ckir-portrait-painter.hf.space\@evil.example/…`; the host with a last dot; `HOST/other/file=/a`; `HOST/gradio_api/file=/tmp/../a`; the same with `%2e%2e` and with `/./`; `HOST/gradio_api/file=/a?x=1`; `…/a#x`; `…/a\n`; `HOST:99999/…`; `""`.

  `wait_until_awake`, with `space._sleep` and `gateway._monotonic` patched to one false clock:

| Test | Stages | Result |
|---|---|---|
| awake at once | `RUNNING` | `None`, nothing said, no `wake`, no sleep |
| asleep | `SLEEPING, APP_STARTING, APP_STARTING, RUNNING` | `None`; said once `waking the painter, this takes about two minutes`; `asked() == ["stage", "wake", "stage", "stage", "stage"]`; sleeps of 5 s |
| still asleep | `SLEEPING, SLEEPING, RUNNING` | two `wake` |
| starting | `BUILDING, RUNNING` | said once, no `wake` |
| a question and a waking call lost on the way | `SLEEPING`, lost, 503, `RUNNING` | `None` |
| first question lost, or 429, or 500 | | `the painter cannot be reached`, no sleep |
| paused, also after `SLEEPING` | `PAUSED` | `the painter is not running (PAUSED)` |
| refused | 404 | `the painter refused the question (status 404); check the token file` |
| no stage | `{}` | `the painter's answer was not understood` |
| never | `APP_STARTING` for ever | `the painter did not wake (APP_STARTING)`, after at least 290 and at most 300 s |

- [ ] **Step 3:** `uv run pytest -q tests/test_space.py` → FAIL (no module `aiportal.space`).
- [ ] **Step 4: Implement `space.py`.** What the tests leave open:
  - A stage is `[A-Z_]{1,40}`, by `fullmatch`; anything else is no stage.
  - `SpaceUnreached` and `SpaceRefused` are raised after the `try`, as `list_models` does, and carry this code's own words.
  - In `paint` the three steps run inside one `_logged` call and give one `Attempt`: `model_id` the painter's id, `status_code` of the answer of the step that ended it, None when that step brought none (so a lost connection in the second step is `error`, not `error 200`), `routed_via` always set. `painted_by` is the painter asked for, only with a picture.
  - Each step's timeout is `httpx.Timeout(left, read=min(left, 60))`, `left` being what the deadline leaves; `left <= 0` ends it as a timeout.
  - The stream is read whole by `send_bounded`, decoded as UTF-8 with replacement and split at `\n` only, as `_read_stream` does; an event ends at a blank line or the end of the text, and its data are its first `data:` line.
  - The address: a string, without `?`, `#` or a `.`/`..` part in `urllib.parse.unquote` of it; then `httpx.URL`, whose `scheme`, `host`, `port` (None), `userinfo` (empty) and decoded `path` (begins with `/gradio_api/file=`, no such part) are checked; that very `httpx.URL` is fetched.
  - `RecursionError` counts as unreadable JSON.
- [ ] **Step 5:** `uv run pytest -q tests/test_space.py tests/test_gateway.py` → all pass; ruff.
- [ ] **Step 6: Commit** `Portraits: a client for the painter on the owner's Space`.

---

### Task 3: The timer

**Files:**
- Modify: `src/aiportal/portraits.py`, `src/aiportal/newsroom.py:45-57,565-575,593-618`, `src/aiportal/cli.py` (`make_client` 98; `_newsroom_run`)
- Test: `tests/test_portraits.py`, `tests/test_newsroom.py`, `tests/test_cli.py`

**Interfaces — Consumes:** Task 1's `Painter.credited`, `PortraitConfig.backup`; Task 2's `SpaceClient`, stages, exceptions, `StandInSpace`.
**Produces:**

```python
# newsroom.py
Newsroom.open_space: Callable[[str], SpaceClient] | None = None   # raises SettingsError without a usable token file

# portraits.py
@dataclass(frozen=True)
class Unreached:
    who: str = "gateway"             # or "painter"

def remake(newsroom, editor, painter, made_by, space: SpaceClient | None = None) -> Made | Failed | Unreached
def repaint(newsroom, editor_id, painter, made_by, space: SpaceClient | None = None, began: datetime | None = None) -> Made | Failed | Unreached
    # `began`: when the try began, now without it; its day is the day a failure is noted for
    # `space`: the open client of painter.space; the caller opens and closes it
def words_to_paint(db: sqlite3.Connection, editor_id: str) -> int | None    # the id repaint would paint
def pictures_work() -> bool                                                 # `_pictures_work`, now public
def work_backup(newsroom: Newsroom) -> str | None   # "made", "failed", "waking", "unreached" or None

# cli.py
def make_space_client(settings: Settings, space: str) -> SpaceClient
    # read_gateway_key(settings.space_token_file, kind="Hugging Face token file"), call log data_dir/"calls.jsonl"
```

- [ ] **Step 1: Write the failing tests** in `test_portraits.py`. Helpers: `backed(newsroom, standin)` returns the newsroom with two Space painters appended (`replace`) and an `open_space` that counts its calls and gives `SpaceClient("ckir/portrait-painter", TOKEN, transport=standin.transport)`; `next_day(newsroom)` moves the clock 24 h and calls `no_edition_today`; `fire(newsroom)` returns `run_once(newsroom)["portrait"]` with the clock moved 15 minutes before it.

| Test | Asserts |
|---|---|
| `test_the_backup_steps_in_on_the_second_day` | usual painter 502. Day one: `failed`, `None`, and the Space never asked. Day two: `failed` (usual), then `made`; the portrait is public, `painter == "flux-2-klein-4b"`, `made_by == "timer"`, the words are the kept ones; the painting attempt's `routed_via` is `huggingface/ckir/portrait-painter/flux-2-klein-4b` |
| `test_the_usual_painter_goes_first_each_day` | Space `PAUSED`; on days two and three the first call of the day is the usual painter's |
| `test_the_third_day_still_has_its_backup` | usual 502, Space failing until day three: on day three `failed`, `made`, though the words have had their three tries |
| `test_new_words_on_the_fourth_day` | both failing: day four asks the model anew, and after the usual painter's failure the backup paints the **new** words, by the earlier day's failure on old ones |
| `test_the_backups_failures_are_not_the_usual_painters` | rows with `backup: error 500` by the timer on two days and one usual failure: kept words are not given up. And an earlier day with `backup: error 500` by the timer only, with a usual failure today → None: the backup's row is no earlier failure of the usual painter; the same with the two days changed about |
| `test_what_makes_no_model_due_for_the_backup` | parametrized, each None and no request to the Space: no failure today; failure today only; today's failure by a command; the earlier one by a command; today's with step `words`; either one `pillow_missing`; today's before the words were kept; words not kept; a withdrawn, replaced or public portrait; the backup failed today by the timer |
| `test_a_failed_command_does_not_stop_the_backup` | a `backup: timeout` of today by `command` → `made` |
| `test_the_stages` | each row of the spec's table: result, steps asked, failure row. Reasons: `backup: stage PAUSED`, `backup: stage RUNTIME_ERROR`, `backup: stage error 404`, `backup: stage unreadable`; painting faults `backup: error 500`, `backup: timeout`, `backup: refused`, `backup: one_colour` for a picture that `pictures.prepare` refuses |
| `test_a_sleeping_space_is_painted_on_at_a_later_firing` | `SLEEPING` → `waking`; `APP_STARTING` → `waking`; `RUNNING` → `made`; no failure row, no attempt row before the last |
| `test_a_lost_first_call_is_unreached_and_tried_again` | `unreached`, no failure row; the next firing paints |
| `test_one_model_a_firing_in_roster_order` | two due: first, then second |
| `test_another_models_first_try_goes_before_the_backup` | with A due for the backup and B new, B is asked first |
| `test_the_gates_hold_for_the_backup` | open edition; switch off; before `not_before` → None, Space not asked |
| `test_without_a_token_the_firing_goes_on` | `open_space` raises `SettingsError("m")`: `portrait` None, one note of kind `backup_token` with text `m` after two firings; a firing with nothing due does not call `open_space`; a firing with the edition, interview and translation parts due is as without the backup |
| `test_without_a_backup_or_an_opener_nothing_changes` | no Space painter; `open_space=None` → None |
| `test_an_unforeseen_fault_ends_the_backup_only` | `open_space` raises `RuntimeError("secret words")`: `work_translations` and `work_paintings` still run, note `backup_error` is `RuntimeError`, `secret words` in neither log nor note |
| `test_the_owners_later_word_stands` | the portrait changes while the backup paints → stored `replaced`, as the usual painter's test does |
| `test_a_paused_space_costs_one_question_a_day` | four firings of one day after the usual failure → one `stage` request, one failure row |
| `test_a_try_across_midnight_counts_for_the_day_it_began` | the clock passes midnight during the stage question, then a stage of `PAUSED`, and then a painting that fails: the failure row has the day before, and the new day begins with the usual painter |
| `test_a_space_painter_by_command` | `remake(..., "command", space)` with the gateway's model disconnected → `Unreached("gateway")`; with the Space's first call lost → `Unreached("painter")`; `repaint` stores `credited`; without Pillow the reason is `backup: pillow_missing`; refused words have no prefix |

  `test_cli.py`: `newsroom-run` twice with a Space painter in the file, a model due for the backup and no token file, both ending 0. The first publishes the duel as in `test_a_bad_portraits_file_does_not_stop_the_matchup` and does not come to the portraits (it called models); the second, with nothing else due, prints `portrait=none` and `note=backup_token`. With an open (0644) and an empty file the same.
- [ ] **Step 2:** `uv run pytest -q tests/test_portraits.py` → the new ones FAIL (no `work_backup`).
- [ ] **Step 3: Implement.**
  - The gates of `work_portrait` (switch, hour, open edition) move into one function that both parts call.
  - The due model is one SQL statement: a `portrait` row in state `words`, no row in another state, and the spec's conditions 2 to 4; `usual` means `reason NOT LIKE 'backup: %' AND reason != 'pillow_missing'`. Condition 2 has `at >= words_at`, condition 3 `day < today`. `_has_words_to_paint` uses the same meaning of usual. Order by the roster.
  - `_paint` calls `space.paint` when `painter.space` is set, else `newsroom.client.paint`; `_publish` stores `painter.credited`; the prefix is put on in one place, for step `picture` only.
  - `run_once`: when `work_portrait` was asked and gave None, `_guarded(newsroom, "backup_error", lambda: work_backup(newsroom), <log>)`. The log line is made as `_log_painting_error` makes it, class and places only; share its body.
  - `_newsroom_run` passes `open_space=lambda space: make_space_client(settings, space)`.
  - `work_backup` reads the clock once, at its start: that reading gives the gates, the day of the query and `began`.
  - With a model due, `pictures_work()` is asked before anything of the Space: without Pillow the day's failure `backup: pillow_missing` is noted, the result is `failed` and the Space is not asked (a test of its own).
  - The client is opened only once a model is due, and always closed.
- [ ] **Step 4:** `uv run pytest -q tests/test_portraits.py tests/test_newsroom.py tests/test_cli.py tests/test_space.py` → all pass; ruff.
- [ ] **Step 5: Commit** `Newsroom: from the second day a painter on the owner's Space steps in`.

---

### Task 4: The commands, the list and the texts

**Files:**
- Modify: `src/aiportal/cli.py` (`_paint_command`, `_portrait_outcome`, the `portraits` branch), `src/aiportal/portrait_admin.py:19-24,56-58`, `README.md` (commands table, portraits passage), `docs/superpowers/specs/2026-12-28-model-portraits-design.md:107`
- Test: `tests/test_cli.py`, `tests/test_portrait_admin.py`

**Interfaces — Consumes:** `make_space_client`, `wait_until_awake`, `words_to_paint`, `pictures_work`, `Unreached.who`, `backup_of`.
**Produces:** `ListingConfig.space_fault: str | None = None` (why the token file cannot be used).

- [ ] **Step 1: Write the failing tests.** In `test_cli.py` a fixture `space_cli` on top of `portraits_cli`: a portraits file with the two Space painters, a good token file, `cli.make_space_client` replaced by one with the false Space's transport that still reads the token file. `run` also asserts that the token is in no output.

| Test | Asserts |
|---|---|
| `test_a_space_painter_by_command` | remake with `--painter space-flux-2-klein-4b` → `(0, "portrait 1 of glm-5.3 is public, painted by flux-2-klein-4b\n", "")`; repaint with `space-z-image-turbo` → `painted by z-image-turbo`; the gateway's painter is never asked |
| `test_the_space_is_woken_before_the_lock_and_the_model` | `SLEEPING, APP_STARTING, RUNNING`: stdout begins with `waking the painter, this takes about two minutes\n`; at each stage question the newsroom's lock is free and the model has not been asked |
| `test_a_space_that_cannot_paint_stops_the_command` | each message of `wait_until_awake`'s table as `no portrait made: <message>\n` on stderr, status 1; no portrait, failure or attempt row; model not asked |
| `test_what_costs_nothing_is_checked_first` | unknown model, unknown painter, repaint without words, no Pillow (`no portrait made: Pillow is missing`), no token file, token file 0644, for both commands an empty database file, and for a remake no key file of the gateway: status 1, its message (the last two: the message of today), and no request to the Space or the gateway |
| `test_a_run_in_progress_after_the_wake` | lock held: `a newsroom run is in progress; try again when it has finished`, status 1, the model not asked |
| `test_who_was_not_reached_is_named` | `no portrait made: the gateway was not reached`; `no portrait made: the painter was not reached` |
| `test_no_command_uses_the_backup_by_itself` | usual painter 502, no `--painter`: `picture: error 502`, the Space never asked |

  In `test_portrait_admin.py`: `painters: flux-2-klein-9b (default), flux-2-dev, space-x (backup), space-y`; with `space_fault="m"` a next line `the painters on a Space cannot be used: m`; without a Space painter the list is as now and `test_cli.py` shows that the token file is not read then. In `test_cli.py` with `space_cli`: `portraits` marks the backup; with a good token file there is no fault line; without the file, and with it 0644, the fault line stands and the status is 0.
- [ ] **Step 2:** `uv run pytest -q tests/test_cli.py tests/test_portrait_admin.py` → the new ones FAIL.
- [ ] **Step 3: Implement.** One client, opened before the waiting, serves both the waiting and the painting. `say` prints at once (`flush=True`). With a Space painter a remake opens the gateway's client once, before the waiting, and uses that one under the lock; a repaint asks the gateway nothing, so it opens none (`nullcontext()`, as `translation-import` does) and works without the gateway's key. Each client is closed on every way out. The words are looked for through `open_db_frontdesk`, as the command opens the database later; that connection is closed before the waiting, and both commands open it. `repaint` looks again under the lock. Without a Space painter the order of the checks and every message stay as they are. The success line names `painter.credited`.
- [ ] **Step 4: Texts.** README: `portraits` row adds the backup's mark; the portraits passage gets a paragraph: when the default painter fails for a second day on a model's first portrait, the first painter with a `space` tries, on the owner's private Hugging Face Space; its read-only token is alone in `~/.config/aiportal/hf.token`, private to its owner (`chmod 600`), never printed or logged; without it there is no backup and the rest goes on; the Space sleeps when unused and a command waits for it up to five minutes. The older design's line 107 gets: `From the second day the timer has a backup: 2027-01-02-backup-painter-design.md.`
- [ ] **Step 5:** the four test files of Tasks 3 and 4 and `tests/test_space.py` → all pass; ruff; then the whole suite, `uv run pytest -q` → all pass, `node --test tests/browser/site.test.mjs` → `fail 0`.
- [ ] **Step 6: Commit** `Portraits: the Space's painters by command, and the backup in the list`.

---

## After the tasks (the session's own part, no helper)

1. AGY-CAPSTONE on `f5dfc14..HEAD` until green, then AGY-TEST-AUDIT.
2. By hand with the owner's read-only token, on a copy of the data in the scratch folder: the stage question; `portrait-remake`/`portrait-repaint` with both Space painters; once from sleep if the Space sleeps by itself by then.
3. The release, only with the owner's new yes: `release.py`, then `aiportal portraits` shows `(backup)` and no fault line, and the next firing ends as before.

## Stand-downs

- The event stream is read to its end: the Space closes it after `complete` (measured three times). Should that change, the 60 s and 120 s bounds make it one failure of the day, with the reason `backup: timeout`.
