# Panel Round 2 Analysis: Plan D1 (`docs/superpowers/plans/2026-12-25-aiportal-d1-serving-code.md`)

HEAD: `757081b` (branch `main`). Review-only; no repository files modified.
Agreed with dropping Activation Auditor for D1. All items in the round-2 already-folded ledger respected and not re-raised.

---

## Axiom Breaker

### AB-1 (Task 1 lines 190–191 vs Task 9 line 942): `ProtectHome=yes` vs fatal `PermissionError` on `USER_SETTINGS_FILE`
- **What is wrong:** Task 1 makes `USER_SETTINGS_FILE` (`~/.config/aiportal/settings.toml`, expanded) fatal on any error other than `FileNotFoundError` and `NotADirectoryError` — including `PermissionError` — before ever checking `SYSTEM_SETTINGS_FILE` (`/etc/aiportal/settings.toml`). Task 9 sets `ProtectHome=yes` on `aiportal-frontdesk.service`.
- **Evidence:** READ plan lines 188–191 and 942; READ `src/aiportal/settings.py:34` (uses `Path(...).expanduser()`).
- **Concrete consequence:** If D2 creates `aiportal-web` with a home path under `/home` (or `/root`), systemd's `ProtectHome=yes` hides it with `EACCES`, so `stat(USER_SETTINGS_FILE)` raises `PermissionError` and `load_settings()` aborts gunicorn at boot before reading `/etc/aiportal/settings.toml`.
- **What settles it:** Either explicitly require D2 to set `aiportal-web`'s home directory outside `/home` and `/root` (e.g., `/nonexistent` or `/var/lib/aiportal-web`) and note it in `ops/public/README.md`, or specify how `load_settings()` treats `EACCES` on a protected home directory (actually keeping `EACCES` fatal for a user shell and fixing `aiportal-web`'s home dir is cleaner).

---

## Cascade Analyst

### CA-1 (Task 6, lines 754–761): `load_or_create_secret` mode-check order on empty/blank file
- **What is wrong:** Task 6 states a file that is empty or blank is replaced via `os.replace`, and "The mode and character rules of `read_gateway_key` still apply." It does not specify whether `st_mode & 0o077` is checked *before* deciding to replace an empty/blank file.
- **Evidence:** READ plan lines 754–761; READ `src/aiportal/settings.py:57-67`.
- **Concrete consequence:** If emptiness is checked first, an empty file with mode `0o640` is silently replaced with a new secret instead of raising `SettingsError`.
- **What settles it:** State explicitly that mode `0o600` (and UTF-8/readability) are checked first, and only a readable mode-`0o600` empty/blank file is replaced.

---

## Boundary Smuggler

no new findings

---

## State Corruptor

### SC-1 (Task 6, lines 756–757 & 781–782): `os.replace` race when two processes heal an empty secret
- **What is wrong:** Missing files use `os.link` so the first process wins and the second reads the winner's secret. Empty/blank files use `os.replace`, which always succeeds and overwrites.
- **Evidence:** READ plan lines 756–757 and 781–782 (`test_two_processes_creating_a_secret_agree` covers only `os.link`).
- **Concrete consequence:** If two processes simultaneously see an empty/blank cookie secret, both generate a secret and call `os.replace`; the first returns secret A while the file holds secret B, so the two processes disagree on cookies until restart.
- **What settles it:** Accept this explicitly (low probability since `workers = 1` in prod) or guard empty-file replacement with a lock / verify-after-replace.

### SC-2 (Task 8, lines 890 & 897): `db-backup` has no lock and deletes `.partial` at start
- **What is wrong:** Task 8 specifies removing any `.partial` file left by a killed run at the start of the next run, with no lock preventing concurrent `db-backup` invocations.
- **Evidence:** READ plan lines 885–897.
- **Concrete consequence:** A manual `aiportal db-backup` started while the 03:20 timer run is copying deletes the in-progress `.partial` file (or collides on `aiportal-<timestamp>.db.partial` if started in the same second).
- **What settles it:** Take a non-blocking lock file in `backup_dir` (e.g., `backup.lock`) and refuse when already held, or use a unique `.partial` name (e.g., with PID) and only clean stale ones under a lock.

---

## Protocol Pedant

### PP-1 (Task 7, lines 817, 821, 823): `PageTotals` logger name unspecified
- **What is wrong:** Task 6 explicitly names `aiportal.frontdesk` as the logger for secret-creation warnings (line 758). Task 7 says "with a warning", "one warning", and "logged by type" without naming the logger (`aiportal.page_totals` vs `aiportal.frontdesk` vs `app.logger`).
- **Evidence:** READ plan lines 758, 817, 821, 823; READ `src/aiportal/frontdesk/server.py:33`.
- **Concrete consequence:** Implementers may pick different logger names; under gunicorn's logging setup or tests using `caplog` on a named logger, warnings could be missed or formatted inconsistently.
- **What settles it:** Specify `logging.getLogger("aiportal.frontdesk")` (or `aiportal.page_totals`) in Task 7.

