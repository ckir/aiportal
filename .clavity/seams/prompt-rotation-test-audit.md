# Test audit: the longest-rested prompt (agy-test-audit, round 1)

REVIEW-ONLY. The code is a separate clone: `/tmp/agy-prompt-rotation` (HEAD f7af8c6). Read there and nowhere else, with
`git -C /tmp/agy-prompt-rotation` for diff, show, log and grep only. No checkout, switch, reset, stash or commit anywhere; no git
command in the owner's repository; do not run tests; do not call the gateway. Write only your analysis:
`/home/user/Development/Python/aiportal/.clavity/scratch/prompt-rotation-test-audit/agy-r1.md` (and the driver's own reply file if named).
You may decline or say you need more.

## Scope
Range `7660064..f7af8c6`; the capstone of this range was a clean GREEN, confirmed by the owner. The question now: would the
tests catch the NEXT mistake? Source: `src/aiportal/chief.py`; in `src/aiportal/newsroom.py` only `unused_prompts` and
`start_edition`. Tests: `tests/test_chief.py`, `tests/newsroom_data.py`, `tests/test_newsroom.py`, the edition tests of
`tests/test_cli.py`. The WHOLE suite counts as cover: before you claim a gap, grep all of `tests/` for the behaviour.

## Seats
Mechanism Gamer (a test that passes without asserting the behaviour), State Corruptor (order and state of earlier matchups),
Protocol Pedant (the chief's message and its JSON), Cascade Analyst (chief silent, late, unusable). A seat with nothing new
writes "no new findings". Dropped: Boundary Smuggler (no new input).

## Open questions - answer each in your own words
1. I think the weakest spot is that nothing runs several days in a row with a chief that answers. Where do you think it is?
   Say plainly if I am wrong.
2. For each line you would change in `start_edition` between `unused_prompts` and `_insert_edition`: which test goes red?
   Name it with the assertion quoted, or say NONE.
3. Is there a behaviour no test of this kind can show, which only the running newsroom would?
4. What did you read least?

## Do not raise again (measured red on tests/test_newsroom.py)
`[:2]`, `[:20]`, `[-1:]` in place of the first prompt; counting published matchups only.

## Severity
high: a reader or the owner would meet the mistake; medium: a rare reachable state; low: text. Floor: medium. List the top one
or two you discarded below it.

## Reply contract
At most 5000 characters in chat; the complete analysis goes to the analysis file. Order: one line a seat, the four answers, the
discarded items, one fenced `json` block (an array, one row a gap, [] if none; only the keys seat, id, file, line, quoted_line,
claim-type, evidence, missing_test, severity, detail; `quoted_line` verbatim; `missing_test` is a name and what it asserts, no
code), a [VERIFIED: files you read] line. Then, immediately before the terminal verdict, quote verbatim the last line of this file
that carries at least 8 letters or digits. Nothing after the terminal token: [VERDICT: EXHAUSTIVE] or [VERDICT: GAPS FOUND].
End of seam prompt-rotation-test-audit round 1 range 7660064..f7af8c6.
