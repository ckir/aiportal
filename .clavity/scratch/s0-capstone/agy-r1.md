# AGY-CAPSTONE Round 1: aiportal S0 (`a70f718..e877b0dc0bbc74bac29a794fb67230fb8ed36122`)

Reviewed paths at HEAD (`e877b0dc0bbc74bac29a794fb67230fb8ed36122`): `src/`, `tests/`, `scripts/`, `config/`, `ops/`, `pyproject.toml`. Review-only (no tests, scripts, CLI, or network calls executed; pure-Python stdlib checks on `ipaddress` and `codecs` run in `/tmp/agy-s0-capstone/`).

---

## Boundary Smuggler (`fetch.py`)

`fetch.py` is tightly constructed: URLs are parsed once into `_Target`, `allowed_hosts`/`allowed_ports`/`has_user` are re-checked on every redirect hop, `_check_redirect` blocks host changes, port changes (except `http:80 -> https:443`), and `https -> http` downgrades, `_connect` resolves DNS once, tests every returned IP against `is_public_address` (verified in Python 3.14 against all IANA special IPv4/IPv6 ranges), and connects directly to the tested IP tuple, `_read_body` bounds both raw and incrementally-inflated gzip bytes, and `_decode` blocks `punycode` (verified in Python 3.14 to be the only slow stdlib text codec; `idna` rejects `errors="replace"` with `UnicodeError`) and strips lone surrogates.

### Finding `BS-1` (medium)
- **Location:** `src/aiportal/fetch.py:241` (with `src/aiportal/fetch.py:227`)
- **Quoted line:** `        if encoding not in ("", "gzip"):`
- **What is wrong:** `_exchange` explicitly sends `"Accept-Encoding": "identity"` (`fetch.py:227`), but `fetch.py:240-242` only accepts `""` or `"gzip"` in the response's `Content-Encoding` header and refuses `"identity"` with `FetchRefused("not_html", "the content encoding is not supported")`.
- **Why it matters:** While `Content-Encoding: identity` is deprecated in RFC 9110, legacy HTTP servers and proxies still echo it when a client explicitly requests `Accept-Encoding: identity`. Refusing it causes valid HTML pages on allowed hosts to fail as `not_html`.
- **Trigger (falsifiable prediction):** Calling `fetch_page("http://127.0.0.1:<port>/", allowed_hosts=frozenset({"127.0.0.1"}), allowed_ports=frozenset({<port>}), address_ok=lambda _: True)` against a local server returning `200 OK` with `Content-Type: text/html; charset=utf-8`, `Content-Encoding: identity`, and body `b"<p>ok</p>"` raises `FetchRefused(reason="not_html")` instead of returning `Page(..., html="<p>ok</p>")`.
- **Evidence:** `reasoned`

---

## Mechanism Gamer (`checker.py`, `checks.py`, `roster.py`, `poll.py`, `trial.py`)

`parse_verdict` (`checker.py:32-51`) enforces whole-content JSON (at most one outer fence), rejects repeated keys (`_no_repeated_key`), extra keys, and mismatched `verdict`/`unsupported_claims` combinations, preventing false `"supported"` verdicts. `authorship_ok` (`roster.py:78-83`) and `parse_routed_via` (`gateway.py:28-33`) enforce exact case-insensitive equality on the upstream ID after the first `/`, failing closed on missing or multi-value headers. `check_article` (`checks.py:29-53`) and `trial.py`'s `_Check.counted` (`trial.py:133-134`) fail closed on misrouted or cut-off answers.

### Finding `MG-1` (low)
- **Location:** `src/aiportal/checker.py:45` (with `src/aiportal/checker.py:49-50`)
- **Quoted line:** `    if not isinstance(claims, list) or not all(isinstance(claim, str) for claim in claims):`
- **What is wrong:** `parse_verdict` checks that every element of `unsupported_claims` is a `str`, but does not require each claim to be non-empty after stripping whitespace.
- **Why it matters:** A checker returning `{"verdict": "unsupported", "unsupported_claims": [""]}` or `["   "]` is accepted as a valid readable `"unsupported"` verdict even though it named no unsupported claim, inflating `verdicts_readable` and fault/catch counts. (Severity is `low` because `"unsupported"` fails safe rather than producing a false `"supported"` verdict.)
- **Trigger (falsifiable prediction):** Calling `parse_verdict('{"verdict": "unsupported", "unsupported_claims": [""]}')` returns `Verdict(supported=False, unsupported_claims=("",))` instead of `None`.
- **Evidence:** `reasoned`

