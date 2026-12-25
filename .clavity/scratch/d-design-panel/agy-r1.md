# Panel Round 1 Analysis: Plan D Design (`2026-12-25-aiportal-serving-design.md`)

Commit: `b06c434` (branch `main`). Scope: strictly review-only against `docs/superpowers/specs/2026-12-25-aiportal-serving-design.md`.

Note on dropped seats: agreeing with the brief's drop list (Protocol Pedant, Activation Auditor, Resource Vampire, State Corruptor), except that State Corruptor's restart-loss concern is raised under Blindspot Auditor (BL1) and undo-WAL concern under Cascade Analyst (C2).

---

## Axiom Breaker

### A1. Direct contradiction on the old database file after cutover
- **Section**: 5.7 (lines 244-245) vs 6.3 (line 293) and 6.6 (lines 330-333)
- **What is wrong**: 5.7 says "D2 renames the old file after the move, so that anything still pointing at it fails loudly." 6.3 says "the original is kept, untouched, until the owner says to remove it." 6.6 does not mention renaming it back during undo.
- **Concrete consequence**: A D2 builder cannot satisfy both; if renamed, 6.6 leaves the newsroom pointing at a missing file on rollback; if left untouched, 5.7's loud-failure safeguard is absent.
- **What would settle it**: Pick one rule and align 5.7, 6.3, and 6.6 (renaming to a `.pre-d2` suffix keeps the file intact on disk and satisfies loud failure, provided 6.6 renames it back).

### A2. Rate limiter runs before missing/unparseable header rejection
- **Section**: 5.2 (lines 160-164)
- **What is wrong**: 5.2 says a missing, repeated, or unparseable header is treated as "no usable address" and gets the existing "voting is unavailable on your connection" answer (403), and "The same value feeds the rate limiter." In `src/aiportal/frontdesk/app.py:390-398` (READ), `limiter.allow(_rate_key(address))` runs *before* `range_digest(address, ...)`, and `_rate_key` (`app.py:109-110`, READ) returns `address` verbatim on `ValueError`.
- **Concrete consequence**: Every request with a missing/unusable header shares bucket `""` in `RateLimiter`. After 10 POSTs in 60 seconds, readers get **429** instead of **403**.
- **What would settle it**: Specify whether unusable addresses return 403 before consuming a rate-limit bucket, or explicitly state 429 is intended.

### A3. Non-ASCII digit rule omits `/interviews/<int>`
- **Section**: 5.4 (line 191)
- **What is wrong**: 5.4 says "An address containing digits other than 0 to 9 (`/matchup/١`) answers 404." `TODO.md:175` (READ) names both `/matchup/١` and `/interviews/١`, and `src/aiportal/frontdesk/app.py:321, 351` (READ) uses Flask's `<int:...>` converter on both routes.
- **Concrete consequence**: A literal fix could guard only `/matchup/` and leave `/interviews/١` answering 200.
- **What would settle it**: State the rule for every `<int:...>` route in the front desk.

---

## Cascade Analyst

### C1. Running `systemd --user` session will not inherit the new `aiportal` group
- **Section**: 6.1 (lines 264-265) and 6.2 (lines 285-286)
- **What is wrong**: Adding the owner to group `aiportal` does not update the credentials of the already-running `systemd --user` manager or linger session (standard Linux behavior, GUESS not tested live).
- **Concrete consequence**: Once `aiportal-web` creates a `-wal` or `-shm` file owned by `aiportal-web:aiportal` mode `0660` (`db.py:340, 380`, READ), the owner's newsroom or backup user unit gets `EACCES` even though the owner owns `/var/lib/aiportal`.
- **What would settle it**: Require restarting the user manager (or rebooting/`loginctl terminate-user`) after group membership change, and verify live read-write across both units.

