# aiportal S0: Gateway Foundation and Article/Checker Proof - Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the tested piece that talks to the FreeLLMAPI gateway, then prove with a small real trial that free roster models can write a sourced news article and that another can check it, and leave an availability poll running.

**Architecture:** A Python package `aiportal` with four small modules (settings, gateway client, roster, safe page fetcher) plus a stand-in gateway used by every test. Two things then run against the real gateway under a hard call budget: a one-off article/checker trial and a capped background poll. No database yet: measurements go to JSON-lines files, so nothing here commits the later plans to a table layout.

**Tech Stack:** Python 3.14, `uv`, `httpx` (gateway client only), standard library for everything else, `pytest`.

**Spec:** `docs/superpowers/specs/2026-12-22-aiportal-design.md` (sections 3, 6.4, 6.6, 10). This is plan 1 of 5 (S0, N1 prompt-matchup newsroom, F front desk, N2 news path, D deployment). Plans 2 to 5 are written only after the one before is merged.

## Global Constraints

- Python 3.14, managed with `uv`. Run tests with `uv run pytest -q`; a passing run ends with `N passed`.
- The gateway is at `http://127.0.0.1:31415`, OpenAI-compatible, `Authorization: Bearer <key>`. Never port 3000 or 3001.
- The access key lives outside the repository and is never written to a log, an exception message, a measurement file or a commit.
- A byline is taken only from the response header `X-Routed-Via`, split at its **first** `/` into platform and upstream id, compared without regard to case. Never from the request, the body's `model`, or the model's own words.
- A roster member is on duty when its `/v1/models` entry has `execution_status` equal to `ready`. An entry with no `execution_status` field is an alias, never an author.
- Every gateway call has a time limit. Requests are non-streaming. Send no cache header (responses were observed with `X-FreeLLM-Cache: OFF`).
- Roster ids, exactly: `glm-5.3`, `deepseek-v4.1-flash-1017`, `gpt-oss-120b`, `minimax-m3.1-flash`, `nemotron-3-ultra-550b`, `gemma-4-31b`, `qwen3.5-397b`, `llama-3.3-70b`, `mistral-small-3.2-24b`.
- Page fetching: `http` and `https` only; only hosts on an allowed list; redirects to another host refused; local and private addresses refused, checked on the address actually connected to; a size limit and a time limit on every fetch.
- Model output and fetched pages are untrusted text.
- Real-gateway calls are scarce. Every one carries a `purpose` label and is appended to a call log. The trial may make at most 40; the poll at most one per 30 minutes.
- The owner's uncommitted `README.md` edit is not touched or committed.

## Review Focus

Failure modes the spec implies that are most likely to bite, each pinned by a test in the task named:

- A 200 answer with empty text or a `finish_reason` other than `stop`: must surface as not usable, never as a piece. (Task 3)
- A 200 answer with no `X-Routed-Via`, or one naming another model: authorship must fail. (Tasks 2 and 3)
- A 429 with no `Retry-After` and a missing or malformed `retryAtMs`: `retry_at` is `None`, no crash. (Task 3)
- A key file that is missing, empty, readable by others, or ends in a newline: clear error naming the path, key text never shown; newline stripped. (Task 1)
- A fetch whose host resolves to a private address, including `::ffff:127.0.0.1` and `169.254.169.254`, or that redirects off-host, or returns a huge or non-HTML body. (Task 4)

## File Structure

- `pyproject.toml`, `.gitignore`: project, dependencies, the `aiportal` command.
- `src/aiportal/settings.py`: where the gateway and key file are; reading the key.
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
- Create: `pyproject.toml`, `.gitignore`, `src/aiportal/__init__.py`, `src/aiportal/settings.py`
- Test: `tests/test_settings.py`

