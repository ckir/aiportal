# Test Audit — Plan F (the front desk)

Commit reviewed: `1d11989` (branch `f-front-desk`; HEAD is `81b2219`, which differs only by one line in `docs/agy-capstone-ledger.md`).
Review-only: the test suite was not run and no repository source/test files were modified.

## Mechanism Gamer
No new findings. The suite checks concrete identities, exact response headers, exact SQLite rows, and exact displayed strings rather than weak substrings or bare status codes.

## Boundary Smuggler
No new findings above floor. `Origin: null` is not explicitly parametrized in `tests/test_frontdesk_matchup.py:390-398`, and `"http://127.0.0.1."` (trailing dot on IPv4) is not parametrized in `tests/test_frontdesk_config.py:116-144`; both are noted below as discarded `low` gaps.

## State Corruptor
- **TA-1 (`medium`) — No concurrency test through the web route `POST /matchup/<id>/react`**:
  - Source: `src/aiportal/frontdesk/app.py:373` (`        outcome = record_reaction(`).
  - `tests/test_frontdesk_store.py:138-151` tests 20 concurrent threads calling `record_reaction` directly and 2 threads for one reader calling `record_reaction` directly. No test in `tests/test_frontdesk_matchup.py` sends concurrent `POST /matchup/<id>/react` requests through Flask's route handler.
  - Mutant: introducing route-level shared mutable state or failing to isolate per-request database connections/cookies across concurrent requests in `react()` leaves every single-threaded route test and every direct store thread test green.
  - Missing test: `test_concurrent_votes_through_the_web_route` — sends concurrent `POST /matchup/<id>/react` requests from multiple threads (multiple readers from the same `/24` and a double-submit from one reader without a cookie) and asserts every response is 303 with `Set-Cookie`, exactly one row is `counted=1` for the range, and only one row exists for the double-submit reader.

## Protocol Pedant
No new findings. Cookie attributes (`HttpOnly`, `SameSite=Lax`, `Path=/`, `Max-Age=31536000`, `Secure` when configured), security headers (`Content-Security-Policy`, `X-Content-Type-Options`, `Referrer-Policy`), `Cache-Control: no-store`, RSS structure/escaping/XML-1.0 character stripping, and SQL constraints are all pinned.

## Cascade Analyst
No new findings. Missing DB, `sqlite3.OperationalError`, `PermissionError` at DB vs static file, rate limiting (10/min and 61s reset), `db-upgrade` locking and unreachable DB, and `frontdesk` CLI failures (missing DB, unreachable DB, uncreatable secret, invalid `site_url`) are all covered.

## Discarded `low` gaps
1. `src/aiportal/frontdesk/config.py:70`: no test in `tests/test_frontdesk_config.py` passes an IPv4 address with a trailing dot (`"http://127.0.0.1."`) to verify `host.rstrip(".")` rejects it.
2. `src/aiportal/frontdesk/app.py:297-298`: `profile()` runs `list_matchups`, `attempts_by_editor`, and `closed_entries_of` as three separate queries without a snapshot transaction; no test checks consistency if a matchup changes state mid-request.

## Open questions
1. My guess is that the net is thinnest at route-level concurrency (`POST /matchup/<id>/react` under simultaneous threads) and the `profile()` multi-query snapshot boundary. Your guess is right about web-route concurrency: store-level thread tests do not exercise Flask's request lifecycle, cookie handling, or rate-limiter locking under contention.
2. In `src/aiportal/frontdesk/app.py`, mutating `        outcome = record_reaction(` or the surrounding request-scoped `database()` handling to share state across concurrent requests would leave the suite green because route tests are single-threaded.
3. Per-route example tests catch specific leaks, but a whole-site property test (asserting no open matchup's entry text or author appears on any page or feed item until voting closes or that reader reacts) would express the reveal rule more directly than individual examples.
4. All coverage claims in this audit are `reasoned` from reading the committed source and test files; the test suite was not executed.

```json
[
  {
    "seat": "State Corruptor",
    "id": "TA-1",
    "file": "src/aiportal/frontdesk/app.py",
    "line": 373,
    "quoted_line": "        outcome = record_reaction(",
    "claim-type": "defect",
    "evidence": "reasoned",
    "missing_test": "test_concurrent_votes_through_the_web_route: send concurrent POST /matchup/<id>/react requests from multiple threads (multiple readers from the same /24 and a double-submit from one reader without a cookie) and assert every response is 303 with Set-Cookie, exactly one row is counted=1 for the range, and only one row exists for the double-submit reader.",
    "severity": "medium",
    "detail": "tests/test_frontdesk_store.py:138-151 tests concurrency against record_reaction directly, but no test sends concurrent POST /matchup/<id>/react requests through the Flask route. A route-level regression under concurrency (shared state, cookie handling, or per-request DB isolation) would leave the suite green."
  }
]
```
