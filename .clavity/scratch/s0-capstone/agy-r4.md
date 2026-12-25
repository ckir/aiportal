# AGY-CAPSTONE Round 4 — Complete Analysis

Reviewed range: `a70f718..efa76490106e267585a5a4c040c05d98fd343fb2` on branch `s0-gateway-and-spike`.
Reviewed paths: `src/`, `tests/`, `scripts/`, `config/`, `ops/`, `pyproject.toml`.

---

## Fix Commit Audit (`git show efa7649 -- src scripts`)

1. **`scripts/s0_recheck.py:49`** (`except (SettingsError, RosterError, GatewayUnreachable, ValueError, OSError, KeyError) as error:`):
   - **Complete?** Yes. Now matches `scripts/s0_trial.py:48` in handling missing keys in `config/trial_sources.toml`.
   - **Breaks another case?** No.
   - **Adjacent case still open?** None.

2. **`src/aiportal/gateway.py:206`** (`compressed = response.headers.get("Content-Encoding", "").strip().lower() not in ("", "identity")`):
   - **Complete?** Yes. Treats an absent or empty `Content-Encoding` header and `"identity"` (case-insensitively) as uncompressed, matching `fetch.py:241`.
   - **Breaks another case?** No.
   - **Adjacent case still open?** None.

3. **`src/aiportal/gateway.py:221-232`** (`list_models` raises `GatewayUnreachable(*failure)` outside `try/except`):
   - **Complete?** Yes. Mirrors `settings.py:38-48`, leaving both `__context__` and `__cause__` as `None` so transport errors carrying the `Authorization` header never travel on the exception chain.
   - **Breaks another case?** No (`response` is always bound when `failure is None`).
   - **Adjacent case still open?** None.

4. **`src/aiportal/settings.py:24-25`** (`env = {name: value for name, value in env.items() if value.strip()}`):
   - **Complete?** Yes. Empty or whitespace-only `AIPORTAL_*` variables fall back to defaults instead of resolving `Path("")` to `Path(".")`.
   - **Breaks another case?** No.
   - **Adjacent case still open?** None above the floor.

---

## Regression Hunter

no new findings

*(Reviewed all eleven fix commits `dff6649..efa7649` together: exception-chain scrubbing in `settings.py` and `gateway.py` now uses the same pattern; `Content-Encoding` handling in `fetch.py` and `gateway.py` is aligned; lone-surrogate sanitisation in `gateway.py`, `fetch.py`, and `trial.py` uses the same idiom; `s0_trial.py` and `s0_recheck.py` catch the same exception tuple; `poll_report` and `cli.py` agree on the optional `roster` argument; `parse_verdict` callers gate on `Attempt.is_usable` and `authorship_ok`.)*

---

## Successor's Eyes

no new findings

*(Reviewed `GatewayClient`, `Attempt`, `Roster`, `authorship_ok`, `fetch_page`, `extract_text`, `check_article`, and `parse_verdict`: every public signature, default, and docstring matches what its body enforces, and safe defaults are active without hidden caller-side preconditions.)*

---

## Unicode Smuggler

no new findings

*(Checked `authorship_ok` (`casefold()` against ASCII roster upstream ids, failing closed on any non-ASCII/zero-width input), `fetch.py` `_normalise_host` (homoglyphs and NUL bytes fail closed as `host_not_allowed`), `checks.py` link equality and refusal phrases (zero-width characters fail closed on link checks; ASCII and `\u2019` apostrophes handled), `checker.py` claim checks (fails closed), and lone-surrogate replacement at every ingress boundary (`gateway.py:147`, `fetch.py:290`, `trial.py:154`).)*

---

## Open Questions

1. **Why did rounds 1 to 3 each find two or three defects, and what does that say about when to stop?**
   The severity trend tells the story: round 1 found 1 high, 1 medium, 1 low; round 2 found 1 medium, 2 low; round 3 found 1 medium, 1 low; round 4 found 0. Each new lens surfaced its own edge-case tier (and by rounds 2–3, findings were already mostly unusual-input or defense-in-depth parity items rather than normal-use bugs). Stop when a fresh set of lenses produces no critical/high findings and then a clean pass — which is now.

2. **Is there anything in this range you would refuse to build on until it changes?**
   No — there is nothing in this range I would refuse to build on.

3. **What should a fifth round look at, if there were one — or would it be looking for work?**
   A fifth static-review round on this same S0 diff would be looking for work. Any further verification value now comes from running the suite, merging, updating the frozen poll checkout, and building the next step (S1) against these modules.

4. **Is the branch ready, and what does that judgement not cover?**
   Yes, the branch is ready to merge for S0. That judgement does not cover: (a) executing `pytest` or live gateway/systemd checks (review-only), (b) updating the frozen poll worktree (`b4900ee`) and its systemd unit after the merge, or (c) live upstream model formatting and rate-limit behavior beyond the recorded S0 trial measurements.

---

```json
[]
```
