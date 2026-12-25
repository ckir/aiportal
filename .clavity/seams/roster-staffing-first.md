# Fork: the roster cannot staff the newsroom - what to do before plan N1

REVIEW-ONLY. Do not edit, create, move, or delete any file. Do not run mutating commands.
Do not redirect output into the repository. Respond with analysis only. The one exception is the
analysis file named below. You may decline, or say you need more; you must not act.
Do NOT call the gateway at 127.0.0.1:31415 and do not read anything under /opt/FreeLLMAPI or the
owner's key files. If a measurement would settle something, name the command and the driver will
run it and paste the result back.

This brief stands alone; assume no earlier conversation.

## The project in four lines

aiportal is a public web portal whose articles are written by AI models reached through a local
gateway (FreeLLMAPI) that fans out to free tiers of several providers. The owner keeps a roster of
nine models, one per family. The next piece of work, plan N1, is the "newsroom" for prompt
matchups: two different roster models answer the same prompt and readers vote blind. Later, a news
path needs a writer plus a DIFFERENT model as checker for every piece.

## Read these (and only these)

- docs/measurements/2026-12-24-availability.md  (the new measurement - read all of it)
- docs/superpowers/specs/2026-12-22-aiportal-design.md  sections 3, 5, 6.4, 6.6, 9 and 10
- docs/measurements/2026-12-23-s0-trial.md  (who wrote and checked in the trial)
- config/roster.toml

## The measured problem

Over 39.5 hours and 80 half-hourly ticks, two of the nine roster models ever answered, and for the
last 19.5 hours only one did. The availability file gives the per-model counts and the three
different causes it found. The gateway's "ready" flag did not predict an answer.

## Goal and success criterion

Goal: decide what must be true, and what must be done, BEFORE plan N1 is written, so that N1 is
not planned against a roster that cannot staff a single matchup.
A good answer names (a) the smallest set of actions that would let the owner know within a few
days whether a free-only roster can staff the site at all, (b) what N1 should assume meanwhile,
and (c) what evidence would make you change your mind.

## Directions on the table (unranked; none is the driver's or the document's own)

- Repair first: the owner fixes or removes the failing OpenRouter keys in the gateway, the poll
  keeps running, decide after another day of data.
- Re-pick the roster from measurement: ask every model the gateway lists as ready (about 123) one
  short question, a few times over a day, and build the roster from those that answer, still one
  per family.
- Change what the roster promises: drop "nine models, warn under five"; N1 publishes a matchup
  whenever any two different families answer, and skips the slot otherwise.
- Relax free-only: one paid key as a floor so two writers and a checker always exist.
- Do not wait: write N1 now against the stand-in gateway, and treat staffing as a deploy-time
  question.

## Seats - answer under one heading each; "no new findings" is a correct answer

- Axiom Breaker: which decision already taken in the design silently assumes the roster answers?
- Cascade Analyst: what happens to an edition, a matchup and the 24-hour vote when the second
  writer disappears mid-way, under each direction?
- Blindspot Auditor: what would the owner not find out until the site is public?
- Mechanism Gamer: how could each direction look fine in a measurement and still fail live
  (for example a model that answers a one-line probe and fails a 700-word article)?
- Dependency Cynic: what does each direction make the project depend on that it does not control?
Dropped, with reason: State Corruptor and Protocol Pedant (no state or wire question in this fork).

## Open questions - answer each in your own words

1. My guess is that the poll's design hides the answer: each model is asked once every 4.5 hours
   and only when flagged ready, so "2 of 9" may understate or overstate what a newsroom that asks
   at its own times would get. Where do YOU think the measurement is weakest? Say plainly if my
   guess is wrong.
2. Is there a direction neither this brief nor the design has named?
3. Is "how many roster models answer" even the right thing to measure before N1, or is there a
   different quantity the plan actually depends on?
4. For Nemotron's change from answering to 404 at both providers: if you cannot explain it from
   the files, say so plainly rather than constructing a story. Do not state anything about any
   provider's free tier, quota or catalogue as fact unless a file in this repository says it;
   mark it as a guess.

## Where to write, and the form of the reply

Write your complete analysis to .clavity/scratch/roster-staffing/agy-analysis.md - the only file
you may create. Anything else written inside the repository is a breach.

Keep your chat reply to at most 6000 characters. Write the complete analysis (every seat's prose,
every finding in full) to the reply file named in this brief - writing that one file is the only
exception to "do not create any file" - and let the chat reply carry only a one-line summary per
seat, then the report blocks this contract requires, then the echo, then the terminal token. In the
ordering above, "your report" means that compact chat summary, not the full analysis. If the
required blocks cannot fit in 6000 characters, shorten each detail and drop the seat lines first:
the cap never displaces a required block, the echo or the terminal token.

The chat reply, in this order: one line per seat; your recommendation in at most ten lines, with
(a), (b) and (c) from the success criterion; a list headed CLAIMS TO CHECK of every factual claim
your recommendation rests on, each with the file and line it comes from or the word GUESS; then
the echo; then the token.

Immediately before your terminal verdict, quote verbatim the last line of this brief that carries
at least 8 letters or digits. Quote it exactly.

Put nothing after the terminal token. It must be the LAST thing in your reply - no summary, no
"standing by for your feedback", no offer of next steps. Every REQUIRED block comes immediately
BEFORE it. The token is one of: [VERDICT: ALIGNED] if you would proceed on one of the listed
directions as written; [VERDICT: NEGOTIATE - reason] if you recommend something materially
different from every listed direction.

End of the roster staffing brief, round one, written on 2026-12-24.
