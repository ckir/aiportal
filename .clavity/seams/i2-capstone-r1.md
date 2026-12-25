# Capstone round 1: plan I2 (interviews shown on the front desk), committed code

REVIEW-ONLY. Do not edit, create, move, or delete any file, with one exception: your analysis file
`.clavity/scratch/i2-capstone/agy-r1.md`. Do not run mutating commands (no git commit, reset,
checkout, amend; no uv add). Do not run the test suite: you read and reason, the driver measures.
Do not call the gateway (127.0.0.1:31415) or any network address. Do not read or touch
`~/.local/share/aiportal`, `~/.config/aiportal` or `~/.local/share/aiportal-runtime`. You may
decline or say you need more. Any throwaway program goes under `${TMPDIR:-/tmp}/agy-i2-capstone/`,
never inside the repository.

Repository `/home/user/Development/Python/aiportal`, branch `i2-interview-pages`.
**Range under review: `8c51264..4a8891d`** (seven commits). Read it yourself:
`git diff 8c51264..4a8891d -- src tests` and `git log --stat 8c51264..4a8891d`.
Docs changed in the range (README, the design's one sentence, one measurement file) are not the
subject; the code and tests are.

Scope: ONLY that diff, plus the contracts and execution paths that intersect it
(`src/aiportal/frontdesk/app.py`, `store.py`, `feed.py`, the templates; the rows it reads are
written by `src/aiportal/interview.py` and changed by `src/aiportal/interview_admin.py`; the
schema is `src/aiportal/db.py` lines 128-168; the connection is `open_db_frontdesk`). Assume the
rest is correct unless obviously flawed. No global discovery.

What the change is: read-only pages for weekly signed interviews. New module
`src/aiportal/frontdesk/interview_store.py` (every interview read; the rule "a reader may see an
interview only when `state = 'published' AND withdrawn_at IS NULL`"); routes `/interviews`,
`/interviews/<int>`, `/questions/<id>`; interviews on the home page, a model's profile and the
RSS feed (now ordered by date); a rewritten About page.

## Seats and forcing functions

Each seat writes under its own heading and must try to produce a REACHABLE defect citing
`file:line`: invert the happy path, the hostile input, the out-of-order case, the empty / zero /
boundary case. A seat with nothing writes "no new findings". No style, no contrived edge.

- Axiom Breaker: an invariant the pages assume that the writer side (`interview.py`,
  `interview_admin.py`) does not guarantee.
- Boundary Smuggler: stored text (answers, display name, maker, group titles, questions) and
  request input (ids, question ids) reaching HTML, XML, SQL, logs, headers.
- State Corruptor: rows changing between statements of one request; the newsroom publishing or
  the owner withdrawing while a page is built.
- Protocol Pedant: the feed as a contract (identifiers, dates, order, limits, XML validity) and
  HTTP semantics (status codes, Cache-Control, methods).
- Mechanism Gamer: a test in the range that stays green with the behaviour it names removed.
- Cascade Analyst: database missing, locked, or of another schema version, on each new route.

## Severity vocabulary (use exactly these)

`blocking`: wrong behaviour a reader or the owner can reach (a hidden interview shown, a 500, an
author revealed, an invalid feed). `debt`: a real weakness that does not change behaviour today
(an unpinned rule, a misleading comment). `none`: observation only. Floor: report `blocking` and
`debt`; list the top one or two things you set aside below the floor.

## Do-not-re-raise ledger (already known; do not report these)

- A final whole-branch review already ran 40 mutants (33 killed). Survivors known and accepted:
  visibility dropped from the ANSWERS statement inside `load_interview` (redundant: the interview
  row is checked first in the same snapshot); `ORDER BY answer.position` removed (index order);
  `_LARGEST_ID` off by one.
- Fixed in `4a8891d`: escaping of the "Other models" names is now tested; feed tie order is
  pinned; the limit of 20 is one constant `feed.INTERVIEWS`.
- Known and tracked elsewhere, older than this range: Flask's `int` converter accepts non-ASCII
  digits (`/interviews/<Arabic-Indic 1>` is an alias of id 1); stored control characters reach
  HTML unstripped; a departed model's profile answers 200 when its only published entry is in an
  open matchup, and its name differs between its profile and matchup columns.
- By the owner's ruling: the feed title `Interview with <model>: <group title>`; Greek titles
  shown as stored; the About wording.
- `interview_answer.text` is nullable in the schema and typed `str` in the views: the newsroom
  publishes only when every answer is accepted. Re-raise ONLY if you find a path in
  `interview.py` or `interview_admin.py` that leaves a published interview with a NULL answer.

## Open questions (answer in your own words)

1. My guess is that the weakest point left is the profile page (`app.py`, `profile`), because it
   mixes three sources of truth (roster, matchup entries, interviews). Where do you think the
   weakest point is? Say plainly if my guess is wrong.
2. Is there a way for a reader to learn something about an interview that is open, failed or
   withdrawn (its existence, its model, its timing) from any response, header, status code or
   feed, that neither the tests nor the ledger above covers?
3. Is "ordered by date, ties in build order" the right contract for the feed, or does it break
   something a feed reader relies on?
4. What did you not read? If you cannot explain a behaviour from the code, say so plainly rather
   than constructing a story.

## Reply contract

Keep your chat reply to at most 6000 characters. Write the complete analysis (every seat's prose, every
finding in full) to `.clavity/scratch/i2-capstone/agy-r1.md` - writing that one file is the only exception to
"do not create any file" - and let the chat reply carry only a one-line summary per seat, then the report
blocks this contract requires, then the echo, then the terminal token. If the required blocks cannot fit in
6000 characters, shorten each `detail` and drop the seat lines first. If the driver also asks you to copy your
reply verbatim into its own reply file, that file holds this compact chat reply; the analysis file is a separate one.

After the seat lines and your answers to the four questions, emit one fenced `json` block: an ARRAY
of row objects, one per finding (an empty array if none). These keys are DECLARED and no others are
accepted - `seat`, `id`, `file`, `line`, `quoted_line`, `claim-type`, `evidence`, `trigger`,
`severity`, `detail`. `file` and `quoted_line` are REQUIRED in every row. `quoted_line` must be a
VERBATIM line from `file`. `claim-type` is one of `defect`, `by-design`, `out-of-scope`,
`true-unsupported`, `already-known`. `evidence` is `measured` or `reasoned`. Phrase `trigger` as a
FALSIFIABLE PREDICTION ("with X, GET /y answers 200 and shows Z"; "removing X leaves the suite green").

Then a line `[VERIFIED: <every file you actually read>]`.

Immediately before your terminal verdict, quote verbatim the last line of this brief file
(`.clavity/seams/i2-capstone-r1.md`) that carries at least 8 letters or digits. Quote it exactly.

End with exactly one token as the LAST thing in your reply, nothing after it: `[VERDICT: ALIGNED]`
if you found no `blocking` defect, or `[VERDICT: NEGOTIATE - <one line>]` if you found one.

End of the capstone brief for plan I2, round 1, range 8c51264..4a8891d.
