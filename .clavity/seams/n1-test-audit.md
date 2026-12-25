# N1 test audit: would the tests catch the next regression?

REVIEW-ONLY. Do not edit, create, move, or delete any file other than the one reply file named
below. Do not run mutating commands. Do not run the test suite in the repository, and contact no
gateway or network service. You may decline or say you need more. If you want to measure
something by running code, copy what you need to a directory OUTSIDE the repository
(`${TMPDIR:-/tmp}/agy-n1-test-audit/`) and work there; anything written inside the repository
other than the reply file is a breach.

Repository: /home/user/Development/Python/aiportal, branch `main`, commit 65724f8. The code under
audit is the range 09cb5cc..65724f8 (plan N1, the newsroom for prompt matchups). Its capstone
review ended in a clean GREEN confirmed by the owner at 12caafe (four rounds, no waiver).

This audit does NOT ask whether the code has defects. It asks: if someone broke a rule of this
code tomorrow, would a test go red?

## Files (audit ONLY these; assume everything else is correct; no wider discovery)

Sources: src/aiportal/newsroom.py, src/aiportal/chief.py, src/aiportal/db.py,
src/aiportal/newsroom_config.py, src/aiportal/checks.py, src/aiportal/roster.py,
src/aiportal/checker.py (`read_one_object`), src/aiportal/settings.py, src/aiportal/cli.py
(`_now`, `_newsroom_run`, `_status_of_database`, `_newsroom_status`, `main`),
src/aiportal/testing/standin.py (`on_request`, `disconnect`).
Tests: tests/test_newsroom.py, tests/test_chief.py, tests/test_db.py,
tests/test_newsroom_config.py, tests/test_checks.py, tests/test_roster.py, tests/test_cli.py,
tests/test_settings.py.
The rules these must uphold: docs/superpowers/plans/2026-12-24-aiportal-n1-prompt-matchup-newsroom.md
(sections "Global Constraints", "Decisions made here", "Review Focus") and
docs/superpowers/specs/2026-12-22-aiportal-design.md sections 5, 6.5, 6.6 and 9.

tests/test_newsroom.py (about 1160 lines) and tests/test_cli.py must be read from the first line
to the last, in as many parts as it takes. Earlier reviews of this branch skipped their middles.

## Method for every gap you claim

A gap is: a line or condition in a source file above which, if removed or inverted, leaves every
test green. For each, name the exact source line, the one-line change (the mutant) that you say
survives, the regression a user would see, and the test that should exist (its name and what it
asserts; a specification, not code). Before claiming, search the test files for a test that
already kills that mutant; a claimed gap that an existing test covers is a false claim.

Severity floor: skip gaps on wording of messages, on log text, and on states that no input can
reach. List the top one or two gaps you discarded below the floor.

## Seats (each under its own heading, in its own voice; "no new findings" rather than padding)

- Mechanism Gamer: tests that pass without asserting the behaviour in their name; assertions on a
  count where the identity or order of the items is the rule; a matcher tested only on what it
  accepts and never on a near-miss it must reject.
- Cascade Analyst: each failure path of a firing (gateway closed, refused, timeout, interrupted
  process, call cap reached, deadline passed): is the state left behind asserted, or only the
  return value?
- State Corruptor: rules about what must NOT happen (no publication with fewer than two families,
  no call inside a transaction, no settle after a closed gateway before the deadline, a closed
  gateway charges nobody): is there a test that would go red if it did happen?
- Time Keeper: every time boundary (deadline, retry_at, 24 and 48 hours, the owner's day in
  Europe/Athens): is the exact boundary pinned on both sides?
- Protocol Pedant: stored formats and printed lines that other plans will read (table columns,
  note `detail` JSON, status lines, exit codes): which could change shape with every test green?
Dropped: Boundary Smuggler and Config Fuzzer (seated in the capstone on the loaders).

## Already known, do NOT re-raise

1. tests/test_newsroom.py and tests/test_cli.py load the shipped config files and assert some
   shipped values: tracked in TODO.md.
2. `tests/test_db.py::test_second_note_of_a_kind_on_a_day_updates_the_first` runs its own copy of
   an older upsert: tracked.
3. The fixture's consistency checks in tests/test_newsroom.py are themselves tested for one of
   six checks: tracked.
4. No run against the real gateway or under systemd exists; the unit files have no test: tracked.
5. `main` turning `sqlite3.DatabaseError` into one line is tested only for the newsroom commands:
   tracked.
6. Whitespace-only roster `id` / `upstream_ids`, and all-capitals GEMMA / MISTRAL: tracked.

## Open questions (answer each in your own words, in the analysis file)

1. My guess is that the weakest tests are the ones on "must not happen" rules in `run_once` and
   `settle`, because a test of an absence passes for many wrong reasons. Where do YOU think the
   suite is weakest? Say plainly if my guess is wrong.
2. Is line-by-line mutant survival even the right measure here, or is there a behaviour of the
   newsroom over SEVERAL firings (a day, a week of editions) that no single-firing test can pin
   and that the suite therefore cannot protect?
3. Which test in these files would you delete because it gives false comfort, and why?
4. What did you NOT read or could not judge? If you cannot tell whether a mutant survives without
   running it, say so plainly rather than guessing; mark that row `evidence: reasoned`.

## Reply contract

Keep your chat reply to at most 6000 characters. Write the complete analysis (every seat's prose,
every gap in full, the answers to the four questions) to `.clavity/scratch/n1-test-audit/agy-r1.md`
- writing that one file is the only exception to "do not create any file" - and let the chat reply
carry only a one-line summary per seat, then the blocks below, then the echo, then the terminal
token. If the blocks cannot fit, shorten each `detail` and drop the seat lines first.

Emit one fenced `json` block: an ARRAY of row objects, one per gap. These keys are DECLARED by this
discipline and no others are accepted - `seat`, `id`, `file`, `line`, `quoted_line`, `claim-type`,
`evidence`, `missing_test`, `severity`, `detail`. `file` and `quoted_line` are REQUIRED in every row.
`quoted_line` must be a VERBATIM line from `file` (the SOURCE line whose mutant survives).
`evidence` is `measured` or `reasoned`. `missing_test` is the test's NAME and what it ASSERTS - a
specification, never code.

Then a `[VERIFIED: ...]` block naming every file and line range you actually read. A verdict of
EXHAUSTIVE without that block is invalid.

Immediately before your terminal verdict, quote verbatim the last line of this file that carries
at least 8 letters or digits. Quote it exactly.

Put nothing after the terminal token. It must be the LAST thing in your reply - no summary, no
"standing by for your feedback", no offer of next steps. Every REQUIRED block comes immediately
BEFORE it, in this order: your report, then the `[VERIFIED: ...]` block, then any closing
disclosures, then the token: exactly one of `[VERDICT: EXHAUSTIVE]` or `[VERDICT: GAPS FOUND]`.

End of the N1 test audit brief 7c41e9d2.
