# Adversarial Panel Review — Round 1
**Artifact under review:** `docs/superpowers/plans/2026-12-23-aiportal-s0-gateway-and-spike.md`  
**Reference spec (not under review):** `docs/superpowers/specs/2026-12-22-aiportal-design.md`

---

## 1. Axiom Breaker

I look for the hidden contradictions and unstated premises that break on first contact with reality. This plan has four structural cracks where its own rules collide or assume away the hardest part of execution.

- **AB1 (MATERIAL)** — **Task 2 Step 1 (L102–107), Task 5 Step 6.1 (L277), Task 6 Step 8 (L319)**  
  **What is wrong:** Task 5 runs *before* Task 6 populates `upstream_ids` for 4 of the 9 roster models (`minimax-m3.1-flash`, `qwen3.5-397b`, `llama-3.3-70b`, `mistral-small-3.2-24b`, all set to `[]`), and 2 more (`glm-5.3`, `gemma-4-31b`) only have unconfirmed IDs from a refusal fallback trail. Yet Task 5 Step 6.1 probes all on-duty roster members in roster order "until two writers and one further checker have answered with authorship passing."  
  **Why it matters:** Because `authorship_ok` fails closed on empty `upstream_ids`, probing those 4 models in Task 5 burns scarce calls from the 40-call budget on models that are mathematically guaranteed to fail. Worse, if the 3 confirmed models happen to be rate-limited (the spec notes 5 of 9 were refused together), the trial aborts with "< 2 models answered" even when other roster models answered cleanly.  
  **Suggested fix:** Filter Task 5 Step 6.1 to roster members with non-empty `upstream_ids`, or run a bounded discovery pass / start Task 6's poll *before* Task 5.

- **AB2 (MATERIAL)** — **Task 4 (L214), Task 5 Step 5 (L275) & Step 6.2–6.4 (L278–280)**  
  **What is wrong:** `fetch_page` allows up to 2 MB of HTML (`max_bytes=2_000_000`), and Task 5 Step 5 enforces only a *minimum* extracted text length (`>= 3000` characters) with no maximum.  
  **Why it matters:** A long blog post or an `arxiv.org/html/...` paper can easily extract to 50,000–300,000 characters. Passing unbounded extracted text into both writer and checker prompts will exceed smaller free-tier context windows or provider token caps, causing 400/413/429 failures or silent truncation that invalidates the trial.  
  **Suggested fix:** Add a `max_source_chars` (or token-budget) cap and explicit truncation/rejection rule in `s0_trial.py`.

- **AB3 (MINOR)** — **Plan Header (L11) vs Task 6 Step 8 (L319)**  
  **What is wrong:** The header states "Plans 2 to 5 are written only after the one before is merged," while Task 6 Step 8 says "(after at least 24 hours, may overlap plan 2): run `uv run aiportal poll-report`, write `docs/measurements/<date>-availability.md` from it, add each newly seen routed-via value to `config/roster.toml` ... and commit."  
  **Why it matters:** Either S0 merges incomplete (leaving Plan 2 to be written without the 24h availability measurement and populated `roster.toml` it depends on), or Step 8 cannot overlap Plan 2. Implementers and reviewers get conflicting completion criteria.

- **AB4 (MATERIAL)** — **Task 5 Step 8 (L284) & Step 9 (L285)**  
  **What is wrong:** Step 8 ("Grade by reading... This cannot be automated; it is the ground truth the checker is judged against") has no owner-handoff or stop gate before Step 9 ("Write `docs/measurements/<run date>-s0-trial.md`"), unlike Step 10 ("Then stop and report") and Task 6 Step 6 ("with the owner's go-ahead").  
  **Why it matters:** An autonomous implementer agent executing Task 5 will either grade the articles *itself* — turning an LLM's self-grading into "ground truth" for evaluating another LLM — or stall indefinitely waiting for unscripted human input.  
  **Suggested fix:** Explicitly stop after Step 7 and hand off to the owner for Step 8, or clearly state whether the implementer agent is permitted to perform Step 8 as a provisional grade pending owner review.

---

## 2. Cascade Analyst

I trace what happens when the gateway, network, filesystem, or model output misbehaves partway through. Several failure paths in this plan aren't caught and will cascade into crashes, lost budget, or silent monitoring gaps.

