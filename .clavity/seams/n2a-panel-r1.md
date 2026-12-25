# Panel review, round 1: plan N2a

REVIEW-ONLY. Do not edit, create, move, or delete any file. Do not run mutating commands. Respond
with analysis only. The one exception: write your complete analysis to
`.clavity/scratch/n2a-panel/agy-r1.md`. Anything you must run to measure goes in
`${TMPDIR:-/tmp}/agy-n2a/`, outside the repository. No network call, no model-gateway call. You
may decline or say you need more.

Artifact: `docs/superpowers/plans/2026-12-25-aiportal-n2a-news-newsroom.md` in
/home/user/Development/Python/aiportal (branch `n2-news-path`). Review ONLY this artifact. Read
the code it cites to check its claims (`src/aiportal/db.py`, `newsroom.py`, `fetch.py`,
`checker.py`, `checks.py`, `roster.py`, `newsroom_config.py`, `settings.py`, `cli.py`, `trial.py`,
`tests/conftest.py`, `tests/data/`, `config/`) and the design it implements
(`docs/superpowers/specs/2026-12-22-aiportal-design.md` sections 6.2 to 6.4, 6.6). No wider
discovery.

Stance: relentless adversarial auditor of a plan about to be executed by implementers who see
one task at a time.

Seats, each under its own heading in the analysis file, each hunting its own class of defect. A
seat with nothing new writes "no new findings"; do not pad.
- Axiom Breaker: contradictions, unstated assumptions, decisions that fail on first real use.
- Cascade Analyst: failure paths that are unhandled, silent, or that stop editions from closing.
- State Corruptor: a killed run, two firings, stale state, out-of-order steps in Task 7.
- Boundary Smuggler: untrusted feed, page and model text; the fetch rules; the quoted verdict.
- Resource Vampire: calls against the cap, fetch time within a firing, database growth.
- Protocol Pedant: the schema and its upgrade, the answer forms, the printed lines.
- Literal Implementer: any step where an implementer must guess, or where the plan cites code
  that is not as the plan says (give `path:line` for what you found).
- Mechanism Gamer: gates and tests that can pass without the behaviour being right (Task 5
  Step 6's gate in particular).

Already folded, do not re-raise:
- An unexpected exception in gathering closes news with a note instead of blocking the edition.
- Past the deadline, news is closed whatever its state.
- The printed run line gains `stories=` and existing tests of that line are updated.
- The owner ruled: two plans; minimal withdrawal before news is shown (plan N2b); two single
  stories and no news matchup; one checker decides; a fault must quote; makers' and research
  feeds only. Challenge one of these only for a correctness or safety reason.

For each finding give: the seat, the plan line or task, the `path:line` of any code fact it rests
on, what goes wrong concretely, and severity (blocks execution / wrong behaviour / minor).
Apply a floor: no style points.

Keep your chat reply to at most 6000 characters: one line per seat, then the findings as a
numbered list (one or two lines each, most severe first), then a `[VERIFIED: <files you read>]`
block. Write the complete analysis to the reply file named above.
Immediately before your terminal verdict, quote verbatim the last line of the artifact that
carries at least 8 letters or digits. Quote it exactly.
End the round with one closing line that starts with `PANEL VERDICT:` followed by the round's
outcome, for example `PANEL VERDICT: FINDINGS-3` or `PANEL VERDICT: CLEAN`. That line is the
terminal token: put nothing after it.
