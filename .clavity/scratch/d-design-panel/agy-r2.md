# Panel Round 2: Plan D Design (`docs/superpowers/specs/2026-12-25-aiportal-serving-design.md`)

Commit: `158a567` (branch `main`, clean working tree). Review-only.

## Axiom Breaker

### A1. `settings.toml` "first found wins" contradicts undo (5.7, 6.1, 6.6)
- **What is wrong:** Section 5.7 states `settings.toml` is looked up first-found-wins: `AIPORTAL_SETTINGS_FILE`, then `~/.config/aiportal/settings.toml`, then `/etc/aiportal/settings.toml` (lines 270–272). Section 6.1 installs `/etc/aiportal/settings.toml` pointing to `/var/lib/aiportal` (lines 316–317). Section 6.6 says undo works by "removing the database's place from the owner's settings file" (lines 408–409) and never removes or disables `/etc/aiportal/settings.toml`.
- **Consequence:** If the undo script deletes `~/.config/aiportal/settings.toml` rather than stripping the database key from it, the owner's commands silently fall through to `/etc/aiportal/settings.toml` and keep reading/writing `/var/lib/aiportal` while the old front desk reads `~/.local/share/aiportal`.
- **What settles it:** State explicitly in 6.6 whether undo edits the owner's file to keep it present (without `db_file`) or also removes/renames `/etc/aiportal/settings.toml`. (READ: spec lines 270–275, 316–317, 408–409.)

### A2. Environment precedence contradicts undo (5.7, 6.2, 6.6)
- **What is wrong:** Section 5.7 states "A variable in the environment still wins over the file" (lines 272–273). Section 6.2 adds the database's new path (and `UMask=0007`) to the owner's newsroom and backup user units (lines 329–330). Section 6.6 reverts only the owner's `settings.toml` and never reverts those user units (lines 408–410).
- **Consequence:** After undo, restarting the newsroom timer still writes new editions to `/var/lib/aiportal/aiportal.db` instead of the restored `~/.local/share/aiportal/aiportal.db`, splitting state silently.
- **What settles it:** Add reverting the newsroom and backup user units (and `systemctl --user daemon-reload`) to 6.6 before starting the timer. (READ: spec lines 272–273, 329–330, 408–410.)

## Cascade Analyst

### CA1. Release procedure skips in-flight newsroom runs, pre-upgrade backup, dependency updates, and commit reporting (6.2)
- **What is wrong:** Section 6.2 specifies: `(timer stopped, both copies moved, database upgraded if needed, front desk restarted, timer started) and checks both report the same commit` (lines 340–345).
- **Consequence:** (a) Stopping a systemd `.timer` does not wait for an already-running `aiportal-newsroom.service` to finish, so code move or `db-upgrade` can race a live run. (b) Running `db-upgrade` before stopping `aiportal-frontdesk.service` leaves the old code serving against the new schema during the upgrade, with no pre-upgrade backup or rollback step if `db-upgrade` fails. (c) Moving git checkouts alone does not refresh `/opt/aiportal`'s virtualenv when dependencies change, nor `/etc/aiportal/*`. (d) Neither D1 nor D2 defines how the running front desk reports its commit.
- **What settles it:** Specify waiting for `aiportal-newsroom.service` to be inactive, taking a backup before `db-upgrade`, stopping the front desk during a schema upgrade, defining the virtualenv/config step, and specifying the non-public commit check. (READ: spec lines 340–345; GUESS: standard systemd `.timer` semantics.)

### CA2. Undo procedure omits non-vote state, service stop, stale WAL/SHM, and unit enable/disable symmetry (6.6)
- **What is wrong:** Section 6.6 checks only "if the new database has any vote or published piece the old one lacks" (lines 406–407), omits stopping `aiportal-newsroom.service` (stops only the timer), omits cleaning up stale `-wal`/`-shm` next to the renamed old DB, and omits disabling `aiportal-frontdesk.socket`/`service` and re-enabling the old user unit (which 6.2 disabled at line 331).
- **Consequence:** Post-cutover interviews, withdrawals, suggestions, or notes can be dropped on undo; a reboot can bring the new system unit back up; and the old user unit stays disabled across reboots.
- **What settles it:** Stop both newsroom timer and service, copy back if the new DB differs in *any* table (or compare max row/mtime / always backup), clean stale `-wal`/`-shm` before renaming/restoring, disable the system socket/service, and re-enable the old user unit. (READ: spec lines 331, 404–410.)

