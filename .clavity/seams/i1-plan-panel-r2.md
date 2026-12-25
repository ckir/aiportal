# Panel review, round 2: plan I1 (interviews, the newsroom side)

REVIEW-ONLY. Do not edit, create, move, or delete any file. Do not run mutating commands. Respond
with analysis only. The one exception: write your complete analysis to
`.clavity/scratch/i1-plan-panel/agy-r2.md`. Anything you must run goes in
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

The artifact changed since round 1: read it again in full.

Seats, each under its own heading in the analysis file. A seat with nothing new writes "no new
findings"; do not pad.
- Blindspot Auditor (new this round): what the owner cannot see, undo or diagnose - a failed
  interview, a paused feature, a bad settings file, the rollout and the way back.
- Boundary Smuggler (new this round): model text reaching a terminal, a note, a status line or a
  later prompt; the settings file as input.
- Axiom Breaker: walk one full year by hand with the frozen two-group file and three models, one
  of which is never ready; say where the plan's rules and its tests disagree.
- Cascade Analyst: the new rule for a bad or missing interview file (Task 8) and everything it
  touches; `work_interview` raising inside `run_once`.
- Literal Implementer: task order - name any step that needs something a later task produces, and
  any existing test that would fail between tasks.

Already folded, do not re-raise: a bad interview file no longer stops the firing; Task 5's file
list names the moved test helpers; line citations corrected; the messages at tests/test_db.py
216 and 314 and tests/test_cli.py 509 are named; the Task 4 English check compares whole lines.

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
