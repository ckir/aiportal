# Test audit: writers by rest and fewest meetings (agy-test-audit, round 1)

REVIEW-ONLY. The code is a separate clone: `/tmp/agy-writer-rotation` (HEAD 6c820c5). Read there and nowhere else, with
`git -C /tmp/agy-writer-rotation` for diff, show, log and grep only. No checkout, switch, reset, stash or commit anywhere; no git
command in the owner's repository; do not run tests; do not call the gateway. Write only your analysis:
`/home/user/Development/Python/aiportal/.clavity/scratch/writer-rotation-test-audit/agy-r1.md` (and the driver's own reply file if
named). You may decline or say you need more.

## Scope
Range `34389bd..6c820c5`; its capstone was a clean GREEN, confirmed by the owner. The question now: would the tests catch the NEXT
mistake? Source: `src/aiportal/chief.py`; in `src/aiportal/newsroom.py` `_last_turns`, `_rank`, `pick_writers`, `start_edition`,
`_ask_for_suggestions`, `_insert_edition`, `appoint_standby`. Tests: `tests/test_chief.py`, `tests/newsroom_data.py`,
`tests/test_newsroom.py`, `tests/test_cli.py`, `tests/test_interview.py`. The WHOLE suite counts as cover: before you claim a gap,
grep all of `tests/` for the behaviour. Many tests were removed or rewritten in this range: check what they covered.

## Seats
Mechanism Gamer (a test that passes without asserting the behaviour), Lost-Test Detective (`git diff 34389bd..6c820c5 -- tests`:
which behaviour lost its only test?), State Corruptor (kills, standbys, returned matchups), Protocol Pedant (the chief's message and
JSON). A seat with nothing new writes "no new findings". Dropped: Boundary Smuggler.

## Open questions - answer each in your own words
1. I think the weakest spot is `appoint_standby` under the new order: only `eligible_editors` is tested for it. Where do you think
   it is? Say plainly if I am wrong.
2. For each line you would change in `_ask_for_suggestions` and `_insert_edition`: which test goes red? Name it, or say NONE.
3. Is there a behaviour that only the running newsroom would show?
4. What did you read least?

## Do not raise again (measured red)
28 mutants: order by rest, the bench (six variants), published meetings only, families, a standby's turn, a failed turn, newest or
oldest turn, last failure in `_rank`, the uncounted unreachable chief, `start_edition` not using `pick_writers`, a prompt missing from
the message, a surrogate in a suggestion, the chief's attempt without its edition.

## Severity
high: a reader or the owner would meet the mistake; medium: a rare reachable state; low: text. Floor: medium. List the top one
or two you discarded below it.

## Reply contract
At most 5000 characters in chat; the complete analysis goes to the analysis file. Order: one line a seat, the four answers, the
discarded items, one fenced `json` block (an array, one row a gap, [] if none; only the keys seat, id, file, line, quoted_line,
claim-type, evidence, missing_test, severity, detail; `quoted_line` verbatim; `missing_test` is a name and what it asserts, no
code), a [VERIFIED: files you read] line. Then, immediately before the terminal verdict, quote verbatim the last line of this file
that carries at least 8 letters or digits. Nothing after the terminal token: [VERDICT: EXHAUSTIVE] or [VERDICT: GAPS FOUND].
End of seam writer-rotation-test-audit round 1 range 34389bd..6c820c5.
