# Capstone round 1 - plan F (the front desk), committed implementation

REVIEW-ONLY. Do not edit, create, move, or delete any file. Do not run mutating commands. Respond with analysis only.
The one exception: write your complete analysis to `.clavity/scratch/f-capstone/agy-r1.md`. Any probe program or scratch
database you need goes OUTSIDE the repository, in `${TMPDIR:-/tmp}/agy-f-capstone/` (your own mkdir). Never touch
`~/.local/share/aiportal`, `~/.config/aiportal`, the gateway at 127.0.0.1:31415, or ports 3000, 3001, 31420.
Do NOT run the test suite; the driver measures. You may decline or say you need more.

## Range
Repository /home/user/Development/Python/aiportal, branch `f-front-desk`, commits `981023f..1d11989`
(`git diff 981023f..1d11989 -- . ':(exclude)uv.lock'`). Review ONLY that diff and the contracts it intersects; assume the
rest is correct unless obviously flawed. Reviewed code: `src/aiportal/db.py`, `cli.py`, `newsroom.py`, `newsroom_config.py`,
`settings.py`, everything under `src/aiportal/frontdesk/` (config, identity, store, rating, app, feed, server, templates,
static), `config/frontdesk.toml`, and the tests `tests/test_frontdesk_*.py`, `tests/frontdesk_data.py`, `tests/test_db.py`,
`tests/test_cli.py`. Requirements: `docs/superpowers/plans/2026-12-25-aiportal-f-front-desk.md` and the design
`docs/superpowers/specs/2026-12-22-aiportal-design.md` sections 6.7 to 6.11 (the design wins where they differ).

## What it is
A Flask site on one SQLite file that a separate newsroom process also writes. Readers see three anonymous answers, vote or
skip once; authors are revealed to a reader after their reaction, and to everyone when voting closes. One counted reaction
per IPv4 /24 per matchup (salted digest; the address itself is never stored or logged). Ranking: Bradley-Terry with a ridge
prior, Newton's method. No JavaScript.

## Seats (each under its own heading, in its own voice; "no new findings" if none)
- Boundary Smuggler: every byte a reader controls (URL parts, form fields, headers, cookie, body length, method).
- State Corruptor: two processes on one WAL file; a reaction racing the closing instant, publication, the upgrade; the
  cookie/token/reader-id life cycle across requests.
- Mechanism Gamer: any way to learn an author before the reveal, to get a second counted reaction, to move a rating
  or a reliability figure with something that should not count, or to make a test pass without the behaviour.
- Protocol Pedant: the token and cookie encodings, the SQL constraints against what the code assumes, the RSS document,
  HTTP statuses and headers, times as stored text.
- Cascade Analyst: what happens after a failure (database locked, missing, old version, unreadable; secret file; a
  matchup row the code does not expect, for example NULL salt or one entry).
Each finding must be REACHABLE and cite file:line. Severity vocabulary, exactly: `critical` (data loss, wrong counted
vote, author leak, address stored or logged), `high` (a reader-visible wrong result or a 500 on a reachable path),
`medium` (wrong under an operator mistake or rare timing), `low` (anything else that is still a defect). Skip style.

## Do-not-re-raise ledger (already found and fixed, or ruled, during execution)
- Form token used to hold entry ids in shown order: now opaque HMAC tags (identity.py).
- No request-size limit / chunked body without Content-Length: 16 KiB cap and 411.
- werkzeug logged client addresses: silent request handler (frontdesk/server.py).
- site_url with a path/upper case/default port: refused by config.
- PermissionError opening the database gave 500: now 503.
- db-upgrade under an in-flight old newsroom run: it now takes the newsroom lock.
- cli imported Flask at module level: now inside the frontdesk command.
- Interrupted attempts counted in reliability: excluded.
- rating_prior below 1e-6: refused. Rating fit: three earlier methods replaced (see plan Task 5).
- Deferred, known: the rate limiter scans all keys per call; host accepts 0.0.0.0 (plan D); no socket timeout on the
  development server (plan D); a salted /24 digest is reversible by someone holding the database (design accepts it);
  the upgrade lock belongs to the data directory; a crash while creating the cookie secret leaves an empty file;
  `/models/<id>` answers 200 for an off-roster id whose only entries are in open matchups; `fit` depends on key order
  by about 1e-6 points.

## Open questions (answer each in your own words)
1. My guess is that the weakest seam left is the reveal rule being written in several places (`_visible` in app.py,
   `feed.build`, and SQL in store.py) and the per-reader reveal depending on a cookie. Where do YOU think the weakest
   point is? Say plainly if my guess is wrong.
2. Is there a way for a reader to end up with a reaction recorded that differs from what their page showed them
   (order, entry, counted or not) that neither the plan nor this brief names?
3. Is one counted reaction per /24, decided by a partial unique index and an INSERT ... SELECT, even the right
   mechanism for what section 6.7 wants - or does it fail in a way a different mechanism would not?
4. If you cannot determine whether something is reachable without running it, say so plainly and mark it `reasoned`.

## Reply contract
Keep your chat reply to at most 6000 characters. Write the complete analysis (every seat's prose, every finding in full)
to `.clavity/scratch/f-capstone/agy-r1.md` - writing that one file is the only exception to "do not create any file" -
and let the chat reply carry only a one-line summary per seat, then the report blocks this contract requires, then the
echo, then the terminal token. If the required blocks cannot fit in 6000 characters, shorten each `detail` and drop the
seat lines first.

Emit one fenced `json` block: an ARRAY of row objects, one per finding. These keys are DECLARED by this discipline and
no others are accepted - `seat`, `id`, `file`, `line`, `quoted_line`, `claim-type`, `evidence`, `trigger`, `severity`,
`detail`. `file` and `quoted_line` are REQUIRED in every row. `quoted_line` must be a VERBATIM line from `file`; the
driver locates by that text and treats `line` as untrusted. `evidence` is `measured` or `reasoned`. `claim-type` is one
of `defect`, `by-design`, `out-of-scope`, `true-unsupported`, `already-known`. Phrase `trigger` as a FALSIFIABLE
PREDICTION ("a POST with X returns 500", "removing X leaves the suite green"). An empty array is a valid answer.
Then a `[VERIFIED: <file>, ...]` block naming every file you actually read.

Immediately before your terminal verdict, quote verbatim the last line of `.clavity/seams/f-capstone-r1.md` that
carries at least 8 letters or digits. Quote it exactly.

Put nothing after the terminal token. It must be the LAST thing in your reply - no summary, no "standing by for your
feedback", no offer of next steps. Every REQUIRED block comes immediately BEFORE it, in this order: your report, then
any `[VERIFIED: ...]` block, then any closing disclosures, then the token. The terminal token is exactly one of
`[VERDICT: ALIGNED]` (you found no reachable defect at `low` or above) or `[VERDICT: NEGOTIATE - <one line>]` (you did).

End of brief for capstone round one of plan F at commit 1d11989.
