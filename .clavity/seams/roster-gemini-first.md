# Fork: add Gemini 3.5 Flash Lite as an eighth roster editor (agy-first, round 1)

REVIEW-ONLY. Do not edit, create, move, or delete any file, except the one analysis file
`.clavity/scratch/roster-gemini/agy-analysis.md` (and the driver's own reply file if it names one).
Do not run mutating commands. Do not call the gateway (127.0.0.1:31415). Do not commit.
You may decline or say you need more.

## Goal and success criterion
Goal: the site publishes one matchup every day with entries that differ from each other, and goes on
publishing when one provider or key fails.
Criterion: name what you would measure, over how many days, to say that this change helped or harmed.

## Read these yourself
- `config/roster.toml` (seven editors; note that the Gemma editor has "Gemini" in other_names),
  `config/newsroom.toml`, `config/interview.toml`
- `src/aiportal/newsroom.py` (choice of editors, `_rank`, stand-ins, call cap), `src/aiportal/roster.py`
  (`names`, one model per family), `src/aiportal/checks.py`, `src/aiportal/interview.py`
- `.clavity/scratch/roster-gemini/answers.jsonl`: seven real calls, one JSON object a line, all six prompts
  of the bank; full text in `text`
- `.clavity/scratch/roster-gemini/availability.md`: what was measured, and what was not

## Options (stated evenly)
A. Leave the roster at seven.
B. Add gemini-3.5-flash-lite as an eighth editor, family "Gemini", maker "Google", upstream id
   "gemini-3.5-flash-lite"; matchup_size 3 and the chiefs unchanged; interviews allowed.
C. As B, with `interviews = false` at first.
D. Replace the Gemma editor by it, so that Google has one editor.
E. Watch it for some days first (the availability poll or a repeated trial), then decide.

## Open questions - answer each in your own words
1. I suspect the weak point is availability (one quarter of an hour measured, a small daily limit), not the
   writing. Where do you think the weak point is? Say plainly if I am wrong.
2. Is there an option that this file does not name?
3. Read the seven records. Judge the writing against what a reader would want to compare. Is passing the answer
   check on six prompts the right signal for adding an editor at all? If not, what is, and what does it cost?
4. What changes elsewhere if B is done: names check, two Google editors in one matchup, length of an interview
   group, pages, tests? Give `path:line`. Where you cannot tell, say so instead of guessing.

## Seats
Answer under these headings: Axiom Breaker, Cascade Analyst, Blindspot Auditor, Literal Implementer (the exact
roster entry). A seat with nothing new writes "no new findings". Dropped: State Corruptor and Mechanism Gamer
(no schema or gate changes).

## Reply contract
Keep your chat reply to at most 6000 characters. Write the complete analysis to
`.clavity/scratch/roster-gemini/agy-analysis.md`. The chat reply carries one line per seat, your recommended
option, the answers to the four questions in short, then the echo, then the terminal token.
Immediately before your terminal verdict, quote verbatim the last line of this file that carries at least 8
letters or digits. Quote it exactly.
Put nothing after the terminal token, which is one of [VERDICT: ALIGNED], [VERDICT: NEGOTIATE - <reason>],
[VERDICT: REJECTED - <reason>]. ALIGNED here means: you recommend option B as written.
End of seam roster-gemini-first round 1.
