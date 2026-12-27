# Capstone round 1: the longest-rested prompt (agy-capstone)

REVIEW-ONLY. Do not edit, create, move, or delete any file, except the one analysis file
`.clavity/scratch/prompt-rotation/agy-r1.md` (and the driver's own reply file if it names one).
Do not run mutating commands, the test suite, or the gateway. Do not commit. You may decline or ask for more.

## Range
`7660064..c8de0df` on branch `prompt-rotation`. Read the diff yourself: `git diff 7660064 c8de0df -- src tests docs README.md site`.
Review only this diff and the contracts it touches (`start_edition`, `unused_prompts`, `chief_messages`, `read_choice`,
`fallback_choice`, section 6.5 of the design). The owner chose this on 2026-12-27: plain code takes the longest-rested prompt, the
chief picks only the editors. That choice is settled.

## Seats
Axiom Breaker; Cascade Analyst; Mechanism Gamer (would the changed tests stay green with a wrong rule?);
Protocol Pedant (is every changed sentence in README, design and site/index.html true of the code?).
Each names a REACHABLE defect with `file:line`, or writes "no new findings". Dropped: Boundary Smuggler (no new input).

## Open questions - answer each in your own words
1. The chief's message still says "Pick one prompt" and asks for `"prompt": <number>` although one is offered. I left it.
   What does a chief do wrong with it, what happens then, and is that worth a change?
2. An edition is refused by a lock, killed half-way, or started twice in a day: which prompt comes next in each case?
3. What did you examine least?
4. Which input would make each touched test red, and which wrong rule would leave all of them green? "None found" is fine.

## Do not raise again
- Order becomes predictable; a returned prompt loses its turn: both accepted by the owner's choice.
- Mutants run by the driver on tests/test_newsroom.py, all red: `[:2]`, `[:20]`, `[-1:]` in place of `[:1]`.

## Severity
critical: wrong or lost publication; high: wrong behaviour a reader or the owner meets; medium: wrong in a rare reachable
state; low: text only. Floor: style and contrived states do not count, but list the top one or two you discarded.

## Reply contract
At most 5000 characters in chat; the complete analysis goes to `.clavity/scratch/prompt-rotation/agy-r1.md`. Order: one line
a seat, the four answers, the discarded items, then one fenced `json` block: an array, one row a finding ([] if none), with
only these keys: seat, id, file, line, quoted_line, claim-type, evidence, trigger, severity, detail. `quoted_line` is verbatim.
Then a [VERIFIED: files you read] line. Then, immediately before the terminal verdict, quote verbatim the last line of this
file that carries at least 8 letters or digits. Nothing after the terminal token: [VERDICT: ALIGNED] (no blocking finding),
[VERDICT: NEGOTIATE - <reason>] or [VERDICT: REJECTED - <reason>].
End of seam prompt-rotation-capstone-r1 range 7660064..c8de0df.