---

## State Corruptor (`poll.py`, `cli.py`)

no new findings

(Checked: `AIPORTAL_POLL_UNTIL` offset validation and expiry short-circuit before touching `gateway.key` or `data_dir` in `cli.py:83-100`; non-blocking `fcntl.flock` on `poll.lock` before `make_client` in `cli.py:105-111`; atomic `.tmp` + `os.replace` rotation advance in `poll.py:99-102` before `client.complete`; resilient `_read_index` modulo `len(roster.editors)`; `"a+b"` open before request and newline guard in `_append` at `poll.py:105-112` against torn prior lines; byte-level `splitlines()` and strict per-field validation in `poll_report`.)

---

## Protocol Pedant (`gateway.py`, `testing/standin.py`)

no new findings

(Checked: `_read_answer` and `_read_token_use` cannot diverge or crash on any JSON body accepted by `_read_answer`; `list_models` and `complete` catch `ValueError`/`LookupError`/`RecursionError`/`TypeError`/`AttributeError` and `_TRANSPORT_ERRORS`; `_retry_at` guards bool `retryAtMs`, overflow, and digit-limit errors; `trust_env=False` and `follow_redirects=False` default; `calls.jsonl` opened before sending. `StandInGateway` omits `Authorization`/`stream` validation, but `tests/test_gateway.py:28-31,105` asserts those fields directly, so tests do not pass falsely.)

---

## Cascade Analyst (`trial.py`, `scripts/`)

### Finding `CA-1` (high)
- **Location:** `src/aiportal/trial.py:486` (and `src/aiportal/trial.py:246-263`)
- **Quoted line:** `                able = _probe(calls, candidates)`
- **What is wrong:** `run_trial` calls `_probe(calls, candidates)` without checking `len(candidates) < 2`, and `_probe` loops over every candidate without stopping early when `len(able) + remaining_candidates < 2`.
- **Why it matters:** On a gateway where only 1 roster editor with `upstream_ids` is `ready` (a normal state on this machine, where most roster models are unavailable), or where earlier probes fail so that at most 1 editor can become `able`, `_probe` still sends a real `POST /v1/chat/completions` probe call to the last candidate even though `len(able) < 2` is already mathematically guaranteed, and then immediately stops with `stopped="too_few_writers"`. That spends a scarce real gateway call that can never advance the trial.
- **Trigger (falsifiable prediction):** Calling `run_trial` when `list_models()` reports only 1 ready editor with `upstream_ids` (e.g., `g.set_models([{"id": "gpt-oss-120b", "execution_status": "ready"}])` with `g.answer("gpt-oss-120b", "ready", routed_via="groq/gpt-oss-120b")`) sends 1 `POST /v1/chat/completions` and returns `calls_used == 1, stopped == "too_few_writers"`, instead of spending 0 completion calls. Likewise, with 2 ready editors `[A, B]` where `A`'s probe fails (`len(able) == 0`), `_probe` still sends a completion call to `B` (`calls_used == 2`) even though `len(able)` can at most reach 1.
- **Evidence:** `reasoned`

---

## Secret Keeper (all reviewed files)

no new findings

(Checked: `read_gateway_key` validates `st_mode & 0o077` before reading and uses `from None` on `OSError` and `UnicodeDecodeError`; `GatewayClient` sets `trust_env=False`, does not follow redirects, uses `from None` on `list_models` transport errors, and catches `_TRANSPORT_ERRORS` including `ValueError` in `complete`; `calls.jsonl`, `availability.jsonl`, `s0-trial-*.jsonl`, `cli.py`, and `scripts/` never log or print the key or request headers; all keys in `tests/` are obvious test sentinels.)

---

## Open Questions

