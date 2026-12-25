# S0 Plan Adversarial Panel Review — Round 2

Target: `/home/user/Development/Python/aiportal/docs/superpowers/plans/2026-12-23-aiportal-s0-gateway-and-spike.md` (post-Round 1 rewrite, commit `6264f8a`).
Reference only: `/home/user/Development/Python/aiportal/docs/superpowers/specs/2026-12-22-aiportal-design.md`.

---

## 1. Axiom Breaker

### AB1 (MATERIAL) — Task 5, Step 6 (lines 347–348)
**What is wrong:** Step 6.1 probes roster models against the real gateway (spending up to 8 scarce real-gateway calls) *before* Step 6.2 reads `config/trial_sources.toml` and fetches the three source web pages (which cost zero gateway calls).
**Why it matters:** If `config/trial_sources.toml` has a syntax error, or any of the three source URLs fails `fetch_page` (transient 404, TLS/SNI error, redirect refusal, timeout) or yields unusable text, the script aborts after already burning real-gateway quota on probes.
**Suggested fix:** Fetch and validate all three sources (and cut them to <=12,000 characters) before calling `list_models()` or sending any probe.

### AB2 (MINOR) — Task 5, Step 6.1 (line 347)
**What is wrong:** Trial probe selection accepts models that "have answered with authorship passing", without requiring `attempt.is_usable`.
**Why it matters:** By Task 3's contract (lines 173, 179, 198), a 200 response whose reasoning exhausts `max_tokens=512` (`content: null` or `finish_reason="length"`) still has `outcome == "answered"` and can carry a valid `X-Routed-Via` header, yet `is_usable` is `False`. Selecting such a model as a writer or checker contradicts Review Focus (line 37) and wastes write/check budget on a model that could not even finish a one-word probe.
**Suggested fix:** Require `attempt.is_usable and authorship_ok(editor, attempt.routed_via)` when selecting writers and checker.

---

## 2. Cascade Analyst

### CA1 (MATERIAL) — Task 5, Step 6.3 (line 349)
**What is wrong:** Step 6.3 instructs the trial script to run `check_article`, `authorship_ok`, and `longest_shared_run` on each writer's attempt without guarding against non-answered outcomes (`refused`, `timeout`, `error`, `unreachable`) or `attempt.text is None`.
**Why it matters:** `check_article(text: str, ...)` and `longest_shared_run(text: str, ...)` both require a `str` and call `.split()`. On the free tier, a 429 refusal or timeout on one of the 6 write calls is expected, not exceptional. Without an explicit guard (`if attempt.outcome == "answered" and attempt.text is not None:`), a single refusal or `content: null` raises `AttributeError` and aborts the entire trial mid-run, losing all remaining writes and checks.
**Suggested fix:** Record every write attempt to `s0-trial.jsonl`; only run `check_article` and `longest_shared_run` when `attempt.outcome == "answered" and attempt.text is not None`, and skip Step 6.4/6.5 for non-passing or non-answered writes.

### CA2 (MATERIAL) — Task 3 (`list_models` line 176, `cli.py` line 227) & Task 6 (`poll_report` line 371)
**What is wrong:** Multiple error paths escape uncaught across module boundaries:
1. `GatewayClient.list_models()` only maps `ConnectError` (`connect`), `TimeoutException` (`timeout`), non-200 status (`status`), and bad JSON/envelope (`malformed`) to `GatewayUnreachable`. Other `httpx.TransportError` / `httpx.HTTPError` subclasses (e.g., `httpx.RemoteProtocolError`, `httpx.ReadError`) are not mapped, leaking raw `httpx` exception text (violating Global Constraints line 17) and crashing `poll_once` (which only catches `GatewayUnreachable`).
2. `cli.py` (line 227) catches only `SettingsError` and `GatewayUnreachable`. Three predictable operator errors still crash with tracebacks:
   - `RosterError` (e.g., `AIPORTAL_ROSTER_FILE` pointing to a missing or invalid TOML file).
   - `aiportal probe <model_id>` with a `<model_id>` not on the roster (e.g., a typo or alias): `roster.get(model_id)` returns `None`, which either crashes `authorship_ok(None, ...)` with `AttributeError` *after* burning a real gateway call, or is unhandled.
   - `aiportal poll-report` run before any tick has created `<data_dir>/availability.jsonl` (`FileNotFoundError`).
