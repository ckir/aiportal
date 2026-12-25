# S0 test audit - brief for the review peer (round 1)

REVIEW-ONLY. Do not edit, create, move, or delete any file. Do not run mutating commands.
Respond with analysis only. The two exceptions are named below (one analysis file, and
throwaway work outside the repository). You may decline, or say you need more; you must not act.

## What this is

Repository: /home/user/Development/Python/aiportal, branch main, committed state at c8460a3.
Range under audit: a70f718..c8460a3 (plan "S0 gateway and spike").
A code review of this range (the capstone) ended clean after 4 rounds and the owner confirmed it.
That review asked "are there defects in the code?". This audit asks a different question:

**Would the tests catch the next defect?** Hunt for reachable behaviour no test exercises, for
assertions that would still pass if the behaviour broke, and for missing edge cases.

Run the suite with `uv run pytest -q` (307 passed at c8460a3). Do NOT call the real gateway at
127.0.0.1:31415 and do not fetch real web pages; the tests use a stand-in gateway and local servers.

## Files to audit - ONLY these; assume everything else is correct; no wider discovery

Source:
- src/aiportal/settings.py
- src/aiportal/roster.py
- src/aiportal/gateway.py
- src/aiportal/testing/standin.py
- src/aiportal/cli.py
- src/aiportal/fetch.py
- src/aiportal/checks.py
- src/aiportal/checker.py
- src/aiportal/trial.py
- src/aiportal/poll.py
- scripts/s0_trial.py
- scripts/s0_recheck.py
- config/roster.toml
- config/trial_sources.toml

Tests:
- tests/conftest.py
- tests/test_settings.py
- tests/test_roster.py
- tests/test_gateway.py
- tests/test_cli.py
- tests/test_fetch.py
- tests/test_checks.py
- tests/test_checker.py
- tests/test_trial.py
- tests/test_poll.py

The contracts the code must keep are in "Global Constraints" (lines 13-31) of
docs/superpowers/plans/2026-12-23-aiportal-s0-gateway-and-spike.md. Read that section only.

## Where you may write

- Your complete analysis goes to `.clavity/scratch/s0-test-audit/agy-r1.md`. That is the only
  file you may create inside the repository.
- If you want to MEASURE a gap (for example by breaking a line of source and seeing whether any
  test goes red), do it in a copy outside the repository: `cp -r` the repository to
  `/tmp/agy-s0-test-audit/` and work there. Never change a file in the repository itself.
  Anything written inside the repository other than the one analysis file is a breach.

## Seats

Answer under one heading per seat. A seat with nothing new writes "no new findings".
- Mechanism Gamer: a test that passes without asserting the behaviour it names.
- Cascade Analyst: failure paths (refusal, timeout, error, misrouted answer, broken file) with no test.
- Protocol Pedant: the wire shapes and file formats (429 body, X-Routed-Via split, JSONL records,
  the checker's verdict form) - is each contract pinned by a test that would go red on a change?
- Boundary Smuggler: untrusted input (model output, fetched pages, addresses, redirects) - which
  refusal has no test, or only a test of the happy side?
- State Corruptor: the poll's state file, lock and round-robin turn; the trial's call cap and its
  stop conditions - out-of-order, repeated or interrupted runs.
Dropped, with reason: Resource Vampire and Dependency Cynic (no test question of their own here).

## Severity floor

Report a gap only if a plausible one-line change to the source would ship a wrong byline, leak the
access key, make an unintended real call, connect to a non-public address, accept a bad verdict or
article, or corrupt a record, with all 307 tests still green. Skip style, naming and contrived
cases. List the top 1-2 gaps you discarded below this floor, so they are seen.

## Do-not-re-raise

None yet. This is the first audit of this repository.

## Open questions - answer each in your own words

1. My guess is that the weakest part is src/aiportal/trial.py: it is the largest file, it
   orchestrates many steps, and its tests lean on the stand-in gateway. Where do YOU think the
   suite is weakest? Say plainly if my guess is wrong.
2. The fetch tests pass `address_ok=lambda a: True` so they can use 127.0.0.1. Does any test
   actually prove that the address the socket CONNECTS to is the one that was checked? If you
   cannot tell from the code, say so rather than constructing a story.
3. Is "would a one-line mutant survive" even the right measure for this code, or is there a class
   of regression here (for example the stand-in gateway drifting from the real gateway's shapes)
   that no mutant of the source would ever show?
4. Is there a kind of test this suite lacks entirely, which neither the plan nor I have named?

## Form of the reply

For each gap: the untested behaviour; its source file and line; the concrete regression that would
slip through; and the test that should exist (its name and what it asserts - a description, not
code). Say for each whether you measured it (broke the line in the /tmp copy and saw the suite stay
green) or reasoned it.

Keep your chat reply to at most 6000 characters. Write the complete analysis (every seat's prose,
every finding in full) to the reply file named in this brief - writing that one file is the only
exception to "do not create any file" - and let the chat reply carry only a one-line summary per
seat, then the report blocks this contract requires, then the echo, then the terminal token. In the
ordering above, "your report" means that compact chat summary, not the full analysis. If the
required blocks cannot fit in 6000 characters, shorten each `detail` and drop the seat lines first:
the cap never displaces a required block, the echo or the terminal token. If the driver also asks
you to copy your reply verbatim into its own reply file, that file holds this compact chat reply;
the analysis file is a separate one.

The chat reply, in this order:
1. One line per seat.
2. One fenced `json` block: an ARRAY of row objects, one per gap. These keys are DECLARED by this
   discipline and no others are accepted - `seat`, `id`, `file`, `line`, `quoted_line`,
   `claim-type`, `evidence`, `missing_test`, `severity`, `detail`. `file` and `quoted_line` are
   REQUIRED in every row. `quoted_line` must be a VERBATIM line from `file`; the driver locates by
   that text and treats `line` as untrusted. `evidence` is `measured` or `reasoned`.
   `missing_test` is the test's NAME and what it ASSERTS - a specification, never code, because
   the driver authors every test itself. An empty array if there are no gaps.
3. `[VERIFIED: <file>, <file>, ...]` naming every file you actually read.
4. Immediately before your terminal verdict, quote verbatim the last line of `tests/test_trial.py`
   that carries at least 8 letters or digits. Quote it exactly.
5. The terminal token: `[VERDICT: EXHAUSTIVE]` or `[VERDICT: GAPS FOUND]`.

Put nothing after the terminal token. It must be the LAST thing in your reply - no summary, no
"standing by for your feedback", no offer of next steps. Every REQUIRED block comes immediately
BEFORE it, in this order: your report, then any `[VERIFIED: ...]` block, then any closing
disclosures, then the token.
