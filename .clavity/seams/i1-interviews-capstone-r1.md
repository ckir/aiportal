# AGY-CAPSTONE round 1 - plan I1 (weekly interviews, newsroom side)

REVIEW-ONLY. Do not edit, create, move, or delete any file (one exception: the reply file named below). Do not run mutating commands. Do not run the test suite, `aiportal newsroom-run` or `aiportal db-upgrade`. Never read or touch `~/.local/share/aiportal` or `~/.config/aiportal`. No network. You may decline or say you need more; you must not act. Any throwaway program you need goes outside the repository, in `${TMPDIR:-/tmp}/agy-i1-capstone/`.

## What to review
The COMMITTED implementation, not the plan: `git diff fdd6f22..996e07a` in `/home/user/Development/Python/aiportal` (branch `i1-interviews`), restricted to executable code, tests and shipped configuration:

- `src/aiportal/db.py`, `roster.py`, `settings.py`, `interview_config.py`, `interview.py`, `interview_admin.py`, `newsroom.py`, `cli.py`
- `config/interview.toml`, `ops/dev/aiportal-newsroom.service`
- `tests/` (as evidence of what is and is not pinned)

Review ONLY that diff plus the contracts and execution paths that intersect it (the readers of the `attempt` table, `run_once`, the front desk's database open). Assume the surrounding code is correct unless obviously flawed. No open-ended discovery.

What the code is meant to do, in one paragraph: once per interview week (seven days from `interview_weekday`, newsroom time zone) the newsroom picks one roster model and one group of six questions; each timer firing (every 15 minutes) makes at most one interview call carrying the conversation so far; each answer is checked (authorship, finish, refusal, word count, no link); one re-ask per question; the interview is published when all six are accepted or failed (`deadline` 72 h, `checks`, `calls` 14, `left_roster`); an answer to a question flagged `asks_for_questions` is stored as a suggestion; the owner can list, show, withdraw and restore. Schema version 2 -> 3. The spec is `docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md`.

## Seats (each under its own heading, in its own voice; "no new findings" if nothing)
- State Corruptor: orders of firings, kills between any two statements, a second process (the owner's withdraw/restore, `db-upgrade`, the front desk) between any two statements.
- Cascade Analyst: every failure path of one call and of one firing; what the next firing then does.
- Boundary Smuggler: model text (answers, suggestions) and file text (titles, questions, ids) reaching the database and the terminal; ids and numbers at their limits.
- Mechanism Gamer: any check, limit or count that can be passed or starved without doing the thing (call limit, tries, group passing, "one per week", the answer checks).
- Protocol Pedant: the exact messages sent to the model, the stored shapes, the CLI output lines as contracts.

Each finding must be REACHABLE and cite file:line. No stylistic or contrived-edge items.

## Severity vocabulary (use exactly these)
`critical` = wrong or lost stored data, a published interview that is incomplete or misattributed, the daily matchup stopped. `high` = a reachable wrong behaviour an owner or reader would see. `medium` = a reachable wrong behaviour with a narrow trigger. `low` = wording or hygiene. Floor: `medium`.

## Do-not-re-raise ledger (already found and settled)
- The rollout text's backup method was fixed in the plan (SQLite backup, wait for the service).
- A test now pins that the interview call is counted before it is made and is outside a transaction.
- `run_once`'s `note` is the edition's note when there is one.
- The note `interview_questions_used_up` now reads "no roster model owes any group".
- Interview numbers have upper bounds in the loader.
- An open interview whose model lost its `upstream_ids` fails as `left_roster`.
- A bad or missing interview file pauses an open interview while its deadline runs: accepted by ruling.
- A model returning server errors uses all 14 calls in about 3.5 hours: the spec's two limits, for the owner to review after real interviews.
- `interview-withdraw`'s refusal reason is read after its UPDATE (a wrong message in a narrow race, nothing wrong written): accepted.
- `cli.py` repeats the order of the start rules for the status line and imports private names: left for the next plan.

## Open questions (answer each in your own words)
1. My guess is that the weakest place is the interplay of `interview_try`, `interview_group` and the week computation in `start_interview` and `owing` (who owes what, when a group is passed for ever). Where do YOU think the weakest place is? Say plainly if my guess is wrong.
2. Is there a sequence of ordinary events (roster edits, a questions-file edit, the switch off and on, a withdraw) after which a model is interviewed twice on one group, or a group is skipped that somebody still owed, or no interview can ever start again?
3. Is "one call per firing, state in the database, resumed by the next firing" even the right mechanism for what it protects, or does it leave a hole (for example around a call that outlives its firing) that a different mechanism would not?
4. If there is a part of this diff whose behaviour you cannot determine by reading, say so plainly and name it rather than constructing a story.

## Reply contract
Keep your chat reply to at most 6000 characters. Write the complete analysis (every seat's prose, every finding in full) to `.clavity/scratch/i1-capstone/agy-r1.md` - writing that one file is the only exception to "do not create any file" - and let the chat reply carry only a one-line summary per seat, then the report blocks this contract requires, then the echo, then the terminal token. If the required blocks cannot fit in 6000 characters, shorten each `detail` and drop the seat lines first.

Emit one fenced `json` block: an ARRAY of row objects, one per finding. These keys are DECLARED by this discipline and no others are accepted - `seat`, `id`, `file`, `line`, `quoted_line`, `claim-type`, `evidence`, `trigger`, `severity`, `detail`. `file` and `quoted_line` are REQUIRED in every row. `quoted_line` must be a VERBATIM line from `file`; the driver locates by that text and treats `line` as untrusted. `claim-type` is one of `defect`, `by-design`, `out-of-scope`, `true-unsupported`, `already-known`. `evidence` is `measured` or `reasoned`. Phrase `trigger` as a FALSIFIABLE PREDICTION ("with X, command Y prints Z").

Immediately before your terminal verdict, quote verbatim the last line of `.clavity/seams/i1-interviews-capstone-r1.md` that carries at least 8 letters or digits. Quote it exactly.

Put nothing after the terminal token. It must be the LAST thing in your reply - no summary, no "standing by for your feedback", no offer of next steps. Every REQUIRED block comes immediately BEFORE it, in this order: your report, then any `[VERIFIED: ...]` block, then any closing disclosures, then the token. The terminal token is one of `[VERDICT: ALIGNED]` (no finding at or above the floor) or `[VERDICT: NEGOTIATE - <one line>]` (findings at or above the floor).

End of brief for capstone round one of plan I1, range fdd6f22..996e07a.
