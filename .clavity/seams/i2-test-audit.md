# Test audit: plan I2 (interviews shown on the front desk)

REVIEW-ONLY. Do not edit, create, move, or delete any file, with one exception: your analysis file
`.clavity/scratch/i2-test-audit/agy-r1.md`. Do not run mutating commands. Do not run the test
suite: you read and reason, the driver measures every claimed gap with a mutant. No network, no
gateway (127.0.0.1:31415). Do not read or touch `~/.local/share/aiportal`, `~/.config/aiportal`
or `~/.local/share/aiportal-runtime`. You may decline or say you need more. Any throwaway program
goes under `${TMPDIR:-/tmp}/agy-i2-test-audit/`, never inside the repository.

Repository `/home/user/Development/Python/aiportal`, branch `i2-interview-pages`.
Range `8c51264..4a8891d`. The capstone on this range was a clean GREEN, confirmed by the owner
(not a waiver). The question here is different: **would these tests catch the next regression?**

## Audit ONLY these files

Tests (read in full):
- `tests/test_frontdesk_interview_store.py`
- `tests/test_frontdesk_interviews.py`
- `tests/frontdesk_data.py` (the helper `add_interview` and `QUESTIONS`)
- `tests/test_frontdesk_pages.py` (only the lines changed in the range: `git diff 8c51264..4a8891d -- tests/test_frontdesk_pages.py`)

Source they guard (read in full):
- `src/aiportal/frontdesk/interview_store.py`
- `src/aiportal/frontdesk/feed.py`
- `src/aiportal/frontdesk/app.py` (the routes `home`, `profile`, `interviews`, `interview`, `question`, `rss`)
- `src/aiportal/frontdesk/templates/interviews.html`, `interview.html`, `question.html`, `home.html`, `model.html`, `about.html`, `base.html`

Assume the surrounding code is correct. No global discovery.

## Seats

Each seat asks "what regression of MY class would this suite let through?" under its own heading.
A seat with nothing writes "no new findings".

- Mechanism Gamer: a test whose assertion would still pass with the behaviour it names removed
  (a substring that appears elsewhere on the page, a count where identity is needed, a status
  check with no body check).
- Boundary Smuggler: untrusted text and request input whose handling no test pins.
- State Corruptor: the snapshot in `load_interview`; behaviour when rows change between reads.
- Protocol Pedant: the feed and HTTP contract (guid, isPermaLink, pubDate format, order, limits,
  Content-Type, Cache-Control, status codes) - which parts could change with the suite green?
- Literal Implementer: each conditional and each template branch in the source files - name any
  branch no test reaches (for example a template `{% if %}` arm, a `None` path, an `else`).

Dropped: Cascade Analyst (the missing/locked database path is pre-existing code shared by all
routes; one test per new route covers the missing file).

## Accepted boundaries and known survivors (do not re-raise)

- Visibility dropped from the ANSWERS statement inside `load_interview`: equivalent mutant, the
  interview row is checked first in the same snapshot.
- `ORDER BY answer.position` removed: the index gives that order; reversing it is caught.
- `_LARGEST_ID` off by one: no practical effect.
- Already pinned (each proven by a mutant): visibility on every list read and on the interview
  line; the `_LARGEST_ID` guard; reversed feed sort; feed tie order; the limit `feed.INTERVIEWS`;
  roster-versus-stored precedence for name and maker; escaping of the "Other models" names;
  removal of the snapshot; newest-first by date not id; home block order.
- The About test pins part of the approved text, not all of it: known, deferred minor.
- Rendering in a real browser, a production server, real parallel load: not this suite's job.

## Severity floor

Report a gap only if a plausible one-line change to the source files above would change what a
reader sees or what the feed says, and the suite would stay green. Skip style and contrived
edges, but list the top one or two you set aside.

## Open questions (answer in your own words)

1. My guess is the thinnest coverage is in the templates' conditional arms (the Greek line when
   a Greek title or question is empty, the "reworded" note on the question page, the profile's
   notice when a model has neither entries nor interviews). Where do you think it is thinnest?
   Say plainly if my guess is wrong.
2. Is mutation of one line at a time the right probe for this suite, or is there a class of
   regression here (a template rewrite, a route added without the visibility rule) that such
   mutants cannot represent and the tests would still miss?
3. Is there a test in these files you would delete or rewrite because it gives false confidence?
4. What did you not read? If you cannot tell whether a branch is covered, say so plainly rather
   than guessing.

## Reply contract

Keep your chat reply to at most 6000 characters. Write the complete analysis (every seat's prose, every
gap in full) to `.clavity/scratch/i2-test-audit/agy-r1.md` - writing that one file is the only exception to
"do not create any file" - and let the chat reply carry only a one-line summary per seat, the answers to
the four questions in brief, then the blocks below, then the echo, then the terminal token. If the blocks
cannot fit, shorten each `detail` and drop the seat lines first.

Emit one fenced `json` block: an ARRAY of row objects, one per gap (empty array if none). These keys
are DECLARED and no others are accepted - `seat`, `id`, `file`, `line`, `quoted_line`, `claim-type`,
`evidence`, `missing_test`, `severity`, `detail`. `file` and `quoted_line` are REQUIRED in every row;
`file` is the SOURCE file and `quoted_line` a VERBATIM line from it (the line whose change would go
unnoticed). `claim-type` is `defect`, `by-design`, `out-of-scope`, `true-unsupported` or
`already-known`. `evidence` is `measured` or `reasoned`. `severity` is `high`, `medium` or `low`.
`missing_test` is the test's NAME and what it ASSERTS - a specification, never code. In `detail`,
state the one-line change that would stay green.

Then a line `[VERIFIED: <every file you actually read>]`.

Immediately before your terminal verdict, quote verbatim the last line of this brief file
(`.clavity/seams/i2-test-audit.md`) that carries at least 8 letters or digits. Quote it exactly.

End with exactly one token as the LAST thing in your reply, nothing after it:
`[VERDICT: EXHAUSTIVE]` or `[VERDICT: GAPS FOUND]`.

End of the test audit brief for plan I2, range 8c51264..4a8891d.
