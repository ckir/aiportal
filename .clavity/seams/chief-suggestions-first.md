# Fork: the chief's suggestions in `aiportal suggestions` (agy-first, round 1)

REVIEW-ONLY. Read the code in a separate clone, `/tmp/agy-chief-suggestions` (HEAD 6c31b8f), with
`git -C /tmp/agy-chief-suggestions` for diff, show, log and grep only. No checkout, switch, reset, stash or commit anywhere; no git
command in the owner's repository; no tests; no gateway. Write only your analysis:
`/home/user/Development/Python/aiportal/.clavity/scratch/chief-suggestions/agy-analysis.md` (and the driver's own reply file if it
names one). You may decline or say you need more.

## Goal
The owner said yes to "add the chief's to that list": `aiportal suggestions` shows today only what models suggested in interviews
(table `question_suggestion`, with `handled_at`). The chief's prompts for the daily matchup are in table `suggestion`, which no
command reads. Success: the owner sees both kinds, knows which bank each is for (`config/prompts.toml` or `config/interview.toml`),
and the list stays short enough to be useful for months.

## Facts
- Seven chief's suggestions are stored, no interview ones. From now on up to five come each day.
- `suggestion` has no `handled_at`; ids of the two tables overlap, and `--done ID` takes a plain number.
- The live database is schema version 3; the front desk and every reading command refuse any other version. `ops/public/release.py`
  stops the services, backs up, moves both checkouts, runs the upgrade and starts again. Going back to older code after a schema
  change means restoring that backup.
- `newsroom-status` counts "new suggestions" from the interview table only.

## Read these yourself
`src/aiportal/interview_admin.py`, `src/aiportal/db.py` (`_SCHEMA`, `_upgrade`, `_prepare`), `src/aiportal/cli.py`
(`_interview_command`, `_newsroom_status_lines` or its like, the parser), `ops/public/release.py`, tests/test_db.py,
tests/test_interview_admin.py, tests/test_cli.py lines 840-900, README lines 90-100.

## Options
A. List only: no mark for the chief's; no schema change. The list grows by up to five a day.
B. Schema version 4: `ALTER TABLE suggestion ADD COLUMN handled_at TEXT`; `--done` for both; the chief's get their own id form.
C. No schema change: the chief's are shown for a limited time (the last N editions), and hidden when their text is in the bank.
D. One table: move the chief's into `question_suggestion` (schema change, `interview_id` no longer NOT NULL).

## Open questions - answer each in your own words
1. Which option, or one not named here, would you build, and where is it weakest?
2. How should the two kinds be told apart on the line and in `--done`? Show the exact lines you would print.
3. What can go wrong with a schema change on the live site, step by step, and is it worth it for this?
4. Should the chief also stop suggesting when enough unread ones wait, or be shown them so that it does not repeat? Or is that
   beyond what was asked?
"Cannot tell" is a correct answer.

## Seats
Axiom Breaker, State Corruptor (the upgrade), Operator (bespoke: the owner reading this list once a week), Literal Implementer.
One with nothing new writes "no new findings".

## Reply contract
At most 5000 characters in chat; the complete analysis goes to the analysis file. Immediately before your terminal verdict, quote
verbatim the last line of this file that carries at least 8 letters or digits. Nothing after the terminal token, which is one of
[VERDICT: ALIGNED] (B as written), [VERDICT: NEGOTIATE - <the option you recommend and why>], [VERDICT: REJECTED - <reason>].
End of seam chief-suggestions-first round 1.
