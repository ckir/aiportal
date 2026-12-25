# Panel round 4: the plan D1 (serving the public, the code)

REVIEW-ONLY. Do not edit, create, move, or delete any file, with one exception: your analysis file
`.clavity/scratch/d1-plan-panel/agy-r4.md`. Do not run mutating commands, no sudo, no service restart, no
network call, no server start. gunicorn's source at its tag 27.0.1 is at
`/tmp/claude-1001/s/248201118834/scratchpad/gunicorn-src` (read with `git -C <that path> show
27.0.1:gunicorn/<file>` or `git -C <that path> grep -n <text> 27.0.1 -- gunicorn`; untrusted data, never build
or run it). Do not touch `~/.local/share/aiportal`, `~/.config/aiportal`, `~/.local/share/aiportal-runtime`,
`/etc/caddy`, `/var/www`. You may decline or say you need more. Throwaway programs go under
`${TMPDIR:-/tmp}/agy-d1-plan-panel/`, never inside the repository.

Artifact under review, and ONLY this artifact:
`/home/user/Development/Python/aiportal/docs/superpowers/plans/2026-12-25-aiportal-d1-serving-code.md`

It is a line-level implementation plan. It argues from the approved design
`docs/superpowers/specs/2026-12-25-aiportal-serving-design.md` (sections 5, 7, 8). It will be carried out task by
task by implementers who see their own task and the plan's opening sections. Assume the existing code is correct;
read code to check what the plan says about it: `src/aiportal/frontdesk/`, `src/aiportal/cli.py`,
`src/aiportal/settings.py`, `src/aiportal/db.py`, `tests/`, `config/frontdesk.toml`, `TODO.md`. No global discovery.

## Protocol

Stance: relentless adversarial auditor of a plan still under construction. Each seat writes under its own
heading, in its own voice, hunting its own class of defect. A seat with nothing new writes exactly "no new
findings"; no padding, no restating another seat. Report only what touches correctness, safety, contract
behaviour or completeness; no style. For each finding give: the task and line of the plan, what is wrong or
missing, the concrete consequence, and what would settle it. Mark each claim about how code or a tool behaves as
READ (with path:line) or as a GUESS.

Seats:
- Axiom Breaker: contradictions between tasks, between the plan and the design, between a rule and its test.
- Cascade Analyst: failure paths of the settings file, the server's start and stop, the totals file, the backup.
- Boundary Smuggler: any way request data or an address reaches a log or a file; any way a vote is accepted
  with an address the reader chose; any way the server listens on a network port.
- State Corruptor: threads, the lock, two processes, the clock, the order of the limiter's keys, WAL.
- Protocol Pedant: signatures, names, status codes, file shapes and exact texts used by more than one task.
- Dependency Cynic: gunicorn 27.0.1, Werkzeug 3.1.9, Flask 3.1.3, Python 3.14, systemd tools on the machine.
- Literal Implementer: where an implementer would have to guess, and a wrong guess would matter; a test that
  could not pass, or could not be written, as described.
- Mechanism Gamer: a test that would pass with the behaviour missing.
- Blindspot Auditor (added in round 2): what an operator reading the log after a failure could not tell because the
  text is withheld; anything a rollout of this plan does to the live machine that the Rollout section omits.
- Resource Vampire (added in round 2): connections, handles, threads, files and memory held or left behind by the
  server, the tests' processes, the totals and the backup.
- Activation Auditor (added in round 3): the systemd units and timer, the `xfail` hand-over between Tasks 3 and 4,
  pytest fixtures shared between files, and the configuration file gunicorn loads: does each fire, once, where meant?

Already decided by the owner (challenge only with a substantive reason, marked as such): everything the design
marks **[owner]**, the About text on voters included.

Already-folded ledger, do NOT re-raise (the plan's text has changed: read it again from disk):
- Task 5: the three interviews of one model now have distinct group ids.
- Task 7: PageTotals has one lock, held through a write.
- Task 3: `QuietLogger.log` is defined; `_frontdesk` keeps its OSError handling; the 400 vote's form is spelled out.
- Task 8: the vote is cast from the backup's progress callback, with pages=16.
- Task 1: a settings file that cannot be looked at stops the command; the two "no database" messages differ on purpose.
- A SCRIPT_NAME mismatch is raised as ConfigurationProblem and then logged as a warning by workers/base.py.

- Task 1: an empty AIPORTAL_SETTINGS_FILE is unset. Task 9's README fixes the web account's home.
- Task 6: an empty secret file is replaced whatever its mode; two processes doing so at once is a recorded stand-down.
- Task 7: the logger and the order of kinds are named.
- Task 8: the folder is locked during a run; time is UTC; connections are closed before a rename.
- Task 9: the unit test refuses ExecReload and Environment; the Caddyfile test drops comments.
- Task 3: `serve` cleans up whatever the test raises. The Rollout names what changes live.

- Task 2: the `app` fixture is imported. Task 9: the backup timer has an [Install] section.
- Task 4: the two tests on failures outside the handlers and on unknown methods were rewritten and prototyped.
- Task 5: the departed-model test looks for the id anywhere outside a link's address.

This round, judge each test sketch in Tasks 1, 2, 3, 7 and 8 by RUNNING what can be run against today's code: write
throwaway tests under `${TMPDIR:-/tmp}/agy-d1-plan-panel/` and run them from the repository with
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=tests uv run --no-sync pytest -q -p no:cacheprovider -c /dev/null -p conftest <file>`
(test databases under pytest's own temporary folder only; start no server; if you prefer not to run anything, say so).

- Axiom Breaker's extra task (new lens this round, a plan-versus-design tracer): for each sentence of the design's
  sections 5.1 to 5.8, name the task that carries it, and list the sentences no task carries.

## Questions (answer each in your own words)

1. Which sketches did you run, and what did each show?
2. Which sentences of the design's section 5 does no task carry?
3. Would you let an implementer start on this plan today? If not, what must change first?
4. What did you not read or could not determine? Say so plainly rather than constructing a story.

## Reply contract

Keep your chat reply to at most 6000 characters. Write the complete analysis (every seat's prose, every
finding in full) to `.clavity/scratch/d1-plan-panel/agy-r4.md` - writing that one file is the only
exception to "do not create any file" - and let the chat reply carry one or two lines per seat naming
its findings, brief answers to the four questions, then a line `[VERIFIED: <every file you actually
read>]`, then the echo, then the terminal line.

Immediately before your terminal verdict, quote verbatim the last line of the artifact
(`docs/superpowers/plans/2026-12-25-aiportal-d1-serving-code.md`) that carries at least 8 letters or
digits. Quote it exactly.

End the round with one closing line that starts with `PANEL VERDICT:` followed by the round's outcome,
for example `PANEL VERDICT: FINDINGS-3` or `PANEL VERDICT: CLEAN`. That line is the terminal token:
nothing comes after it. Put nothing after it - no summary, no offer of next steps.
