# Panel round 2: plan I2 (interviews shown on the front desk)

REVIEW-ONLY. Do not edit, create, move, or delete any file, with one exception: your analysis file
`.clavity/scratch/i2-plan-panel/agy-r2.md`. Do not run mutating commands (no git commit, no
checkout, no uv add). Do not call the gateway (127.0.0.1:31415) or any network address. Do not
read or touch `~/.local/share/aiportal`, `~/.config/aiportal` or `~/.local/share/aiportal-runtime`.
You may decline or say you need more. If you want to run a throwaway program to measure
something, write it under `${TMPDIR:-/tmp}/agy-i2-plan-panel/`, never inside the repository.

Artifact: `docs/superpowers/plans/2026-12-25-aiportal-i2-interview-pages.md` at commit `b6744fd`
(repository `/home/user/Development/Python/aiportal`, branch `i2-interview-pages`).

Scope: review ONLY this plan, against the design
(`docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md`, sections 6.5 to 6.7) and the
code and tests it cites (`src/aiportal/frontdesk/`, `src/aiportal/db.py` lines 128-168 and
372-392, `tests/frontdesk_data.py`, `tests/test_frontdesk_matchup.py` lines 1-110,
`tests/test_frontdesk_pages.py`). Assume the rest of the codebase is correct. No global discovery.

The plan will be executed by agents who see one task at a time and are given the tests as
written. So a test in the plan that cannot pass against the schema or fixtures as they are, or
that passes without the behaviour it names, is a defect of the plan.

Decisions already ruled by the owner (plan section "Decisions made here", items 1 to 4) are not
open, unless you find a correctness or safety reason; say so plainly if you do.

## Already folded - do NOT re-raise

- Round 1, F1: escaping of stored interview names on `/` and `/models/<id>` was untested; a test was added to Task 3.
- Round 1, F2: `interviews_of`, the profile, the home page and the feed were not tested against open and failed interviews; tests were added to Tasks 1 and 3.
- Round 1, F3: `load_interview` now runs `BEGIN` outside the `try` whose `finally` rolls back.
- Round 1, below floor: the citation `db.py:146-148` was corrected; the import note of Task 2 was completed.
- Round 1, stood down (see the plan's "Stand-downs"): the snapshot test pins the exact statements `BEGIN` and `ROLLBACK`.

## Panel protocol

Persona: relentless-adversarial-auditor. Seats, each under its own heading in its own voice, each
hunting its own defect-class:

- Axiom Breaker: contradictions between the plan, the design and the code; unstated invariants.
- Cascade Analyst: failure paths the plan leaves unhandled.
- State Corruptor (new this round): a row changing between two statements of one request, on every
  page the plan touches; what the newsroom writing at the same moment does to a page.
- Blindspot Auditor (new this round): what the owner would misread or could not find out when
  operating this (the rollout paragraph, Task 5, what a page says when there is nothing).
- Resource Vampire (new this round): reads without a limit, work per request that grows with the
  number of interviews or answers.
- Literal Implementer: the tests ADDED in round 1 checked line by line against the schema's
  constraints and unique indexes (`db.py:128-168`) and the fixtures; and whether the fixes of
  round 1 are complete or left an adjacent edge.

A seat with nothing new writes "no new findings"; no padding. Severity floor: correctness,
safety, contract or completeness only; no style. List the top one or two things you set aside
below that floor.

Every finding cites `path:line` in the plan and, where it is a claim about code, in the code.

## Open questions (answer in your own words)

1. Did folding round 1 introduce a test that cannot pass, or that contradicts another test in the plan?
2. Which requirement of the design's sections 6.5 and 6.6 has no test in the plan?
3. Is there anything in this plan that the next plan (the site goes public behind a proxy under
   a real address) would be forced to undo?
4. What did you not read or not check? Say so plainly.

## Reply contract


Keep your chat reply to at most 6000 characters. Write the complete analysis (every seat's prose, every
finding in full) to `.clavity/scratch/i2-plan-panel/agy-r2.md` - writing that one file is the only exception to
"do not create any file" - and let the chat reply carry only a one-line summary per seat, then a numbered
list of findings (one or two lines each, with severity and citation), then your answers to the four
questions in brief, then the echo, then the terminal token. If the driver also asks you to copy your reply
verbatim into its own reply file, that file holds this compact chat reply; the analysis file is a separate one.

Immediately before your terminal verdict, quote verbatim the last line of
`docs/superpowers/plans/2026-12-25-aiportal-i2-interview-pages.md` that carries at least 8 letters
or digits. Quote it exactly.

End the round with one closing line that starts with `PANEL VERDICT:` followed by the round's
outcome, for example `PANEL VERDICT: FINDINGS-3` or `PANEL VERDICT: CLEAN`. That line is the
terminal token: nothing comes after it. Put nothing after the terminal token - no summary, no
"standing by", no offer of next steps.
