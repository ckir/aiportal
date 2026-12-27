# Fork: keep a question from coming back too soon (agy-first, round 1)

REVIEW-ONLY. Do not edit, create, move, or delete any file, except the one analysis file
`.clavity/scratch/prompt-rest/agy-analysis.md` (and the driver's own reply file if it names one).
Do not run mutating commands or tests in the repository. Do not call the gateway (127.0.0.1:31415). Do not commit.
You may decline or say you need more.

## Goal and success criterion
A reader who comes every day should not meet the same question again while others have waited longer.
Checkable: for a bank of n prompts, state the smallest number of editions between two runs of one prompt that the
rule guarantees, for n = 1, 2, 3, 6 and 20, and what a prompt that is always returned does to it.

## What happened
Editions of 25, 26, 27 December 2026 ran `change-one-thing`, `misunderstood`, `change-one-thing`. Four of the six
prompts in `config/prompts.toml` had never run. The chief (a model) made each choice.

## Read these yourself
- `src/aiportal/newsroom.py`: `unused_prompts`, `_CHIEF_PROMPT_LIMIT`, `start_edition`
- `src/aiportal/chief.py`: `chief_messages`, `read_choice`, `fallback_choice`
- `docs/superpowers/specs/2026-12-22-aiportal-design.md`, section 6.5 (an owner ruling of 2026-12-24 is in it)
- `tests/test_newsroom.py`: the tests between "prompts_are_offered_longest_rested_first" and "# Commissioning"

## Options
A. Offer only the prompts that never ran while there are any; when all have run, offer the longest-rested half of the
   bank (three of six).
B. Tell the chief when each prompt last ran and ask it to prefer the rested ones; offer the same list as now.
C. No choice of prompt for the chief: plain code takes the longest-rested; the chief picks only the editors.
D. Offer always the longest-rested k prompts (never run first), with a fixed k, whether or not some never ran.
The owner likes A as described, and wants your view before it is built.

## Open questions - answer each in your own words
1. Which option, or which one not named here, meets the goal with the least code? Where is it weakest?
2. Walk A by hand through the state above and then ten more editions, with a chief that always takes number 1 and with
   one that always takes the last number. What does a reader see? What happens when the owner adds two prompts to the
   bank after all have run, and when one is removed?
3. What should count as "ran": a matchup that was returned (never shown to readers) as well as a published one?
   What does each reading do to a prompt that keeps being returned?
4. Which existing tests and which words of section 6.5 stop being true under your choice? Quote them. If you cannot
   tell, say so.

## Reply contract
Answer as three seats, each under its own heading: Axiom Breaker, State Corruptor, Literal Implementer. A seat with
nothing new writes "no new findings". Dropped: Boundary Smuggler, Protocol Pedant (no untrusted input, no format change).
At most 5000 characters in chat; the complete analysis goes to `.clavity/scratch/prompt-rest/agy-analysis.md`.
Immediately before your terminal verdict, quote verbatim the last line of this file that carries at least 8 letters or
digits. Put nothing after the terminal token, which is one of [VERDICT: ALIGNED] (you recommend A as written),
[VERDICT: NEGOTIATE - <reason>], [VERDICT: REJECTED - <reason>].
End of seam prompt-rest-first round 1.