**Suggested fix:** Map any `httpx.HTTPError` (other than timeout) in `list_models` to `GatewayUnreachable(reason="connect")`; catch `RosterError` in `cli.py`; validate `<model_id>` against the roster (or handle `editor is None` as `authorship=n/a` / refuse unknown ids before calling the gateway); and define `poll_report` on a missing file (e.g., return a "no data" message or raise a caught error).

---

## 3. State Corruptor

### SC1 (MATERIAL) — Task 5, Steps 6.6 & 7 (lines 352, 354)
**What is wrong:** `s0_trial.py` writes to fixed, non-timestamped paths `<data_dir>/s0-trial.jsonl` and `<data_dir>/s0-trial-articles.md` with no overwrite-vs-append rule and no run identifier, even though Step 7 explicitly anticipates a possible second run ("a second run is a second, separately reported sample").
**Why it matters:** If the script opens those files with `"w"`, a second run (or an accidental rerun after a partial failure) silently destroys the first run's raw JSONL and articles. If it opens them with `"a"`, two runs' records and markdown sections are interleaved with no run boundary.
**Suggested fix:** Include a run timestamp/id in the filenames (e.g., `s0-trial-<UTC-timestamp>.jsonl` and `s0-trial-<UTC-timestamp>-articles.md`) or refuse to overwrite an existing file unless a run id is supplied.

### SC2 (MINOR) — Task 6, `poll_once` (line 369)
**What is wrong:** Two state-update hazards in `poll_once`:
1. The plan specifies updating `state_path` "through a temporary file and `os.replace`" without requiring the temporary file to be created in `state_path.parent`. Using `tempfile.NamedTemporaryFile()` without `dir=state_path.parent` writes to `/tmp`, which on Linux is commonly `tmpfs` (a different filesystem from `$HOME`), causing `os.replace` to fail with `OSError: [Errno 18] Invalid cross-device link` on every tick.
2. Only the cron fallback wraps execution in `flock`; `poll_once` / `aiportal poll-once` itself has no lock. If an operator runs `aiportal poll-once` manually while a `systemd` timer tick is in flight, both read the same index from `poll-state.json`, probe the same editor twice, and overwrite each other's state.
**Suggested fix:** Specify creating the temp file in `state_path.parent`, and optionally take a non-blocking `fcntl.flock` on `<data_dir>/poll.lock` inside `aiportal poll-once`.

---

## 4. Blindspot Auditor

### BA1 (MATERIAL) — Task 6, `poll_once` & `poll_report` (lines 370–371)
**What is wrong:** `availability.jsonl` does not record `is_usable` or `finish_reason`, and `poll_report` omits both `unreachable` and `authorship` counts from its per-editor summary.
**Why it matters:**
- Global Constraints (line 25) and Review Focus (line 37) warn that reasoning models can return HTTP 200 with `content: null` or `finish_reason="length"`. Because `Attempt.outcome` is still `"answered"` for such responses, `poll_report` counts unusable empty/truncated 200s as successful answers, silently inflating availability in the 7-day measurement that feeds N1's roster decisions.
- If `list_models` succeeds (`gateway == "ok"`) and `complete()` then hits `ConnectError` (`Attempt.outcome == "unreachable"`), `poll_report` only counts `answered`, `refused`, `timeouts`, `errors` — silently dropping `unreachable` so the outcome counts do not sum to `probes`.
- Omitting `authorship` pass/fail counts from `poll_report` hides when an editor answered with an unexpected upstream id.
**Suggested fix:** Add `is_usable` (bool or null) and `finish_reason` (str or null) to the `availability.jsonl` schema; include `usable`, `authorship_ok`, and `unreachable` counts in `poll_report`.

