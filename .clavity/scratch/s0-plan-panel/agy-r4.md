# Adversarial Panel Review — Round 4

**Artifact:** `/home/user/Development/Python/aiportal/docs/superpowers/plans/2026-12-23-aiportal-s0-gateway-and-spike.md` (commit `00afad6`)  
**Scope:** Global Constraints and Tasks 3–6 (Tasks 1–2 implemented and out of scope; design spec `docs/superpowers/specs/2026-12-22-aiportal-design.md` read as reference only).

---

## 1. Axiom Breaker

no new findings

---

## 2. Cascade Analyst

no new findings

---

## 3. False-Green Hunter

I walked every test named in Tasks 3–6 (`tests/test_gateway.py`, `tests/test_cli.py`, `tests/test_fetch.py`, `tests/test_checks.py`, `tests/test_checker.py`, `tests/test_trial.py`, and `tests/test_poll.py`) against the plan's interface requirements. Tasks 3, 5, and 6 tests are tight against the severity floor. Task 4 (`tests/test_fetch.py`) has three false-green gaps that allow a wrong implementation to pass every test while breaking explicit plan requirements.

### FGH1 — MATERIAL
- **Location:** Task 4, Interface (line 243) and Step 1 `tests/test_fetch.py` (lines 258–283); Global Constraints (line 27).
- **What is wrong:** Every test in `tests/test_fetch.py`—including `test_default_refuses_local_server`, `test_host_match_ignores_case_and_trailing_dot`, and `test_tls_is_checked_against_the_host_name`—passes on an implementation that calls `socket.getaddrinfo(host, port)` to check `address_ok`, discards the resolved addresses, and then opens `http.client.HTTPConnection(host, port)` / `http.client.HTTPSConnection(host, port)` (which calls `socket.create_connection((host, port))` and performs a second, unvalidated DNS lookup).
- **Why it matters:** This breaks the explicit SSRF/DNS-rebinding requirement ("checked on the address actually connected to" / "The socket connects only to addresses that were tested, trying them in turn until one accepts"). Because `http.client.HTTPConnection(host, port)` is the default instinct for an implementer using only the standard library, the test suite will report green on an implementation that leaves the DNS-rebinding boundary open.
- **Suggested fix:** Add a test (or tighten `test_host_match_ignores_case_and_trailing_dot`) that monkeypatches `socket.getaddrinfo` for a non-existent allowed host (e.g., `"example.test"`) to return `127.0.0.1` on the first call and raise `socket.gaierror` on any second call, asserting that the fetch succeeds and sends `Host: example.test`.

### FGH2 — MINOR
- **Location:** Task 4, Interface (line 253) and Step 1 `test_extract_prefers_article_and_drops_script` / `test_extract_falls_back_to_all_paragraphs` (lines 284–288).
- **What is wrong:** An `HTMLParser` implementation that only collects text inside `<p>` tags (preferring `<article>`/`<main>` when present) and has zero logic to drop `<script>`, `<style>`, or `<nav>` still passes both extraction tests. In `test_extract_prefers_article_and_drops_script` (`<nav><p>Menu</p></nav><article><p>First.</p><script>x()</script><p> Second\n line. </p><p></p></article>`), `<nav>` is outside `<article>` (so `<article>` preference excludes it automatically), `<script>x()</script>` is outside any `<p>` tag (so `<p>`-only collection ignores it automatically), and `<style>` is absent.
- **Why it matters:** The test named `test_extract_prefers_article_and_drops_script` passes falsely when script, style, and nav dropping are completely unimplemented. On real pages that fall back to all paragraphs (no `<article>`/`<main>`) or contain `<nav>` or inline `<script>`/`<style>` within `<article>`/`<p>`, boilerplate and script text leak into the material passed to trial models.
- **Suggested fix:** Place `<script>x()</script><style>y{}</style>` inside a `<p>` and `<nav><p>Skip</p></nav>` inside `<article>` (or put `<nav><p>Menu</p></nav>` in the fallback test).

### FGH3 — MINOR
- **Location:** Task 4, Interface (lines 247–248) and Step 1 `test_gzip_body_is_inflated_and_bounded` (line 275).
- **What is wrong:** An implementation that reads up to `max_bytes` of compressed bytes, calls unbounded `gzip.decompress(raw)` to inflate the entire body into memory at once, and only afterwards checks `if len(inflated) > max_bytes: raise FetchRefused("too_large")` still passes `test_gzip_body_is_inflated_and_bounded`. Inflating 1 MB of zeros succeeds trivially in memory before tripping the post-hoc size check.
- **Why it matters:** Breaks the explicit requirement that a gzip body be "inflated with a bounded decompressor" and "abandoned once more than `max_bytes` have arrived, before or after inflating", weakening the fetch boundary against zip-bomb responses that expand far beyond `max_bytes` in RAM before any post-decompression check runs.
- **Suggested fix:** Either verify bounded streaming decompression (e.g., via a decompressor cap / `zlib.decompressobj` with `max_length` tested against a payload whose full inflation is much larger or by asserting the connection stops reading once inflated output exceeds `max_bytes`), or document/test with a streaming gzip response that aborts early without reading the full stream.

---

## 4. Fix Auditor

no new findings

*(Both Round 3 fixes were verified against the plan text: Global Constraints line 27 now matches Task 4 line 244 on the `http` default-port to `https` default-port redirect exception, and Task 6 Step 1 `test_state_is_advanced_before_the_probe` at line 387 now replaces `client.complete` with a callable that raises `RuntimeError` and asserts propagation plus advancing to the next editor on the subsequent tick.)*

---

## Open Questions

**A. Which requirement in the plan's text for Tasks 3 to 6 has no test that would notice its absence, and matters?**
Three fetch-boundary requirements in Task 4 have no test that would notice their absence:
1. **Connecting only to tested/resolved addresses without re-resolving** (Task 4 line 243 / Global Constraints line 27; see `FGH1`).
2. **Refusing `https` to `http` downgrade redirects on the same host** (Task 4 line 244 / Global Constraints line 27) — no test redirects from `https://` to `http://`, so omitting the downgrade check goes unnoticed.
3. **Refusing unsupported `Content-Encoding` values as `not_html`** (Task 4 line 247) — no test serves e.g. `Content-Encoding: br` or `deflate`, so an implementation that ignores unknown encodings and decodes raw compressed bytes with replacement characters would silently return garbage instead of raising `FetchRefused("not_html")`.

**B. If there is something you cannot evaluate, say so plainly.**
- Live runtime behavior of the candidate source hosts in Task 5 Step 5 (whether they currently return >=3000 characters of extractable HTML without anti-bot gates) and of the real FreeLLMAPI gateway (actual `X-Routed-Via` headers for the five refusal-trail models, live rate limits and timeouts).
- The already-implemented Tasks 1–2 code in `src/` and `tests/` (excluded from this review's scope).
- Whether the trial's proposed reference lines and 40-call budget will prove well-calibrated once run against live models.

---

- REJECTED: "do not commit the trial's articles". The owner decides sections 6.4 and 6.6 by reading them, and the data directory is not durable. They are committed as quoted measurement text, never executed or rendered.
PANEL VERDICT: FINDINGS-3
