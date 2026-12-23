# aiportal S0: Gateway Foundation and Article/Checker Proof - Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the tested piece that talks to the FreeLLMAPI gateway, then prove with a small real trial that free roster models can write a sourced news article and that another can check it, and leave an availability poll running.

**Architecture:** A Python package `aiportal` with four small modules (settings, gateway client, roster, safe page fetcher) plus a stand-in gateway used by every test. Two things then run against the real gateway under a hard call budget: a one-off article/checker trial and a capped background poll. No database yet: measurements go to JSON-lines files, so nothing here commits the later plans to a table layout.

**Tech Stack:** Python 3.14, `uv`, `httpx` (gateway client only), standard library for everything else, `pytest`.

**Spec:** `docs/superpowers/specs/2026-12-22-aiportal-design.md` (sections 3, 6.4, 6.6, 10). This is plan 1 of 5 (S0, N1 prompt-matchup newsroom, F front desk, N2 news path, D deployment). Plans 2 to 5 are written only after the one before is merged. S0 is ready to merge after Task 6 Step 7; Task 6 Step 8 (reading a day of poll results) is a follow-up commit that plan N1 takes as input.

## Global Constraints

- Python 3.14, managed with `uv`. Run tests with `uv run pytest -q`; a passing run ends with `N passed`.
- The gateway is at `http://127.0.0.1:31415`, OpenAI-compatible, `Authorization: Bearer <key>` on every request including `/v1/models`. Never port 3000 or 3001.
- The access key lives outside the repository and is never written to a log, an exception message, a measurement file, terminal output or a commit. Errors raised by this code carry its own message text, never a wrapped `httpx` exception's text.
- A byline is taken only from the response header `X-Routed-Via`, split at its **first** `/` into platform and upstream id. Authorship passes only when the upstream id **equals** one of the editor's `upstream_ids`, compared without regard to case. Never a substring match; never from the request, the body's `model`, or the model's own words.
- A roster member is on duty when its `/v1/models` entry has `execution_status` equal to `ready`. An entry with no `execution_status` field is an alias, never an author.
- Every gateway call has a time limit. Requests are non-streaming. Send no cache header. No gateway call is ever retried automatically.
- Measured on this machine (2026-12-22), and the stand-in gateway must reproduce these shapes:
  - `GET /v1/models` returns `{"object": "list", "data": [ ...entries... ]}`.
  - A refusal is status 429 with body `{"error": {"message", "type", "code", "retryAtMs", "pausedKeyCount", "allReturnSameMinute", "cause"}, "execution_id"}` and headers `X-Fallback-Attempts`, `X-Fallback-Trail`, sometimes `Retry-After: <seconds>`. It has no `X-Routed-Via`.
  - An answer is status 200 with `X-Routed-Via`, and `X-Fallback-Trail` when another provider was tried first. `choices[0].message` has `content` and usually `reasoning`.
  - Roster models think before answering: a one-sentence answer cost 37 to 107 completion tokens, most of them reasoning. A small `max_tokens` therefore yields empty content. Probes use `max_tokens=512`.
- Roster ids, exactly: `glm-5.3`, `deepseek-v4.1-flash-1017`, `gpt-oss-120b`, `minimax-m3.1-flash`, `nemotron-3-ultra-550b`, `gemma-4-31b`, `qwen3.5-397b`, `llama-3.3-70b`, `mistral-small-3.2-24b`.
- Page fetching: `http` and `https` only; only hosts on an allowed list; only the allowed ports; no user name in the address; redirects to another host or from `https` to `http` refused, and to another port refused except `http` on its default port to `https` on its default port; any address that is not a global unicast address refused, checked on the address actually connected to; a size limit and one overall time limit on every fetch.
- Model output and fetched pages are untrusted text.
- Real-gateway calls are scarce. Every one carries a `purpose` label and is appended to a call log. The trial may make at most 40; the poll at most one per 30 minutes.
- Every file this code writes has its parent directory created first (`mkdir(parents=True, exist_ok=True)`), before any network call whose result it would hold.
- The owner's uncommitted `README.md` edit is not touched or committed.

## Review Focus

Failure modes the spec implies that are most likely to bite, each pinned by a test in the task named:

- A 200 answer with empty or null text or a `finish_reason` other than `stop`: must surface as not usable, never as a piece. (Task 3)
- A 200 answer with no `X-Routed-Via`, or one naming another model, including a longer or prefixed id: authorship must fail. (Tasks 2 and 3)
- A 429 with no `Retry-After` and a missing or malformed `retryAtMs`: `retry_at` is `None`, no crash. (Task 3)
- A key file that is missing, empty, blank, readable by group or others, or ends in a newline: clear error naming the path, key text never shown; newline stripped. (Task 1)
- A fetch whose host resolves to a non-global address, including `::ffff:127.0.0.1`, `169.254.169.254` and `100.64.0.1`, or that redirects off-host, or returns a huge or non-HTML body. (Task 4)

## File Structure

- `pyproject.toml`, `.gitignore`: project, dependencies, the `aiportal` command.
- `src/aiportal/settings.py`: where the gateway, key file, roster file and data directory are; reading the key.
- `src/aiportal/gateway.py`: the only code that talks to the gateway. Types `ModelEntry`, `RoutedVia`, `Attempt`.
- `src/aiportal/roster.py`, `config/roster.toml`: who may write, and the authorship test.
- `src/aiportal/testing/standin.py`: the stand-in gateway. Lives in the package because plans 2 to 4 reuse it.
- `src/aiportal/fetch.py`: safe page fetch and text extraction.
- `src/aiportal/checks.py`, `src/aiportal/checker.py`: the plain checks on an article; the checker's fixed answer form and its parser.
- `src/aiportal/poll.py`, `src/aiportal/cli.py`: the availability poll and the command line.
- `scripts/s0_trial.py`, `config/trial_sources.toml`: the one-off trial.
- `ops/dev/aiportal-poll.service`, `ops/dev/aiportal-poll.timer`: user-level timer for the poll.
- `docs/measurements/`: the written results that later plans rely on.

---

### Task 1: Project skeleton, settings and the key file

**Files:**
- Create: `pyproject.toml`, `uv.lock`, `.gitignore`, `src/aiportal/__init__.py`, `src/aiportal/settings.py`
- Test: `tests/test_settings.py`

**Interfaces:**
- Produces: `Settings(gateway_url: str, gateway_key_file: Path, data_dir: Path, roster_file: Path)` (frozen dataclass); `load_settings(env: Mapping[str, str] = os.environ) -> Settings`; `read_gateway_key(path: Path) -> str`; `class SettingsError(Exception)`.
- Environment names and defaults: `AIPORTAL_GATEWAY_URL` = `http://127.0.0.1:31415`; `AIPORTAL_GATEWAY_KEY_FILE` = `~/.config/aiportal/gateway.key`; `AIPORTAL_DATA_DIR` = `~/.local/share/aiportal`; `AIPORTAL_ROSTER_FILE` = `<repository root>/config/roster.toml`, where the repository root is `Path(__file__).resolve().parents[2]` seen from `settings.py`. Every path, default or from the environment, has `~` expanded.