### BA2 (MATERIAL) — Task 4, Step 1 (`tests/test_fetch.py`, lines 255–285)
**What is wrong:** Every server test in `tests/test_fetch.py` uses plain HTTP (`http.server` on `127.0.0.1`). Zero tests exercise `https://`, TLS SNI (`server_hostname`), or certificate hostname verification when connecting to a pre-resolved IP address (line 243).
**Why it matters:** Connecting a socket to an IP address while preserving `Host` header + TLS SNI + certificate verification against the original hostname is the single most error-prone part of stdlib `http.client`/`ssl` SSRF defense (e.g., passing the IP to `HTTPSConnection(ip)` makes `ssl` validate the cert against the IP and fail on every real HTTPS site). With no HTTPS test in Task 4, a broken TLS/SNI implementation passes `uv run pytest -q` cleanly and is only discovered in Task 5 Step 5 against live sites.
**Suggested fix:** Add a local self-signed TLS test (or a mock/monkeypatched `ssl.SSLContext` test) asserting that `wrap_socket` is called with `server_hostname=<normalized_host>` rather than the resolved IP.

---

## 5. Activation Auditor

### AA1 (MATERIAL) — Task 1 Step 1 (line 69) & Task 5 Steps 1–4 (lines 295, 307, 342–344)
**What is wrong:** Task 5 places `BudgetSpent`, `Budget`, and `plant` in `scripts/s0_trial.py` ("importable for its tests") and tests them in `tests/test_trial.py` using `uv run pytest -q`. However, Task 1's `pyproject.toml` uses a `src/` layout with no `[tool.pytest.ini_options] pythonpath = ["."]`, and Task 5 creates no `scripts/__init__.py` and does not install `scripts`.
**Why it matters:** Empirically verified on this machine (Python 3.14.4, `/usr/bin/pytest`): in a `src/` layout without `pythonpath = ["."]`, both `pytest tests/test_trial.py -q` and `pytest -q` fail during test collection with `ModuleNotFoundError: No module named 'scripts'`. Task 5 Step 4 cannot pass as written unless the implementer deviates from the plan by modifying `pyproject.toml` or hacking `sys.path` in `tests/test_trial.py`.
**Suggested fix:** Either move `BudgetSpent`, `Budget`, and `plant` into `src/aiportal/` (e.g., `src/aiportal/trial.py`) and have `scripts/s0_trial.py` import them, or add `[tool.pytest.ini_options] pythonpath = ["."]` to `pyproject.toml` in Task 1.

### AA2 (MATERIAL) — Task 6, Step 6 (line 392)
**What is wrong:** Two activation gaps in the 7-day poll setup:
1. `systemd --user` timers only fire while the user has an active login session unless user lingering is enabled (`loginctl enable-linger`). Step 6 never checks `loginctl show-user "$USER" -p Linger` or mentions lingering. If the owner logs out overnight, the 7-day poll silently stops firing with no error logged.
2. In the cron fallback (`*/30 * * * * flock -n <data_dir>/poll.lock <command> >> <data_dir>/poll-cron.log 2>&1`), the shell opens `<data_dir>/poll-cron.log` and `flock` opens `<data_dir>/poll.lock` *before* `aiportal poll-once` executes. If `<data_dir>` does not yet exist, every cron tick fails before Python starts. Also, `AIPORTAL_POLL_UNTIL=...` is referenced as "with the same variable" without showing it in the crontab line.
**Suggested fix:** In Step 6, verify `loginctl show-user "$USER" -p Linger` (and ask the owner before enabling linger if it is `no`); for the cron fallback, run `mkdir -p <data_dir>` first and show `AIPORTAL_POLL_UNTIL=<...> flock -n ...` explicitly.

---

## 6. Literal Implementer

