# AGY-TEST-AUDIT ledger

One row per audit of the committed tests. The range's right end is the last commit the audit
covered (the last test-adding commit, when it added any). Newest row at the bottom. A `|` inside
a cell is written `\|`. This is a record, not a proof.

| Date | Range | Rounds | Verdict | Evidence |
|---|---|---|---|---|
| 2026-12-24 | a70f718..6772035 | 1 | GAPS FOUND, all four closed (owner scoped: all four) | Brief `.clavity/seams/s0-test-audit.md`; code audited at c8460a3. The peer claimed 5 gaps; each was measured by removing the guard in a copy and running the whole suite. 4 held (307 tests stayed green): in `fetch.py` data after a gzip body, a body that ends early (both halves of the condition), the punycode charset guard; in `trial.py` the three exclusive-create sites. FOLDED in 6772035, tests only, each new test shown to fail with its guard removed. 1 REJECTED: "nothing proves the socket connects to the checked address" - resolving again before connecting turns `test_connects_to_the_address_it_tested` red. Set aside as minor and tracked in TODO.md: a retry time too large to be a date; a damaged `on_duty` field. Also tracked there: no test ties the stand-in gateway to real responses. |