### CA3. First-boot ordering for the `/run` socket and front desk service is unspecified (6.2)
- **What is wrong:** Section 6.2 says the socket lives under `/run` (line 325) and the service "starts at boot" (line 328), without specifying `Requires=`/`After=` on the socket, `RuntimeDirectory=`, or whether the service starts eagerly at boot vs on first socket activation.
- **Consequence:** If Caddy starts and serves a request before the socket exists (or while the service fails to start on `/run`), Caddy hits the 502 error-log path in 6.4 (lines 375–386).
- **What settles it:** Specify socket-vs-service activation units, `RuntimeDirectory=` if the socket is in a subdirectory of `/run`, and ordering relative to `caddy.service` (or accept brief 502 only if error-route suppression is verified). (READ: spec lines 325–328, 375–386; GUESS: standard systemd `/run` tmpfs behavior.)

## State Corruptor

### SC1. `page-totals.json` can lose counts across overlapping restarts and hide history on transient `EACCES` (5.5)
- **What is wrong:** On start the server reads `page-totals.json`, holds counts in memory, and replaces it whole at most once a minute and on shutdown; an unreadable/unparseable file is "moved aside under a dated name" (lines 227–235). (Concurrent reads by the stats command are safe under POSIX `os.replace`.)
- **Consequence:** (a) If a restart/reload ever overlaps two gunicorn processes (old flushes after new has already loaded), one process's counts overwrite the other's. (b) Moving aside on `PermissionError` (e.g. a temporary mode mismatch) silently hides valid history from the stats command, and a date-only suffix (`YYYY-MM-DD`) can collide if moved aside twice in one day.
- **What settles it:** Forbid `ExecReload`/overlapping workers (stop completes before start), distinguish parse errors from `PermissionError` (fail loud on `EACCES`), and use a timestamped or non-clobbering suffix when moving a corrupt file aside. (READ: spec lines 227–235.)

### SC2. Companion-file permissions under caller `umask` cannot be fixed by the other account (5.7)
- **What is wrong:** Section 5.7 relies on SQLite giving `-wal`/`-shm` the database file's permissions (lines 259–261) while also requiring any command creating a file in the DB folder to give it group write "whatever the caller's umask" (lines 279–282).
- **Consequence:** SQLite creates `-wal`/`-shm` in C, filtered by the caller's process `umask`. Under `umask 0077`, `0660 & ~0077 = 0600`, locking out the other account. On Linux, the locked-out account cannot `chmod` a file it does not own (`EPERM`).
- **What settles it:** Name the mechanism (e.g., POSIX default ACLs on `/var/lib/aiportal`, which replace process `umask` for newly created files, or a wrapper rule) and test under `umask 0077` with two real UIDs on the target filesystem. (READ: spec lines 259–261, 279–282; GUESS: standard Linux POSIX/ACL semantics.)

### SC3. Missing `AIPORTAL_SETTINGS_FILE` silently falls through to a different database (5.7)
- **What is wrong:** "Looked for in this order, first found wins: the file named by `AIPORTAL_SETTINGS_FILE`; `~/.config/aiportal/settings.toml`; `/etc/aiportal/settings.toml`... A file that exists and cannot be read or parsed... stops the command" (lines 270–275).
- **Consequence:** If `AIPORTAL_SETTINGS_FILE` is explicitly set to a typoed or unmounted path, it does not exist, so lookup silently falls through to `~/.config/aiportal/settings.toml`, `/etc/aiportal/settings.toml`, or built-in defaults. It is also unstated whether "first found wins" forbids key-merging across files.
- **What settles it:** Treat an explicitly set `AIPORTAL_SETTINGS_FILE` that does not exist as a hard error, and state plainly that no key-merging occurs across files. (READ: spec lines 270–275.)

## Resource Vampire

### RV1. Removing `RateLimiter`'s per-call scan leaves memory unbounded without an eviction rule (5.4)
- **What is wrong:** Today `RateLimiter.allow()` sweeps expired keys on every call (`src/aiportal/frontdesk/app.py:82-83`, READ). Section 5.4 says "The rate limiter no longer scans every key on every call" (line 209) without specifying periodic eviction or a max-key bound.
- **Consequence:** Under a flood of distinct IPv4 `/24` ranges (or one-shot clients that never return), `_calls` grows without bound in memory if cleanup becomes purely per-key lazy.
- **What settles it:** Require a periodic sweep (e.g. every N calls or T seconds) and/or a bounded max-key cap with defined eviction behavior. (READ: spec line 209, `src/aiportal/frontdesk/app.py:69-90`.)