### PP-2 (Task 7, lines 829–833): `aiportal readers` kind order unspecified
- **What is wrong:** Line 830 shows `2026-12-25  15 pages (home 3, matchup 12)  2 readers acted` without stating whether kinds are ordered alphabetically or in `KINDS` tuple order.
- **Evidence:** READ plan lines 800–801 (`KINDS` starts `"home", "arena", "matchup", ...`) and lines 829–833.
- **Concrete consequence:** Both orders happen to print `(home 3, matchup 12)` in the example; a day with `arena` and `matchup` would differ depending on the implementer's guess.
- **What settles it:** State either `KINDS` order or sorted alphabetically.

---

## Dependency Cynic

no new findings

(Verified `gunicorn/arbiter.py:210` at tag `27.0.1` calls `systemd.sd_notify("READY=1\nSTATUS=Gunicorn arbiter booted", self.log)`, matching Task 9's `Type=notify`. Checked `tests/test_settings.py`, `tests/test_db.py`, `tests/test_frontdesk_interviews.py`, `ops/dev/`, and `README.md`; no conflicts with the plan beyond items already reported.)

---

## Literal Implementer

### LI-1 (Task 1, lines 188–195; `tests/test_settings.py:67-83`): empty `AIPORTAL_SETTINGS_FILE`
- **What is wrong:** Existing `load_settings()` drops empty/blank env values (`src/aiportal/settings.py:31`, READ). Task 1 says "the one named by `AIPORTAL_SETTINGS_FILE` in `env`, else `USER_SETTINGS_FILE`" without explicitly saying whether `AIPORTAL_SETTINGS_FILE = ""` or `"  "` counts as unset (falls through) or raises `SettingsError("does not exist")`.
- **Concrete consequence:** An implementer who reads `os.environ` / `env` *before* filtering blanks will raise `SettingsError` on `AIPORTAL_SETTINGS_FILE=""`, contradicting the convention in `tests/test_settings.py:67-83`.
- **What settles it:** Explicitly say `AIPORTAL_SETTINGS_FILE` is read after the empty/blank env filter, matching all other env vars.

### LI-2 (Task 8, lines 889–891): `now` timezone and closing connections before `os.rename`
- **What is wrong:** Task 8 specifies `aiportal-<20261225T183000Z>.db` without stating whether `backup.run()` converts non-UTC aware datetimes with `.astimezone(UTC)` and rejects naive ones (as `db.to_db` does, `src/aiportal/db.py:402-405`). It also does not explicitly state to close `copy` (and `source`) before `os.rename` in step 6 and before deleting `.partial` on failure.
- **Concrete consequence:** A naive or `+02:00` `now` could produce a mislabelled UTC filename; renaming/unlinking while `copy` is still open delays journal cleanup and header flush.
- **What settles it:** Require aware `now` converted to UTC (`ValueError` if naive) and closing `copy` before `os.rename` or cleanup.

---

## Mechanism Gamer

### MG-1 (Task 9, lines 944 & 969): `test_ops_public.py` never checks `ExecReload` is absent
- **What is wrong:** Line 944 requires `no ExecReload (a reload ends the server)` in `aiportal-frontdesk.service`. Line 969 checks only that each listed directive appears once and fixed paths are present.
- **Evidence:** READ plan lines 944 and 969.
- **Concrete consequence:** Adding `ExecReload=/bin/kill -HUP $MAINPID` (which kills the server on reload because `LISTEN_PID`/`LISTEN_FDS` were unset) would still pass `tests/test_ops_public.py`.
- **What settles it:** Add `"ExecReload" not in text` (ignoring comment lines) to `tests/test_ops_public.py`.

### MG-2 (Task 9, line 971): `Caddyfile.site` check for `log` and `trusted_proxies` needs comment stripping
- **What is wrong:** Line 971 says "`Caddyfile.site` contains no `log` directive and no `trusted_proxies`."
- **Evidence:** READ plan lines 955–960 (`Caddyfile.site` has `# to measure in D2` comments) and line 971.
- **Concrete consequence:** A naive substring check trips on comments mentioning `log` or `trusted_proxies`, while an overly specific check (e.g., matching only top-level `log {`) could miss a bare `log` directive inside a block.
- **What settles it:** Strip `#` comments and assert no token/line starts with `log` or `trusted_proxies`.

---

## Blindspot Auditor

### BA-1 (Rollout, lines 1001–1009): live effects of D1 rollout understated
- **What is wrong:** The Rollout section says D1 changes only a no-op default in `config/frontdesk.toml` until D2. In reality, rolling out D1 and restarting the old `aiportal-frontdesk.service` (and letting `aiportal-newsroom.timer` fire) immediately activates:
  1. Task 1's settings-file lookup (`~/.config/aiportal/settings.toml` and `/etc/aiportal/settings.toml`): any stray file already there stops both services.
  2. Task 2's strict `host` check (`127.0.0.1` or `::1` only).
  3. Task 4's removal of exception text from unexpected-error logs (`<type> (at <file>:<line>)` only).
- **Evidence:** READ plan lines 1001–1009, 188–195, 329–330, 639.
- **Concrete consequence:** An operator diagnosing a live 500 or failed newsroom firing right after D1 rollout is unprepared for the changed log shape or a surprise settings file.
- **What settles it:** Add two sentences to Rollout noting those three active changes and a pre-restart check that neither fixed settings path exists yet.

---

## Resource Vampire

### RV-1 (Task 3, lines 429–434 & 505–517): `tests/served.py` cleanup on test exception
- **What is wrong:** `tests/served.py` specifies removing the `mkdtemp(prefix="fd-")` socket directory afterwards and `.stop() -> int`, but does not require `serve()`'s context manager `__exit__`/`finally` to close `.client`, close captured stdout/stderr handles, and terminate (with `SIGKILL` fallback) gunicorn if a test failed before calling `.stop()`.
- **Evidence:** READ plan lines 429–434 and 505–517.
- **Concrete consequence:** Any assertion failure before `served.stop()` could leak a live gunicorn worker process and open pipe/socket descriptors until pytest exits (or longer).
- **What settles it:** State explicitly that `serve()`'s `finally` calls `.stop()` (with `kill()` fallback if still alive after timeout), closes `.client`, closes subprocess handles, and removes the temp socket folder.

---

## Answers to the Four Questions

1. **Decisions an implementer of Tasks 6 and 7 must make alone:**
   - Task 6: whether `load_or_create_secret` checks mode `0o600` before replacing an empty/blank file (CA-1); how to handle two processes racing on `os.replace` for an empty file (SC-1); whether `RateLimiter.allow` evicts *before* or *after* checking if `key` is already in `_calls` when `len == max_keys`; exact wording of the error messages for unreadable/invalid cookie secret files (only `cookie secret file` replacing `key file` is specified).
   - Task 7: which logger `PageTotals` warns on (PP-1); exact sort order of kinds in `aiportal readers` output (PP-2); whether `page-totals.json` is written with `ensure_ascii=True/False` and indent/separators; whether `PageTotals.flush()` logs on a missing parent folder or `IsADirectoryError` identically to `os.replace` failure; how `readers.by_day` parses `created_at` (using `from_db` vs SQL `substr(created_at, 1, 10)`).
2. **First line to check on a real machine for each file in Task 9:**
   - `aiportal-frontdesk.socket`: `SocketUser=caddy` / `SocketGroup=caddy` / `SocketMode=0600` (and `DirectoryMode=0755` — verifies only Caddy can open it).
   - `aiportal-frontdesk.service`: `ProtectHome=yes` (combined with `aiportal-web`'s home dir and Task 1's `PermissionError` rule, AB-1) and `Type=notify` (`NOTIFY_SOCKET` handshake).
   - `aiportal-backup.service`: `ExecStart=%h/.local/share/aiportal-runtime/newsroom/.venv/bin/aiportal db-backup` (exists and executable under owner's account).
   - `aiportal-backup.timer`: `OnCalendar=*-*-* 03:20:00` and `Persistent=true` (local time vs UTC, catches missed runs).
   - `frontdesk.toml`: `client_address_header = "X-Aiportal-Client-Address"` and `site_url = "https://kirgoussios.com"` (exact origin match).
   - `settings-web.toml`: `AIPORTAL_COOKIE_SECRET_FILE` (matches `StateDirectory=aiportal-web` path `/var/lib/aiportal-web/cookie.secret`).
   - `settings-owner.toml`: `AIPORTAL_DB_FILE` (points at `/var/lib/aiportal/aiportal.db`).
   - `Caddyfile.site`: `header_up X-Aiportal-Client-Address {remote_host}` and `request_buffers 32k` (replaces client header, buffers body).
3. **Tests in Tasks 6–9 that could pass on a broken implementation:**
   - Task 9 `tests/test_ops_public.py` (line 969): passes even if `ExecReload=/bin/kill -HUP $MAINPID` is added to `aiportal-frontdesk.service` (MG-1).
   - Task 6 `test_two_processes_creating_a_secret_agree` (lines 781–782): passes even if two processes race on `os.replace` for an empty file and return different secrets (SC-1).
   - Task 8 `test_what_a_killed_run_left_is_removed` (line 914): passes even if `db-backup` has no lock and deletes a concurrent run's active `.partial` file (SC-2).
   - Task 7 `test_a_file_of_the_wrong_shape_is_moved_aside` (lines 845–848): passes even if `read_totals` accepts string digits like `{"home": "3"}` (minor; `type(v) is int` prevents it).
   - Task 6 `test_an_empty_secret_file_is_replaced` (line 778): passes even if `load_or_create_secret` replaces a mode-`0o640` empty file without refusing it (CA-1).
4. **What I did not read or could not determine:** Did not read `src/aiportal/frontdesk/rating.py`, `src/aiportal/newsroom_config.py`, `src/aiportal/roster.py`, `ops/dev/aiportal-poll.{service,timer}`, or the full `gunicorn/sock.py` / C parser / `ctl/server.py`. Did not inspect systemd unit directives on this host or run pytest/ruff/gunicorn (review-only).
