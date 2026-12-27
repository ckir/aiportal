# Capstone round 2: the longest-rested prompt (agy-capstone)

REVIEW-ONLY. The code to review is a separate clone: `/tmp/agy-prompt-rotation` (HEAD f7af8c6). Work there and nowhere else: every
git command with `git -C /tmp/agy-prompt-rotation`, reading only (diff, show, log, grep). In round 1 you ran `git checkout` in the
owner's repository; do not run any git command in `/home/user/Development/Python/aiportal`, and no checkout, switch, reset, stash or
commit anywhere. Do not run tests or call the gateway. Write only your analysis:
`/home/user/Development/Python/aiportal/.clavity/scratch/prompt-rotation/agy-r2.md` (and the driver's own reply file if it names one).

## Range
`7660064..f7af8c6`. The new commit since round 1 is `c8de0df..f7af8c6`: look hardest there. It (a) shows the chief one prompt without
a number and no longer asks for `"prompt"`, (b) makes `read_choice` take exactly the keys `editors` and `suggest`, (c) gives
`chief_messages`, `read_choice` and `fallback_choice` one `Prompt` in place of a sequence, (d) moves the test for an empty bank
to `prompt is None` in `start_edition`, (e) rewrites tests/test_chief.py, tests/newsroom_data.py and one line of tests/test_cli.py,
(f) corrects step 4 of the design.

## Seats
Fold Auditor (a to f, one by one); Contract Lawyer (every caller, every reader of the chief's JSON, every text that describes
it); Lost-Test Detective (which behaviour did the old tests pin that no test pins now?). A seat with nothing writes "no new findings".

## Open questions - answer each in your own words
1. A chief from habit may still send `"prompt": 1` beside the two keys. What happens, and is it right?
2. What did the old test cases guard that is gone, and does the code still need it?
3. Which sentence in README, design or site/index.html is still untrue of the code? Quote it, or say none found.
4. What did you examine least?

## Do not raise again
- F1 (a wrong prompt number loses the chief's editors): FOLDED by this commit. F2 (design step 4): FOLDED.
- Published-only counting of runs: REJECTED, that mutant turns 4 tests of tests/test_newsroom.py red.
- Predictable order; a returned prompt loses its turn: the owner's choice. Mutants `[:2]`, `[:20]`, `[-1:]`: red.

## Severity
critical: wrong or lost publication; high: wrong behaviour a reader or the owner meets; medium: wrong in a rare reachable
state; low: text only. Floor: style and contrived states do not count, but list the top one or two you discarded.

## Reply contract
At most 5000 characters in chat; the complete analysis goes to the analysis file. Order: one line a seat, the four answers, the
discarded items, one fenced `json` block (an array, one row a finding, [] if none; only the keys seat, id, file, line, quoted_line,
claim-type, evidence, trigger, severity, detail; `quoted_line` verbatim), a [VERIFIED: files you read] line. Then, immediately before the
terminal verdict, quote verbatim the last line of this file that carries at least 8 letters or digits. Nothing after the
terminal token: [VERDICT: ALIGNED] (no blocking finding), [VERDICT: NEGOTIATE - <reason>] or [VERDICT: REJECTED - <reason>].
End of seam prompt-rotation-capstone-r2 range 7660064..f7af8c6.