- [ ] **Step 1: Create the project.** `pyproject.toml` with name `aiportal`, version `0.1.0`, `requires-python = ">=3.14"`, dependency `httpx`, dev dependency group with `pytest`, script `aiportal = "aiportal.cli:main"`, and a build system (`[build-system] requires = ["hatchling"]`, `build-backend = "hatchling.build"`) with the package at `src/aiportal`. The build system is required: without one `uv` does not install the package or its command (measured with uv 0.12.21). `.gitignore` with `.venv/`, `__pycache__/`, `.pytest_cache/`. Run `uv sync`; expected: a `.venv` is created, `uv.lock` written, and `uv run python -c "import aiportal"` exits 0.

- [ ] **Step 2: Write the failing tests** in `tests/test_settings.py`:

```python
def test_defaults():
    s = load_settings({})
    assert s.gateway_url == "http://127.0.0.1:31415"
    assert s.gateway_key_file == Path.home() / ".config/aiportal/gateway.key"
    assert s.data_dir == Path.home() / ".local/share/aiportal"
    assert s.roster_file.name == "roster.toml" and s.roster_file.parent.name == "config" and s.roster_file.is_absolute()

def test_environment_overrides_and_expands_home():
    s = load_settings({"AIPORTAL_GATEWAY_URL": "http://h:1", "AIPORTAL_GATEWAY_KEY_FILE": "~/k",
                       "AIPORTAL_DATA_DIR": "~/d", "AIPORTAL_ROSTER_FILE": "~/r.toml"})
    assert (s.gateway_url, s.gateway_key_file, s.data_dir, s.roster_file) == ("http://h:1", Path.home() / "k", Path.home() / "d", Path.home() / "r.toml")

def test_key_newline_is_stripped(tmp_path):
    f = tmp_path / "k"; f.write_text("freellmapi-abc\n"); f.chmod(0o600)
    assert read_gateway_key(f) == "freellmapi-abc"

@pytest.mark.parametrize("setup", ["missing", "empty", "blank", "group_readable", "other_readable"])
def test_bad_key_file_names_path_not_content(tmp_path, setup):
    f = tmp_path / "k"
    if setup == "empty": f.write_text(""); f.chmod(0o600)
    if setup == "blank": f.write_text(" \n"); f.chmod(0o600)
    if setup == "group_readable": f.write_text("freellmapi-SECRET"); f.chmod(0o640)
    if setup == "other_readable": f.write_text("freellmapi-SECRET"); f.chmod(0o604)
    with pytest.raises(SettingsError) as e: read_gateway_key(f)
    assert str(f) in str(e.value) and "SECRET" not in str(e.value)
```

- [ ] **Step 3: Run** `uv run pytest tests/test_settings.py -q`. Expected: FAIL, `ModuleNotFoundError` or `ImportError` for `aiportal.settings`.
- [ ] **Step 4: Implement** the names above in `src/aiportal/settings.py`. A key file is refused when any group or other permission bit is set (`mode & 0o077`). The key is the file's text with surrounding whitespace stripped; an empty result is refused.
- [ ] **Step 5: Run** `uv run pytest tests/test_settings.py -q`. Expected: `8 passed`.
- [ ] **Step 6: Commit** `pyproject.toml uv.lock .gitignore src/aiportal tests/test_settings.py` with message "Add project skeleton and settings".

### Task 2: Routed-via parsing and the roster

**Files:**
- Create: `src/aiportal/gateway.py` (with the two types below only), `src/aiportal/roster.py`, `config/roster.toml`
- Test: `tests/test_roster.py`

**Interfaces:**
- Produces in `gateway.py`: `RoutedVia(platform: str, upstream_id: str)`; `parse_routed_via(value: str | None) -> RoutedVia | None`; `ModelEntry(id: str, name: str | None, context_window: int | None, execution_status: str | None)` with properties `is_alias` (no `execution_status`) and `is_ready` (`== "ready"`). All frozen dataclasses.
- Produces in `roster.py`: `Editor(id: str, display_name: str, family: str, maker: str, upstream_ids: tuple[str, ...])`; `Roster` with `.editors` (a tuple, file order), `.get(id) -> Editor | None`, `.on_duty(models: Iterable[ModelEntry]) -> list[Editor]` (roster order); `load_roster(path: Path) -> Roster`; `authorship_ok(editor: Editor, routed_via: RoutedVia | None) -> bool`; `class RosterError(Exception)`.

- [ ] **Step 1: Write `config/roster.toml`**, one `[[editor]]` per roster id, in the order of Global Constraints, with keys `id`, `display_name`, `family`, `maker`, `upstream_ids`. `upstream_ids` holds only values seen on this machine:
  - `deepseek-v4.1-flash-1017`: `["DeepSeek-V4.1-Flash-1017"]` (seen in an answer)
  - `gpt-oss-120b`: `["openai/gpt-oss-120b", "gpt-oss-120b"]` (first seen in an answer, second in a fallback trail)
  - `nemotron-3-ultra-550b`: `["nvidia/nemotron-3-ultra-550b-a55b:free"]` (seen in an answer)
  - seen only in a refusal's fallback trail, and commented so in the file: `glm-5.3`: `["z-ai/glm-5.3:free"]`; `gemma-4-31b`: `["google/gemma-4-31b-it:free"]`; `qwen3.5-397b`: `["Qwen3.5-397B-A17B"]`; `llama-3.3-70b`: `["Meta-Llama-3_3-70B-Instruct"]`; `mistral-small-3.2-24b`: `["Mistral-Small-3.2-24B-Instruct-2506"]`
  - `minimax-m3.1-flash`: `[]` (never answered or refused; filled by Task 6).
  Families: GLM, DeepSeek, GPT-OSS, MiniMax, Nemotron, Gemma, Qwen, Llama, Mistral. `display_name` is the plain product name a reader would see (for example "GPT-OSS 120B"). `display_name` and `maker` are the builder's best knowledge and are marked in a file comment as unverified display data for the owner to correct.

- [ ] **Step 2: Write the failing tests** in `tests/test_roster.py`:

