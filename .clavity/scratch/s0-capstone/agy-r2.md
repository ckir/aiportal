# AGY-CAPSTONE Round 2 — Complete Analysis

Reviewed range: `a70f718..3056be76516eee6a71a57b24213e276c5a25f607` on branch `s0-gateway-and-spike`.
Reviewed paths: `src/`, `tests/`, `scripts/`, `config/`, `ops/`, `pyproject.toml`.

---

## Fix Commit Audit (`git show 3056be7 -- src scripts`)

1. **`src/aiportal/checker.py:45`** (`all(isinstance(claim, str) and claim.strip() for claim in claims)`):
   - **Complete?** Yes. Rejects empty strings, whitespace-only strings, and lists mixing real claims with blank strings.
   - **Breaks another case?** No. For `verdict == "supported"`, `claims == []`, and `all(...)` on an empty list is `True`, so `Verdict(True, ())` is unaffected.
   - **Adjacent case still open?** Non-whitespace control characters (e.g., `"\x00"`) pass `str.strip()`, though a model emitting `["\x00"]` is contrived and still fails closed on publication (`supported=False`).

2. **`src/aiportal/fetch.py:241`** (`if encoding not in ("", "identity", "gzip"):`):
   - **Complete?** Yes. Accepts `Content-Encoding: identity` (case-insensitively, stripped) and leaves `encoding == "gzip"` as `False` so `_read_body` does not inflate it.
   - **Breaks another case?** No.
   - **Adjacent case still open?** Multi-value headers such as `Content-Encoding: identity, gzip` or legacy `x-gzip` are refused as `not_html`; failing closed on those is safe and acceptable.

3. **`src/aiportal/trial.py:249-252`** (`if len(able) == 3 or len(able) + len(candidates) - index < 2: break`):
   - **Complete?** Yes for probing: with 0 or 1 candidate it sends 0 probes; with 2 candidates where the first fails it sends 1 probe; with 3 candidates where the first two fail it sends 2 probes; with 3 candidates where the first succeeds and the second fails it still probes the third (which could become the second writer).
   - **Breaks another case?** No.
   - **Adjacent case still open?** If `run_trial` is given an empty `sources` sequence (`[]`), `_read_sources` returns `[]` (not `None`), so `run_trial` still calls `list_models()` and `_probe()` (spending up to 3 real calls) only to write 0 articles. Recorded below as `AB-1`.

4. **`scripts/s0_trial.py:48`** (`except (SettingsError, RosterError, GatewayUnreachable, ValueError, OSError) as error:`):
   - **Complete?** Partially. It now catches `OSError` and `ValueError` raised by `run_trial` (for example, `FileExistsError` on a same-second stamp collision or an unwritable `data_dir`).
   - **Breaks another case?** No.
   - **Adjacent case still open?** Lines 26–28 (`with _SOURCES.open("rb") as file: config = tomllib.load(file)` and `config["allowed_hosts"]`) sit *outside* the `try:` block that starts at line 33, unlike `scripts/s0_recheck.py:29-31` which wraps `_SOURCES` loading inside `try:`. If `config/trial_sources.toml` is unreadable or malformed, `s0_trial.py` exits with an uncaught traceback instead of a clean one-line error (not raised as a standalone finding because `config/trial_sources.toml` is a committed repo file).

---

## Axiom Breaker

### AB-1 (medium) — `src/aiportal/trial.py:226`
- **Quoted line:** `def _read_sources(sources: Sequence[Mapping[str, str]], fetch: Callable[[str], str]) -> list[_Source] | None:`
- **What is wrong:** `_read_sources` validates each entry's `url`, `subtle_claim`, and minimum extracted length, but never enforces two invariants the rest of `trial.py` and `scripts/s0_recheck.py` assume: (1) `sources` is non-empty, and (2) `url` values are unique.
  - When `sources == []`, `_read_sources` returns `[]` instead of `None`. `run_trial` (`trial.py:485-487`) then writes a header-only `s0-trial-<stamp>-sources.md` that `read_material` (`trial.py:371`) rejects with `ValueError`, and proceeds to call `list_models()` and `_probe()`, spending up to 3 real completion calls to produce 0 articles (`stopped=None`).
  - When `sources` contains two entries with the same `url`, `_write_sources` writes both sections, but `read_material` (`trial.py:369`, `material[url] = ...`) and `scripts/s0_recheck.py:31` (`claims = {source["url"]: ...}`) silently overwrite the first entry with the second.
