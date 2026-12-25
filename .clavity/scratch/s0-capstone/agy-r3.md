# AGY-CAPSTONE Round 3 — Complete Analysis

Reviewed range: `a70f718..9d45cf2b2b7acfc6d43fefeaf5936264ce19e059` on branch `s0-gateway-and-spike`.
Reviewed paths: `src/`, `tests/`, `scripts/`, `config/`, `ops/`, `pyproject.toml`.

---

## Fix Commit Audits (`3797127` and `9d45cf2`)

### Commit `3797127 -- src scripts`
1. **`src/aiportal/settings.py:36-48`** (raise `SettingsError` outside `try/except` so `__context__` is `None`):
   - **Complete?** Yes. Both `OSError` and `UnicodeDecodeError` record `failure` and raise `SettingsError(failure)` after the `try` block, leaving `__context__` and `__cause__` both `None`.
   - **Breaks another case?** No. The `0o077` permission check raises `SettingsError` directly without entering either `except`, so `key` is always bound when line 49 runs.
   - **Adjacent case still open?** `src/aiportal/gateway.py:225-228` (`list_models`) still raises `GatewayUnreachable(...) from None` *inside* `except`, leaving the key-bearing `httpx` exception on `__context__`. Recorded below as `EP-1`.

2. **`src/aiportal/trial.py:228-234`** (`_read_sources` refuses empty or duplicate-URL sources):
   - **Complete?** Yes for empty `sources` and exact duplicate `url` strings, before any fetch or gateway call.
   - **Breaks another case?** No.
   - **Adjacent case still open?** If a valid first source is followed by a second source lacking `url` or `subtle_claim`, the first source is fetched before the second is rejected (still 0 gateway calls, minor).

3. **`src/aiportal/gateway.py:21, 103-120, 203-219`** (`_MAX_BODY_BYTES = 8 * 1024 * 1024` in `_DeadlineStream`):
   - **Complete?** Yes for uncompressed responses; stops reading as soon as `received > _MAX_BODY_BYTES`, closes the response, and returns an empty-body `httpx.Response` preserving status code and headers.
   - **Breaks another case?** No.
   - **Adjacent case still open?** None after `9d45cf2` (see below).

4. **`scripts/s0_trial.py:26-48`** (loads `_SOURCES` inside `try:` and adds `KeyError`):
   - **Complete?** Yes for `s0_trial.py`.
   - **Breaks another case?** No.
   - **Adjacent case still open?** `scripts/s0_recheck.py:49` still does not catch `KeyError` (on line 31: `tomllib.load(file)["source"]`, `source["url"]`, `source["subtle_claim"]`), unlike `s0_trial.py:48` (below floor since `config/trial_sources.toml` is committed).

### Commit `9d45cf2 -- src`
5. **`src/aiportal/gateway.py:181, 206-218`** (`Accept-Encoding: identity` and refusing compressed responses unread):
   - **Complete?** Nearly: `Accept-Encoding: identity` is set on the client, and any compressed response is closed unread with `Content-Encoding` stripped from the returned empty `httpx.Response`.
   - **Breaks another case?** No (verified against the real gateway per brief).
   - **Adjacent case still open?** Line 206 checks `response.headers.get("Content-Encoding", "identity").strip().lower() != "identity"`: an explicit empty header `Content-Encoding:` returns `""`, which evaluates `!= "identity"` and is refused as compressed (contrast `fetch.py:241`, which accepts `""` and `"identity"`). Below floor because normal servers omit `Content-Encoding` rather than sending an empty value.

---

## Concurrency Saboteur

no new findings

*(Checked: two `aiportal poll-once` ticks serialize via non-blocking `fcntl.flock` on `poll.lock` without unlinking it; concurrent poll + trial appends to `calls.jsonl` use `O_APPEND` single-line writes; same-second trials/rechecks fail atomically on `open("x")` before any gateway call; using a closed `GatewayClient` raises `RuntimeError` from `httpx`, which is standard caller-bug behavior.)*

---

## Operator's Proxy

### OP-1 (medium) — `src/aiportal/settings.py:25`
- **Quoted line:** `        return Path(env.get(name, default)).expanduser()`
- **What is wrong:** `load_settings` (`settings.py:23-32`) uses `env.get(name, default)` without treating an empty string `""` as unset or invalid. Because `Path("").expanduser()` resolves to `Path(".")` (the current working directory):
  - Running `AIPORTAL_DATA_DIR="" aiportal poll-once` (or `probe`) silently writes `poll.lock`, `poll-state.json`, `availability.jsonl`, and `calls.jsonl` into the current working directory instead of `~/.local/share/aiportal`.
  - Running `AIPORTAL_GATEWAY_KEY_FILE="" aiportal models` passes `Path(".")` to `read_gateway_key`, which sees `st_mode & 0o077` on a `0o755` directory and prints `key file . is readable or writable by group or others; run chmod 600` — a misleading instruction that would remove execute/traverse bits on `.` if followed.
- **Trigger:** Calling `load_settings({"AIPORTAL_DATA_DIR": "", "AIPORTAL_GATEWAY_KEY_FILE": ""})` returns `data_dir=Path(".")` and `gateway_key_file=Path(".")`; calling `read_gateway_key(Path("."))` on a `0o755` directory raises `SettingsError("key file . is readable or writable by group or others; run chmod 600")`.
- **Evidence:** `reasoned`.

