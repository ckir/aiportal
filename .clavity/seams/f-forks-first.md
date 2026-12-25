# Plan F (front desk): four design forks (agy-first, round 1)

REVIEW-ONLY. Do not edit, create, move, or delete any file, except the one reply file
`.clavity/scratch/f-forks/agy-analysis.md`. Do not run mutating commands, do not install anything
into the repository, do not call the gateway. Any throwaway program you need to run to measure
something goes under `${TMPDIR:-/tmp}/agy-f-forks/`, never in the repository. You may decline.

## Goal and success criterion
Goal: a front desk that shows the newsroom's published matchups, takes blind votes under the
design's rules, and shows a ranking - run locally in this plan, put behind Caddy in a later plan.
Checkable criterion: for each fork, name the test or measurement that would show your choice wrong.

## Read these yourself
- Design: `docs/superpowers/specs/2026-12-22-aiportal-design.md` sections 6.1, 6.7, 6.8, 6.9, 6.10,
  6.11, 7, 8.
- Schema and connection code: `src/aiportal/db.py` (`_SCHEMA`, `open_db`, `open_db_readonly`,
  `transaction`). Newsroom writer: `src/aiportal/newsroom.py`. Run lock: `src/aiportal/cli.py:159`.
- Open items: `TODO.md` lines 70-92 (the "database is locked" item; the `entry` family rule).
- `pyproject.toml`: Python >= 3.14, one runtime dependency (httpx), tests with pytest.
- Scope agreed with the owner: matchups only (news articles and "appreciate" come in plan N2);
  local port now, Caddy and its local socket in plan D; withdrawal of an entry in plan D.

## Measured
- `uv pip compile --python-version 3.14` resolves each of these today: flask 3.1.3 (7 packages),
  starlette 1.11.2 + jinja2 + uvicorn (9), fastapi 0.168.4 + uvicorn + jinja2 (16), litestar 2.25.0
  (22), bottle 0.13.5 (1). Resolving is not the same as working; nothing was run.
- The real database holds one published matchup with three entries. The roster has seven
  families, three entries per matchup, one matchup a day. The site is not public; vote volume
  after launch is unknown and may be a handful per matchup.

## Fork 1 - web framework and templates
Options: Flask + Jinja2; Starlette + Jinja2; FastAPI; Litestar; Bottle; the standard library
alone (`http.server`/`wsgiref` + `string.Template`); something not listed. Consider: the code uses
the blocking `sqlite3` module; the design wants pages that work without script; plan D connects
Caddy over a local socket; signed cookies and a form token are needed.

## Fork 2 - rating method and the minimum-votes rule
The design (6.8) asks for pairwise results (the favourite beats each other entry), a standard
paired-comparison rating that copes with few votes without wild swings and does not reward
appearing more often, and a set minimum of counted votes for a matchup to count.
Options: Elo applied in time order; Bradley-Terry fitted over all results, with or without a
prior; Glicko/TrueSkill-style with uncertainty; a plain win rate with a prior; something else.
Also: what counts as one result (each vote, or each matchup's winner), what the minimum is, and
what the ranking page shows when there is too little data.

## Fork 3 - new tables, and the `entry` family rule
Needed: a reader's vote or skip per matchup; one counted vote per network-range digest per
matchup; the refusal of a late vote or a vote after a skip made in the database when the vote is
saved (6.7); the per-matchup salt; the per-reader column order. Options: one `reaction` table with
a kind column versus separate `vote` and `skip` tables; constraints versus triggers versus a
conditional insert for the refusals; a `reader` table versus the cookie's id stored directly.
Also: add a database-level unique `(matchup_id, family)` on `entry` or leave it to code; and how
an existing database at schema version 1 moves forward.

## Fork 4 - two writers on one database
Today the newsroom is the only writer, under a file lock. The front desk adds a second process
that writes votes at any moment. Options: rely on WAL + busy_timeout + short `BEGIN IMMEDIATE`
transactions in both; a separate database file for votes; a retry layer; something else. Also:
which program may create or migrate the schema, given 6.11's least-privilege text, and what the
front desk does when the file does not exist or is at an older version.

## Open questions - answer each in your own words
1. For each fork: which option, and exactly what (package names, table definitions in SQL, the
   rating formula and its constants)? Cite `path:line` for every claim about this code, and mark
   any claim about a library's behaviour that you did not read in its source as a hypothesis.
2. I suspect the weakest part of any answer is Fork 3's "refused in the database" rule meeting
   Fork 4's concurrency - two requests from one reader or one network range arriving together.
   Where do you think the weakest part is? Say plainly if my guess is wrong.
3. Is there an option or a whole fork this file does not name that the plan will trip over?
4. Is "a rating" even the right thing to show while votes are this few? If you cannot justify a
   method's constants from anything measurable here, say so instead of constructing a reason.

## Reply contract
Keep your chat reply to at most 6000 characters. Write the complete analysis to
`.clavity/scratch/f-forks/agy-analysis.md` - writing that one file is the only exception to "do
not create any file" - and let the chat reply carry a compact summary per fork, then the echo,
then the terminal token.
Immediately before your terminal verdict, quote verbatim the last line of this file that carries
at least 8 letters or digits. Quote it exactly.
Put nothing after the terminal token. It must be the LAST thing in your reply.
End of seam f-forks-first round 1.
