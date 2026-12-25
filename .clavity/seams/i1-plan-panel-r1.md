# Panel review, round 1: plan I1 (interviews, the newsroom side)

REVIEW-ONLY. Do not edit, create, move, or delete any file. Do not run mutating commands. Respond
with analysis only. The one exception: write your complete analysis to
`.clavity/scratch/i1-plan-panel/agy-r1.md`. Anything you must run goes in
`${TMPDIR:-/tmp}/agy-i1/`, outside the repository. No network call, no model-gateway call, and
never touch ~/.local/share/aiportal. You may decline or say you need more.

Artifact: `docs/superpowers/plans/2026-12-25-aiportal-i1-interviews-newsroom.md` in
/home/user/Development/Python/aiportal (branch `i1-interviews`). It is an implementation plan for
the spec `docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md` (sections 6.1-6.5,
6.7, 6.8, 9; section 6.6 is a later plan by the owner's ruling). Review ONLY this artifact,
against the spec and the code it cites: `src/aiportal/db.py`, `newsroom.py`, `newsroom_config.py`,
`roster.py`, `settings.py`, `cli.py`, `checks.py`, `gateway.py`, `frontdesk/store.py`,
`testing/standin.py`, `tests/conftest.py`, `tests/test_newsroom.py`, `tests/test_db.py`,
`tests/test_cli.py`, `ops/dev/aiportal-newsroom.service`. No wider discovery.

Stance: relentless adversarial auditor of a plan about to be executed by implementers who see one
task at a time.

Seats, each under its own heading in the analysis file. A seat with nothing new writes "no new
findings"; do not pad.
- Axiom Breaker: contradictions inside the plan, and between plan and spec; walk the "owes",
  "passed group" and "failed try" rules with a changing roster and a year of weeks.
- Cascade Analyst: every failure path of `work_interview` and `start_interview`; anything that
  leaves an interview open for ever, or that can stop or delay the daily matchup.
- State Corruptor: a run killed at each point; the schema constraints against every state the
  steps can write; the upgrade chain 1 -> 2 -> 3 and two processes opening at once.
- Protocol Pedant: the DDL (does each CHECK and index hold for every row the plan writes?), the
  settings file shape against `read_settings`, the command outputs.
- Literal Implementer: every cited `path:line` (open each one and say which are wrong); every
  step an implementer would have to guess; tests named but not determinable; a task that needs
  something a later task produces.
- Mechanism Gamer: tests that would pass with the behaviour missing; the Task 4 oracle check.
- Resource Vampire: calls, firing time against the unit limit, table growth.
Dropped on purpose: Boundary Smuggler beyond terminal output (no page is rendered in this plan),
Dependency Cynic (no new dependency), Activation Auditor (no hook or trigger).

Already folded, do not re-raise: a bad interview file no longer stops the firing; Task 5's file
list names the moved test helpers.

For each finding give: the seat, the task or section, the `path:line` it rests on, what goes
wrong concretely, and severity (blocks execution / wrong behaviour / minor). No style points.

Keep your chat reply to at most 6000 characters: one line per seat, then a numbered list of
findings (most severe first, one or two lines each), then a `[VERIFIED: <files you read>]`
block. Write the complete analysis to the reply file named above.
Immediately before your terminal verdict, quote verbatim the last line of the artifact that
carries at least 8 letters or digits. Quote it exactly.
End the round with one closing line that starts with `PANEL VERDICT:` followed by the round's
outcome, for example `PANEL VERDICT: FINDINGS-3` or `PANEL VERDICT: CLEAN`. That line is the
terminal token: put nothing after it.
