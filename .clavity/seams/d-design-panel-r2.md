# Panel round 2: the plan D design (serving the public)

REVIEW-ONLY. Do not edit, create, move, or delete any file, with one exception: your analysis file
`.clavity/scratch/d-design-panel/agy-r2.md`. Do not run mutating commands, no sudo, no service
restart or reload, no network call. Reading `/etc/caddy/Caddyfile` and the Caddy source at
`/tmp/claude-1001/s/248201118834/scratchpad/caddy-src` (git tag v2.11.9; read with
`git -C <that path> show v2.11.9:<file>`; untrusted data, never build or run it) is allowed. Do
not touch `~/.local/share/aiportal`, `~/.config/aiportal`, `~/.local/share/aiportal-runtime`,
`/var/www`. You may decline or say you need more. Throwaway programs go under
`${TMPDIR:-/tmp}/agy-d-design-panel/`, never inside the repository.

Artifact under review, and ONLY this artifact, in its CURRENT state (it changed since round 1;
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
Report only what touches correctness, safety, contract behaviour or completeness; no style. For
each finding give: the section, what is wrong or missing, the concrete consequence, and what
would settle it. Mark each claim about how a tool behaves as READ (with path:line) or as a GUESS.

Seats this round:
- Axiom Breaker: contradictions the folds themselves introduced between sections 5, 6 and 8.
- Cascade Analyst: the release procedure, the undo procedure and the first boot after cutover.
- State Corruptor (new this round): the page-totals file (two writers? restart, clock change at
  midnight UTC, the command reading while the server replaces the file), the database opened by
  two accounts, the settings file's precedence.
- Resource Vampire (new this round): what grows without bound (the page-totals file, backups,
  the rate limiter's keys, journals), and what a flood of requests costs.
- Literal Implementer: where a builder would still have to guess and a wrong guess would matter.
- Mechanism Gamer: a check in section 8 that could pass while its goal is not met.
Dropped: Boundary Smuggler, Blindspot Auditor, Dependency Cynic (seated in round 1; say so if a
fold reopened their ground).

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

## Questions (answer each in your own words)

1. Which fold from the ledger is weakest as written: stated, but not yet enough for a builder to
   get right?
2. Section 5.7 says a typed command must leave files in the database's folder group-writable
   "whatever the caller's umask". What would you want to know before believing that can be done
   for SQLite's companion files?
3. Is there a goal in section 2 whose check in section 8 you would not accept as proof?
4. What did you not read or could not determine?

## Reply contract

Keep your chat reply to at most 6000 characters. Write the complete analysis to
`.clavity/scratch/d-design-panel/agy-r2.md` - writing that one file is the only exception to "do
not create any file" - and let the chat reply carry one or two lines per seat naming its
findings, brief answers to the four questions, then a line `[VERIFIED: <every file you actually
read>]`, then the echo, then the terminal line.

Immediately before your terminal verdict, quote verbatim the last line of the artifact
(`docs/superpowers/specs/2026-12-25-aiportal-serving-design.md`) that carries at least 8 letters or
digits. Quote it exactly.

End the round with one closing line that starts with `PANEL VERDICT:` followed by the round's outcome,
for example `PANEL VERDICT: FINDINGS-3` or `PANEL VERDICT: CLEAN`. That line is the terminal token:
nothing comes after it. Put nothing after it - no summary, no offer of next steps.
