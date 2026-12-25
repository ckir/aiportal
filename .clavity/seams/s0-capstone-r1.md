# AGY-CAPSTONE round 1: aiportal S0 (gateway foundation, trial, availability poll)

Repository: /home/user/Development/Python/aiportal, branch s0-gateway-and-spike.
Reviewed range: a70f718..e877b0dc0bbc74bac29a794fb67230fb8ed36122 (plan base = merge-base with main).
Reviewed paths (committed code and tests only): src/ tests/ scripts/ config/ ops/ pyproject.toml
Excluded: uv.lock (generated), docs/ (plan, spec, measurement text), README.md (owner's uncommitted edit).
Read the committed diff yourself, read-only:
  git diff a70f718..e877b0dc0bbc74bac29a794fb67230fb8ed36122 -- src tests scripts config ops pyproject.toml
or open the files at HEAD directly. Assume code outside these paths is correct. No global discovery.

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
