# N1 capstone, round 2: review of the COMMITTED implementation

REVIEW-ONLY. Do not edit, create, move, or delete any file other than the one reply file named
below. Do not run mutating commands (no git commit/reset/checkout/stash, no installs). Do not run
the test suite and do not contact any gateway or network service: you read and reason, the driver
measures. You may decline or say you need more.

## Range and scope

Repository /home/user/Development/Python/aiportal, branch n1-prompt-matchup-newsroom.
Range: 09cb5cc..ffb979f (read it with `git diff 09cb5cc..ffb979f -- <path>` or `git show ffb979f:<path>`).
Review ONLY this code and the paths that intersect it:
- src/aiportal/db.py, newsroom_config.py, chief.py, newsroom.py, cli.py (the two `newsroom-*` commands),
  checks.py (`names_found`, `check_answer`), roster.py (`other_names`, `ordinary_words`, `names()`),
  checker.py (`read_one_object`), settings.py (three new fields), testing/standin.py (two hooks)
- config/newsroom.toml, config/prompts.toml, config/roster.toml
- ops/dev/aiportal-newsroom.service, ops/dev/aiportal-newsroom.timer
- tests/test_db.py, test_newsroom_config.py, test_chief.py, test_newsroom.py, test_cli.py,
  test_checks.py, test_roster.py, test_settings.py
Excluded: docs/ and README.md (prose), uv.lock. Older code (gateway.py and the rest) is in scope
only where a path through the new code reaches it. No open-ended discovery elsewhere.

What it is: `aiportal newsroom-run`, fired every 15 minutes under a file lock, once a day starts an
"edition": an editor-in-chief model picks a prompt and up to four editor models of different
families; each is asked for an answer through a local OpenAI-compatible gateway; plain code checks
each answer (authorship from the X-Routed-Via header, length, refusal, naming any AI model/family/
maker); standbys replace failed editors; a matchup is published into SQLite only with at least two
entries of different families, else the prompt is returned at the deadline. Rules that must hold are
in docs/superpowers/plans/2026-12-24-aiportal-n1-prompt-matchup-newsroom.md ("Global Constraints",
"Decisions made here") and the design docs/superpowers/specs/2026-12-22-aiportal-design.md section 6.

## What round 1 did not read, and this round must

Round 1 returned no findings, and its own list of files read shows it did NOT open: any test file,
src/aiportal/roster.py, newsroom_config.py, checker.py, settings.py, testing/standin.py,
config/roster.toml, and all but the tail of src/aiportal/cli.py. A round that finds nothing says
what it covered, not what the code is. This round reads THOSE files in full first, then newsroom.py
again with the tests beside it.

## Seats (each under its own heading, in its own voice; "no new findings" rather than padding)

New this round:
- Test Skeptic: for each rule the plan's Global Constraints state, name the test that pins it and
  say what single-line change to the code would leave that test green. Read the test bodies.
- Operator's Eyes: run through `newsroom-status` (cli.py) line by line as the owner would read it
  on a bad day; where does a printed line say something the database does not support, or stay
  silent about a failure?
- Config Fuzzer: config/newsroom.toml, prompts.toml and roster.toml are hand-edited by the owner;
  which plausible slip (a duplicate id, an empty list, a chief id that is not on the roster, a zero
  or negative number, min above max, a prompt id reused, two editors sharing a name) is accepted by
  the loaders and then breaks or silently misleads the newsroom?
Kept from round 1:
- State Corruptor: out-of-order, repeated, killed or concurrent firings; rows left in a state no code handles.
- Boundary Smuggler: model output and gateway headers are untrusted; what reaches the database, the
  terminal, or a published entry that should not.
Dropped this round: Axiom Breaker, Cascade Analyst, Protocol Pedant (seated in round 1).

Every finding must be REACHABLE and cite file:line: a concrete input, state or sequence of events,
what happens, what should happen. No stylistic points and no contrived edges.

Severity vocabulary (use exactly these): `blocking` = wrong behaviour reachable in normal operation or
on an ordinary failure (wrong byline, a published matchup breaking a rule, lost or duplicated work,
the key exposed, a command that lies or crashes); `debt` = real but only wording, comments, or test
strength; `none` = withdrawn. Floor: below `debt` do not report, but list the top 1-2 things you
discarded below the floor.

## Do-not-re-raise ledger (already known; each is fixed, decided, or tracked)