```python
def test_split_at_first_slash_only():
    assert parse_routed_via("kilo/nvidia/nemotron-3-ultra-550b-a55b:free") == RoutedVia("kilo", "nvidia/nemotron-3-ultra-550b-a55b:free")

@pytest.mark.parametrize("v", [None, "", "noslash", "/x", "x/"])
def test_unusable_header_is_none(v): assert parse_routed_via(v) is None

def test_authorship_ignores_case(roster):
    assert authorship_ok(roster.get("deepseek-v4.1-flash-1017"), RoutedVia("ovh", "deepseek-v4.1-flash-1017"))

@pytest.mark.parametrize("upstream", ["openai/gpt-oss-20b", "openai/gpt-oss-120b-mini", "evil/openai/gpt-oss-120b", "gpt-oss-120", ""])
def test_authorship_needs_the_whole_id(roster, upstream):
    assert not authorship_ok(roster.get("gpt-oss-120b"), RoutedVia("groq", upstream))

def test_authorship_fails_closed(roster):
    assert not authorship_ok(roster.get("gpt-oss-120b"), None)
    assert not authorship_ok(roster.get("minimax-m3.1-flash"), RoutedVia("groq", "anything"))  # no upstream ids yet

def test_on_duty_needs_ready(roster):
    models = [ModelEntry("gpt-oss-120b", "x", 1, "ready"), ModelEntry("glm-5.3", "x", 1, "exhausted"),
              ModelEntry("auto", "x", 1, None), ModelEntry("not-on-roster", "x", 1, "ready")]
    assert [e.id for e in roster.on_duty(models)] == ["gpt-oss-120b"]

def test_shipped_roster_has_the_nine_ids_one_per_family(roster):
    assert [e.id for e in roster.editors] == NINE_IDS and len({e.family for e in roster.editors}) == 9

@pytest.mark.parametrize("fault", ["duplicate_id", "duplicate_family", "missing_field"])
def test_bad_roster_file_is_refused(tmp_path, fault): ...  # a two-editor file with that fault -> RosterError
```

  `roster` is a fixture loading `load_settings({}).roster_file`; `NINE_IDS` is the list in Global Constraints.

- [ ] **Step 3: Run** `uv run pytest tests/test_roster.py -q`. Expected: FAIL on import.
- [ ] **Step 4: Implement** the names above. `load_roster` uses `tomllib` and raises `RosterError` on a duplicate id, a duplicate family, or a missing field.
- [ ] **Step 5: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 6: Commit** with message "Add roster and routed-via parsing".

### Task 3: Stand-in gateway and the gateway client