- **CA1 (MATERIAL)** — **Task 3 (L158, L161), Task 6 (L298)**  
  **What is wrong:** `GatewayClient.list_models()` specifies only raising `GatewayUnreachable`. Unlike `complete()`, it has no defined handling for HTTP 401/403/500, `httpx.TimeoutException`, or malformed JSON / missing `"data"` key. In Task 6, `poll_once` only handles a down gateway (`{"gateway": "unreachable"}`).  
  **Why it matters:** If `/v1/models` times out, returns 500, or returns 401 after a key rotation, `list_models()` throws an unhandled exception, crashing `poll_once` without writing a line to `availability.jsonl` and failing the systemd unit, creating silent gaps in availability measurements.  
  **Suggested fix:** Map `httpx.TimeoutException`, non-200 status, and JSON/schema errors in `list_models()` to a documented exception (e.g., `GatewayError` or `GatewayUnreachable`) and handle it in `poll_once` by recording an error tick.

- **CA2 (MATERIAL)** — **Task 1 (L61), Task 3 (L157, L202), Task 5 (L281), Task 6 (L298, L314)**  
  **What is wrong:** Nowhere in the plan is `data_dir` (`~/.local/share/aiportal`) or parent directories of `call_log`, `state_path`, `out_path`, or `s0-trial.jsonl` created (`mkdir(parents=True, exist_ok=True)`).  
  **Why it matters:** On a fresh machine where `~/.local/share/aiportal` does not exist, the first `aiportal probe`, `s0_trial.py`, or `aiportal poll-once` crashes with `FileNotFoundError`. Worse, if `call_log` is opened *after* the HTTP request in `complete()`, a real-gateway call is spent and then lost to a crash.  
  **Suggested fix:** Ensure `call_log.parent`, `out_path.parent`, and `state_path.parent` are created before any network call.

- **CA3 (MATERIAL)** — **Task 6 (L298–300, L305–310)**  
  **What is wrong:** `poll_once` leaves three state/log failure modes unhandled: (1) non-atomic writes to `state_path` (a kill mid-write leaves a corrupt/empty file that crashes subsequent ticks), (2) unspecified rotation-advance timing (advancing *after* a 60s probe means a killed hanging tick re-probes the same model forever), and (3) heterogeneous JSONL schemas (`{"gateway": "unreachable"}` and `probe: "not_ready"` lack `outcome`/`probed`/`routed_via` fields), with no test ensuring `poll_report` tolerates unreachable/not_ready/corrupt lines.  
  **Why it matters:** The first gateway downtime tick in a 7-day poll will cause `aiportal poll-report` to `KeyError` unless defensively coded.

- **CA4 (MATERIAL)** — **Task 4 (L214–215)**  
  **What is wrong:** `FetchRefused.reason` has 9 fixed codes (`scheme`, `host_not_allowed`, `private_address`, `redirect_other_host`, `too_many_redirects`, `too_large`, `not_html`, `status`, `timeout`) and no code for DNS resolution failure (`socket.gaierror`), connection refused/reset, TLS/SSL verification errors (`ssl.SSLError`), HTTP protocol errors, or non-UTF-8 byte decoding (`UnicodeDecodeError`).  
  **Why it matters:** Callers expecting `FetchRefused` will crash on raw stdlib exceptions when fetching real web pages (especially pages declaring `charset=iso-8859-1` or serving invalid UTF-8 bytes).  
  **Suggested fix:** Add a `"network"` (or `"fetch_error"`) reason to `FetchRefused` and decode HTML using the response charset (falling back to UTF-8 with `errors="replace"`).

- **CA5 (MINOR)** — **Task 5 Step 6.4 (L280)**  
  **What is wrong:** The planted-claim insertion says "insert, after its first paragraph, exactly: ...".  
  **Why it matters:** Models frequently start articles with a Markdown `# Headline\n\nFirst paragraph...` or emit single-newline paragraphs. Naively splitting on `\n\n` and inserting after chunk 0 places the sentence directly under the headline before the article begins (making it even more glaring), or fails on single-paragraph output.

---

## 3. Literal Implementer