### C2. Undo procedure (6.6) is incomplete and risks losing votes or cookies
- **Section**: 6.6 (lines 330-333)
- **What is wrong**: (1) Says "copies it back first if any exist" without specifying stopping both units and using the backup command (or checkpointing and including `-wal`/`-shm`); (2) 6.1 *moves* `cookie.secret` to `aiportal-web`'s state folder, so restoring the old user unit leaves `~/.config/aiportal/cookie.secret` missing (breaking cookies or creating a new secret); (3) does not undo any old-DB rename from 5.7.
- **Concrete consequence**: Partial rollback silently drops recent WAL votes, invalidates reader cookies, or fails to start.
- **What would settle it**: Write the exact undo sequence: stop new units, backup/copy new DB cleanly, restore `cookie.secret` to the owner's path (mode `0600`), rename old DB back if renamed, restore Caddyfile backup and reload, point newsroom back, start old user unit.

### C3. Interactive owner commands lack `UMask=0007`
- **Section**: 5.7 (lines 228-233) and 6.2 (lines 282, 285-286)
- **What is wrong**: Only the systemd units specify `UMask=0007`. Owner shell commands (`aiportal newsroom-run`, `aiportal db-upgrade`) run with the shell's default umask (typically `0022`, GUESS for host).
- **Concrete consequence**: If an interactive command creates or recreates the DB or companion files (`db.py:354`, READ), they can land as `0644`, blocking `aiportal-web` from writing votes (503).
- **What would settle it**: Enforce group-writable permissions in `open_db` (or a small helper) or explicitly require `umask 007` and check permissions after manual commands.

---

## Boundary Smuggler

### B1. `aiportal-web` can delete or tamper with database backups
- **Section**: 5.6 (lines 220-221) and 6.1 (lines 272-273)
- **What is wrong**: Backups live inside `/var/lib/aiportal`, which is group `aiportal` and group-writable by `aiportal-web` (READ: serving design lines 220-221, 272-273).
- **Concrete consequence**: A compromised public-facing front desk can unlink or overwrite the `backups` directory, defeating G8.
- **What would settle it**: Put backups in a separate directory owned by the owner (mode `0700`) outside `/var/lib/aiportal` so `aiportal-web` cannot write or unlink them.

### B2. Caddy's default error log (journald) can record reader addresses on 502/timeouts
- **Section**: 6.4 (lines 303-308) and 8 (G3, line 356)
- **What is wrong**: Omitting the `log` directive disables Caddy's *access* log, not its default runtime error logger (`stderr` -> `journald` for `caddy.service`). When `reverse_proxy` hits a down socket or timeout, Caddy's structured error log includes request fields such as `remote_ip`/`client_ip` and headers (GUESS based on Caddy behavior; not verified in `caddy-src` this round).
- **Concrete consequence**: Reader addresses land on disk in Caddy's journal during restarts, crashes, or timeouts, violating G3.
- **What would settle it**: Check Caddy v2.11.9 `reverse_proxy` error logging in source, configure Caddy error logging safely if needed, and add `journalctl -u caddy` to G3's D2 verification.

### B3. Log hygiene omits query strings and Werkzeug-only handler gap
- **Section**: 5.3 (lines 171-178)
- **What is wrong**: 5.3 forbids headers, cookies, form values, and Flask's path, but does not explicitly forbid query strings. Also, `request failed outside the application` lives only in Werkzeug's `SilentRequestHandler` (`src/aiportal/frontdesk/server.py:33-34`, READ), which gunicorn does not use.
- **Concrete consequence**: Query strings or gunicorn error-line fields could leak on unexpected errors in production while 5.3's dev-server cap is irrelevant to gunicorn.
- **What would settle it**: State the no-leak rule for query strings and `REMOTE_ADDR`/header values on gunicorn's error log path as well as Flask's.

---

## Blindspot Auditor

### BL1. Page-totals file has no startup-load requirement
- **Section**: 5.5 (lines 206-212)
- **What is wrong**: 5.5 describes flushing page totals from memory "at most once a minute and when the server stops" by replacing the file whole, but never states that the server loads the existing file on startup.
- **Concrete consequence**: Every restart or deploy silently wipes all previous days' and today's totals on the first flush.
- **What would settle it**: Require loading the existing totals file on startup (treating a missing file as empty) and add a restart-persistence test in D1.

