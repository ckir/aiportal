# Panel review, round 2: the interviews design

REVIEW-ONLY. Do not edit, create, move, or delete any file. Do not run mutating commands. Respond
with analysis only. The one exception: write your complete analysis to
`.clavity/scratch/interviews-panel/agy-r2.md`. Anything you must run goes in
`${TMPDIR:-/tmp}/agy-interviews/`, outside the repository. No network call, no model-gateway
call. You may decline or say you need more.

Artifact: `docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md` in
/home/user/Development/Python/aiportal (branch `n2-news-path`). It is a design document, not a
plan: a line-level plan will be written from it. Review ONLY this artifact, against the code it
must fit (`src/aiportal/newsroom.py`, `db.py`, `checks.py`, `roster.py`, `gateway.py`,
`newsroom_config.py`, `cli.py`, `frontdesk/app.py`, `frontdesk/store.py`, `frontdesk/feed.py`,
`frontdesk/templates/`), the owner's source `Questions.txt`, and the first design
(`docs/superpowers/specs/2026-12-22-aiportal-design.md`). No wider discovery.

Stance: relentless adversarial auditor of a design about to be planned.

The artifact changed since round 1: read it again in full, and this time open the code it must
fit and cite `path:line`.

Seats, each under its own heading in the analysis file. A seat with nothing new writes "no new
findings"; do not pad.
- Resource Vampire (new this round): calls, firing time, the 60-minute unit limit in
  `ops/dev/aiportal-newsroom.service`, growth of the tables.
- Mechanism Gamer (new this round): rules that can be satisfied without the intended effect
  (the "owes" and "failed try" rules, the call limit that leaves refusals out).
- Axiom Breaker: contradictions introduced by the folds below.
- State Corruptor: every state of an interview and of one answer row; name any with no way out.
- Literal Implementer: what a planner would still have to guess, as questions.

Already folded, do not re-raise: models with `interviews = false` owe nothing; a withdrawn
interview counts as published; an interrupted call counts towards the call limit only; the week
is written like `2027-W01`; q12's wording; settings live in `config/interview.toml`; an
interview's question rows are fixed at its start; groups move forward only; a week with no
ready model that owes the group is a failed try for each; one interview call per firing;
refused and unreachable calls are not counted; withdrawal takes no lock; the question page's
heading; what a feed item holds; the About page; name and maker stored with the interview.

Already settled by the owner, challenge only for correctness or safety: weekly; one model; one
group of six in order with the conversation so far; signed; same questions to the next model;
question 36 feeds suggestions; English with Greek beside; before news; a way to take a piece
down before it is shown.

For each finding give: the seat, the section, any `path:line` it rests on, what goes wrong
concretely, and severity (blocks planning / wrong behaviour / minor). No style points.

Keep your chat reply to at most 6000 characters: one line per seat, then a numbered list of
findings (most severe first, one or two lines each), then a `[VERIFIED: <files you read>]`
block. Write the complete analysis to the reply file named above.
Immediately before your terminal verdict, quote verbatim the last line of the artifact that
carries at least 8 letters or digits. Quote it exactly.
End the round with one closing line that starts with `PANEL VERDICT:` followed by the round's
outcome, for example `PANEL VERDICT: FINDINGS-3` or `PANEL VERDICT: CLEAN`. That line is the
terminal token: put nothing after it.
