# Capstone: the chief's suggestions in `aiportal suggestions` (agy-capstone, round 1)

REVIEW-ONLY. The code is a separate clone: `/tmp/agy-chief-suggestions` (HEAD 265e317). Read there and nowhere else, with
`git -C /tmp/agy-chief-suggestions` for diff, show, log and grep only. No checkout, switch, reset, stash or commit anywhere; no git
command in the owner's repository; do not run the test suite; do not call the gateway. Small trials of your own go to
`/tmp/agy-suggest/`. Write only your analysis:
`/home/user/Development/Python/aiportal/.clavity/scratch/chief-suggestions/agy-r1.md` (and the driver's own reply file if named).
You may decline or say you need more.

## Range
`6c31b8f..265e317`: `db.py` (schema version 4), `interview_admin.py` (`list_suggestions`, `mark_suggestions_done`), `cli.py` (command, status
line), tests, README, two design notes. Code outside the diff counts where the change reaches it: every opener of the database,
`backup.py`, `ops/public/release.py`, `ops/public/undo.py`, the front desk.

## What the owner decided (not to be reopened)
One new column in the live database; two parts, numbered i1 and p1; several and ranges in `--done`; done ones hidden unless `--all`.

## My choices, open to attack
- All that is named in one `--done` is marked, or nothing when any part is refused. A range passes over done and unused numbers.
- A plain number is refused with a hint. Eighteen digits at most.
- The upgrade steps are now a list walked in order (`_UPGRADES`); versions 1, 2 and 3 are moved.
- `newsroom-status` counts both kinds in one line.

## Seats
State Corruptor (the upgrade: two programs at once, a kill, an old program meeting version 4, a backup of version 3), Release
Engineer (bespoke: follow `release.py` step by step from the live state: both checkouts at 6c31b8f, database version 3, front desk
running from systemd sockets; and the way back), Axiom Breaker (`_mark_done` and its regular expression: every input a person may
type), Protocol Pedant (exit codes, streams, what is printed). A seat with nothing new writes "no new findings".

## Open questions - answer each in your own words
1. I think the riskiest moment is between `db-upgrade` and the restart of the front desk. Where do you think it is?
2. The owner reads this list once a week with 35 new ones. What will annoy them?
3. Is there a sentence in README or the designs that is no longer true with version 4?
4. What did you read least, or cannot explain?

## Do not raise again (measured)
14 mutants turn tests red. Rehearsed on a copy of the live database: 3 to 4, seven suggestions kept, marked singly and by range,
`db-backup` of version 4 good. Pausing the chief when many are unread: the owner may ask later.

## Severity
critical: data lost, or the site down after a release; high: a command fails or lies in a likely state; medium: a rare reachable
state or a false statement; low: text. Contrived edges are not findings; list the top one or two you discarded.

## Reply contract
At most 5000 characters in chat; the complete analysis goes to the analysis file. Order: one line a seat, the four answers, the
discarded items, one fenced `json` block (an array, one row a finding, [] if none; only the keys seat, id, file, line, quoted_line,
claim-type, evidence, trigger, severity, detail; `quoted_line` verbatim; `trigger` a falsifiable prediction), a [VERIFIED: files you
read] line. Then, immediately before the terminal verdict, quote verbatim the last line of this file that carries at least 8 letters
or digits. Nothing after the terminal token: [VERDICT: ALIGNED], [VERDICT: NEGOTIATE - <reason>] or [VERDICT: REJECTED - <reason>].
End of seam chief-suggestions-capstone round 1 range 6c31b8f..265e317.