### BL2. Shared `:80` block risks logging HTTP requests for aiportal names
- **Section**: 6.4 (lines 311-312) and `/etc/caddy/Caddyfile:13-26` (READ)
- **What is wrong**: Currently `:80` is one site block writing all non-matched/redirected traffic to `/var/log/caddy/access-http.log`. 6.4 requires skipping logs for `kirgoussios.com` and `www.kirgoussios.com` inside port 80.
- **Concrete consequence**: If `log_skip` is misplaced relative to `redir` or omitted, plain-HTTP requests to `kirgoussios.com`/`www.` still write reader IPs to `access-http.log`.
- **What would settle it**: Split `:80` into separate `http://kirgoussios.com`, `http://www.kirgoussios.com` (no `log`), `http://aishelter.kirgoussios.com`, and fallback `:80` blocks (or verify `log_skip` in Caddy v2.11.9), and fetch `http://kirgoussios.com` during D2's G3 check.

### BL3. Replacing an empty `cookie.secret` file must be atomic with mode `0600`
- **Section**: 5.4 (lines 193-194) and `src/aiportal/frontdesk/identity.py:23-40` (READ), `src/aiportal/settings.py:57` (READ)
- **What is wrong**: 5.4 says an empty secret file left by a crash is replaced instead of blocking start, without requiring atomic temp-file + `os.replace` at mode `0600` or warning on replacement.
- **Concrete consequence**: A non-atomic rewrite can leave another empty file on crash, or briefly expose the secret, or silently rotate cookies if an operator intentionally truncated it.
- **What would settle it**: Require atomic replacement preserving `0600` (matching `settings.py:57`) and logging a secret-free warning when replacing an empty file.

---

## Dependency Cynic

### D1. Gunicorn on Python 3.14 and interpreter outside home remain unproven
- **Section**: 5.1 (lines 142-154) and 6.1 (lines 266-271)
- **What is wrong**: The artifact appropriately marks gunicorn on Python 3.14, slow-client timeouts, 411/413 behavior, and installing a Python interpreter under `/opt/aiportal` (instead of `uv`'s interpreter under the owner's home) as `[to measure]`.
- **Concrete consequence**: Plan D2 cannot assume `uv`'s managed Python is reachable under `ProtectHome=true`.
- **What would settle it**: Complete the D1 source-read and socket tests against the exact pinned gunicorn version on Python 3.14, and test starting the unit from `/opt/aiportal` with home directories hidden in D2.

### D2. Caddy `header_up` replacement of repeated/mixed-case headers not yet verified in source
- **Section**: 6.4 (lines 303-308)
- **What is wrong**: `modules/caddyhttp/reverseproxy/reverseproxy.go:995-1035` (READ at `v2.11.9`) shows `X-Forwarded-For` folding/replacement when `trusted_proxies` is unset, but the `header_up` (`Headers.Request.Set`) path was not read in full here.
- **Concrete consequence**: Relying on `header_up` without verifying repeated and mixed-case incoming headers leaves G2 unproven until D2.
- **What would settle it**: Keep as `[to measure, D2]` and test repeated and mixed-case forged headers live.

---

## Literal Implementer

### L1. "Settings file per account" is ambiguous for homeless `aiportal-web`
- **Section**: 5.7 (lines 238-245) and 6.1 (lines 264, 274)
- **What is wrong**: 5.7 says D1 adds "a settings file per account that the program reads on every start" while 6.1 gives `aiportal-web` no home directory and hides `/home`. It does not specify where `aiportal-web` finds that file without an env var, nor what happens if the file is malformed/unreadable.
- **Concrete consequence**: Builders could silently fall back to `~/.local/share/aiportal/aiportal.db` on a missing/unreadable settings file, violating the rule against silently using the default path.
- **What would settle it**: Specify the exact lookup order and fail-loud behavior when a settings file exists but cannot be parsed or read.

### L2. New stats command does not specify how it locates the page-totals file
- **Section**: 5.5 (lines 213-215)
- **What is wrong**: 5.5 says "A new command prints both, newest day first. It reads; it writes nothing" without stating whether the page-totals file is located beside `db_file` (`/var/lib/aiportal`) or in `data_dir` (`~/.local/share/aiportal`), nor what happens if the file does not exist yet.
- **Concrete consequence**: The command reads the wrong directory after D2 or crashes before the first flush.
- **What would settle it**: Tie the page-totals file path explicitly to `db_file.parent` (or a dedicated setting) and define missing-file output.