### LI1 (MINOR) — Task 5 Step 1 (line 336) & Task 6 Step 1 (line 385)
**What is wrong:** Two minor cross-task test wiring gaps:
1. `tests/test_trial.py` (line 336) defines `def test_budget_stops_before_the_extra_call(g, client):`, assuming `(g, client)` pytest fixtures. Task 3 defined those fixtures inside `tests/test_gateway.py` (no `tests/conftest.py` is created in the plan), so they are not available to `tests/test_trial.py` unless duplicated or moved to `conftest.py`.
2. `tests/test_poll.py` (line 385) specifies `test_poll_until_must_have_an_offset` ("cli with `AIPORTAL_POLL_UNTIL="2026-12-30"` -> exit code 1, no request"), but Task 3 Step 5 did not specify a testable `cli.main(argv)` signature or validation order. If `cli.py` calls `read_gateway_key()` before validating `AIPORTAL_POLL_UNTIL`, the test will exit 1 due to a missing key file rather than the missing offset unless it also creates a chmod-600 key fixture.
**Suggested fix:** Put the `g` and `client` fixtures in `tests/conftest.py` in Task 3; specify `main(argv: Sequence[str] | None = None) -> int` in `cli.py` and require `aiportal poll-once` to validate `AIPORTAL_POLL_UNTIL` before reading the key file or opening a client.

---

## 7. Fix Auditor

### FA1 (MATERIAL) — Task 3, Interfaces & Step 1 (lines 178, 218–219)
**What is wrong:** The Round 1 fold added `test_list_models_failures_are_gateway_unreachable(g, client)` (lines 218–219) to verify that a 401, a 500, a bare-list body, a non-JSON body, and a timeout on `GET /v1/models` all raise `GatewayUnreachable` with reasons `"status"`, `"status"`, `"malformed"`, `"malformed"`, `"timeout"`. However, `StandInGateway`'s interface (line 178) was not updated with any method to inject those `/v1/models` failures — it only has `.set_models(list[dict])` (which always serves HTTP 200 inside the valid envelope) and `.down()` (which raises `ConnectError`).
**Why it matters:** A literal implementer cannot make `test_list_models_failures_are_gateway_unreachable(g, client)` pass using `StandInGateway` as specified, forcing them to invent an undocumented API on `StandInGateway` or bypass `g` with a custom `httpx.MockTransport`.
**Suggested fix:** Add a models-response hook to `StandInGateway`, e.g. `.models_raw(status_code: int, body: bytes | str)` and `.models_hang()` (or `.models_error(...)`).

### FA2 (MATERIAL) — Task 4, Step 1 (`test_host_not_allowed`, line 266)
**What is wrong:** The Round 1 fold added userinfo rejection to `fetch_page` (line 242) and added `"http://127.0.0.1@evil.example/"` to `test_host_not_allowed` (line 266) to pin it. In that URL, `urlparse` sees `username="127.0.0.1"`, `hostname="evil.example"`, and default port `80`. Because `server` tests use `allowed_hosts={"127.0.0.1"}` and `allowed_ports={port}`, `"evil.example"` is already rejected by the host allowlist (and port 80 by `allowed_ports`).
**Why it matters:** An implementation that completely omits the userinfo check still passes `test_host_not_allowed`, leaving the userinfo rule unpinned.
**Suggested fix:** Test userinfo against an allowed host and port: `f"http://user@127.0.0.1:{port}/"` (and `f"http://user:pass@127.0.0.1:{port}/"`).

### FA3 (MATERIAL) — Task 4, Interfaces (line 244)
**What is wrong:** The Round 1 redirect fold states: "A redirect (301, 302, 303, 307, 308) has its `Location` resolved against the current address (`urljoin`); a different host, a different port, or `https` to `http`: `redirect_other_host`." Two defects sit in this fix:
1. Forbidding *any* port change conflicts with the `https` to `http` clause: `http://host/x` (default port 80) redirecting to `https://host/x` (default port 443) changes the port from 80 to 443 and is refused with `redirect_other_host`, even though explicitly forbidding only `https` to `http` implies `http` -> `https` upgrades on the same host should work.
2. If a 301/302/303/307/308 response omits the `Location` header, `urljoin(current, None)` raises an uncaught `TypeError` (violating "`fetch_page` raises only `FetchRefused`"), and an empty `Location: ""` loops 4 times until `too_many_redirects`.
**Why it matters:** Same-host `http` -> `https` upgrades are unexpectedly blocked, and a malformed redirect without `Location` leaks `TypeError` out of `fetch_page`.
**Suggested fix:** Allow default-port upgrade on `http` (80) -> `https` (443) when 443 is in `allowed_ports` (refusing all other port changes and any `https` -> `http` downgrade), and treat a missing/empty `Location` header on a redirect as `FetchRefused(reason="network")` (or `"status"`).

