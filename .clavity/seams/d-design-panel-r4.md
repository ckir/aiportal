# Panel round 4: the plan D design (serving the public)

REVIEW-ONLY. Do not edit, create, move, or delete any file, with one exception: your analysis file
`.clavity/scratch/d-design-panel/agy-r4.md`. Do not run mutating commands, no sudo, no service
restart or reload, no network call. Reading `/etc/caddy/Caddyfile` and the Caddy source at
`/tmp/claude-1001/s/248201118834/scratchpad/caddy-src` (git tag v2.11.9; read with
`git -C <that path> show v2.11.9:<file>`; untrusted data, never build or run it) is allowed. Do
not touch `~/.local/share/aiportal`, `~/.config/aiportal`, `~/.local/share/aiportal-runtime`,
`/var/www`. You may decline or say you need more. Throwaway programs go under
`${TMPDIR:-/tmp}/agy-d-design-panel/`, never inside the repository.

Artifact under review, and ONLY this artifact, in its CURRENT state (it changed since round 3;
read the whole file again from the top, not a diff):
`/home/user/Development/Python/aiportal/docs/superpowers/specs/2026-12-25-aiportal-serving-design.md`

It is a design (a specification), not a line-level plan. Assume the surrounding code is correct;
read code only to check a claim the artifact makes (`src/aiportal/frontdesk/`,
`src/aiportal/cli.py`, `src/aiportal/settings.py`, `src/aiportal/db.py`, `config/frontdesk.toml`,
`TODO.md`). No global discovery.

## Protocol

Stance: relentless adversarial auditor of a design still under construction. Each seat writes
under its own heading, in its own voice, hunting its own class of defect. A seat with nothing new
writes exactly "no new findings"; no padding, no restating another seat or the ledger below.

Severity floor for this round. This artifact is a DESIGN. Plan D2 (installation and cutover)
gets its own line-level plan, written against the code after D1 is merged, and its own panel.
Report a finding only if it is one of: (a) a contradiction inside the artifact; (b) a goal of
section 2 that the design as written cannot meet or cannot prove; (c) a decision missing whose
absence would make plan D1 (the code) wrong, not merely less detailed; (d) a factual claim about
a tool or the code that is false. The exact commands, unit directives and ordering of D2's steps
are below the floor unless they make a goal unreachable. Name the top one or two things you set
aside below this floor.

Seats this round:
- Axiom Breaker: contradictions introduced by the round 3 folds.
- Cascade Analyst: any failure path of D1's code contracts still unstated.
- Dependency Cynic: claims the artifact makes about gunicorn, Caddy, systemd or SQLite that are
  stated as fact without a source or a [to measure] mark.
- Blindspot Auditor (rotated back in for the final pass): the one privacy promise (no reader
  address on disk): is there any path left by which this design, built exactly as written,
  writes one?
Dropped: the other seats, seated in rounds 1 to 3.

Already decided by the owner (challenge only with a substantive reason, marked as a challenge to
a ruling): only the front desk gets its own account; two plans; the old site is removed from
every name and its files deleted after an archive.

## Already-folded ledger (do NOT re-raise; these are in the artifact now)

- The old database file is renamed after the move, and the undo procedure covers the rename, the
  cookie secret and copying votes back with SQLite's backup facility.
- A request with no usable address is refused before the rate limiter.
- The non-ASCII digit rule covers every numeric route.
- The owner's running programs do not gain a new group; D2 measures one of two remedies and
  proves cross-account writes before proceeding.
- Files created in the database's folder get the group and group write whatever the umask.
- Backups live outside the folder the public-facing account can write.
- Caddy's error log attaches the request, address included, on a 5xx even without a `log`
  directive; D2 measures an error route against a global log change and proves it live.
- Logs: path and query string included in the no-leak rule; gunicorn's own failure lines to be
  read in its source.
- Page totals are read on start; an unreadable file is moved aside; the file sits in the
  database's folder.
- Port 80 gets separate site blocks for the two aiportal names.
- Replacing an empty cookie secret is atomic, mode 600, and logged without the secret.
- One settings file with a stated lookup order; an unreadable or unknown-key file stops the
  command.
- Template placeholders: only `@OWNER@`.
- Section 8: G1, G3, G6 and G9 checks widened (style sheet, a real vote, http and https, forced
  400/413/502, Caddy's journal, twice as many slow clients as threads, validate the backup,
  run the undo script once).
- Releases after D2 follow one scripted procedure that moves both running copies together.
- G6 has a bar (five seconds with twice as many slow connections as threads) and Caddy reads
  the body whole first for this site.
- Stand-downs recorded: header letter case; gunicorn on Python 3.14 and the interpreter outside
  the home directory are marked to measure.
- Round 2: the undo always copies the new database back, names the old place outright in the
  owner's settings file, disables the system units and waits for the newsroom to be at rest.
- Round 2: the owner's units set no database path in their environment; the owner's settings
  file is the single source.
- Round 2: the release procedure waits for the newsroom, stops the front desk, takes a backup,
  synchronises both environments, and says how to go back.
- Round 2: SQLite's companion files take the database file's mode whatever the umask (measured:
  660 under umask 077, SQLite 3.46.1); the page-totals file is written by the front desk only.
- Round 2: settings file: first found only, no merging; keys are the environment variables'
  names; a named file that does not exist is an error.
- Round 2: the rate limiter stays bounded (periodic eviction and a ceiling).
- Round 2: a failed backup copy is removed; copies get their final name only after the check.
- Round 2: page totals: unparseable file moved aside with a time to the second; unopenable file
  left alone and nothing written; one writer.
- Round 2: section 8: a skip instead of a vote for the live checks; the forged address in a
  different range; markers as well as the address in the G3 search with forced 411 and 500; G5
  from inside the unit's restrictions; G8 checks integrity, location and mode; `www` keeps the
  path.
- Round 2: a deliberate flood of ordinary page requests is a stated non-goal.
- Round 2: Caddy logs at error level again if an error route itself fails.

- Round 3: the service is enabled at boot as well as socket-activated; section 6.2 no longer
  says the 502 case is settled.
- Round 3: the server fails closed with no socket and no path; gunicorn's default bind is to be
  read in its source.
- Round 3: page totals: wrong-shape files are unparseable; a failed write is logged, retried,
  leaves no temporary file and never fails a reader's request.
- Round 3: the settings file refuses `AIPORTAL_SETTINGS_FILE` and empty values.

## Questions (answer each in your own words)

1. Is this design ready to hand to the owner for approval? If not, name the one thing that must
   change first.
2. Which [to measure] item is most likely to come back with an answer that forces a design
   change, not just a detail?
3. What did you not read or could not determine?

## Reply contract

Keep your chat reply to at most 6000 characters. Write the complete analysis to
`.clavity/scratch/d-design-panel/agy-r4.md` - writing that one file is the only exception to "do
not create any file" - and let the chat reply carry one or two lines per seat naming its
findings, brief answers to the three questions, then a line `[VERIFIED: <every file you actually
read>]`, then the echo, then the terminal line.

Immediately before your terminal verdict, quote verbatim the last line of the artifact
(`docs/superpowers/specs/2026-12-25-aiportal-serving-design.md`) that carries at least 8 letters or
digits. Quote it exactly.

End the round with one closing line that starts with `PANEL VERDICT:` followed by the round's outcome,
for example `PANEL VERDICT: FINDINGS-3` or `PANEL VERDICT: CLEAN`. That line is the terminal token:
nothing comes after it. Put nothing after it - no summary, no offer of next steps.
