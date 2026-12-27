# Capstone Review Round 1: Chief's Suggestions in `aiportal suggestions` (`6c31b8f..265e317`)

Reviewed in `/tmp/agy-chief-suggestions` at HEAD `265e317` (read-only; no test suite run, no gateway calls, small trials under `/tmp/agy-suggest/`).

## Seat Summaries

- **State Corruptor:** no new findings. `_prepare` checks `_version_of(connection, path, *range(1, SCHEMA_VERSION + 1))` before setting `WAL` or `foreign_keys`, so a v3 binary refuses a v4 database untouched; `_UPGRADES` walks `(2, 3, 4)` in order, each inside `BEGIN IMMEDIATE ... COMMIT` with an in-transaction `PRAGMA user_version >= target` guard so concurrent `open_db` callers serialize cleanly and a `SIGKILL` rolls back atomically. `list_suggestions` runs inside `BEGIN` in `cli.py:542` for a consistent cross-table snapshot; `mark_suggestions_done` uses `BEGIN IMMEDIATE` via `open_db_frontdesk` (`busy_timeout = 5000`). `backup.py` (`open_db_readonly`) and `undo.py` (raw `sqlite3.connect` checking version + row counts) handle v4 cleanly.
- **Release Engineer:** `release.py` from live `6c31b8f` (v3 DB, systemd socket-activated front desk) is sound end-to-end: it stops timers, drains services, stops both `.socket` and `.service` (blocking socket activation), takes a v3 `db-backup` while still on `6c31b8f`, checks out and syncs `265e317` in both checkouts, runs `db-upgrade` (v3→v4), then starts front desk and timers. `_way_back` restores the v3 backup cleanly when versions differ (`4` vs `3`), with `/var/lib/aiportal` setgid `2770` + default ACLs (`aiportal.tmpfiles.conf`) preserving `aiportal-web` write access after `cp`/`chmod 660`/WAL. One low doc contradiction left behind: `docs/superpowers/specs/2026-12-25-aiportal-serving-design.md:122` still says `Version 4 stays free for N2a.` despite line 88 being updated in this commit (`RE-1`).
- **Axiom Breaker:** `mark_suggestions_done` executes each item's `UPDATE` sequentially in one transaction without deduplicating or checking against pre-transaction state, so duplicate or overlapping items (e.g. `p1 p1`, `p1-p5 p3`, `p1-p5 p2-p4`) see the uncommitted `handled_at` written by the earlier item, roll back everything, and falsely report `suggestion p3 is already done` or `no new suggestion in p2-p4` while all rows remain `new` (`AB-1`, medium). Regex `_SUGGESTION_IDS` otherwise handles boundaries well (`18`-digit cap fits SQLite int64, `fullmatch` rejects trailing `\n`, `found[4] or found[2]` handles `"0"` because `"0"` is truthy, mixed prefixes `p1-i3` rejected, `repr(item)` escapes control characters).
- **Protocol Pedant:** `cli.py:592` defines `--done` with `nargs="+"` and default `action="store"`, so passing `--done` more than once (`aiportal suggestions --done p1 --done p2`) silently overwrites `args.done` with `['p2']`, exits 0, marks only `p2`, and drops `p1` without warning (`PP-1`, medium). Exit codes, stdout/stderr routing, empty/missing-DB handling, `--done`/`--all` mutual exclusion, and v3-DB refusal are otherwise clean.

## Answers to Open Questions

1. **Riskiest moment in the release:** Not between `db-upgrade` (line 256) and `start _FRONTDESK` (line 259). In that window both checkouts are already at `265e317`, timers are stopped, and both `aiportal-frontdesk.socket` and `.service` are stopped, so no votes arrive; if `start _FRONTDESK` fails, the site is down (502) but the v3 backup taken seconds earlier is 100% lossless. The riskiest moment is **immediately after `start _FRONTDESK` (line 259) and `start _TIMERS` (line 262)**, once live votes or an edition land on the v4 database (including if `fetch` at line 271 fails or a bug surfaces shortly after): because `6c31b8f` refuses a v4 database, rolling back to the v3 backup loses every vote/edition recorded after line 259, leaving roll-forward as the only lossless path. (A secondary sharp moment is hand-running the `# ` restore lines in `_way_back` if a rollback is needed.)
2. **What will annoy the owner reading 35 new suggestions once a week:**
   - **Dense wall of text:** 70+ lines with no blank line between entries (`interview_admin.py:125-126`), making wrapped or multi-line prompts hard to separate and scrolling the `for interviews` section off-screen immediately.
   - **Manual range bookkeeping:** no `--done p-all` / `--done all` shortcut, so the owner must scroll to the top and bottom to read the first and last IDs (`p8-p42`).
   - **Fragile batch typing:** a duplicate/overlapping ID in a hand-typed batch aborts and lies (`AB-1`), and repeating `--done` silently drops earlier IDs (`PP-1`).
   - **No undo:** mistyping a range has no `--undone`/`--new` recovery without raw SQL.
   - **Minor display noise:** every row repeats `new` in the default view, and the footer counts only `done` rows, not how many `new` rows were listed.