### RV2. Failed backup copies may accumulate in `backups/` (5.6)
- **What is wrong:** Section 5.6 says the command copies the database, checks integrity, deletes all but the newest 14, and "refuses to run if the copy fails the check, and then deletes nothing" (lines 244–246).
- **Consequence:** Deleting nothing protects the 14 good backups, but if the failed copy itself is left behind in `backups/`, repeated failures accumulate corrupt files without bound.
- **What settles it:** Clarify that a copy is written to a temp file and removed on failure (leaving the existing 14 untouched). (READ: spec lines 244–246.)

### RV3. Unthrottled GETs open SQLite per request and error floods can swamp `journald` (5.1, 5.3, 5.5)
- **What is wrong:** Every GET opens a fresh SQLite connection and reads full matchup lists (`src/aiportal/frontdesk/app.py:200-204, 262, 286, 292`, READ), with no GET rate limit or concurrency cap (only POST `/react` uses `RateLimiter`). Error lines go straight to `stderr`/`journald` without rate-limiting. (`page-totals.json` is bounded in practice at ~73 KB/yr, rewritten whole up to 1,440×/day.)
- **Consequence:** `T` concurrent `GET /models/<editor_id>` or `GET /` requests can saturate all gunicorn threads; a 400/404/502 flood can trigger `journald` rate-limiting or log eviction for other services on the host (GUESS: depends on host `journald.conf`).
- **What settles it:** Accept the risk explicitly or note thread/connection/journal bounds in 5.1/5.3. (READ: `src/aiportal/frontdesk/app.py:200-204, 259-311`.)

## Literal Implementer

### LI1. Companion-file umask rule names no mechanism (5.7)
- **What is wrong:** Section 5.7 requires "any command that creates a file in the database's folder gives it the folder's group and group write permission whatever the caller's umask" (lines 279–282).
- **Consequence:** `os.umask()` is process-global and unsafe in multithreaded gunicorn; SQLite creates `-wal`/`-shm` in C. A builder guessing `chmod` on the main DB file alone leaves `-wal`/`-shm` vulnerable to restrictive umasks.
- **What settles it:** Specify the exact mechanism (default ACL vs post-open `chmod` vs single-threaded CLI `umask` guard) and accept/document any race window. (READ: spec lines 279–282.)

### LI2. `settings.toml` key names and allowed keys are ambiguous (5.7, 5.8)
- **What is wrong:** Section 5.7 says `settings.toml` "may set any path the environment variables can set" (line 272) without stating whether TOML keys use env var names (`AIPORTAL_DB_FILE`) or lowercase names (`db_file`), or whether non-path settings (`AIPORTAL_GATEWAY_URL`) are allowed/rejected as unknown.
- **Consequence:** D1 ships templates (5.8) that D2 installs into `/etc/aiportal/settings.toml`; a mismatch fails startup loudly (line 274).
- **What settles it:** Note the chosen key style or verify D1 templates against the loader test. (READ: spec lines 272–275, 290–293.)

### LI3. G1 asks to withdraw a real vote, but no vote-withdrawal command exists (8)
- **What is wrong:** Section 8 G1 D2 requires "one real vote and its withdrawal by the owner afterwards" (line 431). `src/aiportal/cli.py:475-492` (READ) has `interview-withdraw`, not a vote-withdrawal command.
- **Consequence:** The D2 tester has to improvise a raw SQL delete against the live database (risking corruption or locking).
- **What settles it:** Either specify how the owner removes the test vote (e.g., SQL on an open matchup, or a flag/command) or say the test vote is cast on a disposable matchup. (READ: spec line 431, `src/aiportal/cli.py:475-492`.)

## Mechanism Gamer

### MG1. G2's forged-header test can pass vacuously if the forged IP shares the tester's `/24` (8)
- **What is wrong:** Section 8 G2 D2 tests "a vote sent through Caddy with a forged copy of the header: the stored digest is the true range's, not the forged one's" (line 432).
- **Consequence:** If the forged address shares the tester's `/24`, both digests match and the test passes even if Caddy failed to replace the header.
- **What settles it:** Require the forged header to be in a distinct `/24` from the tester's real IP. (READ: spec line 432.)

