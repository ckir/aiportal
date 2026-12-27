# Capstone: writers by rest and fewest meetings (agy-capstone, round 2)

REVIEW-ONLY. The code is a separate clone: `/tmp/agy-writer-rotation` (HEAD 6c820c5). Read there and nowhere else, with
`git -C /tmp/agy-writer-rotation` for diff, show, log and grep only. No checkout, switch, reset, stash or commit anywhere; no git
command in the owner's repository; do not run the test suite; do not call the gateway. Small calculations of your own go to
`/tmp/agy-writer-sim/`. Write only your analysis:
`/home/user/Development/Python/aiportal/.clavity/scratch/writer-rotation/agy-r2.md` (and the driver's own reply file if named).
You may decline or say you need more.

## Range
`34389bd..6c820c5` in full; new since round 1: `33266a1..6c820c5` (`pick_writers`, two tests, design 6.3 and 6.5).

## Your round 1 findings (ledger, do not raise again)
- F1 a writer of an edition with a standby could write the next day: FOLDED. Everyone with an assignment in the newest matchup
  sits out. Measured over a simulated year, 8 on duty, one call in ten failing: avoidable repeats 45 before, 0 now.
- F2 six on duty give two fixed trios: by the owner's rule (yesterday's writers are left out), stated in design 6.5. Measured: with
  one call in ten failing all 15 pairs meet. The owner is told of it before the merge.
- F3 stale phrase in the stories fallback: FOLDED.
- Discarded: twins of one family on the roster; a call cap of 1.
Also changed: when too few others are left, the remaining places go to the least met too (5 on duty: 41-43 meetings a pair; before
28-56). Ten mutants of `pick_writers` turn tests red.

## Seats (new ones)
Fold Auditor (does the fold do what it says, and what did it break?), Upgrade Watcher (the first firing after the release on the live
database: schema 3, three closed editions, old `planned_by` values, an edition perhaps open at that moment), Reader's Advocate
(do README, site and design say what a reader or the operator will see?). A seat with nothing new writes "no new findings".

## Open questions - answer each in your own words
1. The newest matchup may be one that was returned, or one with a single writer who answered. Is it right that its writers sit out?
2. Where would you look first if, a month from now, one model had written twice as often as another?
3. Is there a simpler rule with the same effect that we have both missed?
4. What did you read least, or cannot explain?

## Severity
critical: a wrong or lost edition, or a secret shown; high: an edition is not made or the rotation is broken in a likely state;
medium: a rare reachable state or a false statement to readers; low: text. Contrived edges are not findings; list the top one or
two you discarded.

## Reply contract
At most 5000 characters in chat; the complete analysis goes to the analysis file. Order: one line a seat, the four answers, the
discarded items, one fenced `json` block (an array, one row a finding, [] if none; only the keys seat, id, file, line, quoted_line,
claim-type, evidence, trigger, severity, detail; `quoted_line` verbatim; `trigger` a falsifiable prediction), a [VERIFIED: files you
read] line. Then, immediately before the terminal verdict, quote verbatim the last line of this file that carries at least 8 letters
or digits. Nothing after the terminal token: [VERDICT: ALIGNED], [VERDICT: NEGOTIATE - <reason>] or [VERDICT: REJECTED - <reason>].
End of seam writer-rotation-capstone round 2 range 34389bd..6c820c5.
