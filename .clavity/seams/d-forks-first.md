# Plan D forks: serving the front desk to the public

REVIEW-ONLY. Do not edit, create, move, or delete any file, with one exception: your analysis file
`.clavity/scratch/d-forks/agy-analysis.md`. Do not run mutating commands, do not use sudo, do not
restart or reload any service, do not touch `/etc/caddy`, `/var/www`, `~/.local/share/aiportal`,
`~/.config/aiportal` or `~/.local/share/aiportal-runtime`. Reading `/etc/caddy/Caddyfile` is
allowed. No network calls. You may decline or say you need more. Any throwaway program goes under
`${TMPDIR:-/tmp}/agy-d-forks/`, never inside the repository.

Repository `/home/user/Development/Python/aiportal`, branch `main` at `a89db44`.

## Goal and success criterion

GOAL: readers on the internet reach the front desk at `https://kirgoussios.com/`, which today
serves another static site of the owner's (to be removed from that name by the owner's ruling).

SUCCESS, checkable: (a) a reader's vote is counted once per network range using the address
Caddy observed, and a forged address header sent through Caddy is ignored; (b) no reader address
is stored or logged anywhere by the site, including by its web server and proxy; (c) the
front desk accepts connections from Caddy alone; (d) the public-facing process cannot read the
gateway key or the owner's home directory; (e) a slow or idle client cannot exhaust the server;
(f) daily page totals and "readers who acted on more than one day" can be read by the owner;
(g) the owner's other sites in the same Caddyfile keep working, and the change can be undone.

## What exists (read these; cite path:line for any claim)

- Design: `docs/superpowers/specs/2026-12-22-aiportal-design.md` sections 6.9 (lines 386-395),
  and the operations list (lines 455-487: returning readers, secrets, least privilege, backups,
  going public).
- Front desk: `src/aiportal/frontdesk/` (`app.py` `_address` at line 103 reads
  `request.remote_addr`; the in-process rate limiter; `server.py`; `config.py`),
  `src/aiportal/cli.py` lines 225-243 (Flask's development server), `config/frontdesk.toml`.
- Open items: `TODO.md` lines 94-121 and 165-181.
- Machine facts (measured by the driver): Caddy v2.11.9 runs as user `caddy` from
  `/etc/caddy/Caddyfile` (root-owned; also serves the owner's other sites; `kirgoussios.com` and
  `www.` currently `root * /var/www/html` with a JSON access log); the newsroom timer, the front
  desk and the model gateway all run today as systemd USER units of the owner's account, with
  lingering on, from a frozen checkout under `~/.local/share/aiportal-runtime/newsroom`; data in
  `~/.local/share/aiportal/` (SQLite, WAL, schema version 3), secrets in `~/.config/aiportal/`
  (mode 600). `kirgoussios.com` has an A record to this machine and no AAAA record; the machine
  has a global IPv6 address. Dependencies today: flask, httpx only. The owner has passwordless
  sudo and wants the exact root-level changes shown before they are applied.
- Parked plan N2a (news) expects to take schema version 4.

## The forks (give your own call on each, with tradeoffs; challenge the framing where wrong)

F1. The production server. Options seen so far: waitress; gunicorn with one worker and threads;
    another you would name. Constraint to check in the code: the rate limiter and any other
    in-process state.
F2. How far least privilege goes in this plan. Options seen so far: (i) the design in full: two
    system accounts, the running copy and data outside the home directory, system units for
    both programs, the newsroom moved too; (ii) only the front desk gets its own account and a
    system unit, the newsroom stays a user unit of the owner, and the database moves to a
    directory both can write; (iii) both stay user units of the owner, hardened by systemd
    settings, with the design's rule recorded as not met.
F3. The reader's address and the access log. The design says a local socket only Caddy's account
    may open. How should the address reach the application (which header, who strips what), and
    what should happen to Caddy's own access log for this site, which records `remote_ip` today?
F4. Page totals and returning readers. Options seen so far: the application counts into the
    database (a schema change); the application writes daily counts to a file; counts are read
    from a Caddy access log with the address fields removed.
F5. Sequencing. One plan, or two (code changes testable without root; then installation and
    cutover on this machine), and where the backup command and timer, and the "before the site
    is public" fixes in `TODO.md`, belong.

Divergence vectors, for at least two forks: the version that could be done in one hour; the
version with no new dependency; the brute-force baseline that still meets the success criterion.

## Seats

Axiom Breaker (does the design's own rule set contradict itself here?), Cascade Analyst (what
fails at cutover and how is it undone?), Blindspot Auditor (irreversible steps, missing
observability, privacy leaks through logs or error pages), Boundary Smuggler (address spoofing,
header trust, socket permissions), Literal Implementer (what would a builder have to guess?).
Dropped: Mechanism Gamer, State Corruptor (no gate or shared mutable state is being designed
yet). Each seat writes under its own heading; a seat with nothing writes "no new findings".

## Open questions (answer in your own words)

1. My guess is that the hardest part is F2 (accounts and file ownership for one SQLite file in
   WAL mode written by two accounts), not the server or the proxy. Where do you think the
   hardest part is? Say plainly if my guess is wrong.
2. Is there an option for any fork that this brief has not named?
3. Is "a local socket only Caddy may open" still the right mechanism on this machine, or is
   there something that meets criterion (c) better?
4. What here can you not determine from the files (for example how Caddy 2.11 treats a
   client-sent forwarding header by default)? Say so plainly rather than constructing a story;
   the driver will read Caddy's source at the installed tag for anything behavioural.

## Reply contract

Keep your chat reply to at most 6000 characters. Write the complete analysis to
`.clavity/scratch/d-forks/agy-analysis.md` - writing that one file is the only exception to "do
not create any file" - and let the chat reply carry one line per seat, your call on F1 to F5 in
one or two lines each, brief answers to the four questions, then a line
`[VERIFIED: <every file you actually read>]`, then the echo, then the terminal token.

Immediately before your terminal verdict, quote verbatim the last line of this brief file
(`.clavity/seams/d-forks-first.md`) that carries at least 8 letters or digits. Quote it exactly.

End with exactly one token as the LAST thing in your reply, nothing after it:
`[VERDICT: ALIGNED]` if you see no material objection to proceeding with a design along your
calls, or `[VERDICT: NEGOTIATE - <one line>]` if the framing itself is materially wrong.

End of the plan D forks brief, written at a89db44.