1. A name followed by a digit matches; an ordinary-word name matches only in its exact capitalisation, anywhere in a sentence (decided).
2. Names spelled oddly on purpose ("0penAI", "G P T"), superscripts after a name, names directly after CJK text: accepted limits.
3. "Google" and "MiniMax" are ordinary words: lower-case "google" / "minimax" (and so lower-case ids like "minimax-m3.1-flash") pass on purpose; "Minimax", "MINIMAX", "GOOGLE" are found again since the round-1 fold.
4. An answer naming an off-roster model ("I am Claude") passes: the design covers roster names only.
5. First open of a brand-new database file can fail at once with "database is locked" if another connection is creating it: tracked.
6. A chief call crossing local midnight dates the edition the next day: tracked.
7. `complete()` failing to open its call log after the attempt row is committed leaves one counted call and a null-outcome attempt, closed by the next firing: tracked.
8. gateway.py reports httpx.ConnectTimeout as "timeout", not "unreachable": tracked.
9. Tests in tests/test_newsroom.py and tests/test_cli.py use the shipped config values and the shipped bank of six prompts: tracked.
10. Prompts rotate longest-rested first with the most recently run left out (owner's decision).
11. When the first chief candidate's call fails, plain code picks; the next candidate is not asked (plan).
12. One edition a day; an edition returned early in the day gets no second try (plan).
13. `main` catches every sqlite3.DatabaseError for the newsroom commands, so a programming error prints one line: known.
15. `entry` has no database-level unique (matchup_id, family); the rule is enforced in code by settle's count and by standby exclusion (round 1, below the floor).
16. At the cap `appoint_standby` writes the `cap_reached` note once per unreplaced failed assignment; the note is one row per day and kind (round 1, below the floor).
14. The prompt "favourite-writing" invites a poem while the instructions ask for 150-450 words of prose: with the owner.

## Open questions (answer each in your own words, in the analysis file)

1. My guess is that the weakest tests are the ones built on hand-made database rows (the helpers
   near the top of tests/test_newsroom.py), because the rows may describe states the code never
   produces. Which test do YOU trust least to fail when its rule is broken, and what change would
   slip past it? Say plainly if my guess is wrong. Round 1 declined this question for not having
   read the tests; this round has no such excuse.
2. Is there a way for the owner to believe the newsroom is healthy from `newsroom-status` while it
   has in fact published nothing for days? Describe the exact database state.
3. Is "roster models that answered in the last 24 hours" the right signal for the warning, or does
   it mislead in a case you can construct from the code?
4. What did you NOT examine this round? If you cannot explain something you read, say so plainly
   rather than constructing a story.

## Reply contract

Write the complete analysis (every seat's prose, every finding in full, the four answers) to
`.clavity/scratch/n1-capstone/agy-r2.md`; writing that one file is the only exception to "do not
create any file". Any throwaway program goes under `${TMPDIR:-/tmp}/agy-n1-capstone/`, never inside
the repository. Keep your chat reply to at most 6000 characters: a one-line summary per seat, then
the blocks below. If they cannot fit, shorten each `detail` and drop the seat lines first.

Emit one fenced `json` block: an ARRAY of row objects, one per finding (an empty array if none).
Only these keys are accepted: `seat`, `id`, `file`, `line`, `quoted_line`, `claim-type`, `evidence`,
`trigger`, `severity`, `detail`. `file` and `quoted_line` are REQUIRED in every row; `quoted_line`
must be a VERBATIM line from `file` at ffb979f. `claim-type` is one of `defect`, `by-design`,
`out-of-scope`, `true-unsupported`, `already-known`. `evidence` is `measured` or `reasoned`.
Phrase `trigger` as a FALSIFIABLE PREDICTION the driver can run (for example "with X in state Y,
run_once publishes with one entry" or "removing line N leaves the suite green").

Then a `[VERIFIED: <file>, ...]` block naming every file you actually read.

Immediately before your terminal verdict, quote verbatim the last line of this file that carries at
least 8 letters or digits. Quote it exactly.

Put nothing after the terminal token. It must be the LAST thing in your reply - no summary, no offer
of next steps. Order: your report, the json block, the `[VERIFIED: ...]` block, the quoted line,
then exactly one of `[VERDICT: ALIGNED]` (no blocking finding) or `[VERDICT: NEGOTIATE - <reason>]`
(you found blocking defects) or `[VERDICT: REJECTED - <reason>]`.

End of the N1 capstone round two brief 9d27b5e3.