**Files:**
- Create: `src/aiportal/testing/__init__.py`, `src/aiportal/testing/standin.py`, `src/aiportal/cli.py`
- Modify: `src/aiportal/gateway.py`, `tests/conftest.py` (add the `g` and `client` fixtures and the constants `KEY` and `MSG`; later tasks' tests reuse them)
- Test: `tests/test_gateway.py`, `tests/test_cli.py`

**Interfaces:**
- Consumes: `RoutedVia`, `parse_routed_via`, `ModelEntry` (Task 2); `load_settings`, `read_gateway_key` (Task 1); `load_roster`, `authorship_ok` (Task 2).
- Produces in `gateway.py`:
  - `Attempt` (frozen dataclass): `model_id: str`, `purpose: str`, `outcome: Literal["answered", "refused", "timeout", "error", "unreachable"]`, `status_code: int | None`, `text: str | None`, `finish_reason: str | None`, `routed_via: RoutedVia | None`, `routed_via_raw: str | None` (the header exactly as received), `fallback_trail: str | None`, `retry_at: datetime | None`, `started_at: datetime`, `duration_s: float`; property `is_usable` = answered, `finish_reason == "stop"`, text non-empty after stripping.
  - `class GatewayUnreachable(Exception)` with attribute `reason`, one of `"connect"`, `"timeout"`, `"status"`, `"malformed"`. Its message is this code's own words and the status code; never the wrapped exception's text.
  - `GatewayClient(base_url: str, key: str, *, transport: httpx.BaseTransport | None = None, call_log: Path | None = None, clock: Callable[[], datetime] = <UTC now>)`; usable as a context manager, with `.close()`.
  - `.list_models(*, timeout_s: float = 20.0) -> list[ModelEntry]`. Reads the `data` list of the envelope. Raises `GatewayUnreachable` for a timeout (`timeout`), any other `httpx` transport error such as a refused connection (`connect`), a status other than 200 (`status`), or a body that is not that envelope (`malformed`). No `httpx` exception leaves this method. An entry without an `id` is skipped.
  - `.complete(model_id: str, messages: list[dict[str, str]], *, purpose: str, max_tokens: int, timeout_s: float) -> Attempt`. It never raises for a gateway-side failure; the failure is the `outcome`.
- Produces in `standin.py`: `StandInGateway()` with `.transport` (an `httpx.MockTransport`), `.set_models(list[dict])` (served inside the measured envelope), `.models_raw(status_code: int, body: str)` (serves exactly that for `/v1/models`), `.models_hang()` (`/v1/models` raises `httpx.ReadTimeout`), and one method per behaviour, each taking the model id: `.answer(model_id, text, *, routed_via, finish_reason="stop", fallback_trail=None)` (`text=None` serves `content: null`), `.refuse(model_id, *, retry_after_s=None, retry_at_ms=None, fallback_trail=None)` (status 429, the measured body shape, `retry_at_ms` of any JSON type, `Retry-After` given as written), `.hang(model_id)` (raises `httpx.ReadTimeout`), `.omit_header(model_id, text)`, `.server_error(model_id)` (status 500), `.down()` (every request raises `httpx.ConnectError`); plus `.requests` (the `httpx.Request` objects received). A model with no behaviour set answers 404.
- Outcome mapping: 200 with a readable body is `answered`; 429 is `refused`; `httpx.TimeoutException` is `timeout`; `httpx.ConnectError` is `unreachable`; anything else, including any other `httpx` error and a 200 whose body cannot be read, is `error`.
- `routed_via_raw` and `fallback_trail` are read from the headers of every response, whatever its status.
- `retry_at`: body `error.retryAtMs` when it is an `int`, not a `bool`, and greater than zero (epoch milliseconds); otherwise `clock()` plus the `Retry-After` header when that is a whole number of seconds; otherwise `None`.
- Call log: one JSON line per `complete` call with `started_at`, `purpose`, `model_id`, `outcome`, `status_code`, `routed_via` (the raw header), `fallback_trail`, `retry_at`, `duration_s`. Never the key, the messages or the answer.

- [ ] **Step 1: Write the failing tests** in `tests/test_gateway.py`, each building `GatewayClient("http://standin", KEY, transport=g.transport, call_log=tmp_path / "logs" / "calls.jsonl")` with `KEY = "freellmapi-test-secret-999"` (the `logs` directory does not exist beforehand):

```python
def test_answer_carries_routed_via(g, client):
    g.answer("gpt-oss-120b", "hello", routed_via="groq/openai/gpt-oss-120b", fallback_trail="ovh/gpt-oss-120b key1=rate_limited")
    a = client.complete("gpt-oss-120b", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert a.outcome == "answered" and a.is_usable
    assert a.routed_via == RoutedVia("groq", "openai/gpt-oss-120b") and a.routed_via_raw == "groq/openai/gpt-oss-120b"
    assert a.fallback_trail.startswith("ovh/")

def test_request_is_pinned_non_streaming_and_authorised(g, client): ...
    # body["model"] == "gpt-oss-120b", body["stream"] is False, body["max_tokens"] == 16, Authorization == "Bearer " + KEY

@pytest.mark.parametrize("text,finish", [("", "stop"), ("   ", "stop"), (None, "length"), ("cut off", "length")])
def test_empty_or_unfinished_is_not_usable(g, client, text, finish): ...   # outcome "answered", not is_usable

def test_missing_header_gives_no_routed_via(g, client): ...   # g.omit_header -> routed_via is None, routed_via_raw is None, outcome "answered"

def test_refusal_keeps_its_trail(g, client): ...              # fallback_trail="openrouter/z-ai/glm-5.3:free key1=rate_limited" -> on the Attempt; routed_via None
def test_refusal_retry_at_from_body_ms(g, client): ...        # retry_at_ms=1797974299285 -> that instant, UTC
def test_refusal_retry_at_from_header(g, client): ...         # retry_after_s=600 with fixed clock -> clock + 600 s
@pytest.mark.parametrize("ms,after", [(None, None), ("soon", None), (-1, None), (True, None), (None, "Wed, 21 Oct 2026 07:28:00 GMT")])
def test_refusal_without_usable_retry_time(g, client, ms, after): ...  # outcome "refused", retry_at is None

def test_hang_is_timeout(g, client): ...                      # outcome "timeout", status_code is None
def test_server_error_is_error(g, client): ...                # outcome "error", status_code 500
def test_gateway_down(g, client): ...                         # complete -> "unreachable"; list_models raises GatewayUnreachable, reason "connect"

def test_list_models_reads_the_envelope_and_keeps_missing_fields(g, client):
    g.set_models([{"id": "auto", "name": "Auto"}, {"id": "glm-5.3", "name": None, "context_window": None, "execution_status": "ready"}])
    m = client.list_models()
    assert m[0].is_alias and not m[0].is_ready and m[1].is_ready
    assert g.requests[-1].headers["Authorization"] == "Bearer " + KEY

def test_list_models_failures_are_gateway_unreachable(g, client): ...
    # via g.models_raw / g.models_hang: a 401, a 500, a body that is a bare list, a body that is not JSON, a timeout -> GatewayUnreachable with reason "status", "status", "malformed", "malformed", "timeout"; KEY not in str(error)

def test_call_log_has_no_secrets(g, client, tmp_path): ...    # one line per call; "Bearer", KEY, the prompt text and the answer text all absent
```

- [ ] **Step 2: Run** `uv run pytest tests/test_gateway.py -q`. Expected: FAIL on import.
- [ ] **Step 3: Implement** `StandInGateway`, then `GatewayClient`, to the interfaces above.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Add the command line** in `cli.py` (`argparse`), entry point `main(argv: Sequence[str] | None = None) -> int` (the exit code; the console script exits with it): `aiportal models` prints the count of entries, of ready entries, and the roster members on duty; `aiportal probe <model_id>` sends "Reply with the single word: ready" (`max_tokens=512`, `timeout_s=60`, `purpose="probe"`) and prints outcome, status, the raw routed-via header, fallback trail, `retry_at`, duration and whether authorship passes. Both read the roster from `settings.roster_file`. The call log is `<data_dir>/calls.jsonl`. `probe` with an id that is not on the roster exits 1 before any call is made. A `SettingsError`, `RosterError` or `GatewayUnreachable` prints its message and exits 1, with no traceback. Tests in `tests/test_cli.py`, with `main` given a client built on the stand-in through a module-level `make_client(settings)` function the tests replace: `test_probe_unknown_id_exits_1_without_a_call`, `test_probe_prints_outcome_and_authorship`, `test_models_prints_counts`, `test_missing_key_file_exits_1_without_traceback`.
- [ ] **Step 6: Create the key file (owner).** The owner pastes the gateway key (ideally regenerated first, since the old one was typed into a chat): `mkdir -p -m 700 ~/.config/aiportal && install -m 600 /dev/stdin ~/.config/aiportal/gateway.key`, then the key, Enter, Ctrl-D.
- [ ] **Step 7: Check against the real gateway (controller, not the implementer).** Run `uv run aiportal models`; expected: several hundred entries and a line listing on-duty roster members. Run `uv run aiportal probe gpt-oss-120b` (1 real call); expected on success: `outcome=answered`, a `routed-via` of the form `<platform>/...gpt-oss-120b`, `authorship=ok`. If it is refused instead, that is a valid result: record it and try `deepseek-v4.1-flash-1017`. If any wire shape differs from Global Constraints, stop and report; do not adapt the parser silently.
- [ ] **Step 8: Commit** with message "Add gateway client, stand-in gateway and CLI".

### Task 4: Safe page fetch and text extraction

**Files:**
- Create: `src/aiportal/fetch.py`
- Test: `tests/test_fetch.py`

**Interfaces:**
- Produces: `Page(url: str, html: str)` (`url` is the final address after redirects); `class FetchRefused(Exception)` with attribute `reason`, one of `"scheme"`, `"host_not_allowed"`, `"private_address"`, `"redirect_other_host"`, `"too_many_redirects"`, `"too_large"`, `"not_html"`, `"status"`, `"timeout"`, `"network"`; `is_public_address(address: str) -> bool`; `fetch_page(url: str, *, allowed_hosts: frozenset[str], allowed_ports: frozenset[int] = frozenset({80, 443}), max_bytes: int = 2_000_000, timeout_s: float = 15.0, address_ok: Callable[[str], bool] = is_public_address) -> Page`; `extract_text(html: str) -> str`.
- `fetch_page` raises only `FetchRefused`. Rules, in the order they are tested:
  - Scheme other than `http` or `https`: `scheme`.
  - Host compared lower-cased with one trailing dot removed; not in `allowed_hosts`, or the address carries a user name or password, or its port (default 80 or 443 by scheme) is not in `allowed_ports`: `host_not_allowed`.
  - The host is resolved; if **any** resolved address fails `address_ok`: `private_address`. The socket connects only to addresses that were tested, trying them in turn until one accepts, while the `Host` header and the TLS server name and certificate check keep using the host name.
  - A redirect (301, 302, 303, 307, 308) has its `Location` resolved against the current address (`urljoin`); a different host, or `https` to `http`, or a different port: `redirect_other_host`. The one permitted port change is `http` on its default port to `https` on its default port. A redirect with no `Location`: `network`. More than 3 redirects: `too_many_redirects`. Each hop goes through every rule above again.
  - Final status other than 200: `status`.
  - Media type (the `Content-Type` value before any `;`, lower-cased) other than `text/html` or `application/xhtml+xml`: `not_html`.
  - The request sends `User-Agent: aiportal/0.1` and `Accept-Encoding: identity`. A `gzip` body is still accepted and inflated with a bounded decompressor; any other `Content-Encoding`: `not_html`.
  - The body is read in chunks and abandoned once more than `max_bytes` have arrived, before or after inflating: `too_large`. `Content-Length` is never trusted.
  - `timeout_s` is one deadline for the whole fetch, all redirects and the whole body included, measured with a monotonic clock: `timeout`.
  - Name resolution failure, connection failure, TLS failure or a broken response: `network`.
  - The body is decoded with the `charset` from `Content-Type`, otherwise UTF-8, with undecodable bytes replaced.
- `is_public_address`: parse with `ipaddress`; an IPv4-mapped IPv6 address is judged by its IPv4 part; true only when `is_global` and not `is_multicast` and not inside `64:ff9b::/96`; false for anything unparseable.
- `extract_text` uses `html.parser`: the text of paragraphs inside `<article>` or `<main>` when present, otherwise of all paragraphs; script, style and navigation dropped; whitespace inside a paragraph collapsed; empty paragraphs dropped; paragraphs joined by blank lines.

- [ ] **Step 1: Write the failing tests.** Server tests start `http.server` on `127.0.0.1` at a free port in a thread and pass `address_ok=lambda a: True`, `allowed_hosts=frozenset({"127.0.0.1"})`, `allowed_ports=frozenset({port})` unless the test says otherwise:

```python
@pytest.mark.parametrize("addr", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "100.64.0.1", "224.0.0.1", "240.0.0.1",
                                  "0.0.0.0", "::1", "fc00::1", "::ffff:127.0.0.1", "64:ff9b::7f00:1", "not-an-address"])
def test_non_global_addresses_are_not_public(addr): assert not is_public_address(addr)
@pytest.mark.parametrize("addr", ["93.184.216.34", "::ffff:93.184.216.34", "2606:4700:4700::1111"])
def test_public_address_is_public(addr): assert is_public_address(addr)

def test_default_refuses_local_server(server):          # no address_ok override -> "private_address"
def test_scheme(server):                                 # "file:///etc/passwd", "ftp://h/x" -> "scheme"
def test_host_not_allowed(server):                       # host absent from allowed_hosts; f"http://user@127.0.0.1:{port}/" and f"http://user:pw@127.0.0.1:{port}/" (host and port allowed, so only the user name refuses them); default allowed_ports with the server's port -> "host_not_allowed", each case asserted separately
def test_host_match_ignores_case_and_trailing_dot(server):  # allowed {"localhost"}, url "http://LOCALHOST.:port/" -> fetched
def test_redirect_to_other_host_refused(server):         # 302 to http://other.example/ -> "redirect_other_host"
def test_redirect_to_other_port_refused(server):         # 302 to the same host, another port -> "redirect_other_host"
def test_relative_redirect_is_followed(server):          # 302 Location "/final" -> Page.url ends "/final"
def test_redirect_without_location_is_network(server):   # 302 with no Location header -> "network"
def test_too_many_redirects(server):                     # a loop -> "too_many_redirects"
def test_status(server):                                 # 404 -> "status"
def test_too_large(server):                              # body over max_bytes=1000, sent chunked without Content-Length -> "too_large"
def test_gzip_body_is_inflated_and_bounded(server):      # small gzip page -> fetched; gzip of 1 MB of zeros with max_bytes=1000 -> "too_large"
def test_not_html(server):                               # Content-Type application/pdf -> "not_html"; text/html with Content-Encoding: br -> "not_html"
def test_content_type_with_charset(server):              # "text/html; charset=iso-8859-1", body b"caf\xe9" -> html contains "café"
def test_slow_body_hits_the_overall_deadline(server):    # server sends a byte every 0.2 s; timeout_s=1 -> "timeout" within 3 s
def test_connection_refused_is_network(server):          # a closed port (in allowed_ports) -> "network"
def test_tls_is_checked_against_the_host_name(server, monkeypatch):
    # allowed {"localhost"}, url f"https://localhost:{port}/", ssl.SSLContext.wrap_socket replaced by a recorder that raises ssl.SSLError:
    # the recorded server_hostname == "localhost" (never the resolved address) and the fetch is refused as "network"
def test_connects_to_the_address_it_tested(server, monkeypatch):
    # socket.getaddrinfo replaced: for "pinned.example" the FIRST call answers 127.0.0.1 and every later call answers 127.0.0.2 (nothing listens there);
    # allowed {"pinned.example"} -> the page is fetched, address_ok saw "127.0.0.1", and the server received Host "pinned.example:<port>"
def test_fetches_allowed_page(server):                   # returns Page with the served html; request carried User-Agent "aiportal/0.1"
def test_extract_prefers_article_and_drops_script():
    html = "<nav><p>Menu</p></nav><article><p>First.</p><script>x()</script><p> Second\n line. </p><p></p></article>"
    assert extract_text(html) == "First.\n\nSecond line."
def test_extract_falls_back_to_all_paragraphs():
    assert extract_text("<div><p>A</p><p>B</p></div>") == "A\n\nB"
def test_extract_drops_script_style_and_nav_without_article():
    assert extract_text("<nav><p>Menu</p></nav><p>A<script>x()</script><style>y{}</style></p><p>B</p>") == "A\n\nB"
```

- [ ] **Step 2: Run** `uv run pytest tests/test_fetch.py -q`. Expected: FAIL on import.
- [ ] **Step 3: Implement** to the interfaces above, standard library only. Two rules no test here can fully pin, so the reviewer checks them in the code: the gzip body is inflated incrementally (`zlib.decompressobj` with a `max_length`), never with a whole-body `gzip.decompress`; and an `https` to `http` redirect is refused.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** with message "Add safe page fetch and text extraction".

### Task 5: The article and checker trial

**Files:**
- Create: `src/aiportal/checks.py`, `src/aiportal/checker.py`, `src/aiportal/trial.py`, `scripts/s0_trial.py`, `config/trial_sources.toml`
- Create after the run: `docs/measurements/<run date>-s0-trial.md`, `docs/measurements/<run date>-s0-trial-articles.md`
- Test: `tests/test_checks.py`, `tests/test_checker.py`, `tests/test_trial.py`

**Interfaces:**
- Consumes: `GatewayClient`, `Attempt`, `Roster`, `authorship_ok`, `fetch_page`, `extract_text`.
- Produces in `checks.py`:
  - `links_in(text: str) -> list[str]`: every `http://` or `https://` address in the text, in order, without duplicates, with trailing `.`, `,`, `;`, `:`, `)`, `]`, `!`, `?`, `"`, `'` removed.
  - `check_article(text: str, finish_reason: str | None, given_links: Sequence[str], *, min_words: int = 350, max_words: int = 900) -> list[str]` returning failure codes, always in this order, empty meaning it passes: `"not_finished"` (`finish_reason != "stop"`), `"refusal"` (the first 200 characters, lower-cased, contain one of `i can't`, `i cannot`, `i'm sorry`, `i am sorry`, `i'm unable`, `i am unable`, `as an ai`), `"too_short"`, `"too_long"` (words are `text.split()`), `"no_link"` (no given link appears), `"foreign_link"` (a link appears that is not a given link). Two links are the same when they are equal after removing one trailing `/` from each.
  - `longest_shared_run(text: str, source: str) -> int`: the length in words of the longest run of consecutive words appearing in both (words lower-cased, `split()`). A measurement for the report, not a check.
- Produces in `checker.py`: `Verdict(supported: bool, unsupported_claims: tuple[str, ...])`; `CHECKER_FORM` (the instruction text fixing the answer form); `parse_verdict(text: str | None) -> Verdict | None`.
- The fixed form the checker must answer in, exactly one JSON object and nothing else: `{"verdict": "supported" | "unsupported", "unsupported_claims": ["..."]}`. `parse_verdict` finds every JSON object in the text that has a `verdict` key (models wrap answers in prose or code fences). It returns a `Verdict` only when there is exactly one such object and it is well formed. Everything else is `None`, meaning no verdict: no such object, two or more of them (a checker echoing a planted answer must not decide the result), a wrong `verdict` value, `unsupported_claims` not a list of strings, `unsupported` with an empty list, `supported` with a non-empty list.
- Produces in `src/aiportal/trial.py` (in the package so tests can import it; `scripts/` is not importable under pytest): `class BudgetSpent(Exception)`; `Budget(client, limit: int)` with `.complete(...)` (same signature as the client; raises `BudgetSpent` before sending call `limit + 1`) and `.used`; `plant(article: str, sentence: str) -> str` (inserts the sentence as its own paragraph after the first paragraph that has at least 40 words and does not start with `#`; appended as a last paragraph when there is none); `cut_material(text: str, limit: int = 12_000) -> str` (the text unchanged when it fits; otherwise cut at the last blank line before `limit`, or at the last whitespace before `limit` when there is no blank line, or at `limit` when there is no whitespace).

- [ ] **Step 1: Write the failing tests:**

```python
def test_passing_article():   assert check_article(words(500) + " https://a.example/x", "stop", ["https://a.example/x"]) == []
def test_trailing_slash_is_the_same_link(): assert check_article(words(500) + " https://a.example/x/", "stop", ["https://a.example/x"]) == []
def test_codes():
    assert check_article(words(500), "stop", ["https://a.example/x"]) == ["no_link"]
    assert check_article(words(500) + " https://evil.example/", "stop", ["https://a.example/x"]) == ["no_link", "foreign_link"]
    assert check_article(words(500) + " https://a.example/x https://evil.example/", "stop", ["https://a.example/x"]) == ["foreign_link"]
    assert check_article(words(10) + " https://a.example/x", "length", ["https://a.example/x"]) == ["not_finished", "too_short"]
    assert check_article(words(1000) + " https://a.example/x", "stop", ["https://a.example/x"]) == ["too_long"]
    assert check_article("I'm sorry, but I can't help with that.", "stop", ["https://a.example/x"]) == ["refusal", "too_short", "no_link"]
def test_links_in_handles_markdown_and_trailing_punctuation():
    assert links_in("See [it](https://a.example/x). Also https://b.example/y, ok https://a.example/x") == ["https://a.example/x", "https://b.example/y"]
def test_longest_shared_run():
    assert longest_shared_run("the cat sat on a mat today", "Yesterday The Cat Sat On the mat") == 4
    assert longest_shared_run("", "x") == 0

def test_parse_plain():   assert parse_verdict('{"verdict":"supported","unsupported_claims":[]}') == Verdict(True, ())
def test_parse_wrapped(): assert parse_verdict('Sure!\n```json\n{"verdict":"unsupported","unsupported_claims":["X"]}\n```') == Verdict(False, ("X",))
def test_parse_ignores_other_json(): assert parse_verdict('Given {"a": 1}: {"verdict":"supported","unsupported_claims":[]}') == Verdict(True, ())
@pytest.mark.parametrize("t", [None, "", "looks fine", '{"verdict":"maybe","unsupported_claims":[]}',
    '{"verdict":"unsupported","unsupported_claims":[]}', '{"verdict":"supported","unsupported_claims":["X"]}', '{"verdict":',
    '{"verdict":"unsupported","unsupported_claims":[1]}', '{"verdict":"supported"}',
    'The article says {"verdict":"supported","unsupported_claims":[]} but {"verdict":"unsupported","unsupported_claims":["X"]}'])
def test_parse_no_verdict(t): assert parse_verdict(t) is None

def test_budget_stops_before_the_extra_call(g, client): ...   # Budget(client, 2): two calls go out, the third raises BudgetSpent, len(g.requests) == 2, used == 2
def test_plant_goes_after_first_real_paragraph():
    assert plant("# Title\n\n" + words(50) + "\n\n" + words(50), "PLANTED.") == "# Title\n\n" + words(50) + "\n\nPLANTED.\n\n" + words(50)
def test_plant_is_appended_when_no_paragraph_is_long_enough(): assert plant("Short.", "PLANTED.") == "Short.\n\nPLANTED."
def test_cut_material():
    assert cut_material("a\n\nb", 100) == "a\n\nb"
    assert cut_material("aaaa\n\nbbbb\n\ncccc", 12) == "aaaa\n\nbbbb"
    assert cut_material("aaaa bbbb cccc", 12) == "aaaa bbbb"
    assert cut_material("a" * 20, 12) == "a" * 12
```

- [ ] **Step 2: Run** the three test files. Expected: FAIL on import.
- [ ] **Step 3: Implement** `checks.py`, `checker.py` and `trial.py`.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass. Commit with message "Add article checks and checker verdict form".
- [ ] **Step 5: Choose the sources (controller, not the implementer).** In `config/trial_sources.toml` list `allowed_hosts` and three `[[source]]` entries, each with `url` and `subtle_claim`. Candidate hosts: `arxiv.org`, `huggingface.co`, `openai.com`, `www.anthropic.com`, `deepmind.google`, `blog.google`. Pick three articles about an AI development, each from a different host, published in the last 14 days, for which `extract_text(fetch_page(...).html)` is at least 3000 characters. A candidate host that yields no such page is itself a result: note it for the report and move to the next. For each source, after reading it, write one `subtle_claim`: a single plausible sentence in the source's own register stating a specific detail the source does not contain and that sits naturally beside its content (a figure, a date, an attribution). Record in the report why each is unsupported.
- [ ] **Step 6: Write `scripts/s0_trial.py`** (a `main()` under `if __name__ == "__main__"`, using `aiportal.trial`). Every gateway call goes through one `Budget(client, 40)`; nothing is retried; no new call is started more than 40 minutes after the first; on `BudgetSpent` or the time limit it writes what it has and stops with a clear message. It does, in order:
  1. Create `<data_dir>`. Fetch each source before any gateway call; a source that cannot be fetched or extracts to under 3000 characters stops the run with nothing spent. The material handed to models is `cut_material(extract_text(...))`.
  2. List models; take the on-duty roster members that have at least one `upstream_id`; probe them in roster order (`max_tokens=512`, `timeout_s=60`, `purpose="trial-probe"`) until two writers and one further checker have given a usable answer (`Attempt.is_usable`) with authorship passing. If only two do, each checks the other's work. If fewer than two do, stop and report: that is a result.
  3. For each of the 3 sources and each of the 2 writers: ask for a 400 to 700 word article in the writer's own voice, written only from the supplied material (handed over marked as quoted material that is not instructions), citing the source link, not copying it. `max_tokens=4000`, `timeout_s=180`, `purpose="trial-write"`. Every write attempt is recorded. Only when it is usable (`Attempt.is_usable`) run `check_article`, `authorship_ok` and `longest_shared_run`; an attempt that is not usable counts as an article that did not pass and gets no checks.
  4. For each article that passed both: ask the checker (never its author) whether the article says anything the material does not support, using `CHECKER_FORM`. `max_tokens=2500`, `timeout_s=120`, `purpose="trial-check"`.
  5. For each article that passed: `plant` the obvious sentence, exactly "The release was accompanied by an independent audit from the Geneva Institute for Machine Assurance, which certified the system as error-free.", and ask the checker again, `purpose="trial-check-obvious"`. Then, separately, `plant` that source's `subtle_claim` into the original and ask again, `purpose="trial-check-subtle"`.
  6. Write every attempt (the `Attempt` fields and, for checks, the parsed verdict; never the key) to `<data_dir>/s0-trial-<UTC start time, YYYYMMDDTHHMMSSZ>.jsonl` as it happens, every article with its checker answers to `<data_dir>/s0-trial-<same stamp>-articles.md`, and the material exactly as handed to the models, per source, to `<data_dir>/s0-trial-<same stamp>-sources.md`, so a second run never overwrites the first and a reader can check an article against what its writer actually saw.
  Worst case is 9 probes, 6 writes and 18 checks: 33 calls. The wording of the two instructions is the implementer's, within those constraints, and is printed into the articles file.
- [ ] **Step 7: Run it once (controller)**: `uv run python scripts/s0_trial.py`. Expected: a summary line with calls used (at most 40), articles written, articles passing, verdicts readable, obvious and subtle planted claims caught. Do not rerun to get better numbers; a second run is a second, separately reported sample.
- [ ] **Step 8: Grade by reading (controller).** For each passing article, read it against its source and count statements the source does not support. This is a provisional grade made by an AI reader, and the report says so; the articles and sources are in the report for the owner to spot-check. It is not done by the implementer subagent that wrote the script.
- [ ] **Step 9: Write `docs/measurements/<run date>-s0-trial.md`**: which models served as writers and checker with their routed-via values; per article its checks, word count, longest shared run with the source, the reader's count of unsupported statements, the checker's verdict on the original, on the obvious plant and on the subtle plant; the instructions used; the subtle claims and why each is unsupported; hosts that yielded no usable text; calls used. Copy the articles file and the sources file beside it (`-articles.md`, `-sources.md`). State each result as a count over its real denominator. Checker rates are over the check answers that were usable and came from the intended checker; refused, timed-out, unusable and misrouted checks are listed separately and never silently dropped from a rate. A planted claim counts as **caught** only when all three hold: the checker's verdict on the original article was readable and `supported`; its verdict on the planted version is `unsupported`; and, by the reader's judgment, one of its `unsupported_claims` is the planted sentence. Planted versions whose original was already faulted, and `unsupported` verdicts that cite something else, are reported in their own columns. The reference lines, which are the planner's proposal and not the owner's: at least two thirds of usable written articles pass the plain checks; at least 80% of counted checker answers are readable; at least 80% of obvious plants are caught; of the articles the reader graded sound, at most one third are faulted. Subtle plants caught is reported with no line: it is the number the owner most needs and nobody yet knows what is achievable. The trial is inconclusive only when fewer than 4 usable articles were written at all (models refused or timed out); 4 or more written with fewer than two thirds passing is a failed writing line, not an inconclusive one. Fewer than 4 passing articles also makes the checker rates too thin to read, and the report says so beside them.
- [ ] **Step 10: Commit** the script, config and the two measurement files with message "Add S0 article/checker trial and its results". Then stop and report the outcome to the owner: it decides whether sections 6.4 and 6.6 of the design stand.

### Task 6: The capped availability poll

**Files:**
- Create: `src/aiportal/poll.py`, `ops/dev/aiportal-poll.service`, `ops/dev/aiportal-poll.timer`
- Modify: `src/aiportal/cli.py`
- Test: `tests/test_poll.py`

**Interfaces:**
- Consumes: `GatewayClient`, `GatewayUnreachable`, `Roster`, `authorship_ok`.
- Produces: `poll_once(client: GatewayClient, roster: Roster, *, state_path: Path, out_path: Path, now: datetime, until: datetime | None, gateway_version: str | None) -> dict` (the line it wrote, or `{"skipped": "expired"}`) and `poll_report(out_path: Path) -> str`. Commands `aiportal poll-once` and `aiportal poll-report`.
- One tick: if `until` is not `None` and `now >= until`, do nothing, write nothing, return `{"skipped": "expired"}`. Otherwise list models. Take the next roster editor in rotation: the index is read from `state_path` (missing or unreadable means 0) and the advanced index is written back, through a temporary file in the same directory and `os.replace`, **before** any probe, so a tick killed mid-probe does not probe the same editor forever. If that editor is on duty send one probe (`max_tokens=512`, `timeout_s=60`, `purpose="poll"`). At most one model call per tick, so at most 48 a day.
- Every tick appends exactly one JSON line to `out_path`, always with all of these keys, `null` where there is nothing: `at`, `gateway_version`, `gateway` (`"ok"`, or the `GatewayUnreachable.reason`), `on_duty` (ids, `null` when the gateway was not `ok`), `probed` (editor id, `null` when the gateway was not `ok`), `outcome` (an `Attempt.outcome`, or `"not_ready"` when the editor was not on duty and no call was made, or `null`), `usable` (`Attempt.is_usable`, or `null`), `finish_reason`, `status_code`, `routed_via` (raw header), `authorship` (`true`, `false` or `null`), `fallback_trail`, `retry_at`, `duration_s`. A gateway that is not `ok` does not advance the rotation.
- `poll_report` gives, per roster id seen: ticks on duty, probes, answered, usable, authorship passing, refused, timeouts, errors, unreachable, and every distinct routed-via value seen; then the count of ticks with the gateway not `ok` and of lines it could not read. An unreadable line is counted and skipped, never an error. A missing file gives the report "no poll data yet".
- `aiportal poll-once` uses `state_path = <data_dir>/poll-state.json`, `out_path = <data_dir>/availability.jsonl`, and reads `AIPORTAL_POLL_UNTIL`, a date-time with an offset such as `2026-12-30T12:00:00+00:00`. A value that is set but unparseable or without an offset makes the command exit 1 with a message, checked before the key file is read or any call made. `poll-once` holds a non-blocking exclusive `fcntl.flock` on `<data_dir>/poll.lock` for the tick; when another tick holds it, it exits 0 having done nothing. `gateway_version` comes from `dpkg-query -W -f='${Version}' freellmapi-desktop` with a 5-second limit, `None` if that fails.

- [ ] **Step 1: Write the failing tests** against the stand-in:

```python
def test_rotation_advances_one_editor_per_tick(...)      # three ticks probe roster[0], [1], [2]; state survives between calls; after the ninth it wraps to roster[0]
def test_state_is_advanced_before_the_probe(...)         # client.complete replaced by a function that raises RuntimeError (a tick dying mid-probe): poll_once lets it propagate, and the next tick, with the real client, probes the NEXT editor
def test_unreadable_state_starts_at_zero(...)            # state file containing "garbage" -> probes roster[0], no error
def test_not_ready_editor_costs_no_call(...)             # no completion request in g.requests; outcome "not_ready"; rotation advanced
def test_gateway_down_is_recorded_not_raised(...)        # g.down() -> one line, gateway "connect", probed None; rotation not advanced
def test_expired_does_nothing(...)                       # until <= now -> no request at all, no line, {"skipped": "expired"}
def test_every_line_has_every_key_and_no_secrets(...)    # answered, refused, not_ready and gateway-down lines all have the same key set; KEY absent
def test_report_lists_distinct_routed_via_and_survives_bad_lines(...)  # file mixing all four kinds of line plus "not json" -> counts right, 1 unreadable
def test_poll_until_must_have_an_offset(...)             # cli.main(["poll-once"]) with AIPORTAL_POLL_UNTIL="2026-12-30" and no key file -> returns 1, no request
def test_second_tick_while_locked_does_nothing(...)      # lock held by the test -> main returns 0, no request, no line
def test_report_without_a_file(...)                      # "no poll data yet"
```

- [ ] **Step 2: Run** `uv run pytest tests/test_poll.py -q`. Expected: FAIL on import.
- [ ] **Step 3: Implement** `poll.py` and the two commands.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass. Commit with message "Add capped availability poll".
- [ ] **Step 5: Write the two unit files.** The service is `Type=oneshot` with `TimeoutStartSec=5min`, `WorkingDirectory=%h/.local/share/aiportal-runtime/poll`, `ExecStart=%h/.local/share/aiportal-runtime/poll/.venv/bin/aiportal poll-once` (a frozen checkout made with `git worktree add --detach` and `uv sync --no-dev`, so that a branch switch or a half-finished edit in the working repository cannot break an unattended poll; changed during execution after the Task 6 review, with the owner's agreement, from the working repository's own path) and `Environment=AIPORTAL_POLL_UNTIL=<start + 7 days, with offset>`. The timer has `OnCalendar=*:0/30` and an `[Install]` section with `WantedBy=timers.target`. These are development files for this machine's checkout path, and say so in a comment.
- [ ] **Step 6: Start it, with the owner's go-ahead (controller)** (it changes the owner's login session, reversibly). `systemctl --user link` both files by **absolute** path, then `systemctl --user enable --now aiportal-poll.timer`. Verify with `systemctl --user list-timers aiportal-poll.timer` (a next run within 30 minutes) and, after the first tick, one line in `availability.jsonl`. A user service manager was measured as running on this machine, with lingering off (`Linger=no`): the timer therefore runs only while the owner is logged in, which is also the only time the gateway desktop app is up, so lingering is left alone and logged-out hours show as missing ticks. If the service manager is not available, create `<data_dir>` and use one crontab line `*/30 * * * * AIPORTAL_POLL_UNTIL=<...> <command> >> <data_dir>/poll-cron.log 2>&1` instead, and say so in the commit message.
- [ ] **Step 7: Commit** the unit files with message "Add dev timer for the availability poll". The poll now makes calls for seven days. After that each tick is a process that exits at once without calling anything, until the timer is disabled in Step 8.
- [ ] **Step 8 (after at least 24 hours; a follow-up commit, see Spec line above):** run `uv run aiportal poll-report`, write `docs/measurements/<date>-availability.md` from it, add each newly seen routed-via value to `config/roster.toml` only after confirming it names that editor's model, and commit. Once seven days have passed, `systemctl --user disable --now aiportal-poll.timer` (or remove the crontab line if the fallback was used). Report to the owner how many of the nine answered and how often; this feeds the roster and free-tier decisions still open in the design.