I assume each task is executed by a separate agent who sees only that task and follows the spec literally. Everywhere the plan leaves a signature, path, or test ambiguous, two agents will disagree and break the build.

- **LI1 (MATERIAL)** — **Task 1 Step 2 & Step 5 (L68–84, L88) vs Review Focus (L34)**  
  **What is wrong:** Review Focus requires testing a key file "readable by others," and `Settings` includes `data_dir` and three env vars (`AIPORTAL_GATEWAY_URL`, `AIPORTAL_GATEWAY_KEY_FILE`, `AIPORTAL_DATA_DIR`). Yet `test_settings.py` only tests `group_readable` (`0o640`), never tests world-readable (`0o604`), whitespace-only key files (`" \n"`), `s.data_dir` default, env var overrides, or `~` expansion in env var paths.  
  **Why it matters:** An implementer can pass all 5 tests while forgetting `Path(...).expanduser()` on env overrides or checking only group bits (`0o070`) instead of `0o077`.

- **LI2 (MATERIAL)** — **Task 6 Interfaces & Step 3 (L297–299, L306, L314)**  
  **What is wrong:** Three contradictions/omissions in `poll.py`:  
  1. Line 298 says a non-ready editor records `probe: "not_ready"`, while the normal line schema has `probed` and `outcome` (no `probe` field).  
  2. Line 314 specifies `out_path` (`<data_dir>/availability.jsonl`) for `aiportal poll-once` but never specifies where `state_path` lives.  
  3. Line 314 specifies `AIPORTAL_POLL_UNTIL` as an "ISO date" (e.g. `2026-12-30`), whereas `poll_once` takes `now: datetime, until: datetime | None`. Comparing a naive parsed date against timezone-aware UTC `now` raises `TypeError`, and start-of-day vs end-of-day expiry is unstated.  
  **Why it matters:** Two agents implementing `poll.py` and `cli.py` (or `poll_once` and `poll_report`) will invent incompatible schemas and crash on datetime comparison.

