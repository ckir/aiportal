# Panel review, round 3: plan I1 (interviews, the newsroom side)

REVIEW-ONLY. Do not edit, create, move, or delete any file. Do not run mutating commands. Respond
with analysis only. The one exception: write your complete analysis to
`.clavity/scratch/i1-plan-panel/agy-r3.md`. Anything you must run goes in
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

The artifact changed since round 2: read it again in full. This round, open the TEST files
(`tests/test_db.py`, `tests/test_cli.py`, `tests/test_newsroom.py`, `tests/test_settings.py`,
`tests/test_roster.py`, `tests/test_frontdesk_*.py`, `tests/frontdesk_data.py`,
`tests/conftest.py`) and list them in your VERIFIED block.

Seats, each under its own heading in the analysis file. A seat with nothing new writes "no new
findings"; do not pad.
- Activation Auditor (new this round): the six new commands and their arguments in `main`
  (`src/aiportal/cli.py`), the unit file, the environment variable; anything that would not fire
  or would fire wrongly.
- Break-the-suite Auditor (bespoke): for each task 1 to 8 in order, which EXISTING test would
  fail after that task's change, and is that test's file in that task's Files list? Name file
  and line for each miss.
- Axiom Breaker: the rule for passing a group (Task 5, rule 4) with every model switched off,
  with one model without upstream ids, and with a roster that changes between weeks.
- Mechanism Gamer: any new test in Tasks 5 to 8 that would pass with its behaviour missing.

Already folded, do not re-raise: a bad interview file no longer stops the firing; Task 5's file
list names the moved test helpers; line citations corrected; the messages at tests/test_db.py
216, 314, 439, 460 and tests/test_cli.py 509 are named; the Task 4 English check compares whole
lines; status says when interviews are switched off; the rollout upgrades the database before
the front desk starts; no group is passed while no model is eligible; tests/test_newsroom.py
lines 803, 946, 1007, 1014 and the full-output status tests are named.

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
