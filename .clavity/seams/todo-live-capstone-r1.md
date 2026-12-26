# Capstone round 1: small faults of the live site, 6655e32..1af4fc9c89c4928e9d865bfc43b17f41038e0cb5

REVIEW-ONLY. Do not edit, create, move or delete any file. Do not run mutating commands, tests, release.py, undo.py, sudo, or any request to
127.0.0.1:31415. Respond with analysis only. The only exception: write your complete analysis to .clavity/scratch/todo-live/agy-r1.md.
You may decline or say that you need more.

Read the committed diff yourself: `git diff 6655e32..1af4fc9c89c4928e9d865bfc43b17f41038e0cb5 -- src ops tests config pyproject.toml` (uv.lock is generated: leave it out).
Review ONLY that diff and the contracts it touches; assume the surrounding code is correct unless obviously flawed.

What it is: 77 small items of TODO.md, in eight parts. The site is public. The code runs as a private newsroom (timer, one SQLite database in WAL
mode, a local AI gateway) and a public front desk (gunicorn behind Caddy). `ops/public/release.py` moves both to a commit; `ops/public/undo.py` goes back
to the old arrangement. The database holds data that cannot be made again.

## Seats: each must look for a REACHABLE defect, with file:line
- Cascade Analyst: release.py and undo.py (the 10-minute limit, SIGHUP/SIGTERM as KeyboardInterrupt, report(), OSError in the except clause, the kept
  secret): which moment of a signal, a closed terminal or a full disk leaves the site stopped with nothing said, or a wrong way back?
- State Corruptor: gateway.py (an answer kept when the log fails), newsroom.py (the edition's day read before the call), backup.py (the length check against a
  live database that another process writes or checkpoints).
- Boundary Smuggler: fetch.py (look-up in a thread, share of time per address, percent-encoding, bytes of Location): any way to reach an address
  that was not tested, or to outlast the time limit by much? config.py (_is_origin).
- Privacy Auditor: error_text(), server.py (_failed_outside), cli.py (surrogateescape, tracebacks let out for IntegrityError/ProgrammingError): can a stored
  text, a reader's address or the key still get into a log or onto the terminal?
- Mechanism Gamer: the tests: which new test passes though its rule is broken? tests/test_standin.py, test_newsroom.py (BREAKING), about.txt.
- Axiom Breaker: any comment, docstring or README sentence in the diff that the code contradicts.

Severity: critical (data lost, private data shown, site down with no way back), high (wrong behaviour in ordinary use), medium (wrong in a rare but
reachable case), low (text or style). Low alone does not count as a finding that blocks.

## Known and settled: do not raise again
- The upgrade lock belongs to the data directory; a warning on how many models can write; rtk and agy_ask faults: open in TODO.md on purpose.
- `_send` can last about twice its limit while it waits for headers: accepted.
- A command killed at 10 minutes may leave a child running: the message says so. Killing sudo was measured to work here.
- A second signal inside the few lines that build a report can cut it short: known; say so only if you see an ordinary way to it.
- fetch.py is used only by the finished trial today.
- The stand-in has no recorded 429.

## Open questions: answer each in your own words
1. I think the weakest place is release.py's error path. Where do you think it is? Say plainly if I am wrong.
2. backup.py refuses a file that is not whole pages, while the newsroom may be writing. Is that the right signal at all, or is there one I have not named?
3. An error text is recognised by its beginning ("Could not decode to UTF-8 column"). What else that Python's sqlite3 or this code raises quotes stored
   text? If you do not know, say so.
4. What did these commits change for the live site that nobody has written down?

## Form of the reply
Chat reply of at most 6000 characters: one line per seat, the answers to the four questions, then one fenced `json` block: an ARRAY, one object per finding,
with exactly these keys: seat, id, file, line, quoted_line, claim-type, evidence, trigger, severity, detail. quoted_line is a VERBATIM line of the file.
claim-type is one of defect, by-design, out-of-scope, true-unsupported, already-known. evidence is measured or reasoned. trigger is a falsifiable
prediction. An empty array if you found nothing. Then the one or two findings you left out as too small. Then quote verbatim the last line of this
file that has at least 8 letters or digits. Then, last of all and with nothing after it, [VERDICT: DEFECTS FOUND] or [VERDICT: NO DEFECTS].

End of the brief for round 1 of the todo-live capstone.
