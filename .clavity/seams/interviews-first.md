# Interviews: design forks, for an independent read

REVIEW-ONLY. Do not edit, create, move, or delete any file. Do not run mutating commands. Respond
with analysis only. The one exception: write your complete analysis to
`.clavity/scratch/interviews/agy-forks.md`. Anything you must run goes in
`${TMPDIR:-/tmp}/agy-interviews/`, outside the repository. No network call, no model-gateway
call. You may decline or say you need more.

Repository: /home/user/Development/Python/aiportal, branch `n2-news-path`.

## What the owner decided (2026-12-25)

The file `Questions.txt` in the repository root (Greek; 36 questions in six groups of six, "the
questions an AI model would want a human journalist to ask it") is, in the owner's words, "the
future of this project", and it comes before news. The owner approved this shape:

- One interview a week, of one roster model.
- It answers six questions, one of the file's six groups, in order; each answer is given with
  the earlier questions and answers in front of it, so it reads as a conversation.
- Signed: published under the model's name, on its profile page.
- The following week another model gets the same six questions, so that over time a reader can
  set two models' answers to one question side by side.
- Question 36 ("What did I not ask you that I should have?"): the model's answer goes into a
  list of suggested questions for the owner to approve.
- Asked in English, with the Greek original shown beside it.
- The daily blind matchup stays as it is.

## Goal and success criterion

Goal: a reader opens an interview and finds one named AI model speaking at length, in its own
voice, to questions worth asking; and can compare models on the same question.

A good set of answers lets a design document be written from which a line-level plan follows
with no open design question.

## Read (by path)

- `Questions.txt`.
- Design: `docs/superpowers/specs/2026-12-22-aiportal-design.md` sections 1, 2, 5, 6.1 to 6.3,
  6.5 to 6.7, 6.10, 6.11.
- Code: `src/aiportal/newsroom.py`, `chief.py`, `checks.py`, `db.py`, `roster.py`, `gateway.py`,
  `newsroom_config.py`, `cli.py`, `frontdesk/app.py`, `frontdesk/store.py`,
  `frontdesk/templates/`; settings `config/newsroom.toml`, `config/roster.toml`,
  `config/prompts.toml`.
- Today's measurement of the roster: `docs/measurements/2026-12-25-n2-roster-trial.md`.
- A parked plan that also wants schema version 3:
  `docs/superpowers/plans/2026-12-25-aiportal-n2a-news-newsroom.md`.

## Forks. For each: pick one, or name another. Options are listed evenly.

**I1. How the conversation is made.** (a) six calls, one per question, each carrying the earlier
questions and the model's own earlier answers as a chat history; (b) one call that asks all six
and has the model answer in a fixed form; (c) six independent calls with no history. Consider
call count, token limits of small models, failure half-way, and what "reads as a conversation"
needs.

**I2. Failure half-way.** A model answers three questions and then is refused, times out, or
fails a check. (a) the interview waits and resumes at the next firing, up to a deadline; (b) it
is published short, saying so; (c) it is dropped and another model is asked from question one;
(d) another.

**I3. Who is interviewed, and when a group changes.** Six groups, seven models. (a) one group
runs until every roster model has answered it, then the next group; (b) each week a different
model AND a different group, cycling so every pair is eventually covered; (c) the
editor-in-chief or the owner picks; (d) another. Include: what happens when the roster changes
mid-cycle, and when a model cannot be reached in its week.

**I4. Where it lives in the machinery.** (a) part of the daily edition (the weekly interview is
one more piece of one edition a week, sharing its deadline and call cap); (b) its own schedule
and lifecycle beside editions, worked by the same timer firing; (c) a separate command and
timer. Consider `run_once`, `_may_start`, `settle` and the call cap in `src/aiportal/newsroom.py`.

**I5. Checks on an interview answer.** It is signed, so the matchup's anonymity rule does not
apply. Which checks should apply: authorship by `X-Routed-Via`, finish reason, refusal, length
bounds (what bounds?), links, naming OTHER models or makers, anything else? What is done with an
answer that fails: ask once more, or stop?

**I6. The questions' text.** The file is Greek; the owner wants them asked in English with the
Greek beside. (a) a fixed English translation kept in a config file beside the Greek, approved
by the owner once; (b) translated by a model at run time; (c) another. And: how a question is
identified so that two models' answers to "the same question" can be joined later, including
after the owner edits a question's wording.

**I7. Question 36 and suggested questions.** How should an answer to "What did I not ask you
that I should have?" become a suggestion the owner can approve: stored as the whole answer for
the owner to read; a second call asking the model to state its question in one line; another?
Where does the owner see and approve them (a command, a file)? Note the existing `suggestion`
table in `src/aiportal/db.py`.

**I8. Reading and reacting.** What a reader sees: one page per interview; a page per question
comparing models; both? Do interviews get a reaction ("appreciate"), and if so is it this work
or later? Do they enter the public feed and the model's profile?

**I9. Schema and the parked news plan.** The parked plan N2a defines schema version 3. This
work comes first. What should each do about the version number, and what in N2a must be
re-verified after this lands?

**I10. Withdrawal.** The owner earlier ruled, for news, that a minimal way to take a piece down
must exist before it is shown. A signed interview is a model speaking freely at length under
its maker's name. Does the same rule apply here, and if so is it part of this work?

## Open questions (answer in your own words)

1. My guess is that the weakest point is I1/I2 on small models: six calls with a growing history
   on free tiers, where this morning two of seven models could not finish one 4,000-token
   answer. Where do YOU think the weakest point is? Say plainly if my guess is wrong.
2. Is there a way of making interviews that neither this brief nor the owner's approved shape
   names, and that would serve the goal better? Say what it would cost the approved shape.
3. Is "the same six questions to every model" the right unit of comparison at all? What would a
   reader actually do with it?
4. If you cannot tell from the files whether something works (for example whether a model keeps
   a voice across six turns), say so plainly rather than constructing a story.

## Reply format

Seat these lenses, each under its own heading in the analysis file: Axiom Breaker, Cascade
Analyst, Literal Implementer, Blindspot Auditor, Boundary Smuggler. A seat with nothing new
writes "no new findings". Dropped on purpose: Protocol Pedant, State Corruptor, Mechanism Gamer
(no artifact with a wire contract or gate yet).

Keep your chat reply to at most 6000 characters: one line per fork with your pick, its main
reason and a `path:line` where a fact supports it; two lines per open question; then a
`[VERIFIED: <files you actually read>]` block. Write the complete analysis to
`.clavity/scratch/interviews/agy-forks.md`.
Immediately before your terminal verdict, quote verbatim the last line of this file that carries
at least 8 letters or digits. Quote it exactly.
Put nothing after the terminal token. End with exactly one of `[VERDICT: ALIGNED]` or
`[VERDICT: NEGOTIATE - <one-line reason>]`.

End of the interviews forks brief, written 2026-12-25.
