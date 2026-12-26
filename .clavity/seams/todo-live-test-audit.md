# Test audit: the open items of TODO.md, done after the site went public

REVIEW-ONLY. Do not edit, create, move, or delete any file, with one exception: your analysis file
`.clavity/scratch/todo-live-test-audit/agy-r1.md`. Do not run mutating commands (no git commit, reset, checkout; no uv
add). Do not run the test suite: you read and reason, the driver measures. No network address, no sudo. Do not read or
touch `~/.local/share/aiportal`, `~/.config/aiportal`, `~/.local/share/aiportal-runtime`, `/etc/caddy`, `/var/lib` or
`.clavity/freellmapi-keys.json`. You may decline or say you need more. A throwaway program of your own goes under
`${TMPDIR:-/tmp}/agy-todo-live-test-audit/`, never inside the repository.

Repository `/home/user/Development/Python/aiportal`, branch `todo-live-site`, range `6655e32..19bec66`. The code review of
this range ended in a clean GREEN, confirmed by the owner; no finding was waived. The question here is another one:
**would these tests catch the next regression?** Hunt untested reachable behaviour, assertions that hold whatever the
code does, and missing edge cases.

Audit ONLY the behaviour that this range changed; assume the surrounding code is correct; no global discovery. Read the
sources by diff (`git diff 6655e32..19bec66 -- <file>`) and whole where you claim that something is not tested:

- `ops/public/release.py`, `ops/public/undo.py`: `tests/test_release.py`, `tests/test_undo.py`
- `src/aiportal/gateway.py`, `roster.py`: `tests/test_gateway.py`, `tests/test_roster.py`, `tests/test_standin.py`
- `src/aiportal/backup.py`, `db.py`, `cli.py`, `settings.py`: `tests/test_backup.py`, `test_db.py`, `test_cli.py`, `test_settings.py`
- `src/aiportal/newsroom.py`, `chief.py`: `tests/test_newsroom.py`, `tests/newsroom_data.py`, `tests/test_checks.py`
- `src/aiportal/fetch.py`: `tests/test_fetch.py`
- `src/aiportal/frontdesk/` (`app.py`, `config.py`, `feed.py`, `identity.py`, `server.py`, `store.py`, `wsgi.py`): the
  `tests/test_frontdesk_*.py` files, `tests/conftest.py`, `tests/frontdesk_app.py`, `tests/served.py`
- `config/roster.toml`, `config/prompts.toml`: the tests that load them

## Seats

Each writes under its own heading and asks "what would MY defect-class slip past this suite?". A seat with nothing
writes "no new findings".

- Mechanism Gamer: a test that passes without asserting the behaviour in its name; a count where the identity matters; a
  matcher without a near-miss that it must reject; a substring that is also in a path or in the error text.
- Cascade Analyst: failure paths of `release.py`, `undo.py` and the gateway's call log that no test enters.
- Protocol Pedant: the exact texts, exit codes, file modes and outcome names (`unreachable`, `timeout`) others rely on.
- State Corruptor: midnight, the closing instant, a matchup withdrawn or unpublished, a second run after a broken one.
- Boundary Smuggler: origins, hosts, redirects, model names and settings values that come from outside.
- Fixture Skeptic: fixtures were moved to `tests/conftest.py`. Where does a shared fixture or stand-in hide a fault?

Dropped: Axiom Breaker (the code review covered it).

## Do not re-raise (already known or closed)

- A Ctrl-C after the page was fetched still prints the way back: decided, pinned by a test.
- A signal inside the few lines that write the report; a second connection attempt in the firing after `unreachable`.
- `text_lines()` in `tests/test_frontdesk_pages.py` drops tags, so a broken link on /about is not seen by that test.
- `fetch.py` is used by the finished trial only (`scripts/s0_trial.py`): weigh gaps there as `low`.
- Everything that needs the real Caddy, systemd or two accounts. There is no accepted-boundary file in this repository.

## Severity (use exactly these)

`high`: a leak of a reader's data, a lost or false vote or backup, the other site on the machine broken, or a printed way
back that loses data could come back unseen. `medium`: another behaviour in the design could. `low`: anything else worth a test. Floor: skip trivial
and contrived ones, and list the top one or two you discarded, each with the reason.

## Open questions (answer in your own words)

1. My guess is that the weakest tests are those of the reports that `release.py` and `undo.py` write, because their text
   is for a person in trouble and a test compares strings. Where do you think the weakest are? Say plainly if I am wrong.
2. Which whole kind of test is missing here, one that I have not named?
3. Each fix was proven by undoing it on a copy. What does that way of proving hide?
4. What did you not read? If you cannot tell whether something is covered, say so plainly rather than constructing a
   story.

## Reply contract

Keep your chat reply to at most 6000 characters. Write the complete analysis (every seat's prose, every gap in full) to
`.clavity/scratch/todo-live-test-audit/agy-r1.md` - writing that one file is the only exception to "do not create any file" - and
let the chat reply carry only a one-line summary per seat, then the report blocks this contract requires, then the echo,
then the terminal token. If the required blocks cannot fit in 6000 characters, shorten each `detail` and drop the seat
lines first. If the driver also asks you to copy your reply verbatim into its own reply file, that file holds this
compact chat reply; the analysis file is a separate one.

After the seat lines and your answers, emit one fenced `json` block: an ARRAY of row objects, one per gap (an empty array
if none). These keys are DECLARED and no others are accepted - `seat`, `id`, `file`, `line`, `quoted_line`, `claim-type`,
`evidence`, `missing_test`, `severity`, `detail`. `file` and `quoted_line` are REQUIRED in every row and name the SOURCE
line whose rule is not tested. `quoted_line` must be a VERBATIM line from `file`. `claim-type` is `gap` or
`vacuous-assertion`. `evidence` is `measured` or `reasoned`. `missing_test` is the test's NAME and what it ASSERTS, never
code. `detail` names the smallest LOGIC change to the source that would leave the suite green (flip a condition, drop a
call): the driver will run exactly that.

Then a line `[VERIFIED: <every file you actually read>]`.

Immediately before your terminal verdict, quote verbatim the last line of this brief file
(`.clavity/seams/todo-live-test-audit.md`) that carries at least 8 letters or digits. Quote it exactly.

Put nothing after the terminal token. End with exactly one token as the LAST thing in your reply:
`[VERDICT: EXHAUSTIVE]` or `[VERDICT: GAPS FOUND]`.

End of the test audit brief for the TODO items, range 6655e32..19bec66.