---

## Error-Path Auditor

### EP-1 (low) — `src/aiportal/gateway.py:228`
- **Quoted line:** `            raise GatewayUnreachable("connect", "cannot get the model list from the gateway") from None`
- **What is wrong:** `GatewayClient.list_models` (`gateway.py:225-228`) raises `GatewayUnreachable(...) from None` *inside* the `except httpx.TimeoutException:` and `except _TRANSPORT_ERRORS:` blocks. In Python, `raise ... from None` sets `__suppress_context__ = True` (so standard `traceback.format_exception` hides the inner error), **but still sets `raised.__context__` to the original `httpx` exception** (verified in Python 3.14). That inner exception can quote `Bearer <KEY>` in its message (e.g., `httpx.LocalProtocolError`) and carries `.request.headers["Authorization"]` with the key. Commit `3797127` specifically eliminated this exact `__context__` retention in `settings.py:36-48` by raising outside the `except` block.
- **Trigger:** In `tests/test_gateway.py::test_a_transport_error_quoting_the_key_is_not_repeated`, asserting `raised.value.__context__ is None` fails because `raised.value.__context__` is the `httpx.LocalProtocolError` carrying `KEY`.
- **Evidence:** `measured` (Python 3.14 reproduction of `raise ... from None` retaining `__context__`; test suite itself was not run per review-only constraint).

---

## Stand-in Skeptic

no new findings

---

## Open Questions

1. **Any part of this range not opened and read?**
   All 27 substantive files in the 29-file range have been opened and read in full (`src/aiportal/{settings,roster,gateway,fetch,checker,checks,poll,cli,trial}.py`, `src/aiportal/testing/standin.py`, `scripts/{s0_trial,s0_recheck}.py`, `config/{roster,trial_sources}.toml`, `ops/dev/aiportal-poll.{service,timer}`, `pyproject.toml`, and all 10 `tests/*.py` files). The only two files not opened are the 0-line `src/aiportal/__init__.py` and the 1-line `src/aiportal/testing/__init__.py`.

2. **Which single remaining weakness would you fix first if only one more change were allowed before the merge, and why?**
   `OP-1` (`settings.py:25`, treating empty `AIPORTAL_*` environment variables as unset or refusing them): it is a two-line fix that prevents `AIPORTAL_DATA_DIR=""` from silently writing runtime files into the current working directory and prevents `AIPORTAL_GATEWAY_KEY_FILE=""` from telling the operator to run `chmod 600 .`.

3. **Is the severity floor hiding something you think the owner would want to know about anyway?**
   Two tiny parity gaps sat below the floor: `gateway.py:206` refuses an explicit empty `Content-Encoding:` header (`"" != "identity"`) whereas `fetch.py:241` accepts `""` and `"identity"`, and `scripts/s0_recheck.py:49` omits `KeyError` from its `except` tuple whereas `scripts/s0_trial.py:48` added it in `3797127`.

4. **Is the branch ready, and what does that judgement not cover?**
   Yes — the branch is **ready to merge** for S0 (taking `OP-1` and `EP-1` is easy and worthwhile, though neither is a merge blocker). That judgement does **not** cover running the test suite or live gateway/systemd execution (review-only), updating the frozen poll worktree (`b4900ee`) and its unit files after merge, or live upstream model formatting/rate-limit drift beyond the recorded S0 runs.

---

```json
[
  {
    "seat": "Operator's Proxy",
    "id": "OP-1",
    "file": "src/aiportal/settings.py",
    "line": 25,
    "quoted_line": "        return Path(env.get(name, default)).expanduser()",
    "claim-type": "defect",
    "evidence": "reasoned",
    "trigger": "Calling load_settings({'AIPORTAL_DATA_DIR': '', 'AIPORTAL_GATEWAY_KEY_FILE': ''}) returns data_dir=Path('.') and gateway_key_file=Path('.'); passing that gateway_key_file to read_gateway_key on a 0o755 directory raises SettingsError('key file . is readable or writable by group or others; run chmod 600').",
    "severity": "medium",
    "detail": "load_settings treats empty AIPORTAL_* environment variables as literal empty strings rather than unset, so Path('').expanduser() silently resolves to Path('.') (current working directory), risking writing poll/call logs into cwd or instructing the owner to chmod 600 '.'."
  },
  {
    "seat": "Error-Path Auditor",
    "id": "EP-1",
    "file": "src/aiportal/gateway.py",
    "line": 228,
    "quoted_line": "            raise GatewayUnreachable(\"connect\", \"cannot get the model list from the gateway\") from None",
    "claim-type": "defect",
    "evidence": "measured",
    "trigger": "In test_a_transport_error_quoting_the_key_is_not_repeated, asserting raised.value.__context__ is None fails because raise ... from None inside except still attaches the httpx.LocalProtocolError carrying KEY to __context__.",
    "severity": "low",
    "detail": "GatewayClient.list_models raises GatewayUnreachable from None inside its except blocks (lines 226 and 228), so although __suppress_context__ hides the inner error from standard tracebacks, raised.__context__ still holds the httpx exception containing the Authorization header/key (unlike settings.py after 3797127)."
  }
]
```
