# N1 plan - panel round 1 (review peer)

REVIEW-ONLY. Do not edit, create, move, or delete any file. Do not run mutating commands. Do not
redirect output into the repository. Respond with analysis only. The one exception is the analysis
file named below. You may decline, or say you need more; you must not act. Do NOT call the gateway
at 127.0.0.1:31415. If a measurement would settle something, name the command and the driver will
run it; or run a throwaway program under /tmp/agy-n1-plan-panel/ (never inside the repository).

This brief stands alone; assume no earlier conversation.

## What to review

The artifact, and ONLY this artifact:
  /home/user/Development/Python/aiportal/docs/superpowers/plans/2026-12-24-aiportal-n1-prompt-matchup-newsroom.md
(branch n1-prompt-matchup-newsroom, commit 605e57c). It is an implementation plan that subagents
will execute task by task, each seeing only its own task.

To judge it you may read, and only read:
- the design it implements: docs/superpowers/specs/2026-12-22-aiportal-design.md (sections 5, 6.1-6.3, 6.5-6.8, 6.11)
- the existing code it builds on: src/aiportal/settings.py, roster.py, gateway.py, checks.py,
  checker.py, cli.py, testing/standin.py; tests/conftest.py, tests/test_cli.py; config/roster.toml;
  ops/dev/aiportal-poll.service and .timer
- docs/measurements/2026-12-24-availability.md (why availability is the plan's main risk)
Assume everything else in the repository is correct. No wider discovery.

## The panel

Stance: relentless adversarial auditor of a plan still under construction. Answer under one heading
per seat, each in its own voice, each hunting its own class of defect. A seat with nothing new
writes exactly "no new findings"; do not pad.

- Axiom Breaker: contradictions inside the plan, or between the plan and the design; unstated
  assumptions; decisions that will not survive first real use.
- Cascade Analyst: failure paths with no stated behaviour; errors that compound once the gateway
  refuses, hangs or closes, or a run is killed.
- State Corruptor: the database state machine (edition, matchup, assignment, attempt, entry):
  out-of-order firings, a killed run, two firings, rows that can reach a state no rule covers.
- Protocol Pedant: the table layout as a contract for the later front desk; the chief's answer
  form; where the plan names an existing function, does that function really have that name,
  signature and behaviour in the file? Quote the line.
- Literal Implementer: any step where an implementer who sees only that task must guess; any
  test described too loosely to write one way; any name used in one task and defined differently
  in another.
- Resource Vampire: gateway calls per firing and per day, time per firing against the timer and
  the service's time limit, anything unbounded.
- Boundary Smuggler: model output and the chief's answer as untrusted input: what can they make
  the newsroom store, choose or publish that the rules mean to prevent?
- Mechanism Gamer: a listed test that would pass with the behaviour broken; a rule that can be
  satisfied without the effect it is for.
Dropped this round, to be seated later if the round finds substance: Blindspot Auditor,
Activation Auditor, Dependency Cynic.

## Already folded - do NOT re-raise (the plan text already reflects each)

1. FOLDED: a closed gateway while looking for a standby raises GatewayClosed and never counts as "nobody left".
2. FOLDED: a matchup with fewer than two entries stays open until the deadline; settle makes no gateway call.
3. FOLDED: every stored time has one fixed-width UTC text form (to_db / from_db).
4. FOLDED: notes are unique per day and kind.
5. FOLDED: the reliability figure's exclusions (unreachable, interrupted, cancelled) are stated for plan F.
6. FOLDED: attempt.edition_id is nullable for a chief's call made before its edition exists.
7. FOLDED: a name followed by a hyphen or 's still matches (GPT-4, OpenAI's).
8. FOLDED: the service's time limit is 60 minutes; a locked database exits 1 and the next firing recovers.
9. FOLDED: the tests' database invariants are checked by the fixture on teardown.
10. FOLDED (as stated limits): oddly spelled names are not caught; a long polite non-answer passes.

## Severity floor

Report only what would make an implementer build the wrong thing, leave a reachable state with no
rule, publish something the design forbids, lose or double-spend a gateway call, or make a listed
test meaningless. Skip wording, style and naming. List the top 1-2 points you discarded below this
floor, so they are seen.

## Open questions - answer each in your own words

1. Walk one edition from the first firing to publication using only the plan's text, then walk it
   again with the run killed once at the worst moment you can find. Report the furthest point you
   could reach without guessing, and what you had to guess there.
2. Which decision in the "Decisions made here" table would you expect to be wrong on first real
   use, and what would show it?
3. Is there a rule in design sections 6.2, 6.3, 6.5 or 6.6 that applies to prompt matchups and
   that no task implements or explicitly leaves out? Quote the design line.
4. What did you examine least? "Everything equally" is not an answer.

## Where to write, and the form of the reply

Write your complete analysis to .clavity/scratch/n1-plan-panel/agy-r1.md - the only file you may
create inside the repository.

For every finding give: the seat; a short id; the plan line it concerns, QUOTED verbatim; what goes
wrong, concretely; and what the plan should say instead. For a claim about existing code, quote the
code line and its file. A finding with no verbatim quote will be discarded.

Keep your chat reply to at most 6000 characters. Write the complete analysis (every seat's prose,
every finding in full) to the reply file named in this brief - writing that one file is the only
exception to "do not create any file" - and let the chat reply carry only a one-line summary per
seat, then the report blocks this contract requires, then the echo, then the terminal token. In the
ordering above, "your report" means that compact chat summary, not the full analysis. If the
required blocks cannot fit in 6000 characters, shorten each detail and drop the seat lines first:
the cap never displaces a required block, the echo or the terminal token.

The chat reply, in this order: one line per seat; a numbered list of findings (id, severity
material or minor, one line each); the discarded-below-floor items; then the echo; then the
terminal token.

Immediately before your terminal verdict, quote verbatim the last line of the plan file (as it is
now, at commit 605e57c) that carries at least 8 letters or digits. Quote it exactly.

End the round with one closing line that starts with `PANEL VERDICT:` followed by the round's
outcome, for example `PANEL VERDICT: FINDINGS-3` or `PANEL VERDICT: CLEAN`. That line is the
terminal token: nothing comes after it.

Put nothing after the terminal token. It must be the LAST thing in your reply - no summary, no
"standing by for your feedback", no offer of next steps. Every REQUIRED block comes immediately
BEFORE it, in this order: your report, then any `[VERIFIED: ...]` block, then any closing
disclosures, then the token.
