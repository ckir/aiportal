# Fork: extend the roster now that OVH answers (agy-first, round 1)

REVIEW-ONLY. Do not edit, create, move, or delete any file, except the one reply file
`.clavity/scratch/roster-extend/agy-analysis.md`. Do not run mutating commands. Do not call the
gateway (127.0.0.1:31415) - only the controller makes real calls. You may decline or say you need more.

## Goal and success criterion
Goal: a roster and newsroom settings that publish one matchup every day, with entries that differ
from each other, and that keep publishing when one provider or key fails.
Checkable criterion: name what you would measure, over how many days, to call a roster "good".

## State at HEAD b56419b (read these yourself)
- `config/roster.toml` - three editors: gpt-oss-120b, nemotron-3.5-super-vl, lfm3-1.7b.
- `config/newsroom.toml` - matchup_size 3, chiefs gpt-oss-120b then nemotron-3.5-super-vl,
  max_calls_per_edition 16.
- `src/aiportal/newsroom.py` - how editors are picked (`_rank`), the publish rule (at least two
  entries of different families), the call cap.
- `src/aiportal/roster.py` - one model per family; duplicate family refused.
- The timer now runs from a frozen checkout at b56419b every 15 minutes. Edition 1 published
  2026-12-24T23:12Z with three entries that said much the same thing.

## New measurement (2026-12-25T01:37Z)
`~/.local/share/aiportal/roster-sweep-answers-20261225T013747Z.jsonl` - one real newsroom answer per
model, prompt `meet-a-person`, full text in field `text`. All nine: outcome answered, check_codes [].
Routes: ovh for mistral-small-3.2-24b, gemma-4-26b-a4b, qwen3.6-35b-a3b, qwen3.6-27b, qwen2.5-vl-72b,
laguna-xs-2.1, olala-v1.0-mini-7a1b, nemotron3-nano-30b; groq for qwen3.8-27b.
Earlier files in the same directory (`roster-sweep-20261224T222926Z.jsonl`,
`roster-sweep-answers-20261224T22*.jsonl`, `...233151Z.jsonl`) show the same OVH routes rate_limited
or forbidden before the owner replaced the key. The sweep also lists `poolside-laguna-xs-2.1` served
by nvidia. There is one OVH key in the gateway.
Read the nine texts and judge their quality yourself; do not rely on any summary.

## Options (stated evenly)
A. Leave the roster at three. Re-test the OVH routes for some days first.
B. Add some or all of the families that now answer (Mistral, Gemma, Qwen, Laguna, Olala), keep
   matchup_size 3, so the editor-in-chief or `_rank` chooses three from a larger bench.
C. Add families and raise matchup_size (4, or more).
D. Add families but require each added model to have a non-OVH route, or cap how many roster
   models depend on one provider.
Sub-questions under B/C/D: which model stands for Qwen; whether a third chief is named; whether
nemotron-3.5-super-vl is swapped; what happens to the poll's frozen roster.

## Open questions - answer each in your own words
1. Which option, with exactly which model ids, matchup_size and chiefs? Give `path:line` or a jsonl
   record for each factual claim, and say what would change your mind.
2. Is there a disposition this file does not name?
3. Is "one answer on one prompt passed the checks" the right signal for adding an editor at all? If
   not, what is, and what does it cost?
4. Which of the nine answers would you refuse to publish under a byline, and why? If you cannot tell
   whether a named person or fact in an answer is real, say so plainly instead of guessing.

## Reply contract
Keep your chat reply to at most 6000 characters. Write the complete analysis to
`.clavity/scratch/roster-extend/agy-analysis.md` - writing that one file is the only exception to
"do not create any file" - and let the chat reply carry a compact summary, then the echo, then the
terminal token.
Immediately before your terminal verdict, quote verbatim the last line of this file that carries at
least 8 letters or digits. Quote it exactly.
Put nothing after the terminal token. It must be the LAST thing in your reply.
End of seam roster-extend-first round 1.