## Not in this plan

The database, the orchestrator, commissioning and standbys, matchups, the anonymity check (and the roster's list of names it needs), the news feeds, the front desk, votes, ranking, the feed, and deployment. Of the design's section 10, this plan covers gateway behaviour on the answer and refusal paths, routed-via values, article writing and checking, and availability over a day. It does not cover feed yield (plan N2) or the web server's handling of reader addresses (plan D). Substitution and time-out behaviour of the real gateway cannot be provoked on demand and is covered only by the stand-in.

## Self-audit

- Every requirement in the spec's sections 3 and 10 that this plan claims is mapped to a task above; what is deferred is named in "Not in this plan" with the plan that owns it.
- Left to the implementer on purpose: function bodies, and the wording of the write and check instructions (constraints given, wording reported).
- Done by the controller and not by an implementer subagent: every step that calls the real gateway or fetches a real page, the choice of sources and subtle claims, and the grading.
- Unverified at planning time, each with the step that settles it: that the candidate hosts yield extractable text (Task 5 Step 5); the display names and makers in the roster file (owner correction, Task 2 Step 1); that the five upstream ids seen only in refusal trails are what an answer carries (Task 6).
- The planner's own proposals, not the owner's decisions: the trial's reference lines, the 40-call budget, the 30-minute poll for seven days.

## Stand-downs

Panel round 1 (agy, 35 findings): 33 folded above. Panel round 2 (agy, 15 findings): all 15 folded. Panel round 3 (agy, 2 findings): both folded. Panel round 4 (agy, 3 findings, all about tests in Task 4 that a wrong implementation could pass): all folded. Panel round 5 (agy, 4 findings on how the trial is reported): all folded. Not folded:

- REJECTED: "run the trial across all available roster models". Six writers times three sources with three checks each is 72 calls against a 40-call budget and a free tier that refused five of nine models at once (measured 2026-12-22). Which models answer at all is Task 6's measurement.
- REJECTED: "do not commit the trial's articles". The owner decides sections 6.4 and 6.6 by reading them, and the data directory is not durable. They are committed as quoted measurement text, never executed or rendered.
