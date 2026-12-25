# Roster re-pick after the sweep (agy-first)

REVIEW-ONLY. Do not edit, create, move, or delete any file other than the one reply file named
below. Do not run mutating commands. Contact no gateway or network service. You may decline or
say you need more.

Repository: /home/user/Development/Python/aiportal, branch main, commit 28f8cf7 (plus two
uncommitted scripts under scripts/). aiportal publishes a daily "prompt matchup": several AI
models each answer the same prompt, readers vote blind, and bylines are revealed afterwards.

## Goal and success criterion

Goal: decide who is on the roster (config/roster.toml) and what config/newsroom.toml says
(`matchup_size`, `chiefs`) for the first real editions, given what the gateway's free models can
actually do today.

Success criterion (checkable): with the chosen files, `aiportal newsroom-run` fired every 15
minutes publishes a matchup with entries from at least two different families on most days of a
week, without any change to the newsroom's code, and no published entry embarrasses a public site.

## Measurements to read (do not take my word; read the files)

- Stage 1, one short question to each of the 120 models the gateway lists as ready:
  `~/.local/share/aiportal/roster-sweep-20261224T222926Z.jsonl` (one JSON line per model:
  `model_id`, `outcome`, `status_code`, `routed_via`, `fallback_trail`, `duration_s`, `text`).
- Stage 2, one real newsroom answer (the newsroom's instructions, 8000-token allowance, 180 s limit,
  its own answer check in `check_codes`; full `text` kept):
  `~/.local/share/aiportal/roster-sweep-answers-20261224T223951Z.jsonl` (17 candidates) and
  `~/.local/share/aiportal/roster-sweep-answers-20261224T224811Z.jsonl` (8 of them asked again
  about ten minutes later, 90 s apart).
- Two days of the availability poll on the old roster: docs/measurements/2026-12-24-availability.md.
- The current files: config/roster.toml (nine editors, one per family), config/newsroom.toml.
- The rules: docs/superpowers/specs/2026-12-22-aiportal-design.md sections 5, 6.5, 6.6;
  src/aiportal/newsroom.py (`eligible_editors`, `appoint_standby`, `settle`);
  src/aiportal/chief.py (`fallback_choice`); src/aiportal/roster.py (`authorship_ok`).
- The scripts that produced the data: scripts/roster_sweep.py, scripts/roster_sweep_answer.py.

Read the answer texts in the stage 2 files yourself and judge them as a reader of a public site
would; do not rely on `check_codes` alone.

## Options (stated evenly; none is my preference)

A. Roster = one model from each family that passed stage 2, nothing else. `matchup_size` stays 4.
B. As A, but `matchup_size` lowered so that at least one roster family is left as a standby.
C. As A or B, plus models that answered the short question but were rate-limited or failed in
   stage 2, kept on the roster as editors that may or may not answer on a given day.
D. Allow more than one model of the same family on the roster (the design says one per family and
   the newsroom counts distinct families when it publishes).
E. Do not launch on this pool: the owner first adds provider keys or providers to the gateway so
   that more families answer, then the sweep is repeated.
F. Launch on what passes today and repeat the sweep on a schedule, treating the roster file as
   something re-picked from measurements rather than chosen once.

## Seats (each under its own heading, in its own voice; "no new findings" rather than padding)

- Axiom Breaker: which assumption of the design (one per family, four per matchup, a chief from a
  fixed list) does this pool break, and which option hides that instead of facing it?
- Cascade Analyst: for each option, what happens on a day when one provider is down or paused?
- Mechanism Gamer: can an option meet the success criterion on paper while publishing matchups a
  reader would find worthless (two near-identical models, a tiny model's filler)?
- Blindspot Auditor: what does two runs on one evening NOT tell us that a roster decision needs?
- Operator's Eyes: what does the owner have to do by hand, and how often, under each option?
Dropped: Protocol Pedant, State Corruptor, Boundary Smuggler (no format, ordering or input
question in this fork).

## Open questions (answer each in your own words)

1. My guess is that the binding constraint is not which models are good but how few independent
   providers stand behind them, so that a "nine-family roster" can still be one provider's outage
   away from nothing. Where do YOU think the binding constraint is? Say plainly if I am wrong.
2. Is there an option that neither this brief nor I have named?
3. Is "one acceptable answer on one evening" even the right test for putting a model on a public
   roster? If not, what is, and what is the cheapest way to measure it?
4. Which of the models that passed would you NOT put in front of readers, having read their
   answers, and why? If you cannot judge a model's answer quality from one text, say so plainly.

## Reply contract

Keep your chat reply to at most 6000 characters. Write the complete analysis to
`.clavity/scratch/roster-repick/agy-analysis.md` - writing that one file is the only exception to
"do not create any file" - and let the chat reply carry a one-line summary per seat, your answers
to the four questions in brief, and your recommended roster as a list of model ids with
`matchup_size` and `chiefs`. Then a `[VERIFIED: ...]` block naming every file you actually read.

Immediately before your terminal verdict, quote verbatim the last line of this file that carries
at least 8 letters or digits. Quote it exactly.

Put nothing after the terminal token. It must be the LAST thing in your reply - no summary, no
"standing by for your feedback", no offer of next steps. Every REQUIRED block comes immediately
BEFORE it, in this order: your report, then the `[VERIFIED: ...]` block, then any closing
disclosures, then the token: exactly one of `[VERDICT: ALIGNED]`,
`[VERDICT: NEGOTIATE - <reason>]`, `[VERDICT: REJECTED - <reason>]`.

End of the roster re-pick fork brief 4e9b1c60.
