# Capstone round 2: small faults of the live site, 6655e32..19bec66b31e0be829a1d354213417c1eb4af4f45

REVIEW-ONLY. Do not edit, create, move or delete any file. Do not run mutating commands, tests, release.py, undo.py, sudo, or any request to
127.0.0.1:31415. Respond with analysis only. The only exception: write your complete analysis to .clavity/scratch/todo-live/agy-r2.md.
You may decline or say that you need more.

Read the committed diff yourself: `git diff 6655e32..19bec66b31e0be829a1d354213417c1eb4af4f45 -- src ops tests config pyproject.toml` (uv.lock is generated: leave it out).
Review ONLY that diff and the contracts it touches; assume the surrounding code is correct unless obviously flawed.

What it is: 77 small items of TODO.md, in eight parts. The site is public. The code runs as a private newsroom (timer, one SQLite database in WAL
mode, a local AI gateway) and a public front desk (gunicorn behind Caddy). `ops/public/release.py` moves both to a commit; `ops/public/undo.py` goes back
to the old arrangement. The database holds data that cannot be made again.

The fixes of round 1 are `git diff 1af4fc9c89c4928e9d865bfc43b17f41038e0cb5..19bec66b31e0be829a1d354213417c1eb4af4f45`: read them first, a fix can bring a fault of its own.

## Seats, new ones for this round: each must look for a REACHABLE defect, with file:line
- Regression Hunter: the fixes of round 1 themselves (release.py's two `suppress(OSError)`, OSError in the opening checks, error_text for UnicodeDecodeError).
- Operator at 3 a.m.: the owner types what release.py or undo.py prints, or reads a report file, a backup error in the journal, `newsroom-status` without a key.
  What would they do wrong because of a text in this diff?
- Upgrade Pathologist: the first release that carries this diff is run by the NEW release.py from the working repository against checkouts at the OLD commit
  875f32f, with the owner's present settings, units and database (schema 3, unchanged). What meets an old partner?
- Concurrency Clockmaker: newsroom.py's day read first, `_may_start`, a firing across midnight; votes at the closing instant; signals in undo.py.
- Contract Lawyer: who else uses what changed: authorship_ok, load_roster (blank ids refused), Attempt's outcome `unreachable` for a connect timeout (follow it
  through newsroom.py and interview.py), MatchupView.closed, `_expanded` in settings.py.
- Test Sceptic: tests/conftest.py and tests/frontdesk_app.py after the move: any test that now runs with another fixture, or not at all?

Severity: critical (data lost, private data shown, site down with no way back), high (wrong behaviour in ordinary use), medium (wrong in a rare but
reachable case), low (text or style). Low alone does not count as a finding that blocks.

## Known and settled: do not raise again
- The upgrade lock belongs to the data directory; a warning on how many models can write; rtk and agy_ask faults: open in TODO.md on purpose.
- `_send` can last about twice its limit while it waits for headers: accepted.
- A command killed at 10 minutes may leave a child running: the message says so. Killing sudo was measured to work here.
- A second signal inside the few lines that build a report can cut it short: known; say so only if you see an ordinary way to it.
- fetch.py is used only by the finished trial today.
- The stand-in has no recorded 429.
- Round 1, folded: a closed terminal after a good release no longer reports a failure; error_text covers UnicodeDecodeError; both halves of the invariants.
- Round 1, refuted by measurement: `os.stat` seeing part of a page during a checkpoint (8.8 million looks at a WAL database that another process grew and
  checkpointed on the same file system: none; SQLite extends the file by whole pages). A stand-in that lacks a key the client needs: 28 other tests turn red.
- Round 1, unreachable: undo.py quoting stored text: it reads table names and counts only (`_rows`, `_version`, `_problem`), never a text column.
- Ctrl-C after the page was fetched still prints the way back: decided earlier, pinned by test_ctrl_c_after_the_page_still_says_how_to_go_back.

## Open questions: answer each in your own words
1. I now expect trouble in how `unreachable` travels: a gateway that accepts no connection in time no longer costs an attempt. Could a firing repeat such a call
   without end, or an assignment wait for ever? Say plainly if I am wrong, and where you would look instead.
2. Is a release that prints a way back after a Ctrl-C, though the site is up, right for the owner? Is there an outcome neither the code nor I have named?
3. Which behaviour of this diff can no test in the repository show, only the real machine?
4. If you cannot say whether something here is a defect, name it and say what you would need to know.

## Form of the reply
Chat reply of at most 6000 characters: one line per seat, the answers to the four questions, then one fenced `json` block: an ARRAY, one object per finding,
with exactly these keys: seat, id, file, line, quoted_line, claim-type, evidence, trigger, severity, detail. quoted_line is a VERBATIM line of the file.
claim-type is one of defect, by-design, out-of-scope, true-unsupported, already-known. evidence is measured or reasoned. trigger is a falsifiable
prediction. An empty array if you found nothing. Then the one or two findings you left out as too small. Then quote verbatim the last line of this
file that has at least 8 letters or digits. Then, last of all and with nothing after it, [VERDICT: DEFECTS FOUND] or [VERDICT: NO DEFECTS].

End of the brief for round 2 of the todo-live capstone.