1. **Weakest area:** You are wrong that `fetch.py`'s redirects/encodings are the weakest area — `fetch.py` is actually the most defensively hardened module in the range, and its only defect (`Content-Encoding: identity`) fails closed. The weakest area is **`trial.py` + `scripts/`**: `run_trial` spends a wasted real probe call when fewer than 2 writers are reachable (`CA-1`), `scripts/s0_trial.py` does not catch `OSError` (unlike `s0_recheck.py` and `cli.py`) and creates empty output files before validating sources, and `trial.py` relies on tight format coupling between `_write_sources` and `read_material`.
2. **Defect class missed by all six lenses:** Two classes: (a) **packaging/runtime-dependency fragility** — `gateway.py:196` mutates `response.stream = _DeadlineStream(response.stream, deadline)` against an unpinned `httpx` dependency in `pyproject.toml:5`, which an upstream `httpx` release could break silently; and (b) **content-extraction fidelity** — `extract_text` (`fetch.py:293-350`) only keeps `<p>` tags, dropping headings, lists, and tables, which can omit key facts from source material and distort writer/checker accuracy without failing any check.
3. **Cross-file contracts vs per-line defects:** Yes — **JSONL schema drift** across the three log formats (`calls.jsonl` uses `started_at` + token counts without `finish_reason`/`usable`; `availability.jsonl` uses `at` + `finish_reason`/`usable` without token counts; `s0-trial-*.jsonl` duplicates `routed_via` and `routed_via_raw` at `trial.py:192-193`) and **unvalidated UTC awareness** on `clock`/`now` parameters in `poll_once`, `GatewayClient`, `run_trial`, and `run_recheck` (only `cli.py` enforces offset-aware `AIPORTAL_POLL_UNTIL`; a future naive caller would hit `TypeError` at `poll.py:48`).
4. **Unverified without execution:** All three findings (`BS-1`, `MG-1`, `CA-1`) are `evidence=reasoned` because no tests, scripts, CLI commands, or network/local servers were executed per the review-only contract. Live FreeLLMAPI wire behavior, the installed `httpx` version's handling of `response.stream` replacement, and systemd timer execution on the host cannot be verified by static reading alone.

---

## Findings JSON

```json
[
  {
    "seat": "Cascade Analyst",
    "id": "CA-1",
    "file": "src/aiportal/trial.py",
    "line": 486,
    "quoted_line": "                able = _probe(calls, candidates)",
    "claim-type": "defect",
    "evidence": "reasoned",
    "trigger": "calling run_trial when list_models returns only 1 ready roster editor with upstream_ids (or 2 ready editors where the first probe fails) sends a real POST /v1/chat/completions probe call to the last candidate before returning stopped='too_few_writers'",
    "severity": "high",
    "detail": "run_trial calls _probe without checking len(candidates) < 2, and _probe does not stop early when len(able) + remaining < 2, spending 1 real completion call even though 2 writers can never be reached."
  },
  {
    "seat": "Boundary Smuggler",
    "id": "BS-1",
    "file": "src/aiportal/fetch.py",
    "line": 241,
    "quoted_line": "        if encoding not in (\"\", \"gzip\"):",
    "claim-type": "defect",
    "evidence": "reasoned",
    "trigger": "calling fetch_page against an allowed HTTP server returning 200 OK with Content-Type: text/html; charset=utf-8 and Content-Encoding: identity raises FetchRefused(reason='not_html') instead of returning Page",
    "severity": "medium",
    "detail": "_exchange explicitly sends Accept-Encoding: identity (fetch.py:227) but rejects Content-Encoding: identity as unsupported, falsely refusing valid uncompressed HTML."
  },
  {
    "seat": "Mechanism Gamer",
    "id": "MG-1",
    "file": "src/aiportal/checker.py",
    "line": 45,
    "quoted_line": "    if not isinstance(claims, list) or not all(isinstance(claim, str) for claim in claims):",
    "claim-type": "defect",
    "evidence": "reasoned",
    "trigger": "calling parse_verdict('{\"verdict\": \"unsupported\", \"unsupported_claims\": [\"\"]}') returns Verdict(supported=False, unsupported_claims=('',)) instead of None",
    "severity": "low",
    "detail": "parse_verdict requires unsupported_claims to be a non-empty list of strings but does not reject empty or whitespace-only claim strings, recording a readable unsupported verdict with no stated claim."
  }
]
```