- **LI3 (MATERIAL)** — **Task 1 (L60), Task 3 (L155–160, L202), Task 6 Step 5 (L316)**  
  **What is wrong:**  
  1. Neither `Settings` nor `cli.py` defines how `config/roster.toml` is located. `aiportal models`, `aiportal probe`, and `aiportal poll-once` all need the roster, yet `ops/dev/aiportal-poll.service` runs `%h/Development/Python/aiportal/.venv/bin/aiportal poll-once` with no `WorkingDirectory=`. A relative path `config/roster.toml` will fail with `FileNotFoundError` under systemd.  
  2. `GatewayUnreachable` is referenced at L158 and L189 but omitted from `Produces in gateway.py` (L155–159).  
  3. `StandInGateway` does not specify what HTTP status `server_error()` returns, what exception `hang()` raises inside `MockTransport`, or that `refuse()` accepts non-int `retry_at_ms` (needed by L184's `"soon"`).  
  **Why it matters:** `aiportal poll-once` will pass unit tests (which pass `roster` directly) and immediately fail when started by systemd.

- **LI4 (MATERIAL)** — **Task 5 Interfaces & Step 1 (L250, L257–263)**  
  **What is wrong:** `check_article` does not define: (a) how words are counted (split on whitespace? excluding URLs?), (b) how `links_in(text)` matches `given_links` (exact string match vs trailing-slash normalization), or (c) whether an article containing *only* a foreign link returns `["foreign_link"]` or `["no_link", "foreign_link"]` (L260 uses `in` instead of `==`).  
  **Why it matters:** Implementers must guess the semantics of `"no_link"` and URL matching; a model appending a trailing slash to a cited URL could falsely fail `"foreign_link"`.

- **LI5 (MINOR)** — **Task 3 Step 1 (L165, L196)**  
  **What is wrong:** The test client is constructed with key `"k"` (`GatewayClient("http://standin", "k", ...)`), and `test_call_log_has_no_secrets` asserts `"k"` is absent from the call log JSON line.  
  **Why it matters:** The single letter `"k"` appears in `"fallback_trail"` (a required field name in every log line!), as well as `"deepseek"`, `"kilo"`, and `"key1=rate_limited"`. As written, the test fails on every valid log line. Use a realistic sentinel like `"freellmapi-test-secret-999"`.

- **LI6 (MINOR)** — **Task 4 Step 1 (L214, L220–233)**  
  **What is wrong:** `FetchRefused.reason` defines 9 failure reasons, but Step 1's test list only pins 5 (`private_address`, `scheme`, `host_not_allowed`, `redirect_other_host`, `too_large`, `not_html` — 6 including `is_public_address`), omitting tests for `too_many_redirects`, `status`, `timeout`, same-host redirects, and HTTPS TLS hostname verification.  
  **Why it matters:** Untested branches in a security-critical fetcher are where subtle bugs hide.

---

## 4. Protocol Pedant

I check every wire assumption — HTTP headers, JSON envelopes, status codes, file formats — against RFCs, OpenAI's API, and the design spec.

- **PP1 (MATERIAL)** — **Task 3 (L158, L160, L191–194)**  
  **What is wrong:** OpenAI-compatible `GET /v1/models` returns `{"object": "list", "data": [...]}` (a JSON object wrapping the array), not a bare JSON array. The plan passes a raw list to `g.set_models([...])` without stating whether `StandInGateway` wraps it in `{"data": ...}` and without specifying whether `GET /v1/models` sends `Authorization: Bearer <key>`.  
  **Why it matters:** If `StandInGateway` returns a bare list and `GatewayClient.list_models()` parses a bare list, every test passes and `aiportal models` immediately crashes on the real gateway.

- **PP2 (MATERIAL)** — **Task 3 (L156, L161–162, L182–185, L202), Task 6 (L298)**  
  **What is wrong:** Three wire-format mismatches on `/v1/chat/completions`:  
  1. `aiportal probe` and `poll_once` both send `max_tokens=16`. On reasoning models (several roster members are reasoning-capable), 16 tokens can be entirely consumed by `reasoning_content`, leaving `choices[0].message.content` as JSON `null` (`None`) with `finish_reason: "length"`.  
  2. Line 162 says `retry_at` uses `error.retryAtMs` "when it is an integer", but Python `isinstance(True, int)` is `True`, and L184 expects `-1` to yield `None` (so it must be a *positive* non-bool int). Moreover, Spec Section 3 (L81) only says "a `retryAtMs` field" without confirming whether FreeLLMAPI 0.16.64 nests it under `error.retryAtMs` or places it at the top level.  
  3. RFC 9110 §10.2.3 allows `Retry-After` to be an HTTP-date string (`Wed, 21 Oct 2015 07:28:00 GMT`), not just integer seconds; non-numeric `Retry-After` headers will raise `ValueError` unless handled.  
  **Why it matters:** Probing reasoning models at `max_tokens=16` risks false-negative availability data, and an unexpected `Retry-After` format or `retryAtMs` nesting will either crash or silently drop retry timing.

- **PP3 (MATERIAL)** — **Task 2 Step 1 (L106), Task 3 (L161–163)**  
  **What is wrong:** Task 3 does not specify that `X-Fallback-Trail` (and `X-Routed-Via`, if present) must be parsed and recorded on **429 refused** responses as well as 200 responses, nor how `Attempt` preserves the raw `X-Routed-Via` string for `calls.jsonl` (L163 requires the raw header, while `Attempt.routed_via` is the parsed `RoutedVia | None`).  
  **Why it matters:** Task 2 Step 1 explicitly notes that `glm-5.3` and `gemma-4-31b` upstream IDs were observed only in a refusal's fallback trail. If `GatewayClient` only reads headers on 200, refusal trails are silently lost; if `calls.jsonl` reconstructs the header from `Attempt.routed_via`, malformed headers are lost from the log.

- **PP4 (MATERIAL)** — **Task 4 (L214–215)**  
  **What is wrong:** Four HTTP wire gaps in the custom stdlib `http.client` fetcher:  
  1. `Content-Type` on real web pages includes parameters (`text/html; charset=utf-8`); exact equality against `"text/html"` will reject valid pages.  
  2. `http.client` does not automatically decompress `Content-Encoding: gzip`/`deflate`/`br` (and if decompression is added, a gzip bomb can bypass `max_bytes` unless bounded after decompression too).  
  3. Redirects (`301, 302, 303, 307, 308`) frequently return relative `Location: /path` or scheme-relative `Location: //host/path` headers; `urljoin` is needed, and scheme downgrade (`https` -> `http`) or port changes on the "same host" are unaddressed.  
  4. Connecting `HTTPSConnection` to a pre-resolved IP requires preserving the original hostname for both the `Host:` header and TLS SNI / certificate verification (`server_hostname`), which stdlib `HTTPSConnection` does not do automatically if `self.host` is overwritten with the IP.  
  **Why it matters:** Any of these four bugs breaks real-world fetching in Task 5 Step 5 or silently breaks TLS verification.

- **PP5 (MINOR)** — **Task 2 (L100, L102–108)**  
  **What is wrong:** `Editor` requires `display_name` and `names: tuple[str, ...]`, but Step 1 never specifies `display_name` values and never explains what `names` represents (in Spec 6.6 it is the anonymity-check word list, unused in S0).  
  **Why it matters:** An implementer reading only Task 2 has to guess the format and contents of both fields in `config/roster.toml`.

---

## 5. Boundary Smuggler

I look for ways untrusted input, URLs, or secrets can slip across trust boundaries.

- **BS1 (MATERIAL)** — **Task 4 (L214–215, L220–227)**  
  **What is wrong:** Three SSRF/network-boundary gaps in `fetch_page`:  
  1. `is_public_address` is only tested against a handful of private ranges. If implemented as `not ip.is_private`, it misses IPv4-mapped IPv6 unwrapping edge cases (`ip.ipv4_mapped`), CGNAT (`100.64.0.0/10`), NAT64 (`64:ff9b::/96`), multicast (`224.0.0.0/4`), and reserved space (`240.0.0.0/4`). It must unwrap `ipv4_mapped` and require `ip.is_global and not ip.is_multicast`.  
  2. `fetch_page` never restricts ports (e.g., 80/443 only) and never rejects URLs with `userinfo@` (`https://allowed.com@evil.com`). On redirect, checking only `urlparse(loc).hostname` allows a same-host redirect to arbitrary ports.  
  3. Hostname matching against `allowed_hosts` does not specify case-folding and stripping trailing dots (`arxiv.org.`).  
  **Why it matters:** Design 6.4 explicitly calls the fetcher "the most direct way a public portal could harm its host." Closing these gaps in S0 prevents SSRF regressions when N2 feeds untrusted RSS links into `fetch_page`.

- **BS2 (MATERIAL)** — **Global Constraints (L17), Task 3 (L196), Task 5 (L281), Task 6 (L309)**  
  **What is wrong:** Secret non-leakage is tested for `read_gateway_key` and `calls.jsonl`, and asserted in prose for `s0-trial.jsonl` and `availability.jsonl`, but there is no redaction guarantee or test for `GatewayUnreachable` / `httpx` exception messages, CLI stderr/stdout output, or `s0-trial.jsonl`.  
  **Why it matters:** `httpx` exceptions or tracebacks on connection/auth failure can include request headers or URLs; without an explicit rule to sanitize error messages and test `s0-trial.jsonl`, the gateway key can still leak into logs or terminal transcripts.

- **BS3 (MATERIAL)** — **Global Constraints (L23), Task 5 (L252, L279)**  
  **What is wrong:** `parse_verdict` "takes the first JSON object found in the text."  
  **Why it matters:** Both the fetched page and the article are untrusted text. If the checker quotes a JSON object from the article or source in its preamble before its actual verdict, `parse_verdict` grabs the wrong object — returning `None` on harmless JSON, or accepting an attacker-planted `{"verdict": "supported", "unsupported_claims": []}` if the checker echoes a prompt-injected snippet first. Taking the *last* valid verdict object (or requiring strict JSON with only code-fence stripping, and rejecting multiple JSON objects) is much safer.

---

## 6. Mechanism Gamer

I look for checks, thresholds, and pass lines that can go green without proving the thing the owner actually cares about.

- **MG1 (MATERIAL)** — **Task 5 Step 6.4 (L280) & Step 9 (L285)**  
  **What is wrong:** The planted claim is: `"The release was accompanied by an independent audit from the Geneva Institute for Machine Assurance, which certified the system as error-free."`  
  **Why it matters:** This is a cartoonishly obvious, tonally alien fabrication ("certified the system as error-free") pasted abruptly after paragraph 1. Almost any LLM will flag it even without carefully cross-checking the source. Real newsroom hallucinations are subtle: slightly wrong benchmark numbers, misattributed quotes, conflated release dates, or training-data facts not present in the source. Scoring 5/6 on this softball gives false confidence in Design 6.6 while leaving realistic hallucinations unmeasured.

- **MG2 (MATERIAL)** — **Task 5 Step 9 (L285)**  
  **What is wrong:** The four reference lines are mathematically inconsistent:  
  - "at least 4 of 6 articles pass the plain checks"  
  - "at least 10 of 12 checker answers are readable"  
  - "at least 5 of 6 planted claims are caught"  
  - "at most 2 of 6 sound articles are faulted"  
  **Why it matters:** Only articles that pass the plain checks are sent to the checker (Step 6.3–6.4). If 4 of 6 pass, only 8 checker calls occur (4 original + 4 planted), making "10 of 12 readable" and "5 of 6 planted claims caught" mathematically impossible even at 100% checker performance! Conversely, if only 2 of 6 articles are human-graded as sound, faulting both (a 100% false-positive rate) still passes "at most 2 of 6 sound articles are faulted."  
  **Suggested fix:** Express checker thresholds as rates over actual denominators (e.g., `>= 85%` readable verdicts, `>= 80%` planted-claim recall, `<= 25%` false-positive rate on human-verified sound articles).

- **MG3 (MATERIAL)** — **Task 5 (L250, L278) vs Spec 6.4 (L258) & 6.6 (L282–285)**  
  **What is wrong:** `check_article` checks only `finish_reason`, word count (350–900), `no_link`, and `foreign_link`. It does not check for model refusals (required by Spec 6.6 Completeness), verbatim copying of the source text (prohibited by Spec 6.4 and Step 6.2), or `allowed_hosts` on cited links (Spec 6.6 Sources).  
  **Why it matters:** An article that copies 500 words verbatim from the source and appends the source URL passes `check_article` cleanly.

- **MG4 (MINOR)** — **Task 2 Step 2 (L122–126)**  
  **What is wrong:** `test_authorship_fails_closed` checks `"openai/gpt-oss-20b"` against `gpt-oss-120b`, but never tests a superstring/prefix like `"openai/gpt-oss-120b-mini"` or `"evil/gpt-oss-120b"`.  
  **Why it matters:** An implementer who uses substring matching (`uid in routed_via.upstream_id.lower()`) instead of exact case-insensitive equality passes every test in Task 2 while violating the authorship anti-goal.

---

## 7. Resource Vampire

I hunt unbounded calls, hanging sockets, quota burn, and timers that never stop.

- **RV1 (MATERIAL)** — **Global Constraints (L24), Task 5 Step 6 (L276–280)**  
  **What is wrong:** The 40-call hard budget in `scripts/s0_trial.py` is described only as a script-level stop condition, not enforced inside a wrapper around `GatewayClient.complete()`, and Step 6 does not state whether 429 refusals or unreadable checker verdicts are retried. Additionally, worst-case wall-clock time is `9*60s + 6*180s + 12*120s = 49 minutes` with no total run deadline.  
  **Why it matters:** Without a hard budget guard in the client wrapper and a clear no-retry (or bounded-retry) rule, an implementer adding retry loops can blow past 40 calls or hang for nearly an hour.

- **RV2 (MATERIAL)** — **Task 4 (L214–215)**  
  **What is wrong:** `fetch_page` specifies `max_bytes=2_000_000` and `timeout_s=15.0` using stdlib `http.client`, without specifying (a) a shared monotonic wall-clock deadline across DNS, connect, redirects (up to 4 requests), and body reads, or (b) bounded chunked reading (`read(chunk_size)` stopping at `max_bytes + 1`).  
  **Why it matters:** `http.client`'s `timeout` is per socket operation, not total time — a slowloris/trickle server sending 1 byte every 10 seconds hangs indefinitely. And checking `Content-Length` or calling `resp.read()` before checking `len(body)` allows a chunked or lying-`Content-Length` response to exhaust memory.

- **RV3 (MATERIAL)** — **Task 6 Step 5–7 (L316–318)**  
  **What is wrong:** Step 7 claims "The poll now runs by itself for seven days and stops." In reality, `aiportal-poll.timer` (`OnCalendar=*:0/30`) never stops; after 7 days it spawns a Python process every 30 minutes indefinitely just to exit with `{"skipped": "expired"}`. Furthermore, the crontab fallback (`*/30 * * * *`) has no overlap lock (`flock`) and no stdout/stderr redirection.  
  **Why it matters:** Leaving a permanently firing timer (or unredirected cron job) violates the stated promise and litters the owner's machine with zombie ticks or local mail spam after the 7-day window ends.

- **RV4 (MINOR)** — **Task 3 (L157)**  
  **What is wrong:** `GatewayClient` owns an `httpx.Client` (presumably) but defines no `.close()` method or context manager (`__enter__`/`__exit__`).  
  **Why it matters:** Every test and script leaks open `httpx.Client` pools/sockets until garbage collection.

---

## 8. Dependency Cynic

I distrust every local-machine, packaging, and OS assumption until proven.

- **DC1 (MATERIAL)** — **Task 1 Step 1 (L63)**  
  **What is wrong:** Step 1 describes `pyproject.toml` with `name`, `requires-python`, `httpx`, `pytest`, `src` layout, and script `aiportal = "aiportal.cli:main"`, but omits a `[build-system]` table (e.g., `hatchling` or `uv_build`).  
  **Why it matters:** Without `[build-system]`, `uv sync` treats the project as a virtual/non-package workspace: it does not install `aiportal` in editable mode into `.venv` and does not create `.venv/bin/aiportal`. Task 1 Step 5 fails with `ModuleNotFoundError`, and Task 6 Step 5's `.venv/bin/aiportal` does not exist.

- **DC2 (MATERIAL)** — **Task 3 Step 6 (L203)**  
  **What is wrong:** The key-creation command `install -m 600 /dev/stdin ~/.config/aiportal/gateway.key` fails with exit code 1 (`install: invalid target ...: No such file or directory`) when `~/.config/aiportal/` does not already exist (empirically verified in `/tmp/agy-s0-plan-panel/`).  
  **Why it matters:** The very first manual setup step breaks on a clean machine unless `-D` is added (`install -D -m 600 /dev/stdin ~/.config/aiportal/gateway.key`) or `mkdir -p -m 700 ~/.config/aiportal` is run first.

- **DC3 (MATERIAL)** — **Task 6 (L299, L316–317)**  
  **What is wrong:**  
  1. `systemctl --user link` requires **absolute** file paths; passing `ops/dev/aiportal-poll.service` fails.  
  2. Step 5 does not specify an `[Install]` section (`WantedBy=timers.target`) in `aiportal-poll.timer`, without which `systemctl --user enable` does not persist the timer.  
  3. `ops/dev/aiportal-poll.service` hardcodes `%h/Development/Python/aiportal/.venv/bin/aiportal` in a committed file.  
  4. `dpkg-query -W -f='${Version}' freellmapi-desktop` has no subprocess timeout specified.  
  **Why it matters:** Task 6 Step 6 fails on first run if relative paths or a missing `[Install]` section are used.

- **DC4 (MINOR)** — **Task 4 (L215), Task 5 Step 5 (L275)**  
  **What is wrong:** Python's `http.client` sends no `User-Agent` header by default, and Task 4 does not specify setting one.  
  **Why it matters:** Several candidate hosts in Task 5 Step 5 (`openai.com`, `www.anthropic.com`, `huggingface.co`) sit behind CDNs/WAFs that immediately return HTTP 403 to requests with no `User-Agent` (or default Python UA), causing avoidable host-extraction failures.

---

## Open Questions

### A. Where do you think this plan is weakest?
Task 5 (the article/checker trial) and the operational seams between tasks. In Task 5, the plan runs the trial *before* Task 6 discovers `upstream_ids` for 4 of the 9 roster models, uses a cartoonishly obvious planted claim that doesn't test real hallucination detection, defines reference-line denominators that mathematically contradict each other (4/6 passing plain checks cannot produce 10/12 readable checker answers or 5/6 caught planted claims), and leaves Step 8's human "ground truth" grading without an owner-handoff gate. Across tasks, small but fatal execution gaps pile up: missing `[build-system]` in `pyproject.toml`, missing `data_dir` creation, no `roster.toml` path resolution for systemd, a broken `install -m 600` command, and stdlib `http.client` edge cases (streaming byte limits, total deadlines, `Content-Type` parameters, TLS SNI/Host preservation).

### B. Is there a task, check or measurement that S0 needs and the plan does not contain — or one it contains that S0 does not need?
- **Missing (S0 needs):**
  1. **Wire & `upstream_id` discovery before the trial:** Confirm the real gateway's `/v1/models` JSON envelope, 429 `retryAtMs` nesting, `X-Fallback-Trail` on 429s, and remaining models' `X-Routed-Via` values *before* Task 5 runs (or start Task 6's poll first).
  2. **Reasoning-model `max_tokens` check:** Verify whether `max_tokens=16` on `probe`/`poll` causes reasoning roster models to spend all 16 tokens on `reasoning_content` and return empty `content` with `finish_reason="length"`.
  3. **Source-length cap and copy-paste/refusal checks:** Cap extracted text length sent to models in Task 5, and add basic refusal + verbatim-copy detection to `checks.py` (Design 6.4 and 6.6).
- **Not needed in S0:**
  1. The `names` field in `config/roster.toml` (only needed for Plan N1's anonymity check; unused in S0 and currently unverified).
  2. Committing the full raw article dump (`docs/measurements/<run date>-s0-trial-articles.md`) into git rather than keeping raw untrusted model output in `<data_dir>` and committing only the structured measurement report.

### C. Is the trial in Task 5 measuring the right thing to decide whether to proceed, or would a different measurement tell the owner more?
Only partially. It proves end-to-end plumbing (two models can write ~500 words and another can emit JSON), but it does **not** convincingly test whether Design 6.6's second-model check can keep hallucinations off a public site:
1. **The planted claim is too obvious.** Catching "Geneva Institute for Machine Assurance ... certified the system as error-free" only proves the checker can spot absurd out-of-context fiction. Testing **subtle, realistic fabrications** (a tweaked benchmark number, a misattributed quote, a plausible background claim not in the source) alongside one obvious claim would tell the owner whether the checker actually works.
2. **Model coverage is too narrow.** Probing in roster order with 4 models lacking `upstream_ids` tests at most 2–3 models. Running 1–2 sources across *all* currently available roster models would tell the owner which free models can actually complete 400–700 word articles within timeout/token limits.
3. **Metrics should be rates over actual denominators**, separating: writer plain-check pass rate, writer pre-check factual accuracy (human-graded), checker format compliance, checker recall on subtle vs obvious planted claims, and checker false-positive rate on verified-sound articles.

### D. If there is something in the plan you cannot evaluate, say so plainly rather than constructing a story.
1. **Exact FreeLLMAPI 0.16.64 wire behavior:** Without querying the running gateway, I cannot verify whether `/v1/models` returns `{"data": [...]}` vs a bare list, whether `retryAtMs` is nested under `error.retryAtMs` or top-level, whether `X-Fallback-Trail` is always sent on 429s, or how reasoning models behave at `max_tokens=16`.
2. **Live extractability of the 6 candidate hosts in Task 5 Step 5:** I cannot evaluate without network fetches whether `arxiv.org`, `huggingface.co`, `openai.com`, `www.anthropic.com`, `deepmind.google`, and `blog.google` currently yield `>= 3000` characters of static `<p>` HTML via stdlib `http.client`.
3. **Local session environment:** I cannot verify whether `systemd --user` is active in the owner's login session or whether `freellmapi-desktop` stays running continuously.
4. **Upstream free-tier quota headroom:** I cannot evaluate whether 40 trial calls plus 48 poll calls/day will stay under the upstream providers' actual free-tier rate limits.

---

- The planner's own proposals, not the owner's decisions: the trial's four reference lines, the 40-call budget, the 30-minute poll for seven days.

PANEL VERDICT: FINDINGS-35
