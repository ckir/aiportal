# Panel review, round 1: plan F (front desk)

REVIEW-ONLY. Do not edit, create, move, or delete any file, except the one reply file named in the
message that sent you here. Do not run mutating commands. Do not call the gateway (127.0.0.1:31415).
Do not open `~/.local/share/aiportal/` for writing. Any throwaway program you run to measure
something lives under `${TMPDIR:-/tmp}/agy-f-plan-panel/`, never in the repository. You may decline.

## Artifact
`docs/superpowers/plans/2026-12-25-aiportal-f-front-desk.md` at commit 406e8b9, branch `f-front-desk`.
Review ONLY this plan. Read alongside it, as given context you assume correct:
- the spec, `docs/superpowers/specs/2026-12-22-aiportal-design.md` sections 6.1, 6.7-6.11, 7, 8;
- the code the plan modifies or cites: `src/aiportal/db.py`, `src/aiportal/newsroom.py` (`settle`),
  `src/aiportal/newsroom_config.py`, `src/aiportal/settings.py`, `src/aiportal/cli.py`,
  `src/aiportal/roster.py`, `tests/conftest.py`, `tests/test_db.py`, `tests/test_newsroom.py`.
No wider discovery.

The plan will be executed task by task by implementers who each see only their own task plus the
header sections, with tests written first. A defect in the plan becomes a defect in the code or a
stalled implementer.

## Panel protocol (complete; do not rely on any earlier round)
Stance: relentless adversarial auditor of a plan still under construction.
Seats this round, each under its own heading, in its own voice, each hunting a different class:
- Axiom Breaker - contradictory constraints, unstated assumptions, decisions that fail on first use.
- Cascade Analyst - unhandled failure paths, silent drops, errors that compound.
- State Corruptor - races, staleness, idempotency, out-of-order events (two writers on one SQLite
  file; reader cookie and reaction rows; the schema upgrade).
- Boundary Smuggler - trust bypass, injection, spoofing (form token, cookie, Origin, address,
  model-written text in HTML and RSS).
- Protocol Pedant - schema and contract mismatch between tasks: signatures, column names, SQL,
  status codes, exact strings, test expectations that the stated rules cannot produce.
- Literal Implementer - steps an implementer would have to guess at; tests whose assertions are
  not determined; citations of code that does not exist as described.
Seats held back for a later round: Resource Vampire, Mechanism Gamer, Blindspot Auditor,
Dependency Cynic, Activation Auditor.

Rules:
- Every finding cites the plan's task and quoted text, and where it concerns existing code, a
  `path:line` you read. A claim about how SQLite, Flask, Werkzeug, Jinja2 or itsdangerous behaves
  that you did not measure or read in source must be labelled HYPOTHESIS.
- Give each finding: what breaks, the concrete input or sequence that breaks it, and severity
  (BLOCKING: an implementer cannot proceed or the built code violates the spec; MATERIAL: wrong
  behaviour a reader or operator would meet; MINOR). No style notes.
- A seat with nothing new writes exactly "no new findings". Do not pad.
- Also say, per seat, what you did NOT examine.
- Already-folded ledger (do not re-raise): none; this is round 1.

End the round with one closing line that starts with `PANEL VERDICT:` followed by the outcome, for
example `PANEL VERDICT: FINDINGS-3` or `PANEL VERDICT: CLEAN`. That line is the terminal token:
nothing comes after it.
End of seam f-plan-panel round 1.
