# Test audit: the chief's suggestions in `aiportal suggestions` (agy-test-audit, round 1)

REVIEW-ONLY. The code is a separate clone: `/tmp/agy-chief-suggestions` (HEAD 013c663). Read there and nowhere else, with
`git -C /tmp/agy-chief-suggestions` for diff, show, log and grep only. No checkout, switch, reset, stash or commit anywhere; no git
command in the owner's repository; do not run tests; do not call the gateway. Write only your analysis:
`/home/user/Development/Python/aiportal/.clavity/scratch/chief-suggestions-test-audit/agy-r1.md` (and the driver's own reply file if
named). You may decline or say you need more.

## Scope
Range `6c31b8f..013c663`; its capstone was a clean GREEN, confirmed by the owner. The question now: would the tests catch the NEXT
mistake? Source: `src/aiportal/db.py` (`_SCHEMA`, `_UPGRADES`, `_prepare`, `_upgrade`), `src/aiportal/interview_admin.py`
(`list_suggestions`, `mark_suggestions_done`, `_mark_done`), `src/aiportal/cli.py` (`_interview_command`, the status line, the parser).
Tests: `tests/test_db.py`, `tests/test_interview_admin.py`, `tests/test_cli.py`, `tests/test_backup.py`. The WHOLE suite counts as
cover: before you claim a gap, grep all of `tests/` for the behaviour. Old tests were rewritten in this range: check what they covered.

## Seats
Mechanism Gamer (a test that passes without asserting the behaviour), Lost-Test Detective (`git diff 6c31b8f..013c663 -- tests`: which
behaviour lost its only test?), State Corruptor (the upgrade: two programs at once, a stop half way, each starting version),
Protocol Pedant (what the command prints, exit codes, streams). A seat with nothing new writes "no new findings". Dropped: Boundary
Smuggler (its one case, hostile model text, is a question below).

## Open questions - answer each in your own words
1. I think the weakest spot is the order of the listing: new before done, and by number inside each. Where do you think it is? Say
   plainly if I am wrong.
2. For each line you would change in `list_suggestions` and `_prepare`: which test goes red? Name it, or say NONE.
3. The chief's text now reaches the owner's terminal by a new path. Which test would notice if it stopped being cleaned there?
4. What did you read least?

## Do not raise again (measured red)
Mutants: the table behind each letter; the `handled_at IS NULL` condition; the transaction around all parts; a mixed range (p1-i3);
the footer; hiding done ones; the 18-digit limit; the end of a range; order of the daily list; the upgrade steps' condition; step 4
folded into step 3; the column missing from a new file; the status count of the daily kind (two variants); `action="extend"`; the
"no suggestion" refusal, single and range.

## Severity
high: the owner would meet the mistake or data is lost; medium: a rare reachable state; low: text. Floor: medium. List the top one
or two you discarded below it.

## Reply contract
At most 5000 characters in chat; the complete analysis goes to the analysis file. Order: one line a seat, the four answers, the
discarded items, one fenced `json` block (an array, one row a gap, [] if none; only the keys seat, id, file, line, quoted_line,
claim-type, evidence, missing_test, severity, detail; `quoted_line` verbatim; `missing_test` is a name and what it asserts, no
code), a [VERIFIED: files you read] line. Then, immediately before the terminal verdict, quote verbatim the last line of this file
that carries at least 8 letters or digits. Nothing after the terminal token: [VERDICT: EXHAUSTIVE] or [VERDICT: GAPS FOUND].
End of seam chief-suggestions-test-audit round 1 range 6c31b8f..013c663.
