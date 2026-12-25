# AGY-TEST-AUDIT - plan I1 (weekly interviews, newsroom side)

REVIEW-ONLY. Do not edit, create, move, or delete any file (one exception: the reply file named below). Do not run mutating commands. Do not run the test suite, `aiportal newsroom-run` or `aiportal db-upgrade`. Never read or touch `~/.local/share/aiportal` or `~/.config/aiportal`. No network. You may decline or say you need more; you must not act. Any throwaway program goes outside the repository, in `${TMPDIR:-/tmp}/agy-i1-test-audit/`.

The capstone for this range ended in a clean GREEN confirmed by the owner (no waiver). This audit asks a different question: not "is the code right" but "would these tests catch the next regression?"

## Audit ONLY these files (repository /home/user/Development/Python/aiportal, commit 996e07a; range fdd6f22..996e07a)
Tests: `tests/test_interview.py`, `tests/test_interview_admin.py`, `tests/test_interview_config.py`, `tests/newsroom_data.py`, and the parts of `tests/test_db.py`, `tests/test_cli.py`, `tests/test_roster.py`, `tests/test_settings.py`, `tests/test_newsroom.py` that `git diff fdd6f22..996e07a` touches.
Sources they guard: `src/aiportal/interview.py`, `src/aiportal/interview_admin.py`, `src/aiportal/interview_config.py`, and the diff's hunks in `src/aiportal/db.py`, `src/aiportal/newsroom.py`, `src/aiportal/cli.py`, `src/aiportal/roster.py`, `src/aiportal/settings.py`.
Read each test file in full, not by diff. Assume the surrounding code is correct. No global discovery.

## Seats (each under its own heading; "no new findings" if nothing). Each asks: what would MY defect-class slip past this suite?
- Mechanism Gamer: a test that passes without asserting the behaviour; a count asserted where identity matters; a substring where the whole line matters.
- State Corruptor: orders of firings, a kill between two statements, a second process, that no test drives.
- Cascade Analyst: failure paths of a call and of a firing with no test (each outcome: answered, codes once, codes twice, refused with and without a time, unreachable, timeout, error, killed).
- Boundary Smuggler: untrusted text and limits (model text, file text, ids, numbers at their bounds) with no test, or a matcher with no near-miss case.
- Protocol Pedant: contracts not pinned by exact value (the messages sent, stored columns, CLI lines, the run line).

## Severity vocabulary and floor
`high` = a regression that would publish a wrong, incomplete or misattributed interview, lose stored data or stop the daily matchup would pass the suite. `medium` = a regression an owner or reader would see would pass the suite. `low` = hygiene. Floor: `medium`. List the top 1-2 gaps you discarded below the floor.

## Accepted boundaries and known gaps (do not re-raise)
- English question wording is not pinned by a test (wordings may be corrected by design); Greek is pinned item by item against `docs/Questions.txt`.
- The surrogate test does not pin `_clean` in `interview.py` (the gateway client replaces lone surrogates first, `src/aiportal/gateway.py`).
- No test starts eight upgrades at once from version 2 (measured correct by a reviewer; the version-1 test covers the shared helper).
- The refusal reason of `interview-withdraw` after a concurrent publish (wrong message only).
- The empty-database-file test covers the reading commands only.
- The status's "longest ago" test only proves a never-interviewed model comes first (the start rule has its own ordering test in `tests/test_interview.py`).
- No status test shows an interview note line (the generic notes loop is tested).
- Ties in the start rule are tested with the gateway listing ids in roster order only.

## Open questions (answer each in your own words)
1. My guess is that the weakest net is around `start_interview`'s rules taken together (the week computation, `interview_try` rows of the current week not counting, group passing), where each rule has a test but combinations do not. Where do YOU think the weakest net is? Say plainly if my guess is wrong.
2. Is there a kind of test this suite lacks entirely for this feature (not one more case of an existing kind)?
3. Is "one named test per rule, against a stand-in gateway and a real SQLite file" the right shape of net for this code, or does it systematically miss something a different shape would catch?
4. If you cannot tell from reading whether some behaviour is covered, say so plainly and name it rather than guessing.

## Reply contract
Keep your chat reply to at most 6000 characters. Write the complete analysis (every seat's prose, every gap in full) to `.clavity/scratch/i1-test-audit/agy-r1.md` - writing that one file is the only exception to "do not create any file" - and let the chat reply carry only a one-line summary per seat, then the report blocks this contract requires, then the echo, then the terminal token. If the required blocks cannot fit in 6000 characters, shorten each `detail` and drop the seat lines first.

Emit one fenced `json` block: an ARRAY of row objects, one per gap. These keys are DECLARED by this discipline and no others are accepted - `seat`, `id`, `file`, `line`, `quoted_line`, `claim-type`, `evidence`, `missing_test`, `severity`, `detail`. `file` and `quoted_line` are REQUIRED in every row; `file` is the SOURCE file whose behaviour is unguarded and `quoted_line` a VERBATIM line from it. `evidence` is `measured` or `reasoned`. `missing_test` is the test's NAME and what it ASSERTS - a specification, never code.

Then a `[VERIFIED: <file>, ...]` block naming every file you actually read in full.

Immediately before your terminal verdict, quote verbatim the last line of `.clavity/seams/i1-interviews-test-audit.md` that carries at least 8 letters or digits. Quote it exactly.

Put nothing after the terminal token. It must be the LAST thing in your reply - no summary, no "standing by for your feedback", no offer of next steps. Every REQUIRED block comes immediately BEFORE it, in this order: your report, then the `[VERIFIED: ...]` block, then any closing disclosures, then the token. The terminal token is `[VERDICT: EXHAUSTIVE]` or `[VERDICT: GAPS FOUND]`.

End of brief for the test audit of plan I1, range fdd6f22..996e07a.