### FA4 (MINOR) — Task 5, Step 6.2 (line 348)
**What is wrong:** The Round 1 source-length cap ("cut at the last paragraph break before 12,000 characters") specifies no fallback when extracted text exceeds 12,000 characters with no `\n\n` before index 12,000.
**Why it matters:** A literal `text[:text.rfind("\n\n", 0, 12000)]` slices `text[:-1]` when `rfind` returns `-1` (sending the entire uncut text minus 1 character), whereas clamping `-1` to `0` sends an empty string.
**Suggested fix:** Specify that when no paragraph break exists before 12,000 characters, cut at 12,000 characters (or the last whitespace before 12,000).

---

## Open Questions

### A. Which test in the plan do you believe cannot pass as written, or pins less than its step claims?
- **Cannot pass as written:**
  1. `tests/test_trial.py` (Task 5, lines 336–339): importing `scripts.s0_trial` fails at collection with `ModuleNotFoundError: No module named 'scripts'` under `uv run pytest` (verified on this machine's Python 3.14.4 + pytest), because `pyproject.toml` has a `src/` layout with no `pythonpath = ["."]` (`AA1`).
  2. `test_list_models_failures_are_gateway_unreachable(g, client)` (Task 3, lines 218–219): cannot be driven through `StandInGateway` as specified on line 178, which lacks `/v1/models` failure-injection methods (`FA1`).
- **Pins less than its step claims:**
  3. `test_host_not_allowed` (Task 4, line 266): `"http://127.0.0.1@evil.example/"` is already rejected by `allowed_hosts` and `allowed_ports`, so it does not pin the userinfo rule (`FA2`).
  4. `tests/test_fetch.py` (Task 4, lines 255–285): zero HTTPS tests, leaving the IP-connect TLS SNI and certificate-verification requirement (line 243) unpinned (`BA2`).

### B. Is there anything in the plan now that an implementer seeing only one task could not build without information held in another task?
- Aside from `AA1` (Task 5 assuming `scripts/s0_trial.py` is importable under Task 1's `pyproject.toml`), there are only two minor cross-task seams (`LI1`): Task 5's `test_budget_stops_before_the_extra_call(g, client)` references `(g, client)` fixtures that Task 3 defined inside `tests/test_gateway.py` instead of a shared `tests/conftest.py`, and Task 6's `test_poll_until_must_have_an_offset` tests `cli.py` without Task 3 specifying a testable `main(argv)` signature or validation order. Otherwise each task's interfaces are cleanly self-contained.

### C. Is there a round-1 fold you think made the plan worse?
- No fold was a wrong direction overall. The only minor regression introduced by a fold is in Task 4's redirect rule (`FA3`), where forbidding any port change alongside `https` -> `http` unintentionally breaks standard `http` (80) -> `https` (443) upgrades on the same host. The remaining Fix Auditor items (`FA1`, `FA2`, `FA4`) are incomplete folds rather than regressions.

### D. If there is something you cannot evaluate, say so plainly rather than constructing a story.
- Four items cannot be evaluated from the plan alone:
  1. Whether the five `upstream_ids` taken from refusal fallback trails in `config/roster.toml` match what those models actually emit in `X-Routed-Via` on a 200 answer (the plan explicitly flags this as unverified until Task 6).
  2. Whether the six candidate news hosts in Task 5 Step 5 return >=3000 characters of `<p>` text to `User-Agent: aiportal/0.1` without JS rendering or bot-blocking.
  3. Whether `loginctl enable-linger` is currently enabled for this user on this host (not inspected).
  4. Whether the real FreeLLMAPI gateway emits any wire-format edge cases beyond what was measured on 2026-12-22.
