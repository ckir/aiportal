# N1 plan - panel round 3 (review peer)

REVIEW-ONLY. Do not edit, create, move, or delete any file. Do not run mutating commands. Do not
redirect output into the repository. Respond with analysis only. The one exception is the analysis
file named below. You may decline, or say you need more; you must not act. Do NOT call the gateway
at 127.0.0.1:31415. If a measurement would settle something, name the command and the driver will
run it; or run a throwaway program under /tmp/agy-n1-plan-panel/ (never inside the repository).

This brief stands alone; assume no earlier conversation.

## What to review

The artifact, and ONLY this artifact:
  /home/user/Development/Python/aiportal/docs/superpowers/plans/2026-12-24-aiportal-n1-prompt-matchup-newsroom.md
(branch n1-prompt-matchup-newsroom, commit 28a5d66 - it CHANGED since round 2; read the file as it is now). It is an implementation plan that subagents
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

- Fold Auditor: look ONLY at the changes made after round 2, listed as 17-20 in the ledger
  below. For each: is the new text complete, does it contradict another line of the plan, and
  what new edge does it open? Quote the line.
- Outage Rehearser (a seat made for this round): rehearse three days using only the plan's text -
  (a) the gateway is closed from 06:00 to 14:00 and then opened; (b) every editor answers but
  every answer names a model; (c) the machine was off all day. For each, write out exactly what
  `aiportal newsroom-status` prints at 15:00 according to the plan, and say where the plan does
  not let you know what it prints.
- Axiom Breaker and Cascade Analyst (core seats): only what the two above would not cover.
All other palette seats were seated in rounds 1 and 2 and are not repeated.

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
11. FOLDED (round 1, CV-1): an answer call whose outcome is unreachable takes its 1 back off edition.calls_used.
12. FOLDED (round 1, CA-2): when the chief's call is unreachable, start_edition starts nothing and writes a gateway_closed note.
13. FOLDED (round 1, SC-1): appoint_standby returns None, asking the gateway nothing, once calls_used has reached the cap.
14. FOLDED (round 1, MG-1): the closed-gateway test now expects calls_used 1 and adds twenty further firings.
15. FOLDED (round 1): answer_max_tokens 8000, chief_max_tokens 6000.
16. FOLDED (round 1): the chief's attempt row gets its outcome fields in the edition's transaction, or in its own when nothing starts.
17. FOLDED (round 2, BS-1): newsroom-status prints when the newsroom last ran and every other note of today and yesterday.
18. FOLDED (round 2, BS-2): reaching the call cap writes a cap_reached note; returning a prompt writes a returned note.
19. FOLDED (round 2): every firing ends by writing a last_run note; a note of a kind already present that day is updated, not added.
20. FOLDED (round 2): run_once's "calls" is defined as this firing's completions that reached the gateway.

## Severity floor

Report only what would make an implementer build the wrong thing, leave a reachable state with no
rule, publish something the design forbids, lose or double-spend a gateway call, or make a listed
test meaningless. Skip wording, style and naming. List the top 1-2 points you discarded below this
floor, so they are seen.

## Open questions - answer each in your own words

1. Does change 19 (an upsert that moves `at`) lose anything an operator would need, compared with
   keeping one row per event? Say what, concretely, or say nothing is lost.
2. Is there any line in the plan that still describes notes, the cap or the status output the
   way they were BEFORE changes 17-20? Quote it, or say there is none.
3. If you find nothing material, say so plainly: `PANEL VERDICT: CLEAN` is a correct answer. What
   did you NOT re-read this round?

## Where to write, and the form of the reply

Write your complete analysis to .clavity/scratch/n1-plan-panel/agy-r3.md - the only file you may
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
now, at commit 28a5d66) that carries at least 8 letters or digits. Quote it exactly.

End the round with one closing line that starts with `PANEL VERDICT:` followed by the round's
outcome, for example `PANEL VERDICT: FINDINGS-3` or `PANEL VERDICT: CLEAN`. That line is the
terminal token: nothing comes after it.

Put nothing after the terminal token. It must be the LAST thing in your reply - no summary, no
"standing by for your feedback", no offer of next steps. Every REQUIRED block comes immediately
BEFORE it, in this order: your report, then any `[VERIFIED: ...]` block, then any closing
disclosures, then the token.
