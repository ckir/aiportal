# Test audit - plan F (the front desk)

REVIEW-ONLY. Do not edit, create, move, or delete any file. Do not run mutating commands. Respond with analysis only.
The one exception: write your complete analysis to `.clavity/scratch/f-test-audit/agy-r1.md`. Any probe goes OUTSIDE the
repository, in `${TMPDIR:-/tmp}/agy-f-test-audit/` (your own mkdir). Never touch `~/.local/share/aiportal`,
`~/.config/aiportal`, the gateway at 127.0.0.1:31415, or ports 3000, 3001, 31420. Do NOT run the test suite and do not
mutate source to try a mutant: the driver measures every claim. You may decline or say you need more.

## The question
Not "is the code right" (the capstone on this range was a clean GREEN, confirmed by the owner) but: WOULD THESE TESTS
CATCH THE NEXT REGRESSION? Find reachable behaviours no test would notice breaking, assertions that would stay green
over broken code, and missing edge cases.

## Scope: audit ONLY these files (commit 1d11989, branch f-front-desk, range 981023f..1d11989)
Tests: `tests/test_frontdesk_matchup.py`, `tests/test_frontdesk_pages.py`, `tests/test_frontdesk_store.py`,
`tests/test_frontdesk_identity.py`, `tests/test_frontdesk_config.py`, `tests/test_frontdesk_rating.py`,
`tests/frontdesk_data.py`, `tests/test_db.py`, `tests/test_cli.py`, and the parts of `tests/test_newsroom.py`,
`tests/test_newsroom_config.py`, `tests/test_settings.py` changed in the range.
Source they guard: `src/aiportal/frontdesk/app.py`, `store.py`, `identity.py`, `config.py`, `rating.py`, `feed.py`,
`server.py`, the templates beside them, `src/aiportal/db.py`, `src/aiportal/cli.py` (`db-upgrade`, `frontdesk`), and
the salt written in `src/aiportal/newsroom.py` (`settle`). Assume everything else is correct; no global discovery.

## Seats (each under its own heading; "no new findings" if none)
- Mechanism Gamer: a test that passes without asserting the behaviour (a count where identity is needed, a substring
  that also appears elsewhere in the page, a status code with no check of what was written, a fixture that hides a
  branch).
- Boundary Smuggler: reader-controlled input with no test (each form field, header, cookie, URL part, body size).
- State Corruptor: ordering and timing with no test (closing instant on each route, reaction then cookie loss,
  upgrade then old writer, two reactions at once through the web route, not only the store).
- Protocol Pedant: the token and cookie formats, cookie attributes, response headers, RSS structure, SQL constraints.
- Cascade Analyst: failure paths (database missing, locked, old, unreadable; secret file; lock held) and what the
  reader or operator is told.
Dropped seats: none of the palette's performance or UX lenses - no timing claim is under test here.

For each gap give: the untested behaviour, its source file:line, the concrete regression that would slip through
(phrase it as a mutant: "changing X to Y at file:line leaves every test green"), and the test that should exist
(name plus what it asserts). Severity vocabulary, exactly: `high` (a regression would break blind voting, the
one-counted-vote rule, the no-address rule, or data integrity, unnoticed), `medium` (a reader-visible wrong result
unnoticed), `low` (an operator-visible or cosmetic wrong result unnoticed). Floor: report `medium` and above in the
json; list the top one or two `low` gaps you discarded in prose so nothing is swept.

## Accepted-boundary ledger (known gaps; do not re-raise)
These were found during execution and deferred with the reason given:
- No test pins `matchup.state = 'published'` in the vote statement (unpublished matchups have a NULL closing time).
- No test pins `already` ahead of `closed` for a reader who reacted and retries after closing.
- No test that a non-integrity `sqlite3.Error` reaches `record_reaction`'s caller.
- "`list_matchups` does not read entry text" is pinned only by the empty result.
- The closing-instant page test does not fetch `/models/<id>` and checks `/models` only before the instant.
- The returned-matchup test does not assert `range_v4_bits IS NULL`.
- `test_the_shipped_file_loads` pins all nine shipped values.
- The rate limiter's cost under a flood of distinct keys is unmeasured.

## Open questions (answer each in your own words)
1. My guess is that the weakest part of the net is the web route's concurrency: the store has thread tests, but the
   Flask route (cookie fallback to the token's reader id, the 303, the cookie on `already`) is tested one request at a
   time. Where do YOU think the net is thinnest? Say plainly if my guess is wrong.
2. Which single line of `src/aiportal/frontdesk/app.py` or `store.py`, if changed, would do the most damage while
   leaving the suite green?
3. Is "a mutant that leaves the suite green" even the right signal for the reveal rule, or is there a property of
   the pages as a whole that per-route example tests cannot express and that should be checked another way?
4. If you cannot tell whether an existing test covers something without running it, say so plainly and mark the row
   `reasoned`.

## Reply contract
Keep your chat reply to at most 6000 characters. Write the complete analysis (every seat's prose, every finding in full)
to `.clavity/scratch/f-test-audit/agy-r1.md` - writing that one file is the only exception to "do not create any
file" - and let the chat reply carry only a one-line summary per seat, then the report blocks this contract requires,
then the echo, then the terminal token. If the required blocks cannot fit in 6000 characters, shorten each `detail`
and drop the seat lines first.

Emit one fenced `json` block: an ARRAY of row objects, one per gap. These keys are DECLARED by this discipline and no
others are accepted - `seat`, `id`, `file`, `line`, `quoted_line`, `claim-type`, `evidence`, `missing_test`,
`severity`, `detail`. `file` and `quoted_line` are REQUIRED in every row. `quoted_line` must be a VERBATIM line from
`file` (the SOURCE line whose regression would go unnoticed); the driver locates by that text and treats `line` as
untrusted. `evidence` is `measured` or `reasoned`. `claim-type` is one of `defect`, `by-design`, `out-of-scope`,
`true-unsupported`, `already-known`. `missing_test` is the test's NAME and what it ASSERTS - a specification, never
code, because the driver authors every test itself. An empty array is a valid answer.
Then a `[VERIFIED: <file>, ...]` block naming every file you actually read; an EXHAUSTIVE verdict without it is invalid.

Immediately before your terminal verdict, quote verbatim the last line of `.clavity/seams/f-test-audit.md` that
carries at least 8 letters or digits. Quote it exactly.

Put nothing after the terminal token. It must be the LAST thing in your reply - no summary, no "standing by for your
feedback", no offer of next steps. Every REQUIRED block comes immediately BEFORE it, in this order: your report, then
any `[VERIFIED: ...]` block, then any closing disclosures, then the token. The terminal token is exactly
`[VERDICT: EXHAUSTIVE]` or `[VERDICT: GAPS FOUND]`.

End of brief for the test audit of plan F at commit 1d11989.
