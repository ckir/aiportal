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

## Carried over from the S0 working notes

Minor points set aside during S0 and still open on 2026-12-24. A read-through checked each
against the code; four were checked a second time by hand (marked *). None was rated a defect
by the S0 code review.

Settings and roster
- [ ] `tests/test_settings.py::test_defaults` does not pin the exact default roster path.*
- [ ] `authorship_ok` (`src/aiportal/roster.py`) compares with `casefold()`, not an ASCII-only comparison.
- [ ] The roster refusal tests use no `match=`, and have no fault-free control case.
- [ ] `load_roster` has untested refusals: an editor entry that is not a table; a non-text `display_name` or `maker`.
- [ ] `load_roster` builds the `Editor` before validating its fields.

Gateway client and commands
- [ ] `GatewayClient.complete`: a call-log write that fails after the request discards the result.*
- [ ] No test asserts directly that `complete` sends `messages` unchanged.
- [ ] No test pins the prompt, `max_tokens=512` or purpose of the `probe` command's request.
- [ ] `test_client_ignores_proxy_environment` reads the private `client._http.trust_env`.
- [ ] No test covers `main` exiting 1 on `RosterError` or `GatewayUnreachable`.
- [ ] No test covers `_gateway_version`, or that `models`, `poll-once` and `poll-report` output is free of the key.
- [ ] `_send` does not enforce the overall time limit while waiting for headers; the worst case (about twice the limit) is unmeasured.
- [ ] No test covers the time-limit check made after the body is read in `_send`.
- [ ] `_send` replaces `response.stream`, which leans on httpx behaviour; `pyproject.toml` does not pin httpx (the lock file does).

Page fetcher
- [ ] Name resolution in `_connect` is not bounded by the fetch's time limit.
- [ ] One unresponsive address can use the whole time limit before the next is tried.
- [ ] A space or non-ASCII character in a path makes the fetch fail as `network` (the path is not percent-encoded).
- [ ] No test completes a successful HTTPS fetch.
- [ ] `extract_text` merges the text of following elements into an unclosed `<p>`.*
- [ ] `extract_text` keeps paragraph text only; headings and lists are dropped. Decide in plan N2.

Trial and poll
- [ ] The trial summary's "caught" counts include any unsupported verdict, whether or not it cites the planted sentence.
- [ ] `run_trial` writes article sections only at the end; a killed run leaves only the header.
- [ ] No test covers a timeout inside `run_trial`, or a refusal at the write or check stage.
- [ ] `src/aiportal/trial.py` mixes running the trial and rendering its report.
- [ ] `_Article.attempt` is typed `Attempt` but a re-check sets it to `None`.
- [ ] The trial record writes the same value under `routed_via` and `routed_via_raw` (`_attempt_fields`).*
- [ ] `poll_once` has no minimum interval, so a suspend and resume can give two ticks under 30 minutes apart.
