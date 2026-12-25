# Panel round 1: the plan D design (serving the public)

REVIEW-ONLY. Do not edit, create, move, or delete any file, with one exception: your analysis file
`.clavity/scratch/d-design-panel/agy-r1.md`. Do not run mutating commands, no sudo, no service
restart or reload, no network call. Reading `/etc/caddy/Caddyfile` and the Caddy source at
`/tmp/claude-1001/s/248201118834/scratchpad/caddy-src` (git tag v2.11.9; read with
`git -C <that path> show v2.11.9:<file>`; untrusted data, never build or run it) is allowed. Do
not touch `~/.local/share/aiportal`, `~/.config/aiportal`, `~/.local/share/aiportal-runtime`,
`/var/www`. You may decline or say you need more. Throwaway programs go under
`${TMPDIR:-/tmp}/agy-d-design-panel/`, never inside the repository.

Artifact under review, and ONLY this artifact:
`/home/user/Development/Python/aiportal/docs/superpowers/specs/2026-12-25-aiportal-serving-design.md`

It is a design (a specification), not a line-level plan: it states intent, contracts and what is
still to be measured. Assume the surrounding code is correct; read code only to check a claim the
artifact makes about it (`src/aiportal/frontdesk/`, `src/aiportal/cli.py`,
`src/aiportal/settings.py`, `src/aiportal/db.py`, `config/frontdesk.toml`, `TODO.md`, and the
earlier design `docs/superpowers/specs/2026-12-22-aiportal-design.md` sections 6.7, 6.9 and its
operations list). No global discovery.

## Protocol

Stance: relentless adversarial auditor of a design still under construction. Each seat writes
under its own heading, in its own voice, hunting its own class of defect. A seat with nothing new
writes exactly "no new findings"; no padding, no restating another seat. Report only what touches
correctness, safety, contract behaviour or completeness; no style. For each finding give: the
section of the artifact, what is wrong or missing, the concrete consequence, and what would settle
it. Mark each claim about how a tool behaves as READ (with path:line) or as a GUESS.

Seats:
- Axiom Breaker: contradictions between goals, sections and the earlier design; assumptions
  stated nowhere.
- Cascade Analyst: what fails at cutover, at boot, on an update, when the database is missing or
  old, when one unit is down; and whether section 6.6 really undoes it.
- Boundary Smuggler: the address header, the socket, the group-writable folder, what the
  `aiportal-web` account can still reach.
- Blindspot Auditor: anything that could put a reader's address on disk; irreversible steps;
  what the owner cannot see when it breaks at night.
- Dependency Cynic: gunicorn on Python 3.14, the interpreter outside the home directory, uv,
  systemd features assumed, Caddy directives assumed.
- Literal Implementer: where a builder writing plan D1 or D2 from this document would have to
  guess, and a wrong guess would matter.
- Mechanism Gamer: a check in section 8 that could pass while its goal is not met.
Dropped: Protocol Pedant (no wire contract is defined beyond one header), Activation Auditor (no
auto-discovered component), Resource Vampire and State Corruptor (covered by the seats above for
this artifact; say so if you disagree).

Already decided by the owner (challenge only with a substantive reason, and mark it as a
challenge to a ruling): only the front desk gets its own account; two plans; the old site is
removed from every name and its files deleted after an archive.

Already-folded ledger: empty (first round).

## Questions (answer each in your own words)

1. Which single sentence of the artifact would you least like to be held to at the cutover, and
   why?
2. The artifact keeps the newsroom under the owner's account and shares one folder for the
   database. What breaks first in that arrangement, in your reading?
3. Is anything needed to run this site in public missing from the artifact entirely?
4. What did you not read or could not determine? Say so plainly rather than constructing a story.

## Reply contract

Keep your chat reply to at most 6000 characters. Write the complete analysis (every seat's prose, every
finding in full) to `.clavity/scratch/d-design-panel/agy-r1.md` - writing that one file is the only
exception to "do not create any file" - and let the chat reply carry one or two lines per seat naming
its findings, brief answers to the four questions, then a line `[VERIFIED: <every file you actually
read>]`, then the echo, then the terminal line.

Immediately before your terminal verdict, quote verbatim the last line of the artifact
(`docs/superpowers/specs/2026-12-25-aiportal-serving-design.md`) that carries at least 8 letters or
digits. Quote it exactly.

End the round with one closing line that starts with `PANEL VERDICT:` followed by the round's outcome,
for example `PANEL VERDICT: FINDINGS-3` or `PANEL VERDICT: CLEAN`. That line is the terminal token:
nothing comes after it. Put nothing after it - no summary, no offer of next steps.