- **Trigger:** Calling `run_trial(..., sources=[])` with 3 ready editors on the stand-in returns `{"calls_used": 3, "articles_written": 0, "stopped": None, ...}` and writes a `-sources.md` file on which `read_material()` raises `ValueError`; calling `run_trial` with two sources sharing a `url` produces a `-sources.md` file whose `read_material()` dict has length 1 (silently dropping the first source's material).
- **Evidence:** `reasoned`.

---

## Clock Watcher

no new findings

---

## Format Archivist

no new findings

*(The empty-sources and duplicate-URL round-trip breaks on `-sources.md` / `read_material` are owned by `AB-1` above and not duplicated here.)*

---

## Resource Miser

### RM-1 (low) — `src/aiportal/gateway.py:197`
- **Quoted line:** `            response.read()`
- **What is wrong:** `GatewayClient._send` (`gateway.py:194-201`) wraps `response.stream` in `_DeadlineStream` to bound elapsed time, but enforces no byte limit on `response.read()`. Both `list_models()` and `complete()` buffer the entire HTTP response body in RAM (and `complete()` also calls `response.json()` twice, once in `_read_answer` and once in `_read_token_use`). A runaway response body from a misbehaving upstream relayed through the gateway or a misconfigured `AIPORTAL_GATEWAY_URL` can grow unboundedly in memory until the process OOMs or `timeout_s` expires.
- **Trigger:** Returning a 200 response from the stand-in transport whose body is a 100 MB JSON payload causes `GatewayClient.list_models()` / `GatewayClient.complete()` to buffer all 100 MB in `response._content` without refusing or capping the read.
- **Evidence:** `reasoned`.

---

## Test Counterfeiter

### TC-1 (low) — `tests/test_settings.py:45`
- **Quoted line:** `    message = str(e.value)`
- **What is wrong:** `test_unusable_key_is_refused_without_quoting_it` (`tests/test_settings.py:42-47`) guards the **key secrecy** rule in `read_gateway_key`, including `src/aiportal/settings.py:36` (`# 'from None': a decoding error would otherwise carry the file's bytes.`). However, the test only inspects `str(e.value)` and never checks `e.value.__context__`, `e.value.__cause__`, or `traceback.format_exception(e.value)`.
- **Mutation & Trigger:** Removing `from None` at `src/aiportal/settings.py:44` (leaving `raise SettingsError(f"key file {path} is not UTF-8 text")`) leaves `test_unusable_key_is_refused_without_quoting_it` green, even though `e.value.__context__` is now the `UnicodeDecodeError` whose `.object` attribute holds the raw key bytes `b"freellmapi-Zq7\xff\xfeWv9"` (measured in Python 3.14 via `/tmp/agy-s0-capstone/`). By contrast, `tests/test_gateway.py:166` checks `traceback.format_exception(raised.value)`.
- **Evidence:** `measured` (pure-Python reproduction of `UnicodeDecodeError` chaining in `/tmp/agy-s0-capstone/`; test suite itself was not run per review-only constraint).

---

## Open Questions

1. **Where is the weakest area now? Is the branch ready?**
   With round 1's three defects fixed, no critical or high defects remain. The weakest remaining spot is the thin edge validation around `trial.py` / `scripts/s0_trial.py` (`AB-1`, plus `_SOURCES` loading outside `try:` in `s0_trial.py`). The branch is **ready to merge** for S0 once `AB-1` and `TC-1` are either fixed (a few lines) or accepted; `RM-1` can wait until the gateway client is reused in long-running unattended services.

2. **Is there a defect class that neither round's lenses look for?**
   Yes: **operational / packaging / environment drift** — for example, whether the frozen poll worktree (`b4900ee`) and its systemd unit (`ops/dev/aiportal-poll.service`) stay aligned with `pyproject.toml`, Python version, and `AIPORTAL_*` defaults after merge, and **prompt / parsing resilience against real model formatting drift** (e.g. reasoning models emitting markdown or partial JSON) which code-level lenses cannot test without live/recorded model outputs.

3. **Is treating "fails closed" defects as lower severity than "fails open" ones the right ordering for THIS system?**
   Mostly yes, with one caveat. For S0 and the publication pipeline, **fails-open** defects (leaking the key, SSRF to private addresses, publishing an unchecked/misattributed article, spending unbounded calls) cause irreversible external harm and must stay `critical`. **Fails-closed** defects (refusing valid HTML like `Content-Encoding: identity`, rejecting a valid verdict) are *recoverable* and preserve safety, so they belong below `critical` — **except** when a fails-closed bug is systematic across a common real-world case (e.g., refusing a standard HTTP header or failing every checker response), in which case it turns into a `high` availability/quota-waste defect because every failed run burns scarce real model calls.

4. **Dependencies on unread source (`httpx`, stdlib, `systemd`):**
   - `RM-1` (`evidence=reasoned`) relies on `httpx.Response.read()` having no built-in max-body cap.
   - `fetch.py`'s header-size bounding relies on Python stdlib `http.client._MAXLINE` (65536) and `_MAXHEADERS` (100) without reading this machine's stdlib source.
   - `ops/dev/aiportal-poll.service` / `.timer` (`%h` specifier expansion, `Type=oneshot` + `TimeoutStartSec=5min` interaction with `OnCalendar=*:0/30`) was reviewed against documented systemd semantics rather than systemd source.

---

```json
[
  {
    "seat": "Axiom Breaker",
    "id": "AB-1",
    "file": "src/aiportal/trial.py",
    "line": 226,
    "quoted_line": "def _read_sources(sources: Sequence[Mapping[str, str]], fetch: Callable[[str], str]) -> list[_Source] | None:",
    "claim-type": "defect",
    "evidence": "reasoned",
    "trigger": "Calling run_trial(..., sources=[]) with 3 ready editors on the stand-in returns calls_used=3, articles_written=0, stopped=None and writes a -sources.md file that read_material() rejects with ValueError; calling run_trial with two sources sharing a url produces a -sources.md file whose read_material() dict silently drops the first source.",
    "severity": "medium",
    "detail": "_read_sources never checks that sources is non-empty or that source URLs are unique, violating invariants assumed by run_trial (which probes up to 3 editors before writing 0 articles), read_material (which rejects empty files and keys by URL), and scripts/s0_recheck.py."
  },
  {
    "seat": "Resource Miser",
    "id": "RM-1",
    "file": "src/aiportal/gateway.py",
    "line": 197,
    "quoted_line": "            response.read()",
    "claim-type": "defect",
    "evidence": "reasoned",
    "trigger": "Returning a 200 response with a 100 MB JSON body from the stand-in transport causes GatewayClient.list_models() or GatewayClient.complete() to buffer the entire 100 MB body in memory without capping or refusing it.",
    "severity": "low",
    "detail": "GatewayClient._send bounds response reading by elapsed time via _DeadlineStream but imposes no byte limit on response.read(), so a huge response from the gateway or a misconfigured AIPORTAL_GATEWAY_URL is buffered unboundedly in RAM."
  },
  {
    "seat": "Test Counterfeiter",
    "id": "TC-1",
    "file": "tests/test_settings.py",
    "line": 45,
    "quoted_line": "    message = str(e.value)",
    "claim-type": "defect",
    "evidence": "measured",
    "trigger": "Removing `from None` at src/aiportal/settings.py:44 leaves test_unusable_key_is_refused_without_quoting_it passing even though e.value.__context__.object now retains the raw key bytes b'freellmapi-Zq7\\xff\\xfeWv9'.",
    "severity": "low",
    "detail": "test_unusable_key_is_refused_without_quoting_it only checks str(e.value) and never checks e.value.__context__ or traceback.format_exception(e.value), so it would not catch a regression that drops `from None` on UnicodeDecodeError in read_gateway_key."
  }
]
```