### L3. Templates vs fixed machine paths in 5.8
- **Section**: 5.8 (lines 249-254)
- **What is wrong**: Says "templates with nothing machine-specific filled in except what this document fixes" while fixing `site_url = "https://kirgoussios.com"` and listing paths from §6.1-6.2.
- **Concrete consequence**: Minor guesswork on which fields remain placeholders (e.g. `<owner>` username for user units/group membership).
- **What would settle it**: List which values are placeholders vs fixed.

---

## Mechanism Gamer

### M1. G3 check misses Caddy's journal, `:80` HTTP log, and error paths
- **Section**: 8 (G3, line 356)
- **What is wrong**: G3 searches only the front desk service journal, `/var/log/caddy`, and `/var/lib/aiportal`.
- **Concrete consequence**: Passes even if `journalctl -u caddy` logs `remote_ip` on a 502/timeout, or if `http://kirgoussios.com` logs to `access-http.log` because the tester only fetched HTTPS, or if malformed/error requests leak addresses.
- **What would settle it**: Include `journalctl -u caddy`, an `http://` request, an `https://www.` request, and a forced error request (e.g., 400/413/502) in G3's D2 check.

### M2. G6 check does not require exceeding thread count
- **Section**: 8 (G6, line 359)
- **What is wrong**: Does not state how many concurrent slow/idle connections are opened.
- **Concrete consequence**: One slow client against a multi-threaded worker passes even if the thread is never timed out.
- **What would settle it**: Require opening more than `threads` concurrent slow/idle clients and proving a subsequent normal request succeeds after timeout.

### M3. G1 and G9 checks miss static assets, live POST voting, and sibling redirects
- **Section**: 8 (G1 line 354, G9 line 362)
- **What is wrong**: G1 says "every page fetched" (could pass with broken CSS or broken HTTPS `Origin` POST). G9 checks `aishelter` answers and backup restores without checking `caddy validate` on the backup or `http://aishelter` / `https://www.` redirects.
- **Concrete consequence**: Functional breakages survive green checks.
- **What would settle it**: Add a static asset check and a live vote/POST round-trip to G1 (overlaps G2), and add `caddy validate` on the backup plus `http://aishelter` and `https://www.` redirect checks to G9.

---

## Answers to the Four Questions

1. **Single sentence I would least like to be held to at cutover**: Section 6.6: *"Until the old site's files are deleted, everything is undone by: restoring the Caddyfile backup and reloading; stopping the system units; pointing the newsroom back at the old database path; starting the old user unit."* It omits moving `cookie.secret` back (moved in 6.1), omits stopping both units and using the backup command (or handling `-wal`/`-shm`) when copying votes back, and ignores the old DB rename required by 5.7.
2. **What breaks first in sharing one folder with the owner's newsroom account**: Group/umask drift. Adding the owner to `aiportal` does not refresh an already-running `systemd --user` manager, and interactive owner commands (`newsroom-run`, `db-upgrade`) lack `UMask=0007`. The first `-wal`/`-shm` or DB file created under the wrong group/umask yields `EACCES` and 503 on voting.
3. **Anything needed to run in public missing entirely**: (a) Separating backups from the `aiportal-web`-writable `/var/lib/aiportal` directory; (b) checking Caddy's own `journald` error logs for reader IPs on 502/timeouts; (c) loading existing page totals on server startup; (d) refreshing the owner's `systemd --user` credentials after `usermod -aG aiportal`; (e) requiring `> threads` concurrency in G6 and an `http://` + error-path sweep in G3.
4. **What I did not read or could not determine**: Did not read `pyproject.toml`, `tests/`, `src/aiportal/frontdesk/interview_store.py`, `src/aiportal/frontdesk/feed.py`, `src/aiportal/frontdesk/rating.py`, or `src/aiportal/cli.py` lines 321-523. Did not read `gunicorn` source or test Python 3.14 compatibility. Did not read Caddy's `header_up` (`Headers.Request.Set`) or `reverse_proxy` error-logging source at `v2.11.9` (only `reverseproxy.go:995-1035` and a brief grep). Did not inspect host `/var/log/caddy`, `/var/lib`, user umask, or live systemd units.
