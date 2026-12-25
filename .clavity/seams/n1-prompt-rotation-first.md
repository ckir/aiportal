# Fork: how the newsroom's prompt bank rotates (agy-first)

REVIEW-ONLY. Do not edit, create, move, or delete any file other than the one reply file named
below. Do not run mutating commands. Respond with analysis only. You may decline or say you need more.

## Goal and success criterion

Goal: one prompt matchup is published a day, unattended, for weeks, from a small operator-kept
bank of prompts (six today, `config/prompts.toml`).
Success criterion (checkable): for any bank of n >= 2 prompts and any pattern of which prompts
get "returned" (fewer than two usable answers by the deadline), the newsroom never offers the
same single prompt day after day while other prompts exist, and never repeats yesterday's prompt
when another choice exists.

## What exists (read these; do not rely on this summary)

- Rule in the design: `docs/superpowers/specs/2026-12-22-aiportal-design.md` section 6.5
  ("The orchestrator picks from the unused prompts, by number.") and section 6.2 (an edition).
- Rule in the plan: `docs/superpowers/plans/2026-12-24-aiportal-n1-prompt-matchup-newsroom.md`,
  Task 5, `unused_prompts`.
- Code: `src/aiportal/newsroom.py`, function `unused_prompts`, and its caller `start_edition`
  (the chief model is offered at most the first 20 of the list and picks one by number; if its
  answer is unusable, plain code takes the first of the list).
- Tests: `tests/test_newsroom.py`, `test_used_and_open_prompts_are_not_offered_and_returned_ones_are`
  and `test_bank_starts_over_when_every_prompt_is_used`.

## What a reviewer measured (reproduce or refute it from the code)

1. With five of six prompts published and the sixth returned every time it runs, the sixth is the
   only prompt offered, day after day; the bank never "starts over" because that needs every
   prompt to have a published or open matchup.
2. Once every prompt has been published, the whole bank is offered again and the chief may pick
   any of them, including yesterday's.

## Options on the table (stated evenly; none is preferred here)

A. Order by last outing of any kind: every prompt is always offered, ordered by the time of its
   most recent matchup whatever its state (never-run first, in bank order), and the chief is
   offered only the least recently run part of that list.
B. Keep "unused" as it is, but a prompt whose latest matchup was returned is skipped while any
   other unused prompt exists, and when only returned prompts remain the bank starts over.
C. Count a returned matchup as a use (the prompt had its day), so the bank starts over normally;
   a prompt returned k times in a row is dropped from the offer until the operator edits the bank.
D. Leave the rule; rely on the operator to see repeated `returned` notes in `newsroom-status`
   and edit the bank.

## Questions (answer each in your own words)

1. Where would you expect the weakness of each option to be, in a bank of 6 and in a bank of 60?
   My own guess is that the hard case is a tiny bank where most prompts get returned; say plainly
   if that guess is wrong.
2. Is there an option neither this file nor I have named?
3. Is "which prompts are unused" even the right thing to compute, or should the rule be stated
   some other way (for example purely as an ordering)?
4. Which option best meets the success criterion with the least new state and the least that can
   go wrong unattended? If you cannot tell from the code, say so rather than constructing a story.

## Reply contract

Keep your chat reply to at most 6000 characters. Write the complete analysis to
`.clavity/scratch/n1-prompt-rotation/agy-analysis.md` - writing that one file is the only
exception to "do not create any file". Any throwaway program you run goes under
`${TMPDIR:-/tmp}/agy-n1-prompt-rotation/`, never inside the repository.

Seats: Axiom Breaker (unstated invariants), State Corruptor (stale or out-of-order state),
Literal Implementer (what an implementer would have to guess), Mechanism Gamer (a rule that
passes its test without meeting the goal). Dropped: Boundary Smuggler and Protocol Pedant (no
untrusted input or wire format is involved in this choice). Each seat answers under its own
heading; a seat with nothing new writes "no new findings".

Immediately before your terminal verdict, quote verbatim the last line of this file that carries
at least 8 letters or digits. Quote it exactly.

Put nothing after the terminal token. It must be the LAST thing in your reply - no summary, no
offer of next steps. Order: your report, then any `[VERIFIED: ...]` block naming the files you
read, then the quoted line, then exactly one of `[VERDICT: ALIGNED]`, `[VERDICT: NEGOTIATE - <reason>]`,
`[VERDICT: REJECTED - <reason>]`.

End of the prompt rotation fork brief 7f3a91c2.