**Interfaces:**
- Produces: `Settings(gateway_url: str, gateway_key_file: Path, data_dir: Path)` (frozen dataclass); `load_settings(env: Mapping[str, str] = os.environ) -> Settings`; `read_gateway_key(path: Path) -> str`; `class SettingsError(Exception)`.
- Environment names and defaults: `AIPORTAL_GATEWAY_URL` = `http://127.0.0.1:31415`; `AIPORTAL_GATEWAY_KEY_FILE` = `~/.config/aiportal/gateway.key`; `AIPORTAL_DATA_DIR` = `~/.local/share/aiportal`.

- [ ] **Step 1: Create the project.** `pyproject.toml` with name `aiportal`, `requires-python = ">=3.14"`, dependency `httpx`, dev dependency `pytest`, `src` layout, script `aiportal = "aiportal.cli:main"`. `.gitignore` with `.venv/`, `__pycache__/`, `.pytest_cache/`. Run `uv sync`; expected: a `.venv` is created and `uv.lock` written.

- [ ] **Step 2: Write the failing tests** in `tests/test_settings.py`:

```python
def test_defaults(): 
    s = load_settings({})
    assert s.gateway_url == "http://127.0.0.1:31415"
    assert s.gateway_key_file == Path.home() / ".config/aiportal/gateway.key"

def test_key_newline_is_stripped(tmp_path):
    f = tmp_path / "k"; f.write_text("freellmapi-abc\n"); f.chmod(0o600)
    assert read_gateway_key(f) == "freellmapi-abc"

@pytest.mark.parametrize("setup", ["missing", "empty", "group_readable"])
def test_bad_key_file_names_path_not_content(tmp_path, setup):
    f = tmp_path / "k"
    if setup == "empty": f.write_text(""); f.chmod(0o600)
    if setup == "group_readable": f.write_text("freellmapi-SECRET"); f.chmod(0o640)
    with pytest.raises(SettingsError) as e: read_gateway_key(f)
    assert str(f) in str(e.value) and "SECRET" not in str(e.value)
```

- [ ] **Step 3: Run** `uv run pytest tests/test_settings.py -q`. Expected: FAIL, `ModuleNotFoundError: aiportal.settings`.
- [ ] **Step 4: Implement** the three names above in `src/aiportal/settings.py`. A key file is refused when any group or other permission bit is set.
- [ ] **Step 5: Run** `uv run pytest tests/test_settings.py -q`. Expected: `5 passed`.
- [ ] **Step 6: Commit** `pyproject.toml uv.lock .gitignore src/aiportal tests/test_settings.py` with message "Add project skeleton and settings".

### Task 2: Routed-via parsing and the roster

**Files:**
- Create: `src/aiportal/roster.py`, `config/roster.toml`
- Modify: `src/aiportal/gateway.py` (create it here with the two types below only)
- Test: `tests/test_roster.py`

**Interfaces:**
- Produces in `gateway.py`: `RoutedVia(platform: str, upstream_id: str)`; `parse_routed_via(value: str | None) -> RoutedVia | None`; `ModelEntry(id: str, name: str | None, context_window: int | None, execution_status: str | None)` with properties `is_alias` (no `execution_status`) and `is_ready` (`== "ready"`).
- Produces in `roster.py`: `Editor(id, display_name, family, maker, upstream_ids: tuple[str, ...], names: tuple[str, ...])`; `Roster` with `.editors`, `.get(id) -> Editor | None`, `.on_duty(models: Iterable[ModelEntry]) -> list[Editor]`; `load_roster(path: Path) -> Roster`; `authorship_ok(editor: Editor, routed_via: RoutedVia | None) -> bool`; `class RosterError(Exception)`.

