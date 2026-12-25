# AGY-CAPSTONE round 3: aiportal S0 (gateway foundation, trial, availability poll)

Repository: /home/user/Development/Python/aiportal, branch s0-gateway-and-spike.
Reviewed range: a70f718..9d45cf2b2b7acfc6d43fefeaf5936264ce19e059 (plan base = merge-base with main).
Reviewed paths (committed code and tests only): src/ tests/ scripts/ config/ ops/ pyproject.toml
Excluded: uv.lock (generated), docs/ (plan, spec, measurement text), README.md (owner's uncommitted edit).
Read the committed diff yourself, read-only:
  git diff a70f718..9d45cf2b2b7acfc6d43fefeaf5936264ce19e059 -- src tests scripts config ops pyproject.toml
or open the files at HEAD directly. Assume code outside these paths is correct. No global discovery.

## New since round 2
Two fix commits (3056be7..9d45cf2): 3797127 (settings.py: the SettingsError for an unreadable or undecodable key file is raised outside the except block, so it carries no __context__; trial.py: empty or repeated sources are refused before any fetch or request; gateway.py: response bodies over _MAX_BODY_BYTES are refused; scripts/s0_trial.py: the sources file is loaded inside the try) and 9d45cf2 (gateway.py: every request carries Accept-Encoding: identity and a response with any other Content-Encoding is refused unread). Measured after 9d45cf2 against the real gateway: the model list and one probe both work. Review these changes for what they break or leave open, then the rest of the range under this round's lenses.

## What the code is
- settings.py: env settings, gateway key file reading (key must never reach a log, exception, terminal, commit).
- roster.py + config/roster.toml: nine "editor" models; authorship_ok compares the upstream id from the
  X-Routed-Via response header (split at the first "/") with the editor's upstream_ids, case-insensitively.
- gateway.py: OpenAI-compatible client for a local quota-limited gateway; non-streaming; no retries; every
  completion logged to calls.jsonl (log opened before sending); overall deadline; Attempt record.
- testing/standin.py: stand-in gateway used by tests.
- fetch.py: page fetcher: allowed hosts only, http/https, ports, redirects re-checked, private/local addresses
  refused on the address actually connected to, size and time limits; extract_text.
- checks.py: plain-code article checks (finished, refusal, length, links). checker.py: parse_verdict reads a
  second model's verdict only when the whole answer is one JSON object of a fixed form.
- trial.py + scripts/s0_trial.py, scripts/s0_recheck.py: a budgeted trial (writers, cross-checks, planted claims).
- poll.py + cli.py + ops/dev/*.service|.timer: one probe per 30-minute tick for seven days, unattended, already
  running from a frozen checkout of an earlier commit (b4900ee); rotation index written before the probe.

## Severity vocabulary (use exactly these)
critical = spends real calls wrongly, leaks the key, fetches a private/local address, executes or mis-stores
untrusted text, or records a verdict/authorship the model did not give;
high = wrong result or crash on a reachable input in normal use;
medium = wrong result on a reachable but unusual input; low = everything else that is still a real defect.
Floor: stylistic points and contrived or unreachable edges are not findings.

## Do-not-re-raise ledger (already known; plain facts)
- timeout_s: the overall deadline is checked only when data arrives; worst case about 2x timeout_s; the headers
  phase is bounded per read only. Known, deferred.
- DNS resolution in fetch.py is not bounded by the fetch deadline. Known, deferred to the plan that first
  fetches unattended.
- A non-ASCII or space-containing URL path is refused as a network error instead of being percent-encoded. Known.
- extract_text merges text after an unclosed <p>. Known.
- Two poll ticks can run less than 30 minutes apart after a suspend/resume or a manual run. Known.
- /v1/models listings are not written to calls.jsonl (only completions are). Decided.
- check_article sees only http(s):// links; "www.x" or "javascript:" text is not a link to it. Known; the
  renderer (a later plan) must escape.
- The trial's summary line counts "caught" loosely; the strict count is made by a reader. Decided.
- trial.py is long and mixes orchestration with markdown rendering. Known.
- _Article.attempt is typed Attempt but is None in run_recheck. Known.
- parse_verdict gives None for extra keys, repeated keys, text around the object. Intended.
- poll-report exits 1 when the roster cannot be loaded. Intended.
- The poll's frozen checkout runs commit b4900ee, older than HEAD. Intended until the merge.
- FIXED in 3056be7 (round 1, CA-1): a probe was sent although two writers could no longer be reached.
- FIXED in 3056be7 (round 1, BS-1): Content-Encoding: identity was refused.
- FIXED in 3056be7 (round 1, MG-1): an unsupported verdict with an empty or whitespace-only claim string was accepted.
- The three jsonl files (calls.jsonl, availability.jsonl, s0-trial-*.jsonl) have different key sets. Decided.
- extract_text keeps paragraph text only (headings, lists and tables are dropped). Known; for the feeds plan.
- gateway.py wraps response.stream of httpx, whose version is not pinned beyond the lockfile. Known.
- FIXED in 3797127 (round 2, AB-1): empty or repeated trial sources were not refused.
- FIXED in 3797127 (round 2, RM-1) and 9d45cf2: the gateway response body had no size bound; compressed answers are refused.
- FIXED in 3797127 (round 2, TC-1): the SettingsError for a non-UTF-8 key file carried the file's bytes in __context__.
- FIXED in 3797127: scripts/s0_trial.py loaded its sources file outside the try.
- An oversized or compressed non-200 answer is still classed by its status code. Intended.
- Keeping the frozen poll checkout and its unit files in step with HEAD is a manual step after the merge. Known.
