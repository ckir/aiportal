# Panel review, round 2: plan N2a

REVIEW-ONLY. Do not edit, create, move, or delete any file. Do not run mutating commands. Respond
with analysis only. The one exception: write your complete analysis to
`.clavity/scratch/n2a-panel/agy-r2.md`. Anything you must run to measure goes in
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
- Blindspot Auditor (new this round): what the operator cannot see or undo - the rollout in
  Task 9 Step 6, the status lines, the notes, a live database moved to version 3.
- Dependency Cynic (new this round): assumptions about the machine, the two services sharing one
  checkout, the feeds' behaviour over time, the frozen test files.
- Axiom Breaker: contradictions introduced by the folds listed below.
- State Corruptor: Task 7's rules after the folds - walk every state of a story and an article
  and name any state with no way out, or two rules that both apply.
- Literal Implementer: any step where an implementer must guess, or code cited that is not as
  the plan says (give `path:line`).
- Mechanism Gamer: tests named in the plan that could pass with the behaviour wrong.

Already folded, do not re-raise:
- `news_stories` is 1 to 6; news is turned off with an empty feed list only.
- Task 5's gate uses two articles, each planted and unplanted; a checker passes only with all four right and no other claim.
- A DOCTYPE is refused by scanning the decoded text (set aside, see the plan's Stand-downs).
- After `news_checkers_per_article` asks without a verdict the article is `unchecked` and the story `dropped` at once.
- Gathering has a wall-clock budget, `news_gather_seconds`.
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
