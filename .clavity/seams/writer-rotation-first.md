# Fork: a rotation for the writers of the daily matchup (agy-first, round 1)

REVIEW-ONLY. Read the code in a separate clone, `/tmp/agy-writer-rotation` (HEAD 34389bd), with `git -C /tmp/agy-writer-rotation`
for diff, show, log and grep only. No checkout, switch, reset, stash or commit anywhere; no git command in the owner's
repository; no tests; do not call the gateway. Small calculations of your own (a simulation, say) go to `/tmp/agy-writer-sim/`. Write
only your analysis: `/home/user/Development/Python/aiportal/.clavity/scratch/writer-rotation/agy-analysis.md` (and the driver's own
reply file if it names one). You may decline or say you need more.

## Goal
The owner asked for "the same rotation for the writers": since today plain code takes the longest-rested prompt; now no
writer should keep appearing while others wait. Readers vote blind among the answers of a matchup, and those votes rate the models.

Criteria to answer for each option, for 8 writers and 3 places: the smallest and largest number of editions between two turns of
one writer; how many of the 28 pairs of writers ever meet; what happens to both when one writer is unavailable for a week,
fails at every call, or joins the roster; whether an edition is still published as surely as today.

## Facts
- Three editions so far: gpt-oss-120b wrote in all three, lfm3-1.7b in two, four others in one each. The chief was gpt-oss-120b each time.
- In six trial calls today with the present message, both chiefs always picked gpt-oss-120b; gemini-3.5-flash-lite five times.
- The chief also suggests prompts; seven are stored, none taken into the bank yet.

## Read these yourself
- `src/aiportal/newsroom.py`: `_rank`, `eligible_editors`, `start_edition`, `commission`, `appoint_standby`, `settle`, `_fill_slots`
- `src/aiportal/chief.py`; `src/aiportal/interview.py` `_longest_ago`; `src/aiportal/frontdesk/rating.py`
- `config/roster.toml` (one model per family; two makers' models are both Google), `config/newsroom.toml`
- design `docs/superpowers/specs/2026-12-22-aiportal-design.md`, step 4 and 5 of the edition, and 6.5; tests of the order in `tests/test_newsroom.py`

## Options
A. Plain code takes the three longest-rested writers (never assigned first); the chief only suggests prompts.
B. As A, but there is no chief call any more.
C. The chief picks from a short list of the longest-rested (five of eight, say).
D. Plain code gives the first place to the longest-rested; the chief picks the other two.
E. Plain code takes the longest-rested first, then fills the other places with writers it has met least often.

## Open questions - answer each in your own words
1. Which option, or one not named here, would you build, and where is it weakest? What would change your mind?
2. What should count as a turn: being assigned, having answered, or being published? What does each do to a writer that
   fails every time, and to one that stood in for another?
3. How should a stand-in be chosen then: as now (`_rank`: recent success first) or by rest? Trace a day on which two of three fail.
4. Is even turn-taking the right aim for a site whose votes rate the models? If you would aim at something else, say what.
"Cannot tell" is a correct answer.

## Seats
Axiom Breaker, State Corruptor, Cascade Analyst, Statistician (bespoke: what the votes can show under each option), Literal
Implementer (exactly which functions, tests and sentences change under your choice). One with nothing new writes "no new findings".

## Reply contract
At most 6000 characters in chat; the complete analysis goes to the analysis file. Immediately before your terminal verdict, quote
verbatim the last line of this file that carries at least 8 letters or digits. Nothing after the terminal token, which is one of
[VERDICT: ALIGNED] (A as written), [VERDICT: NEGOTIATE - <the option you recommend and why>], [VERDICT: REJECTED - <reason>].
End of seam writer-rotation-first round 1.
