# Capstone: writers by rest and fewest meetings (agy-capstone, round 1)

REVIEW-ONLY. The code is a separate clone: `/tmp/agy-writer-rotation` (branch writer-rotation, HEAD 33266a1). Read there and
nowhere else, with `git -C /tmp/agy-writer-rotation` for diff, show, log and grep only. No checkout, switch, reset, stash or
commit anywhere; no git command in the owner's repository; do not run the test suite; do not call the gateway. Small calculations
of your own go to `/tmp/agy-writer-sim/`. Write only your analysis:
`/home/user/Development/Python/aiportal/.clavity/scratch/writer-rotation/agy-r1.md` (and the driver's own reply file if named).
You may decline or say you need more.

## Range
`34389bd..33266a1`: `src/aiportal/chief.py`, `src/aiportal/newsroom.py`, their tests, README, design 4, 5 and 6.5, `site/index.html`,
a comment in `config/newsroom.toml`. Code outside the diff counts where the change reaches it (`_work`, `settle`, `close_interrupted`,
`appoint_standby`, `cli.py` newsroom-status, `interview.py`).

## What the owner decided (not to be reopened)
Plain code picks: the longest-rested writer first, then those it has met least, last edition's writers sitting out; a turn is being
asked. The chief is asked once an edition, only for new prompts; no answer changes nothing for the edition.

## My choices, open to attack
- The edition row is written BEFORE the chief is asked; an unreachable chief no longer cancels the edition, and leaves no note.
- "Sit out" is the last `size` by turn (`len(rested) - size - len(picked)`, at least 1), not a query for the last edition.
- "Met" counts entries of published matchups only. A failed last answer matters for standbys (`_rank`), not for `pick_writers`.
- `planned_by` is now always 'rotation' (the column is NOT NULL; no schema change).

## Seats
State Corruptor (a kill or a closed gateway at each step of start_edition; the next firing), Cascade Analyst (few on duty, many
failures, roster changes, the live database: three editions, gpt-oss-120b in each), Axiom Breaker (does the code do what design 6.5
says, for every number on duty from 2 to 9 and size 2 to 4?), Mechanism Gamer (tests that pass without asserting), Protocol Pedant
(chief message, JSON, status output). A seat with nothing new writes "no new findings". Dropped: Boundary Smuggler.

## Open questions - answer each in your own words
1. I think the weakest spot is the bench formula when standbys were used or few are on duty. Where do you think it is?
2. What will the first ten live editions look like, and is there one that would surprise the owner?
3. Is there a sentence in README, design or site that the code does not keep?
4. What did you read least, or cannot explain?

## Do not raise again (measured)
18 mutants of the new code turn tests red (order, bench size, published only, families, standby turn, failed turn, cap, wiring).
Three real calls to each live chief with the new message: 6 of 6 usable, five suggestions each. The page shuffles the answers while
voting is open. The stored prompt suggestions have no command that lists them (known; before this change too).

## Severity
critical: a wrong or lost edition, or a secret shown; high: an edition is not made or the rotation is broken in a likely state;
medium: a rare reachable state or a false statement to readers; low: text. Contrived edges are not findings; list the top one or
two you discarded.

## Reply contract
At most 6000 characters in chat; the complete analysis goes to the analysis file. Order: one line a seat, the four answers, the
discarded items, one fenced `json` block (an array, one row a finding, [] if none; only the keys seat, id, file, line, quoted_line,
claim-type, evidence, trigger, severity, detail; `quoted_line` verbatim; `trigger` a falsifiable prediction), a [VERIFIED: files you
read] line. Then, immediately before the terminal verdict, quote verbatim the last line of this file that carries at least 8 letters
or digits. Nothing after the terminal token: [VERDICT: ALIGNED], [VERDICT: NEGOTIATE - <reason>] or [VERDICT: REJECTED - <reason>].
End of seam writer-rotation-capstone round 1 range 34389bd..33266a1.
