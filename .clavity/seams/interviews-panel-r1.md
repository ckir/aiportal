# Panel review, round 1: the interviews design

REVIEW-ONLY. Do not edit, create, move, or delete any file. Do not run mutating commands. Respond
with analysis only. The one exception: write your complete analysis to
`.clavity/scratch/interviews-panel/agy-r1.md`. Anything you must run goes in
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

Seats, each under its own heading in the analysis file. A seat with nothing new writes "no new
findings"; do not pad.
- Axiom Breaker: contradictions, unstated assumptions, rules that fail on first real use
  (section 6.2's "owes" rule in particular: walk it with a changing roster and failed tries).
- Cascade Analyst: failure paths that are unhandled or that leave an interview open for ever.
- State Corruptor: a killed run, the deadline, withdrawal, the week boundary and time zone.
- Boundary Smuggler: model text in pages and the feed; a chat history built from model text
  (can an earlier answer steer a later call, and does it matter?); the Greek text.
- Protocol Pedant: the question file's shape, ids, the stored wording, the tables.
- Literal Implementer: anything a planner would have to guess. List each as a question.
- Blindspot Auditor: what the owner cannot see or undo.
- Translator (bespoke): compare the appendix's English with the Greek in `Questions.txt`,
  question by question; report any that changes the meaning, drops a nuance or reads unnaturally.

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
