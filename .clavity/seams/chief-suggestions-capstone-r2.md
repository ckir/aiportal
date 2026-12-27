# Capstone: the chief's suggestions in `aiportal suggestions` (agy-capstone, round 2)

REVIEW-ONLY. The code is a separate clone: `/tmp/agy-chief-suggestions` (HEAD 013c663). Read there and nowhere else, with
`git -C /tmp/agy-chief-suggestions` for diff, show, log and grep only. No checkout, switch, reset, stash or commit anywhere; no git
command in the owner's repository; do not run the test suite; do not call the gateway. Small trials of your own go to
`/tmp/agy-suggest/`. Write only your analysis:
`/home/user/Development/Python/aiportal/.clavity/scratch/chief-suggestions/agy-r2.md` (and the driver's own reply file if named).
You may decline or say you need more.

## Range
`6c31b8f..013c663` in full; new since round 1: `265e317..013c663`.

## Your round 1 findings (ledger, do not raise again)
- AB-1 overlapping parts refused with a false message: FOLDED. "Already done" is no refusal any more: the line says so and the
  command goes on. Only a number or range that names nothing, or a wrong form, refuses (and then nothing is marked).
- PP-1 a repeated `--done` dropped the earlier numbers: FOLDED (`action="extend"`).
- RE-1 the stale line on version 4 in the serving design: FOLDED.
- Discarded: the hint for a 20-digit number; the order of the two kinds in the status line.
- Your remarks on comfort (blank lines, `--done all`, undo, a count of new ones) go to the owner as ideas, not findings.
Eight mutants of the new code turn tests red.

## Seats (new ones)
Fold Auditor (does each fold do what it says, and what did it break?), Mechanism Gamer (tests that pass without asserting; the
version 3 schema in tests/test_db.py against what version 3 programs really wrote), Reader's Advocate (help text, README and
messages: would the owner, whose first language is not English, understand each at once?). A seat with nothing new writes "no new
findings".

## Open questions - answer each in your own words
1. Is there anything a person could type after `--done` that marks a suggestion they did not mean?
2. After the release, what would you look at first to know that the live database is healthy?
3. What would make you hold this release back?
4. What did you read least, or cannot explain?

## Severity
critical: data lost, or the site down after a release; high: a command fails or lies in a likely state; medium: a rare reachable
state or a false statement; low: text. Contrived edges are not findings; list the top one or two you discarded.

## Reply contract
At most 4500 characters in chat; the complete analysis goes to the analysis file. Order: one line a seat, the four answers, the
discarded items, one fenced `json` block (an array, one row a finding, [] if none; only the keys seat, id, file, line, quoted_line,
claim-type, evidence, trigger, severity, detail; `quoted_line` verbatim; `trigger` a falsifiable prediction), a [VERIFIED: files you
read] line. Then, immediately before the terminal verdict, quote verbatim the last line of this file that carries at least 8 letters
or digits. Nothing after the terminal token: [VERDICT: ALIGNED], [VERDICT: NEGOTIATE - <reason>] or [VERDICT: REJECTED - <reason>].
End of seam chief-suggestions-capstone round 2 range 6c31b8f..013c663.
