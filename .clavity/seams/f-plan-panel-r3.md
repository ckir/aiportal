# Panel review, round 3: plan F (front desk)

REVIEW-ONLY. Do not edit, create, move, or delete any file, except the one reply file named in the
message that sent you here. Do not run mutating commands. Do not call the gateway (127.0.0.1:31415).
Do not open `~/.local/share/aiportal/` for writing. Any throwaway program you run to measure
something lives under `${TMPDIR:-/tmp}/agy-f-plan-panel/`, never in the repository. You may decline.

## Artifact
`docs/superpowers/plans/2026-12-25-aiportal-f-front-desk.md` at the working tree's current text (the branch's HEAD), branch `f-front-desk`.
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
- Activation Auditor - routes, the command-line commands, settings keys and environment variables
  that would not fire, would fire wrongly, or collide with what exists.
- Protocol Pedant (second sitting, on the text changed since round 1) - signatures, strings and test
  expectations that no longer agree between tasks after the folds listed in the ledger.
- State Corruptor (second sitting, same reason) - the reader id carried in the form token, the
  upgrade's re-read, the limiter's lock.
Every seat in the palette has now sat at least once.

Rules:
- Every finding cites the plan's task and quoted text, and where it concerns existing code, a
  `path:line` you read. A claim about how SQLite, Flask, Werkzeug, Jinja2 or itsdangerous behaves
  that you did not measure or read in source must be labelled HYPOTHESIS.
- Give each finding: what breaks, the concrete input or sequence that breaks it, and severity
  (BLOCKING: an implementer cannot proceed or the built code violates the spec; MATERIAL: wrong
  behaviour a reader or operator would meet; MINOR). No style notes.
- A seat with nothing new writes exactly "no new findings". Do not pad.
- Also say, per seat, what you did NOT examine.
- Already-folded ledger (do not re-raise):
  1. Task 1 names the two newsroom tests that the one-entry-per-family index breaks and says what
     becomes of each.
  2. Task 2 makes the newsroom test helper `add_matchup` write the salt and width.
  3. The upgrade re-reads the version inside its transaction, so two upgraders both succeed.
  4. The form token carries a reader id used when there is no cookie; a double click is one reader.
  5. Any database error during a vote gives the 503 "could not be saved" page.
  6. The reliability test puts the cancelled assignment on a fourth editor.
  7. The vote-after-closing test fetches its form at T0 + 23h.
  8. Tampering in tests changes a middle character.
  9. The matchup page shows the prompt and date; Home rows show dates.
  10. The rate limiter is keyed by the /24 network, drops idle keys, and is locked.
  11. The feed holds the 50 newest matchups.
  12. Token payloads are signed, not encrypted (accepted: they hold nothing secret).
  13. `list_matchups` reads no entry text; `closed_entries_of` serves the profile page.
  14. Every 503 writes one log line with method, path and error, never the address.

End the round with one closing line that starts with `PANEL VERDICT:` followed by the outcome, for
example `PANEL VERDICT: FINDINGS-3` or `PANEL VERDICT: CLEAN`. That line is the terminal token:
nothing comes after it.
End of seam f-plan-panel round 3.