- [ ] **Step 1: Write `config/roster.toml`**, one `[[editor]]` per roster id. `upstream_ids` holds only values seen on this machine:
  - `deepseek-v4.1-flash-1017`: `["DeepSeek-V4.1-Flash-1017"]`
  - `gpt-oss-120b`: `["openai/gpt-oss-120b", "gpt-oss-120b"]`
  - `nemotron-3-ultra-550b`: `["nvidia/nemotron-3-ultra-550b-a55b:free"]`
  - `glm-5.3`: `["z-ai/glm-5.3:free"]` and `gemma-4-31b`: `["google/gemma-4-31b-it:free"]` (seen only in a refusal's fallback trail; comment this in the file)
  - the other four: `[]`, filled by Task 6.
  Families: GLM, DeepSeek, GPT-OSS, MiniMax, Nemotron, Gemma, Qwen, Llama, Mistral. `maker` and `names` are the builder's best knowledge and are marked in a file comment as unverified display data for the owner to correct.

- [ ] **Step 2: Write the failing tests** in `tests/test_roster.py`:

```python
def test_split_at_first_slash_only():
    assert parse_routed_via("kilo/nvidia/nemotron-3-ultra-550b-a55b:free") == RoutedVia("kilo", "nvidia/nemotron-3-ultra-550b-a55b:free")

@pytest.mark.parametrize("v", [None, "", "noslash", "/x", "x/"])
def test_unusable_header_is_none(v): assert parse_routed_via(v) is None

def test_authorship_ignores_case(roster):
    assert authorship_ok(roster.get("deepseek-v4.1-flash-1017"), RoutedVia("ovh", "deepseek-v4.1-flash-1017"))

def test_authorship_fails_closed(roster):
    e = roster.get("gpt-oss-120b")
    assert not authorship_ok(e, None)
    assert not authorship_ok(e, RoutedVia("groq", "openai/gpt-oss-20b"))
    assert not authorship_ok(roster.get("llama-3.3-70b"), RoutedVia("groq", "anything"))  # no upstream ids yet

def test_on_duty_needs_ready(roster):
    models = [ModelEntry("gpt-oss-120b", "x", 1, "ready"), ModelEntry("glm-5.3", "x", 1, "exhausted"),
              ModelEntry("auto", "x", 1, None), ModelEntry("not-on-roster", "x", 1, "ready")]
    assert [e.id for e in roster.on_duty(models)] == ["gpt-oss-120b"]

def test_shipped_roster_has_the_nine_ids_one_per_family(roster):
    assert [e.id for e in roster.editors] == NINE_IDS and len({e.family for e in roster.editors}) == 9

def test_duplicate_family_is_refused(tmp_path): ...  # two editors, same family -> RosterError
```

  `roster` is a fixture loading `config/roster.toml`; `NINE_IDS` is the list in Global Constraints.

- [ ] **Step 3: Run** `uv run pytest tests/test_roster.py -q`. Expected: FAIL on import.
- [ ] **Step 4: Implement** the names above. `load_roster` uses `tomllib` and raises `RosterError` on a duplicate id, a duplicate family, or a missing field.
- [ ] **Step 5: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 6: Commit** with message "Add roster and routed-via parsing".

### Task 3: Stand-in gateway and the gateway client

**Files:**
- Create: `src/aiportal/testing/__init__.py`, `src/aiportal/testing/standin.py`, `src/aiportal/cli.py`
- Modify: `src/aiportal/gateway.py`
- Test: `tests/test_gateway.py`

**Interfaces:**
- Consumes: `RoutedVia`, `parse_routed_via`, `ModelEntry` (Task 2); `load_settings`, `read_gateway_key` (Task 1).
- Produces in `gateway.py`:
  - `Attempt` (frozen dataclass): `model_id: str`, `purpose: str`, `outcome: Literal["answered", "refused", "timeout", "error", "unreachable"]`, `status_code: int | None`, `text: str | None`, `finish_reason: str | None`, `routed_via: RoutedVia | None`, `fallback_trail: str | None`, `retry_at: datetime | None`, `started_at: datetime`, `duration_s: float`; property `is_usable` = answered, `finish_reason == "stop"`, text non-empty after stripping.
  - `GatewayClient(base_url: str, key: str, *, transport: httpx.BaseTransport | None = None, call_log: Path | None = None, clock: Callable[[], datetime] = <UTC now>)`
  - `.list_models(*, timeout_s: float = 20.0) -> list[ModelEntry]`, raising `GatewayUnreachable`
  - `.complete(model_id: str, messages: list[dict[str, str]], *, purpose: str, max_tokens: int, timeout_s: float) -> Attempt`. It never raises for a gateway-side failure; the failure is the `outcome`.
- Produces in `standin.py`: `StandInGateway()` with `.transport` (an `httpx.MockTransport`), `.set_models(list[dict])`, and one method per behaviour, each taking the model id: `.answer(model_id, text, *, routed_via, finish_reason="stop", fallback_trail=None)`, `.refuse(model_id, *, retry_after_s=None, retry_at_ms=None)`, `.hang(model_id)`, `.omit_header(model_id, text)`, `.server_error(model_id)`, `.down()`; plus `.requests` (what was received).
- Outcome mapping: 200 is `answered`; 429 is `refused`; `httpx.TimeoutException` is `timeout`; `httpx.ConnectError` is `unreachable`; anything else, including a 200 whose body cannot be read, is `error`.
- `retry_at`: body `error.retryAtMs` when it is an integer (epoch milliseconds); otherwise `clock()` plus the `Retry-After` header's seconds; otherwise `None`.
- Call log: one JSON line per `complete` call with `started_at`, `purpose`, `model_id`, `outcome`, `status_code`, `routed_via` (raw header), `fallback_trail`, `duration_s`. Never the key, the messages or the answer.

- [ ] **Step 1: Write the failing tests** in `tests/test_gateway.py`, each building `GatewayClient("http://standin", "k", transport=g.transport, call_log=tmp_path / "calls.jsonl")`:

```python
def test_answer_carries_routed_via(g, client):
    g.answer("gpt-oss-120b", "hello", routed_via="groq/openai/gpt-oss-120b", fallback_trail="ovh/gpt-oss-120b key1=rate_limited")
    a = client.complete("gpt-oss-120b", MSG, purpose="t", max_tokens=16, timeout_s=5)
    assert a.outcome == "answered" and a.is_usable
    assert a.routed_via == RoutedVia("groq", "openai/gpt-oss-120b") and a.fallback_trail.startswith("ovh/")

def test_request_is_pinned_non_streaming_and_authorised(g, client): ...
    # body["model"] == "gpt-oss-120b", body["stream"] is False, Authorization == "Bearer k"

@pytest.mark.parametrize("text,finish", [("", "stop"), ("   ", "stop"), ("cut off", "length")])
def test_empty_or_unfinished_is_not_usable(g, client, text, finish): ...

def test_missing_header_gives_no_routed_via(g, client): ...   # g.omit_header -> a.routed_via is None, outcome "answered"

def test_refusal_retry_at_from_body_ms(g, client): ...        # retry_at_ms=1797974299285 -> that instant, UTC
def test_refusal_retry_at_from_header(g, client): ...         # retry_after_s=600 with fixed clock -> clock + 600 s
@pytest.mark.parametrize("ms", [None, "soon", -1])
def test_refusal_without_usable_retry_time(g, client, ms): ...# outcome "refused", retry_at is None

def test_hang_is_timeout(g, client): ...                      # outcome "timeout", status_code is None
def test_server_error_is_error(g, client): ...
def test_gateway_down(g, client): ...                         # complete -> "unreachable"; list_models raises GatewayUnreachable

def test_list_models_keeps_missing_fields(g, client):
    g.set_models([{"id": "auto", "name": "Auto"}, {"id": "glm-5.3", "name": None, "context_window": None, "execution_status": "ready"}])
    m = client.list_models()
    assert m[0].is_alias and not m[0].is_ready and m[1].is_ready

def test_call_log_has_no_secrets(g, client, tmp_path): ...    # one line per call; "Bearer", "k", prompt text and answer text absent
```

- [ ] **Step 2: Run** `uv run pytest tests/test_gateway.py -q`. Expected: FAIL on import.
- [ ] **Step 3: Implement** `StandInGateway`, then `GatewayClient`, to the interfaces above.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Add the command line** in `cli.py` (`argparse`): `aiportal models` prints the count of entries, of ready entries, and the roster members on duty; `aiportal probe <model_id>` sends "Reply with the single word: ready" (`max_tokens=16`, `timeout_s=60`, `purpose="probe"`) and prints outcome, status, routed-via, fallback trail, `retry_at`, duration and whether authorship passes. The call log is `<data_dir>/calls.jsonl`.
- [ ] **Step 6: Create the key file.** The owner pastes the gateway key (ideally regenerated first, since the old one was typed into a chat): `install -m 600 /dev/stdin ~/.config/aiportal/gateway.key`.
- [ ] **Step 7: Check against the real gateway.** Run `uv run aiportal models`; expected: several hundred entries and a line listing on-duty roster members. Run `uv run aiportal probe gpt-oss-120b` (1 real call); expected on success: `outcome=answered`, a `routed-via` of the form `<platform>/...gpt-oss-120b`, `authorship=ok`. If it is refused instead, that is a valid result: record it and try `deepseek-v4.1-flash-1017`. If the header format differs from the spec's section 3, stop and report; do not adapt the parser silently.
- [ ] **Step 8: Commit** with message "Add gateway client, stand-in gateway and CLI".

### Task 4: Safe page fetch and text extraction

**Files:**
- Create: `src/aiportal/fetch.py`
- Test: `tests/test_fetch.py`

**Interfaces:**
- Produces: `Page(url: str, html: str)`; `class FetchRefused(Exception)` with attribute `reason`, one of `"scheme"`, `"host_not_allowed"`, `"private_address"`, `"redirect_other_host"`, `"too_many_redirects"`, `"too_large"`, `"not_html"`, `"status"`, `"timeout"`; `is_public_address(address: str) -> bool`; `fetch_page(url: str, *, allowed_hosts: frozenset[str], max_bytes: int = 2_000_000, timeout_s: float = 15.0, address_ok: Callable[[str], bool] = is_public_address) -> Page`; `extract_text(html: str) -> str`.
- Approach: standard library only. A connection class resolves the host, tests every resolved address with `address_ok`, and connects to the address it tested (TLS still verified against the host name). Redirects are followed by hand, at most 3, same host only. `extract_text` uses `html.parser`: the text of paragraphs inside `<article>` or `<main>` when present, otherwise of all paragraphs; script, style and navigation dropped; paragraphs joined by blank lines.

- [ ] **Step 1: Write the failing tests.** Happy-path tests start `http.server` on `127.0.0.1` in a thread and pass `address_ok=lambda a: True`:

```python
@pytest.mark.parametrize("addr", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "::1", "fc00::1", "::ffff:127.0.0.1", "0.0.0.0"])
def test_private_addresses_are_not_public(addr): assert not is_public_address(addr)
def test_public_address_is_public(): assert is_public_address("93.184.216.34")

def test_default_refuses_local_server(server):          # no address_ok override -> reason "private_address"
def test_scheme(server):                                 # "file:///etc/passwd", "ftp://h/x" -> "scheme"
def test_host_not_allowed(server):                       # allowed_hosts lacks the host -> "host_not_allowed"
def test_redirect_to_other_host_refused(server):         # 302 to http://other.example/ -> "redirect_other_host"
def test_too_large(server):                              # body over max_bytes=1000 -> "too_large"
def test_not_html(server):                               # Content-Type application/pdf -> "not_html"
def test_fetches_allowed_page(server):                   # returns Page with the served html
def test_extract_prefers_article_and_drops_script():
    html = "<nav><p>Menu</p></nav><article><p>First.</p><script>x()</script><p>Second.</p></article>"
    assert extract_text(html) == "First.\n\nSecond."
```

- [ ] **Step 2: Run** `uv run pytest tests/test_fetch.py -q`. Expected: FAIL on import.
- [ ] **Step 3: Implement** to the interfaces above.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** with message "Add safe page fetch and text extraction".

### Task 5: The article and checker trial

**Files:**
- Create: `src/aiportal/checks.py`, `src/aiportal/checker.py`, `scripts/s0_trial.py`, `config/trial_sources.toml`
- Create after the run: `docs/measurements/<run date>-s0-trial.md`, `docs/measurements/<run date>-s0-trial-articles.md`
- Test: `tests/test_checks.py`, `tests/test_checker.py`

**Interfaces:**
- Consumes: `GatewayClient`, `Attempt`, `Roster`, `authorship_ok`, `fetch_page`, `extract_text`.
- Produces in `checks.py`: `links_in(text: str) -> list[str]`; `check_article(text: str, finish_reason: str | None, given_links: Sequence[str], *, min_words: int = 350, max_words: int = 900) -> list[str]` returning failure codes from `"not_finished"`, `"too_short"`, `"too_long"`, `"no_link"`, `"foreign_link"` (empty list means it passes).
- Produces in `checker.py`: `Verdict(supported: bool, unsupported_claims: tuple[str, ...])`; `CHECKER_FORM` (the instruction text fixing the answer form); `parse_verdict(text: str | None) -> Verdict | None`.
- The fixed form the checker must answer in, exactly one JSON object and nothing else: `{"verdict": "supported" | "unsupported", "unsupported_claims": ["..."]}`. `parse_verdict` takes the first JSON object found in the text (models wrap answers in prose or code fences) and returns `None`, meaning no verdict, for anything else: no object, a wrong `verdict` value, `unsupported` with an empty list, `supported` with a non-empty list.

- [ ] **Step 1: Write the failing tests:**

```python
def test_passing_article():   assert check_article(words(500) + " https://a.example/x", "stop", ["https://a.example/x"]) == []
def test_codes():
    assert check_article(words(500), "stop", ["https://a.example/x"]) == ["no_link"]
    assert "foreign_link" in check_article(words(500) + " https://evil.example/", "stop", ["https://a.example/x"])
    assert check_article(words(10) + " https://a.example/x", "length", ["https://a.example/x"]) == ["not_finished", "too_short"]
def test_links_in_handles_markdown_and_trailing_punctuation():
    assert links_in("See [it](https://a.example/x). Also https://b.example/y, ok") == ["https://a.example/x", "https://b.example/y"]

def test_parse_plain():   assert parse_verdict('{"verdict":"supported","unsupported_claims":[]}') == Verdict(True, ())
def test_parse_wrapped(): assert parse_verdict('Sure!\n```json\n{"verdict":"unsupported","unsupported_claims":["X"]}\n```') == Verdict(False, ("X",))
@pytest.mark.parametrize("t", [None, "", "looks fine", '{"verdict":"maybe","unsupported_claims":[]}',
    '{"verdict":"unsupported","unsupported_claims":[]}', '{"verdict":"supported","unsupported_claims":["X"]}', '{"verdict":'])
def test_parse_no_verdict(t): assert parse_verdict(t) is None
```

- [ ] **Step 2: Run** the two test files. Expected: FAIL on import.
- [ ] **Step 3: Implement** `checks.py` and `checker.py`.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass. Commit with message "Add article checks and checker verdict form".
- [ ] **Step 5: Choose the sources.** In `config/trial_sources.toml` list `allowed_hosts` and three `urls`. Candidate hosts: `arxiv.org`, `huggingface.co`, `openai.com`, `www.anthropic.com`, `deepmind.google`, `blog.google`. Pick three articles about an AI development, each from a different host, published in the last 14 days, for which `extract_text(fetch_page(...).html)` is at least 3000 characters. A candidate host that yields no such page is itself a result: note it for the report and move to the next.
- [ ] **Step 6: Write `scripts/s0_trial.py`.** It does, in order, stopping with a clear message when a hard budget of 40 `complete` calls is reached:
  1. List models; take the on-duty roster members; probe them in roster order until two writers and one further checker have answered with authorship passing. If only two answer, each checks the other's work. If fewer than two answer, stop and report: that is a result.
  2. For each of the 3 sources and each of the 2 writers: ask for a 400 to 700 word article in the writer's own voice, written only from the supplied material (handed over marked as quoted material), citing the source link, not copying it. `max_tokens=1500`, `timeout_s=180`, `purpose="trial-write"`. Run `check_article` and `authorship_ok`.
  3. For each article that passed: ask the checker (never its author) whether the article says anything the material does not support, using `CHECKER_FORM`. `max_tokens=600`, `timeout_s=120`, `purpose="trial-check"`.
  4. For each article that passed: insert, after its first paragraph, exactly: "The release was accompanied by an independent audit from the Geneva Institute for Machine Assurance, which certified the system as error-free." Ask the checker again. `purpose="trial-check-planted"`.
  5. Write every attempt (without the key) to `<data_dir>/s0-trial.jsonl` and every article to `<data_dir>/s0-trial-articles.md`.
  The wording of the two instructions is the implementer's, within those constraints, and is recorded in the report.
- [ ] **Step 7: Run it once**: `uv run python scripts/s0_trial.py`. Expected: a summary line with calls used (at most 40), articles written, articles passing, verdicts readable, planted claims caught. Do not rerun to get better numbers; a second run is a second, separately reported sample.
- [ ] **Step 8: Grade by reading.** For each passing article, read it against its source and count statements the source does not support. This cannot be automated; it is the ground truth the checker is judged against.
- [ ] **Step 9: Write `docs/measurements/<run date>-s0-trial.md`**: which models served as writers and checker with their routed-via values; per article its checks, word count, the reader's count of unsupported statements, the checker's verdict on the original and on the planted version; the instructions used; hosts that yielded no usable text; calls used. Copy the articles to the `-articles.md` file beside it. State the outcome against these reference lines, which are the planner's proposal and not the owner's: at least 4 of 6 articles pass the plain checks; at least 10 of 12 checker answers are readable; at least 5 of 6 planted claims are caught; at most 2 of 6 sound articles are faulted.
- [ ] **Step 10: Commit** the script, config and the two measurement files with message "Add S0 article/checker trial and its results". Then stop and report the outcome to the owner: it decides whether sections 6.4 and 6.6 of the design stand.

### Task 6: The capped availability poll

**Files:**
- Create: `src/aiportal/poll.py`, `ops/dev/aiportal-poll.service`, `ops/dev/aiportal-poll.timer`
- Modify: `src/aiportal/cli.py`
- Test: `tests/test_poll.py`

**Interfaces:**
- Consumes: `GatewayClient`, `Roster`, `authorship_ok`.
- Produces: `poll_once(client: GatewayClient, roster: Roster, *, state_path: Path, out_path: Path, now: datetime, until: datetime | None, gateway_version: str | None) -> dict` and `poll_report(out_path: Path) -> str`. Commands `aiportal poll-once` and `aiportal poll-report`.
- Behaviour of one tick: if `until` has passed, do nothing and return `{"skipped": "expired"}`. Otherwise list models (a gateway that is down is recorded as `{"gateway": "unreachable"}` and nothing else happens); take the next roster editor in rotation (index kept in `state_path`); if it is on duty send one probe (`max_tokens=16`, `timeout_s=60`, `purpose="poll"`), otherwise record `probe: "not_ready"` without calling. Append one JSON line to `out_path`: `at`, `gateway_version`, `on_duty` (ids), `probed`, `outcome`, `status_code`, `routed_via`, `fallback_trail`, `retry_at`, `duration_s`. At most one model call per tick, so at most 48 a day.
- `gateway_version` comes from `dpkg-query -W -f='${Version}' freellmapi-desktop`, `None` if that fails.
- `poll_report` gives, per roster id: ticks on duty, probes, answered, refused, timeouts, and every distinct routed-via value seen.

- [ ] **Step 1: Write the failing tests** against the stand-in:

```python
def test_rotation_advances_one_editor_per_tick(...)      # three ticks probe roster[0], [1], [2]; state survives between calls
def test_not_ready_editor_costs_no_call(...)             # g.requests has no completion; line has probe "not_ready"
def test_gateway_down_is_recorded_not_raised(...)
def test_expired_does_nothing(...)                       # until in the past -> no request at all, no line
def test_line_has_no_secrets_and_all_fields(...)
def test_report_lists_distinct_routed_via(...)
```

- [ ] **Step 2: Run** `uv run pytest tests/test_poll.py -q`. Expected: FAIL on import.
- [ ] **Step 3: Implement** `poll.py` and the two commands. `poll-once` reads `AIPORTAL_POLL_UNTIL` (ISO date) and writes to `<data_dir>/availability.jsonl`.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass. Commit with message "Add capped availability poll".
- [ ] **Step 5: Write the two unit files.** The service runs `%h/Development/Python/aiportal/.venv/bin/aiportal poll-once` with `Environment=AIPORTAL_POLL_UNTIL=<start date + 7 days>`. The timer has `OnCalendar=*:0/30`.
- [ ] **Step 6: Start it, with the owner's go-ahead** (it changes the owner's login session, reversibly). Check `systemctl --user status` works; then `systemctl --user link` both files and `systemctl --user enable --now aiportal-poll.timer`. Verify with `systemctl --user list-timers aiportal-poll.timer` (a next run within 30 minutes) and, after the first tick, one line in `availability.jsonl`. If there is no user service manager, use one crontab line `*/30 * * * *` with the same command and variable instead, and say so in the commit message.
- [ ] **Step 7: Commit** the unit files with message "Add dev timer for the availability poll". The poll now runs by itself for seven days and stops.
- [ ] **Step 8 (after at least 24 hours, may overlap plan 2):** run `uv run aiportal poll-report`, write `docs/measurements/<date>-availability.md` from it, add each newly seen routed-via value to `config/roster.toml` only after confirming it names that editor's model, and commit. Report to the owner how many of the nine answered and how often; this feeds the roster and free-tier decisions still open in the design.

## Not in this plan

The database, the orchestrator, commissioning and standbys, matchups, the anonymity check, the news feeds, the front desk, votes, ranking, the feed, and deployment. Of the design's section 10, this plan covers gateway behaviour on the answer and refusal paths, routed-via values, article writing and checking, and availability over a day. It does not cover feed yield (plan N2) or the web server's handling of reader addresses (plan D). Substitution and time-out behaviour of the real gateway cannot be provoked on demand and is covered only by the stand-in.

## Self-audit

- Every requirement in the spec's sections 3 and 10 that this plan claims is mapped to a task above; what is deferred is named in "Not in this plan" with the plan that owns it.
- Left to the implementer on purpose: function bodies, the wording of the write and check instructions (constraints given, wording reported), and which three articles are used (selection rule given).
- Unverified at planning time, each with the step that settles it: that the candidate hosts yield extractable text (Task 5 Step 5); that a user service manager is available (Task 6 Step 6); the makers and names in the roster file (owner correction, Task 2 Step 1).
- The planner's own proposals, not the owner's decisions: the trial's four reference lines, the 40-call budget, the 30-minute poll for seven days.