3. **Sentences in README or designs no longer true with version 4:**
   - `docs/superpowers/specs/2026-12-25-aiportal-serving-design.md:122`: `Version 4 stays free for N2a.` — directly contradicts line 88 of the same file (updated in this commit).
   - `docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md:185-186, 189, 259`: still describes bare single `--done <id>`, says the `suggestion` table is left alone, and says the parked news plan becomes version 4 (historical I1/I2 spec).
   - `docs/superpowers/specs/2026-12-25-aiportal-serving-design.md:71, 488`: states the live DB is/stays at schema version 3 (historical D1/D2 baseline/constraint).
   - `README.md`: checked in full; lines 95-96 and 129 are accurate for version 4.
4. **Read least / cannot explain:**
   - Did not read the 238-line diff in `tests/test_db.py` (tests are the test audit's subject).
   - Read only lines 260-310 of `src/aiportal/frontdesk/app.py` (DB open/close), not the route handlers.
   - Read lines 1-150 and the diff hunk (282-286) of `docs/superpowers/specs/2026-12-22-aiportal-design.md`, not the rest of the 586-line file.
   - Did not run `pytest` or real `systemd`/`sudo` units (review-only).

## Discarded Items (Below Floor / Contrived)

1. **20-digit bare number hint (`interview_admin.py:150-151`):** `--done 99999999999999999999` prints `say i999... or p999...`, which if followed is then rejected by the 18-digit regex cap. Contrived; nobody types 20-digit suggestion IDs.
2. **Section ordering in `newsroom-status` vs `suggestions` (`cli.py:413`):** `newsroom-status` prints daily edition before interviews while `suggestions`, README, and the bare-number hint put interviews first. Purely cosmetic.

## Findings

```json
[
  {
    "seat": "Axiom Breaker",
    "id": "AB-1",
    "file": "src/aiportal/interview_admin.py",
    "line": 145,
    "quoted_line": "        return [_mark_done(db, item, now) for item in wanted]",
    "claim-type": "correctness",
    "evidence": "Trialed mark_suggestions_done on a fresh v4 DB with p1..p5 all new: ['p1', 'p1'] raised ValueError('suggestion p1 is already done'), ['p1-p5', 'p3'] raised ValueError('suggestion p3 is already done'), ['p1-p5', 'p2-p4'] raised ValueError('no new suggestion in p2-p4'), and after rollback all 5 rows stayed handled_at IS NULL.",
    "trigger": "Running `aiportal suggestions --done p1-p5 p3` when p1..p5 are all new exits 1 with stderr `suggestion p3 is already done` while leaving p1..p5 unmarked (new).",
    "severity": "medium",
    "detail": "Each item updates `handled_at` inside the same uncommitted transaction before later items run, so a repeated or overlapping ID/range sees the earlier item's uncommitted write, fails with a false 'already done' / 'no new suggestion' message, and rolls back the whole batch. Validate all items against pre-transaction state (or check/deduplicate overlapping targets) before mutating, or report duplicate/overlapping arguments honestly."
  },
  {
    "seat": "Protocol Pedant",
    "id": "PP-1",
    "file": "src/aiportal/cli.py",
    "line": 592,
    "quoted_line": "    which.add_argument(\"--done\", nargs=\"+\", metavar=\"ID\", help=\"mark suggestions as handled: p7, i2 or p1-p7\")",
    "claim-type": "cli",
    "evidence": "Verified with the exact argparse parser from cli.py:590-593 that `['suggestions', '--done', 'p1', '--done', 'p2']` yields `args.done == ['p2']` because default action='store' overwrites earlier values.",
    "trigger": "Running `aiportal suggestions --done p1 --done p2` when both are new exits 0, prints only `suggestion p2 marked done`, and leaves p1 unmarked (new).",
    "severity": "medium",
    "detail": "Passing `--done` more than once silently discards every earlier `--done` group. Use `action=\"extend\"` so `--done p1 --done p2` marks both while keeping `args.done is None` when `--done` is omitted."
  },
  {
    "seat": "Release Engineer",
    "id": "RE-1",
    "file": "docs/superpowers/specs/2026-12-25-aiportal-serving-design.md",
    "line": 122,
    "quoted_line": "Version 4 stays free for N2a.",
    "claim-type": "doc",
    "evidence": "Line 88 of the same file was updated in 265e317 to note that version 4 was taken on 2026-12-27 by suggestion.handled_at and N2a takes the next one, leaving line 122 contradicting line 88.",
    "trigger": "Reading `docs/superpowers/specs/2026-12-25-aiportal-serving-design.md` shows line 88 stating version 4 is taken by `suggestion.handled_at` and line 122 stating `Version 4 stays free for N2a.`.",
    "severity": "low",
    "detail": "Update or qualify line 122 so it does not contradict line 88 in the same document."
  }
]
```
