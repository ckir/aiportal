# Adversarial Panel Review — Round 3

Artifact under review: [2026-12-23-aiportal-s0-gateway-and-spike.md](file:///home/user/Development/Python/aiportal/docs/superpowers/plans/2026-12-23-aiportal-s0-gateway-and-spike.md) (commit `cd6a5e4`), scoped to Global Constraints and Tasks 3, 4, 5, and 6.

## 1. Axiom Breaker

no new findings

## 2. Cascade Analyst

no new findings

## 3. Test Oracle Auditor

I worked every test in Tasks 3 through 6 by hand against its interface text (and checked `ssl.SSLContext.wrap_socket` patchability, `fcntl.flock` same-process blocking, and `systemd-analyze calendar '*:0/30'` on this machine). Nearly every oracle now matches its contract; one does not.

### TOA1 — MATERIAL — Task 6, Step 1 (`test_state_is_advanced_before_the_probe`, line 387) vs Task 3 Interfaces (lines 177, 179) and Task 6 Interfaces (line 378)

- **What is wrong:** `test_state_is_advanced_before_the_probe` specifies `# the probed model hangs -> the next tick probes the next editor`. Under Task 3 (lines 177 and 179), `StandInGateway.hang(model_id)` raises `httpx.ReadTimeout`, which `GatewayClient.complete()` catches and returns normally as `Attempt(outcome="timeout", ...)`. Because `complete()` never aborts `poll_once` on a hang, an implementation that violates Task 6 line 378 by writing the advanced index *after* `client.complete()` returns will still pass this test.
- **Why it matters:** The test is a false-green oracle for the crash-safety invariant ("written back ... before any probe, so a tick killed mid-probe does not probe the same editor forever"). If an implementer writes the state after the probe—the natural order when coding `poll_once`—the test suite passes while a tick killed mid-probe (e.g., by `systemd` or an unexpected error) will re-probe the same hanging editor on every subsequent tick, spending real-gateway calls wrongly.
- **Suggested fix:** Assert `state_path` already contains index `1` *during* the probe (via a custom transport or monkeypatched `client.complete` that inspects `state_path` and then raises `RuntimeError` to simulate a mid-probe kill), and verify that the next tick probes `roster[1]`.

## 4. Fix Auditor

Every Round 2 fold landed cleanly except one partial edit that left a top-level constraint contradicting its task.

### FA1 — MINOR — Global Constraints (line 27) vs Task 4 Interfaces (line 244)

- **What is wrong:** The Round 2 fix allowing `http` (port 80) to `https` (port 443) redirects was added to Task 4 line 244 ("The one permitted port change is `http` on its default port to `https` on its default port"), but Global Constraints line 27 was not updated and still states unconditionally: `redirects to another host, port or from https to http refused`.
- **Why it matters:** Global Constraints and Task 4 now give contradictory rules for the same redirect case. An implementer who enforces Global Constraints literally will refuse standard `http://host/` -> `https://host/` upgrades on real sources in Task 5.
- **Suggested fix:** Add the same default-port `http`-to-`https` exception to Global Constraints line 27.

---

## Open Questions

**A. Which single test in Tasks 3 to 6 would you bet fails first when an implementer follows the plan literally, and why? If none, say none.**
None. Every test in Tasks 3 through 6 can pass as written when an implementer follows the interface text (including `test_tls_is_checked_against_the_host_name`, `test_second_tick_while_locked_does_nothing`, `test_cut_material`, and `test_host_match_ignores_case_and_trailing_dot`). The only test defect found (`TOA1`) is the opposite failure mode: `test_state_is_advanced_before_the_probe` passes *too easily* (false green) even if the implementer violates the before-probe ordering.

**B. Is there any place where two sentences of the plan now give different answers to the same question?**
Yes: Global Constraints line 27 ("redirects to another host, port or from https to http refused") vs Task 4 line 244 ("a different host, or https to http, or a different port: `redirect_other_host`. The one permitted port change is `http` on its default port to `https` on its default port.") — logged as `FA1`.

**C. If there is something you cannot evaluate, say so plainly rather than constructing a story.**
I cannot evaluate live external behavior that depends on runtime execution: whether the six candidate hosts in Task 5 Step 5 currently yield >= 3,000 characters of extractable HTML without bot blocks or JS-only rendering, whether the five upstream IDs taken from refusal trails match what live `X-Routed-Via` headers will return, or how the live FreeLLMAPI gateway behaves under real rate limits and timeouts. I also did not inspect the already-implemented `src/` and `tests/` from Tasks 1 and 2, per the review scope.

---

- REJECTED: "do not commit the trial's articles". The owner decides sections 6.4 and 6.6 by reading them, and the data directory is not durable. They are committed as quoted measurement text, never executed or rendered.
PANEL VERDICT: FINDINGS-2
