# Fork: how to cut the interviews work into plans

REVIEW-ONLY. Do not edit, create, move, or delete any file. Do not run mutating commands. Respond
with analysis only. The one exception: write your complete analysis to
`.clavity/scratch/interviews-plan-split/agy.md`. Anything you must run goes in
`${TMPDIR:-/tmp}/agy-interviews/`, outside the repository. No network or model-gateway call.
You may decline or say you need more.

Repository /home/user/Development/Python/aiportal, branch `i1-interviews`. The approved design is
`docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md` (read it in full; sections 6.2
and 6.7 changed today). The trial is `docs/measurements/2026-12-25-interview-trial.md`.

Goal: the feature reaches the live site with no moment in which (a) the newsroom timer or the
front desk refuses to start, or (b) an interview is visible that the owner cannot take down.
Success is checkable: after each merge to main, the 15-minute timer and the front desk both run
from one checkout against one database file.

Facts to check yourself: `src/aiportal/db.py` (`SCHEMA_VERSION`, `open_db_frontdesk` and what
version it accepts), `ops/dev/aiportal-newsroom.service`, `ops/dev/aiportal-frontdesk.service`,
`src/aiportal/frontdesk/app.py`, `src/aiportal/newsroom.py` (`run_once`).

Options, stated evenly:
- A. One plan: schema, question file and settings, newsroom scheduling and calls, commands
  (suggestions, withdraw, restore, status), then pages and feed. One merge, one rollout.
- B. Two plans. First: schema, settings, newsroom, commands; the front desk only learns to accept
  the new schema version. Interviews are made and stored but shown nowhere. Second: pages, feed,
  About text.
- C. Two plans cut the other way, or three; say where.
- D. Something not named here.

Seats (each under its own heading; "no new findings" when empty): Cascade Analyst (what breaks at
each merge boundary), State Corruptor (data made by plan one that plan two must read),
Literal Implementer (which cut leaves the least to guess), Resource Vampire (review and rollout
cost per cut). Dropped on purpose: Boundary Smuggler, Translator (no model text or wording is at
issue in this fork).

Open questions, answer in your own words:
1. Where is the real risk in this feature concentrated, and does either cut isolate it? If you
   think it is somewhere this brief does not look, say so.
2. Is there a cut neither A nor B names that is better?
3. Is "plans" even the right unit to decide here, or is the real decision something else (for
   example what is rolled out when)?
4. If you cannot tell from the code how long interviews would sit unseen under B, say so plainly.

Reply: at most 6000 characters in chat (one line per seat, your pick with reasons and
`path:line` evidence, what would change your mind, a `[VERIFIED: files read]` block); the full
analysis in the file named above. Immediately before your terminal verdict, quote verbatim the
last line of the design document that carries at least 8 letters or digits. End with exactly one
line `[VERDICT: ALIGNED]`, `[VERDICT: NEGOTIATE - <reason>]` or `[VERDICT: REJECTED - <reason>]`
(ALIGNED here means: you have a pick and see no blocker), and put nothing after it.
