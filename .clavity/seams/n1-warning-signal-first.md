# Fork: what the "too few models" warning in newsroom-status should count (agy-first)

REVIEW-ONLY. Do not edit, create, move, or delete any file other than the one reply file named
below. Do not run mutating commands. Respond with analysis only. You may decline or say you need more.
Another agent is editing src/aiportal/roster.py and tests/test_roster.py right now: read code at
commit ffb979f (`git show ffb979f:<path>`), not the working tree.

## Goal and success criterion

Goal: the owner runs `aiportal newsroom-status` and is warned when the cast of models that can
actually write has become too small to keep publishing a matchup a day with standbys to spare.
Success criterion (checkable): the warning is silent on a healthy day (a full matchup published,
every asked model answered) and present when fewer than five roster models are in fact usable;
"usable" must be something the database or the gateway's model list can show.

## What exists (read these)

- Design: docs/superpowers/specs/2026-12-22-aiportal-design.md, section 5 ("The operator is warned
  when fewer than five roster models are usable") and section 9 point 4 with its dated notes: the
  ready flag in the gateway's model list was measured to say "ready" for models that then refuse
  every call, so on 2026-12-24 the owner ruled that the warning counts models that ANSWERED in the
  last day, not the ready flag.
- Code: src/aiportal/cli.py, `_newsroom_status` and the query behind "roster answered in the last
  24 hours" (distinct roster editors with an `answer` attempt, accepted = 1, started in the last 24 h).
- config/newsroom.toml: `matchup_size = 4`, one edition a day; standbys are asked only when an editor fails.
- docs/measurements/2026-12-24-availability.md: what the nine roster models did over 39.5 hours.

## What your own round-2 finding measured

With `matchup_size = 4` and one edition a day, at most four editors get an accepted answer in any
24 hours on a day when nothing fails, so `answering < 5` is true on every healthy day and the
warning never goes away.

## Options on the table (stated evenly; none is preferred here)

A. Widen the window: count roster models with an accepted answer in the last 7 days.
B. Count by latest outcome: roster models whose most recent `answer` attempt that reached a model
   was accepted (no time window), optionally ignoring attempts older than N days.
C. Combine: usable = on duty by the ready flag now AND not failing (its most recent reached attempt,
   if any, was accepted, or it has never been asked).
D. Probe: `newsroom-status` (or the newsroom once a day) makes one short call to each roster model
   not asked in the last day, and the warning counts models that answered in the last day.
E. Keep the count as it is and change the threshold to depend on `matchup_size`.

## Questions (answer each in your own words)

1. For each option, construct from the code and the availability measurement a day on which it
   warns when it should not, and a day on which it stays silent when it should warn. My own guess
   is that any option without a probe cannot tell an idle good model from an idle dead one; say
   plainly if that guess is wrong or beside the point.
2. Is there an option neither this file nor I have named?
3. Is "fewer than five usable" even the right thing to warn on for a newsroom of four slots, or is
   another quantity (for example standbys left, or days since the last published matchup) the
   thing the owner actually needs?
4. Which option meets the success criterion with the fewest new gateway calls and the least new
   state? If you cannot tell, say so rather than constructing a story.

## Reply contract

Keep your chat reply to at most 6000 characters. Write the complete analysis to
`.clavity/scratch/n1-warning-signal/agy-analysis.md` - writing that one file is the only exception
to "do not create any file". Any throwaway program goes under `${TMPDIR:-/tmp}/agy-n1-warning-signal/`.

Seats: Axiom Breaker, Mechanism Gamer (a signal that reads healthy while the thing is broken),
Operator's Eyes (what the owner concludes from the line), Cost Accountant (free-tier calls spent).
Dropped: State Corruptor, Boundary Smuggler (no state machine or untrusted input in this choice).
Each seat under its own heading; "no new findings" rather than padding.

Immediately before your terminal verdict, quote verbatim the last line of this file that carries
at least 8 letters or digits. Quote it exactly.

Put nothing after the terminal token. Order: your report, a `[VERIFIED: ...]` block naming the
files you read, the quoted line, then exactly one of `[VERDICT: ALIGNED]`,
`[VERDICT: NEGOTIATE - <reason>]`, `[VERDICT: REJECTED - <reason>]`.

End of the warning signal fork brief b61f0d44.
