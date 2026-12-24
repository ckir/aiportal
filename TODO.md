# Open items

Small things found while doing other work. Each stays here until fixed or ruled out.

- [ ] `tests/test_fetch.py`: the test server now and then prints "Exception occurred during
  processing of request" to stderr while every test passes (1 run in 15 of
  `uv run pytest -q tests/test_fetch.py`, 2026-12-23). Find the request that is abandoned
  mid-flight and make the server quiet or the test wait for it.
- [ ] Working with `rtk` on this machine (tool behaviour, not this code): `rtk git status --short`
  ends without a newline, so the next command's output is glued to it; the filter reports
  `uv run pytest --collect-only -q` as "No tests collected" when tests are collected; the filter
  hides most `grep -n` matches. Use `rtk bypass` for collect-only and grep whenever a count
  matters. Report upstream to rtk.
- [ ] No test ties the stand-in gateway (`src/aiportal/testing/standin.py`) to what the real gateway
  sends. If the real shapes change (the 429 body, `X-Routed-Via`, `/v1/models`), every test stays
  green. Keep a few real responses, with the key and any text removed, and test the stand-in
  against them. Raised by the S0 test audit, 2026-12-24; decide in plan N1.
- [ ] Untested, rated minor by the S0 test audit (2026-12-24): `GatewayClient._retry_at` ignoring a
  retry time too large to be a date (`src/aiportal/gateway.py`); `_read_line` dropping a poll log
  line whose `on_duty` is not a list of strings (`src/aiportal/poll.py`).