### MG2. G3 D2 searches only for the tester's IP and omits forced `411`/`500` (8)
- **What is wrong:** Section 8 G3 D2 searches for "the tester's own address" after "a forced 400, a 413 and a 502" (line 433).
- **Consequence:** A leaked query string, cookie, or client-sent header in Caddy's or gunicorn's journal passes undetected; an in-app `500` or `411` error log path is never exercised live.
- **What settles it:** Include a marker token in path/query/header on the live D2 probe and add a forced `411` (and confirm `500` via D1's marker test). (READ: spec line 433.)

### MG3. G5 D2 can pass without testing the systemd sandbox (8)
- **What is wrong:** Section 8 G5 D2 reads "as `aiportal-web`: reading the gateway key and the owner's home fails" (line 435).
- **Consequence:** Running `sudo -u aiportal-web` tests POSIX file permissions only. If the owner's home is `0700`, it passes even if `ProtectHome=true` is missing or broken in the unit.
- **What settles it:** Verify the sandbox from inside a systemd transient/unit context matching `aiportal-frontdesk.service` (e.g., `systemd-run --wait -p User=aiportal-web -p ProtectHome=true ...`). (READ: spec line 435.)

### MG4. G8 D2 "the timer's first run" omits integrity and location checks (8)
- **What is wrong:** Section 8 G8 D2 checks only "the timer's first run" (line 438).
- **Consequence:** A timer that exits 0 into the wrong folder or writes an unverified file passes G8 D2.
- **What settles it:** Check that the resulting file sits outside `/var/lib/aiportal`, passes `PRAGMA integrity_check`, and is not writable by group or others. (Also in G9, confirm `www` redirect preserves path, not just `/`.) (READ: spec lines 438–439.)

## Dropped Seats Note (Boundary Smuggler, Blindspot Auditor, Dependency Cynic)
- **Boundary Smuggler:** Caddy's `server.go` lines 645–665 and 738–795 at tag `v2.11.9` (READ) confirm section 6.4's claim: handled error routes log at `DebugLevel` (lines 742–752), unhandled 5xx logs at `ErrorLevel` (lines 775–789). Minor unmentioned branch: if the error route *itself* returns an error (`err2 != nil`), lines 752–763 log at `ErrorLevel` with `errFields()`.
- **Blindspot Auditor / Dependency Cynic:** no reopened ground beyond what is already marked `[to measure]`.

## Open Questions

1. **Weakest fold from the ledger:** "Files created in the database's folder get the group and group write whatever the umask" (section 5.7). It states the desired outcome without choosing a mechanism that works for SQLite's C-created `-wal`/`-shm` files under an arbitrary interactive umask; `os.umask()` is process-global/non-thread-safe, and `chmod` by the other account fails with `EPERM`.
2. **What to know before believing 5.7 works for SQLite companion files:** Whether SQLite creates `-wal`/`-shm` using the main DB's mode *filtered by process `umask`*, and whether the target filesystem supports POSIX default ACLs overriding `umask`. Only a test under `umask 0077` on the real filesystem type checking both UIDs can prove it.
3. **Goal in section 2 whose check in section 8 is insufficient proof:** **G5** (plain `sudo -u aiportal-web` skips verifying systemd's `ProtectHome`/`ReadOnlyPaths`/`NoNewPrivileges` sandbox), **G8** ("the timer's first run" omits integrity and location checks), and **G3** (D2 searches only for the tester's IP and skips forced `411`/`500` and path/query/header markers).
4. **Not read / could not determine:** `src/aiportal/frontdesk/{config,store,server,interview_store,feed,rating}.py`, `config/frontdesk.toml`, `TODO.md`, `docs/superpowers/specs/2026-12-22-aiportal-design.md`, `tests/`, `pyproject.toml`, `gunicorn` source, host `/etc/systemd/journald.conf`, `/var/lib` filesystem/ACL support, and live systemd units.

[VERIFIED: docs/superpowers/specs/2026-12-25-aiportal-serving-design.md (1-467), .clavity/seams/d-design-panel-r2.md (1-101), src/aiportal/frontdesk/app.py (1-438), src/aiportal/settings.py (1-71), src/aiportal/frontdesk/identity.py (1-130), src/aiportal/db.py (1-120), src/aiportal/cli.py (350-523), caddy-src@v2.11.9:modules/caddyhttp/server.go (645-665,738-795)]

  unverified: they are already marked to measure, in 5.1 and 6.1.
PANEL VERDICT: FINDINGS-18
