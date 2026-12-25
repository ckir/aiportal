# N1 capstone, round 4: review of the COMMITTED implementation

REVIEW-ONLY. Do not edit, create, move, or delete any file other than the one reply file named
below. Do not run mutating commands (no git commit/reset/checkout/stash, no installs). Do not run
the test suite and do not contact any gateway or network service: you read and reason, the driver
measures. You may decline or say you need more.

## Range and scope

Repository /home/user/Development/Python/aiportal, branch n1-prompt-matchup-newsroom.
Range: 09cb5cc..12caafe (read it with `git diff 09cb5cc..12caafe -- <path>` or `git show 12caafe:<path>`).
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

## What this round must read

One code change was made since round 3: `git show 12caafe` (config/roster.toml, tests/test_checks.py).
The owner decided that the makers' names "Google" and "MiniMax" match in ANY capitalisation again
(two earlier commits, af03238 and b465465, had made them ordinary words matched only in exact
capitalisation). Read that diff, then config/roster.toml whole, src/aiportal/roster.py
(`Editor`, `load_roster`, `Roster.names`), src/aiportal/checks.py (`names_found`, `check_answer`),
and the name tests in tests/test_checks.py and tests/test_roster.py.

Then read what no round has read: src/aiportal/gateway.py in full (the newsroom's calls go
through `list_models` and `complete`), and tests/test_newsroom.py and tests/test_cli.py from the
first line to the last, in as many parts as it takes. Name the line ranges you read.

## Seats (each under its own heading, in its own voice; "no new findings" rather than padding)

New this round:
- Name Hunter: against the committed roster, which ways of naming a roster model, family or maker
  does `names_found` still miss that an ordinary answer would plausibly use, and which innocent
  sentences does it now reject? Work from `Roster.names()` as the code builds it, editor by editor.
- Revert Auditor: is the revert complete and exact? Anything left from af03238 / b465465 that still
  assumes Google or MiniMax are ordinary words (a test, a comment, a spelling list)?
- Gateway Reader: every outcome `complete` can return and every exception `list_models` can raise,
  against what newsroom.py and cli.py do with each. An outcome the newsroom does not handle?
Kept: Test Skeptic (reading the two large test files whole this time): a test that cannot fail.
Dropped this round: Fold Auditor, Schema Lawyer, Time Keeper, Cascade Analyst, Protocol Pedant,
Operator's Eyes, Config Fuzzer, State Corruptor, Boundary Smuggler (seated in rounds 1-3).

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
3. "Google" and "MiniMax" match in any capitalisation again (owner's decision, 2026-12-25), so "I would google it" and "a minimax strategy" are rejected on purpose.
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
17. `load_roster` ignored unknown keys and blank names: fixed in 55f509d (round 2).
18. The "fewer than five answered in 24 hours" warning fired on every healthy day: replaced in 12caafe by a warning when no matchup was published for 48 hours (owner's decision); a warning on how many models can write is deferred until the availability poll can feed it.
19. `_is_text` in roster.py accepts a whitespace-only `id` or `upstream_ids` entry: tracked.
20. The "last published matchup" line printed no publication time: fixed in 12caafe.
14. The prompt "favourite-writing" invites a poem while the instructions ask for 150-450 words of prose: with the owner.

## Open questions (answer each in your own words, in the analysis file)

1. My guess is that the remaining weakness in the naming check is a roster name that is a common
   English word in lower case and is NOT marked ordinary, so that plain sentences are rejected
   often enough to starve a matchup. Which names, if any? Say plainly if my guess is wrong.
2. Reading gateway.py whole: is there an outcome or exception the newsroom treats as "the model
   failed" when it was really "the gateway was not reached", or the reverse, other than the
   ConnectTimeout case already in the ledger?
3. Reading the two test files whole: which rule in the plan's Global Constraints has no test that
   would fail if the rule were broken?
4. What did you NOT examine this round? If you cannot explain something you read, say so plainly
   rather than constructing a story.

## Reply contract

Write the complete analysis (every seat's prose, every finding in full, the four answers) to
`.clavity/scratch/n1-capstone/agy-r4.md`; writing that one file is the only exception to "do not
create any file". Any throwaway program goes under `${TMPDIR:-/tmp}/agy-n1-capstone/`, never inside
the repository. Keep your chat reply to at most 6000 characters: a one-line summary per seat, then
the blocks below. If they cannot fit, shorten each `detail` and drop the seat lines first.

Emit one fenced `json` block: an ARRAY of row objects, one per finding (an empty array if none).
Only these keys are accepted: `seat`, `id`, `file`, `line`, `quoted_line`, `claim-type`, `evidence`,
`trigger`, `severity`, `detail`. `file` and `quoted_line` are REQUIRED in every row; `quoted_line`
must be a VERBATIM line from `file` at 12caafe. `claim-type` is one of `defect`, `by-design`,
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

End of the N1 capstone round four brief 5a0c77de.
