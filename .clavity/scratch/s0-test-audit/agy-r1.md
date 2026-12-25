# S0 test audit — round 1 analysis (agy)

Baseline: `uv run pytest -q` → `307 passed in 5.53s` at commit `c8460a3`.

## Seats

### Mechanism Gamer
- **S0-MG-1** (`src/aiportal/fetch.py:158`, reasoned): `test_connects_to_the_address_it_tested` (`tests/test_fetch.py:227-248`) checks `"127.0.0.1" in checked` and that the `Host` header is `pinned.example:<port>`, which catches a naive second `getaddrinfo` call only indirectly (because `127.0.0.2` happens not to be bound). It never asserts `len(calls) == 1`, `checked == ["127.0.0.1"]`, or inspects the address actually passed to `sock.connect()`.
  - **Missing test**: `test_connect_uses_single_dns_resolution_and_checked_ip` — assert `socket.getaddrinfo` is called exactly once, `address_ok` receives only that resolved IP, and `sock.connect` is called with that exact IP tuple.

### Cascade Analyst
- **S0-CA-1** (`src/aiportal/fetch.py:267`, measured): `if inflater.unused_data:` raises `FetchRefused("network", "data after the end of the gzip body")`. Replacing it with `if False:` in `/tmp/agy-s0-test-audit/` left all 54 tests in `tests/test_fetch.py` green.
  - **Missing test**: `test_gzip_trailing_data_is_refused` — serve a valid gzip body followed by extra bytes with `Content-Encoding: gzip` and assert `FetchRefused` with `reason == "network"`.
- **S0-CA-2** (`src/aiportal/fetch.py:271`, measured): `if response.length or (inflater is not None and not inflater.eof):` rejects truncated bodies (early close before `Content-Length` or incomplete gzip stream). Replacing it with `if False:` in `/tmp/agy-s0-test-audit/` left all 54 tests in `tests/test_fetch.py` green.
  - **Missing test**: `test_truncated_body_and_incomplete_gzip_are_refused` — serve a response with `Content-Length` larger than the bytes sent (and a truncated gzip stream) and assert `FetchRefused` with `reason == "network"`.

### Protocol Pedant
No new findings beyond the structural stand-in drift noted under Open Question 3. Wire shapes (`X-Routed-Via`, `Accept-Encoding: identity`, `stream: False`, call-log JSONL keys, availability JSONL keys, and `parse_verdict`) are pinned by the existing tests.

### Boundary Smuggler
- **S0-BS-1** (`src/aiportal/fetch.py:284`, measured): `if codecs.lookup(charset).name == "punycode":` guards against quadratic-time decoding when a hostile server picks `charset=punycode`. Replacing it with `if False:` in `/tmp/agy-s0-test-audit/` left all 54 tests in `tests/test_fetch.py` green.
  - **Missing test**: `test_punycode_charset_falls_back_to_utf8` — serve an HTML page with `Content-Type: text/html; charset=punycode` and assert it is decoded as UTF-8 without invoking the punycode codec.

### State Corruptor
- **S0-SC-1** (`src/aiportal/trial.py:483`, reasoned): `run_trial` opens the JSONL records and markdown report with mode `"x"` so an earlier run's files are never overwritten. No test in `tests/test_trial.py` runs twice with the same clock timestamp to verify `FileExistsError` is raised without overwriting existing output.
  - **Missing test**: `test_run_trial_refuses_to_overwrite_existing_run` — run `run_trial` twice with the same clock value and assert the second call raises `FileExistsError` and leaves the first run's files intact.

## Gaps discarded below the severity floor
1. `src/aiportal/gateway.py:313` / `319` (`OverflowError` on absurdly large `retryAtMs` / `Retry-After` values): unlikely to ship a wrong byline, leak a key, or corrupt a record.
2. `src/aiportal/poll.py:124-125` (non-list `on_duty` field in `availability.jsonl`): already partially covered by `_read_line` schema tests and low blast radius.

## Open questions
1. **Is `src/aiportal/trial.py` the weakest part?** No — `src/aiportal/fetch.py` is weaker against real-world hostile input. `trial.py` is heavily exercised (737 lines of tests covering happy path, stop conditions, budget, 40-minute limit, hostile markers, recheck parity, and scripts), whereas `fetch.py` has unexercised security/integrity guards (`punycode`, `inflater.unused_data`, early EOF truncation).
2. **Does any test prove the socket connects to the checked address?** Partially, by accident. `test_connects_to_the_address_it_tested` patches `getaddrinfo` to return `127.0.0.1` on the first call and `127.0.0.2` on subsequent calls, and asserts `"127.0.0.1" in checked` and `page.html == "<p>ok</p>"`. It does not assert `len(calls) == 1` or inspect the argument to `sock.connect()`.
3. **Is "would a one-line mutant survive" the right measure?** Not by itself. It misses contract drift between `StandInGateway` (`src/aiportal/testing/standin.py`) and the real gateway's live wire format (headers, 429 JSON fields, streaming/non-streaming quirks). No mutant of `src/` can detect that.
4. **Is there a kind of test this suite lacks entirely?** Yes: recorded-fixture contract tests verifying `StandInGateway` matches sanitized real gateway responses captured from the live service.
