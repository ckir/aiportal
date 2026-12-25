# Panel round 1: plan I2 (interviews shown on the front desk)

REVIEW-ONLY. Do not edit, create, move, or delete any file, with one exception: your analysis file
`.clavity/scratch/i2-plan-panel/agy-r1.md`. Do not run mutating commands (no git commit, no
checkout, no uv add). Do not call the gateway (127.0.0.1:31415) or any network address. Do not
read or touch `~/.local/share/aiportal`, `~/.config/aiportal` or `~/.local/share/aiportal-runtime`.
You may decline or say you need more. If you want to run a throwaway program to measure
something, write it under `${TMPDIR:-/tmp}/agy-i2-plan-panel/`, never inside the repository.

Artifact: `docs/superpowers/plans/2026-12-25-aiportal-i2-interview-pages.md` at commit `bb24f09`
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

## Panel protocol

Persona: relentless-adversarial-auditor. Seats, each under its own heading in its own voice, each
hunting its own defect-class:

- Axiom Breaker: contradictions between the plan, the design and the code; unstated invariants.
- Cascade Analyst: failure paths the plan leaves unhandled (database missing or locked mid-page,
  a row changing between statements).
- Literal Implementer: every step an executor would have to guess at; every test in the plan
  checked line by line against the schema's constraints and unique indexes (`db.py:128-168`),
  the fixtures, and the existing helpers it imports.
- Protocol Pedant: the feed (order, identifiers, dates, what XML forbids) and the exact markup
  the tests pin.
- Boundary Smuggler: stored text reaching HTML and XML; the odd addresses in Review Focus item 5.
- Mechanism Gamer: a test that would stay green with the visibility rule missing on one surface.

A seat with nothing new writes "no new findings"; no padding. Severity floor: correctness,
safety, contract or completeness only; no style. List the top one or two things you set aside
below that floor.

Every finding cites `path:line` in the plan and, where it is a claim about code, in the code.

## Open questions (answer in your own words)

1. Which single test in the plan is most likely to fail for a reason other than the behaviour it
   names, and why?
2. Is there a surface on which a withdrawn, open or failed interview could still leak that the
   plan's tests would not catch?
3. Is anything in the plan's task order or file allowlists unworkable for an executor who sees
   one task at a time?
4. What did you not read or not check? Say so plainly.

## Reply contract

Keep your chat reply to at most 6000 characters. Write the complete analysis (every seat's prose, every
finding in full) to `.clavity/scratch/i2-plan-panel/agy-r1.md` - writing that one file is the only exception to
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
