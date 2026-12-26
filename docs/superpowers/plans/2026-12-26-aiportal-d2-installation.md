# Installation and cutover (plan D2) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Serve the site at `https://kirgoussios.com` in place of the site there now, with a tried way back.

**Architecture:** Part 1 (Tasks 1 to 5) is code and templates on the branch `d2-installation`; it installs nothing.
Part 2 (Stages A to F) is done on the server by the controller only, each root step shown to the owner first.
The two accounts share the database through one group for `aiportal-web` and access rules (POSIX ACL) that name the
owner, so nothing of the owner's session restarts.

**Tech Stack:** Python 3.14.4 (the system's), gunicorn 27.0.1, SQLite, systemd 259, Caddy 2.11.9, pytest, `uv`.

**Spec:** `docs/superpowers/specs/2026-12-25-aiportal-serving-design.md`, sections 6, 7 and the D2 column of section 8.

## Owner's decisions (2026-12-26)

- Access rules on the database folder; no restart of the owner's user manager, no group membership for the owner.
- Caddy's default log loses the reader's data for the whole server, and this site's failed requests are left out of it.
- The old database, the old Caddyfile and the archive of the old site are kept 30 days.
- AGY-CAPSTONE runs before any actual change (owner, 2026-12-26): over every file this plan touched, and over the exact
  commands and filled-in files of Part 2. Nothing on the server is changed before the owner has confirmed it GREEN.
- Every root step, and the deletion of the old site, still needs its own yes at that moment.

## Global Constraints

- Implementers and reviewers never use `sudo` and never touch `~/.local/share/aiportal`, `~/.config/aiportal`,
  `~/.local/share/aiportal-runtime`, `/opt`, `/etc`, `/var`; they make no network call and listen on no network port.
- Never run `aiportal newsroom-run`, `db-upgrade`, `db-backup` or gunicorn from this branch without `AIPORTAL_DB_FILE`
  and `AIPORTAL_DATA_DIR` at scratch, and `AIPORTAL_SETTINGS_FILE` unset or at scratch.
- Ports 3000 and 3001 are never used. The gateway key is never read, copied or logged.
- The schema stays at version 3. The `aishelter` block of the Caddyfile is not changed by a single character.
- No tracked file names the server's Contabo host name: write "the Contabo name".
- A reader's address is never written to a log, a file, an error message or the database.
- Gate, per task: `uv run pytest -q` passes, with counts before and after that add up, and
  `uv run ruff check --output-format concise <files touched>` shows nothing new. Baseline: `1531 passed`.

## What was measured for this plan (2026-12-26, Caddy on private Unix sockets, scratch files)

- A reader who leaves during a page puts their address into the `error` field of Caddy's own log
  (`modules/caddyhttp/reverseproxy/reverseproxy.go:1378`); deleting five request fields and `error` removed it from
  every line. `msg` cannot be filtered (`modules/logging/filterencoder.go:449-459`), hence the `exclude`.
- `header_up` with a plain name replaced two forged copies of the header.
- Sixteen slow visitors in six ways: an ordinary page in under 0.06 s through Caddy (one run for each setting).
- `systemd-tmpfiles` sets default access rules without `setfacl`, and may be run twice. Under umask 077 the database's
  companion files came out writable for a named account when the database is at 660.
- `open_db_frontdesk` opens a database file of mode 440, and `BEGIN IMMEDIATE` succeeds on it: only a real write fails.
- `caddy validate` opens the log files, so it runs as the user `caddy`; as root it could leave files Caddy cannot write.
- `/usr/bin/python3.14` is what the newsroom's environment already uses.

## Review Focus

- A database file or folder that one account cannot write: the front desk refuses to start and names the path (Task 1).
- A release that fails halfway: nothing after the failed step runs, and the way back is printed (Task 3).
- The undo script run when the old name already has companion files, or run a second time (Task 4).
- A newsroom firing that is still running when a release or an undo starts: both wait for it (Tasks 3 and 4).
- A request with a host in other letters, with a port or with a final dot: its address stays out of the log (Stage E).

---

### Task 1: The front desk refuses a database it cannot write

**Files:**
- Modify: `src/aiportal/db.py` (after `open_db_frontdesk`), `src/aiportal/frontdesk/wsgi.py:25-28` (`make_app`)
- Test: `tests/test_db.py`, `tests/test_frontdesk_served.py`

**Interfaces:**
- Produces: `refuse_unwritable(path: Path) -> None` in `aiportal.db`; raises `DatabaseError`.

- [ ] **Step 1: Write the failing tests**

In `tests/test_db.py`, parametrized over `"folder"`, `"file"`, `"wal"`, `"shm"`. Each makes a database with `open_db`
in a folder of its own, holds one connection open for the two companion cases so that the files exist, takes write
permission from that one path (folder 0o500, file 0o440), and restores it in a `finally`:

```python
with pytest.raises(DatabaseError) as e:
    refuse_unwritable(path)
assert str(e.value) == f"database {path} cannot be used: no permission to write {unwritable}"
```

Two more: `refuse_unwritable` returns None for a writable database without companion files, and for a missing file in a
writable folder (the missing file has its own message in `open_db_frontdesk`).

In `tests/test_frontdesk_served.py`, `test_a_database_that_cannot_be_written_stops_the_server`: `make_database(tmp_path)`,
`chmod 0o440` on `a.db`, then inside `serve(tmp_path)`:

```python
assert server.process.wait(15) == 3
assert server.output().count(f"no permission to write {tmp_path / 'a.db'}") == 1
```

A second case there, `test_a_folder_that_cannot_be_written_stops_the_server`: the database in a folder of its own at 0o500,
exit code 3 and `no permission to write` with that folder's path (`open_db_frontdesk` alone would say something else).

- [ ] **Step 2: Run them; expected: FAIL** (`refuse_unwritable` cannot be imported; the server keeps running)

- [ ] **Step 3: Implement**

`refuse_unwritable` looks at, in this order, `path.parent`, `path`, and `path` with `-wal` and `-shm` added to its name.
One that does not exist is skipped; the first for which `os.access(p, os.W_OK)` is false is named in the error. Not a
trial write: `BEGIN IMMEDIATE` succeeds on a read-only file in WAL mode, and a real write could wait for the newsroom.
`make_app` calls it on the line before `open_db_frontdesk(settings.db_file).close()`.

- [ ] **Step 4: Run the gate; expected: PASS**
- [ ] **Step 5: Commit** `Front desk: refuse a database that cannot be written`

### Task 2: The templates: the whole Caddyfile, the shared folder, the newsroom's umask

**Files:**
- Delete: `ops/public/Caddyfile.site`
- Create: `ops/public/Caddyfile`, `ops/public/aiportal.tmpfiles.conf`
- Modify: `ops/dev/aiportal-newsroom.service`
- Test: `tests/test_ops_public.py`

**Interfaces:**
- Produces: `ops/public/Caddyfile`, the machine's whole Caddyfile; the controller supplies its text from the measured
  candidate as `task-2-Caddyfile` in the plan's workspace, and it is copied byte for byte.

- [ ] **Step 1: Change the tests first**

- `_SITE` becomes `_CADDYFILE`: every line of the new file without comments, whole, in order. The file's blocks, in
  order: the global block (`log default` with `exclude http.log.error.aiportal` and a `format filter` wrapping `json`
  that deletes `request>remote_ip`, `request>client_ip`, `request>remote_port`, `request>headers`, `request>uri` and
  `error`); `https://kirgoussios.com`; `https://www.kirgoussios.com`; both names on `http://`; `:80`;
  `https://aishelter.kirgoussios.com`. `_site_lines` reads `Caddyfile`; the test of the socket and header names stays.
- New: `test_no_block_of_this_site_writes_an_access_log`: each block one of whose host names, scheme removed,
  equals `kirgoussios.com` or `www.kirgoussios.com` (`aishelter.kirgoussios.com` must not match) holds `log aiportal {` followed by `output discard`, and no other `log`.
- `_TEMPLATES` names `Caddyfile` in place of `Caddyfile.site` and gains `aiportal.tmpfiles.conf`;
  `test_the_folder_holds_the_ten_files_and_nothing_else` is renamed for eleven files.
- New: the rules of `aiportal.tmpfiles.conf` without comments are exactly:

```
d /var/lib/aiportal 2770 @OWNER@ aiportal -
a+ /var/lib/aiportal - - - - default:user::rwx,default:user:@OWNER@:rwx,default:group::rwx,default:mask::rwx,default:other::---
```

- New: `ops/dev/aiportal-newsroom.service` holds `UMask=0007` once, in `[Service]`.

- [ ] **Step 2: Run; expected: FAIL**
- [ ] **Step 3: Write the files.** The tmpfiles template's comment says why the owner is named: `aiportal-web` reaches
  the files through their group, the owner is not in it.
- [ ] **Step 4: Run the gate; expected: PASS**
- [ ] **Step 5: Commit** `Templates: the measured Caddyfile, the shared folder and the newsroom's umask`

### Task 3: The release script

**Files:**
- Create: `ops/public/release.py`
- Test: `tests/test_release.py`; `tests/test_ops_public.py` (the folder's file list)

**Interfaces:**
- Produces, for Task 4 to import:
  - `class StepFailed(Exception)`
  - `run(arguments: list[str]) -> str`: runs without a shell, returns standard output stripped, raises `StepFailed`
    naming the command and its exit code, also when the program is not found
  - `wait_until_at_rest(unit: str, run, sleep) -> None`: asks `systemctl --user show UNIT -p ActiveState --value`
    every 5 seconds until the answer is `inactive` or `failed`; raises `StepFailed` after 75 minutes
- `release(commit: str, places: Places, run, sleep, fetch) -> None`, with
  `@dataclass(frozen=True) class Places: newsroom: Path; frontdesk: Path; units: Path; page: str`. The real values:
  `~/.local/share/aiportal-runtime/newsroom`, `/opt/aiportal`, `/etc/systemd/system`,
  `https://kirgoussios.com/about`.

Standard library only: it runs as `python3 -I ops/public/release.py COMMIT`, as the owner, from the working repository.

- [ ] **Step 1: Write the failing tests** with a recording `run`. The whole list of commands, in order, for a good run
  (`N` newsroom, `F` front desk, `C` the full commit id):

```
git -C N status --porcelain
git -C F status --porcelain
git -C N rev-parse --verify COMMIT^{commit}
git -C F rev-parse --verify COMMIT^{commit}
git -C N rev-parse HEAD
git -C F rev-parse HEAD
systemctl --user stop aiportal-newsroom.timer aiportal-backup.timer
systemctl --user show aiportal-newsroom.service -p ActiveState --value
systemctl --user show aiportal-backup.service -p ActiveState --value
sudo systemctl stop aiportal-frontdesk.socket aiportal-frontdesk.service
N/.venv/bin/aiportal db-backup
git -C N checkout --quiet --detach C
git -C F checkout --quiet --detach C
uv sync --locked --python /usr/bin/python3.14 --project N
uv sync --locked --python /usr/bin/python3.14 --project F
N/.venv/bin/aiportal db-upgrade
systemctl --user daemon-reload
sudo systemctl start aiportal-frontdesk.socket aiportal-frontdesk.service
systemctl --user start aiportal-newsroom.timer aiportal-backup.timer
git -C N rev-parse HEAD
git -C F rev-parse HEAD
```

  Then `fetch(places.page)`, which gives up after 15 seconds with `StepFailed`, must return status 200. Tests: the good run; a checkout with changes, or an unknown commit,
  or no `uv` on the PATH (`shutil.which`),
  stops before anything is stopped; for every command from the first `stop` on, a failure there means no later command
  runs, the exit code is 1, and the message holds the failed command, both former commits, the backup's path once one
  was made, and the words `the newsroom and backup timers are stopped`
  (when the `stop` itself failed: `look at the timers: systemctl --user list-timers 'aiportal*'`);
  the backup's path is what follows `backed up to ` in the command's output, and output without it fails the step; commits that differ at the end fail; a page answering 502
  fails; `wait_until_at_rest` waits through `activating`, and with a recording `sleep` and a unit that never
  rests raises `StepFailed` after exactly 75 minutes of waiting; after a failure behind the backup the message holds, in this
  order, the renaming of the database with `-wal` and `-shm`, `cp`, `chmod 660` and `PRAGMA journal_mode = WAL`. After a good run, `/etc/systemd/system/aiportal-frontdesk.socket`
  and `.service` (a `Places` field, `units: Path`) are compared with the checkout's `ops/public/`: one that differs is named
  in a warning, since a release does not install units.

- [ ] **Step 2: Run; expected: FAIL**
- [ ] **Step 3: Implement.** The socket is stopped with the service: left open, the next reader would start the old
  code. The way back is printed as commands to type, never run by the script; it names the backup only as what to use if
  the schema version changed, and says how: first the database and its `-wal` and
  `-shm` renamed away (a `-wal` left beside a restored file would be replayed into it), then `cp` into the folder, not `mv` or `cp -p`, so that the copy takes the folder's
  group, then mode 660, then `PRAGMA journal_mode = WAL`.
- [ ] **Step 4: Run the gate; expected: PASS**
- [ ] **Step 5: Commit** `Release script: both copies to one commit, or stop and say how to go back`

### Task 4: The undo script

**Files:**
- Create: `ops/public/undo.py`
- Test: `tests/test_undo.py`; `tests/test_ops_public.py` (the folder's file list)

**Interfaces:**
- Consumes: `StepFailed`, `run`, `wait_until_at_rest` from `release.py` (same folder, loaded by path in the tests).
- Produces: `move_back(new: Path, old: Path) -> dict[str, int]` (rows per table) and
  `undo(caddy_backup: Path, places: UndoPlaces, run, sleep) -> None`, with `UndoPlaces` holding `caddyfile`, `new_db`,
  `old_db`, `web_secret`, `owner_secret`, `owner_settings`, `newsroom`, `owner` (all but the last a `Path`).

- [ ] **Step 1: Write the failing tests**

`move_back`, on real SQLite files: the copy holds rows written to the new database after the cutover; it is in WAL mode
and at mode 600; it passes `integrity_check`; companion files of the old name left behind are renamed with the suffix
`.left-<UTC time>`, not deleted, and so is a file already standing at the old name; the new database is unchanged and
still there; a missing new database raises `StepFailed` and creates nothing. The copy is made at mode 600 from its first
byte, as `backup._copy` does (the test looks at its mode while the copy runs, under umask 0), under a temporary name in the old folder; only when its integrity and the row count of every
table equal the new database's are the old names moved away and the copy given its name. A copy that fails the check
leaves the old folder as it was.

`undo` first checks that the new database opens and that the Caddyfile backup and the newsroom's checkout exist, and
(`sudo test -f WEB_SECRET`) the cookie secret: if one is missing, nothing at all has been changed. Then, with a recording
`run`, this order, and a failure stops everything after it:

```
sudo -u caddy caddy validate --adapter caddyfile --config BACKUP
sudo install -o root -g root -m 644 BACKUP CADDYFILE
sudo systemctl reload caddy
systemctl --user stop aiportal-newsroom.timer aiportal-backup.timer
systemctl --user show aiportal-newsroom.service -p ActiveState --value
systemctl --user show aiportal-backup.service -p ActiveState --value
sudo systemctl disable --now aiportal-frontdesk.socket aiportal-frontdesk.service
(move_back)
sudo install -o OWNER -g OWNER -m 600 WEB_SECRET OWNER_SECRET
(the owner's settings file is written, naming OLD_DB outright)
systemctl --user daemon-reload
systemctl --user enable --now N/ops/dev/aiportal-frontdesk.service
systemctl --user start aiportal-newsroom.timer aiportal-backup.timer
```

  `N` is the newsroom's checkout: the old unit is enabled by its path, because disabling a linked user unit removes the
  link too.

  The settings file is written to a new file beside it, the path quoted with `json.dumps`, read back with `tomllib`, and
  renamed over the old one; `load_settings` reads the old place from it, also for a path with a space and a quote.

- [ ] **Step 2: Run; expected: FAIL**
- [ ] **Step 3: Implement**, standard library only. `python3 -I ops/public/undo.py CADDYFILE_BACKUP` prints the list of
  steps and asks for the word `undo` before the first one.
- [ ] **Step 4: Run the gate; expected: PASS**
- [ ] **Step 5: Commit** `Undo script: the old Caddyfile back, the current database home`

### Task 5: The texts

**Files:** Modify `ops/public/README.md`, `TODO.md`, `README.md` (its paragraph on running the site, if one speaks of
D2), `docs/superpowers/specs/2026-12-25-aiportal-serving-design.md`

- [ ] **Step 1:** `ops/public/README.md`: the file table for the new files and where each goes; "What the units expect"
  with access rules in place of the owner's group membership; an "Installing" section that lists Stages A to F in short;
  releases only through `release.py`; "Not settled" removed as far as this plan settles it.
- [ ] **Step 2:** The design: 6.1 (the account's home is `/var/lib/aiportal-web`, no login; the owner is not in the
  group; the system's interpreter is used), 6.2 (backup umask 0077; access rules chosen, with the reason: a restart would
  end the desktop program that is the model gateway), 6.4 (the log filter chosen and why an error route is not enough:
  the line at `reverseproxy.go:1378` is written after the answer has begun).
- [ ] **Step 3:** `TODO.md`: tick what Tasks 1 to 4 settle; the rest is ticked by the stage that proves it.
- [ ] **Step 4: Run the gate; commit** `Design, notes and to-do list in line with plan D2`

**After Task 5:** the exact commands and filled-in files of Stages A to F written out in the plan's workspace (not run),
whole-branch review, AGY-CAPSTONE over all files changed since `49a8c65` and those commands until the owner confirms
GREEN, AGY-TEST-AUDIT, then the owner's
word to merge and push. Part 2 uses the merged commit.

---

## Part 2: on the server (controller only)

Each stage begins by showing the owner its root commands and file texts, and waits for a yes. Each ends with its checks
written into `docs/measurements/2026-12-26-d2-cutover.md` (no address, no host name of the server) and the execution
index brought up to date. A failed check stops the plan.

The exact commands are scripts in the plan's workspace (`part2/`), reviewed with the branch. Where they and the list
below differ in order, the scripts hold: Stage C does the root steps first, switches the owner's settings before the old
database gives up its name, and disables the newsroom's timer meanwhile, so that a restart of the machine cannot make an
empty database at the old place. A Stage C that stops is taken back with `c-back.sh`.

### Stage A: preparation, nothing public

- [ ] First of all the owner's own `~/.config/aiportal/settings.toml`, naming the present database. Without it, the newsroom
  and the private front desk would read `/etc/aiportal/settings.toml` as soon as that is there, and work on the new, empty
  place (measured on scratch files, 2026-12-26). Stage C replaces it.
- [ ] The front desk's account and group: `groupadd --system aiportal`; `useradd --system --gid aiportal
  --home-dir /var/lib/aiportal-web --no-create-home --shell /usr/sbin/nologin aiportal-web`.
- [ ] `/opt/aiportal` made for the owner; `git worktree add --detach /opt/aiportal <commit>`;
  `uv sync --locked --python /usr/bin/python3.14 --project /opt/aiportal`.
- [ ] `/etc/aiportal/settings.toml` and `frontdesk.toml` (root, 644); the tmpfiles rule with `@OWNER@` filled in, then
  `systemd-tmpfiles --create` on that file alone; the two system units copied, `daemon-reload`, not started.
- [ ] Newsroom checkout moved to the same commit with the timer stopped and the service at rest;
  `systemctl --user daemon-reload`, `show aiportal-newsroom.service -p UMask --value` answers `0007`; timer started again.
- [ ] Check: `aiportal-web` can read all of `/opt/aiportal` that it needs and write none of it.

### Stage B: proof on a copy

A copy of the live database, made with SQLite's backup, in a scratch folder under `/var/lib` with the same rule.

- [ ] Two real accounts: each creates the companion files in turn (the other's removed by a clean close), and the other
  writes a row; the owner reads `page-totals.json`; a database put at mode 600 makes the front desk refuse to start.
- [ ] The front desk as a one-off service with the unit's own restrictions: pages answer; reading the gateway key,
  listing the owner's home and writing outside its two folders all fail (G5).
- [ ] A refused start under systemd: what the socket does meanwhile, and that the service comes back within about a
  minute once the cause is gone.
- [ ] Sixteen slow visitors through a private Caddy with this Caddyfile's site block, in front of that service: two runs,
  machine otherwise idle, the range recorded. Bar: 5 seconds. If it is missed, the plan stops here.
- [ ] `undo.py` run once with every place at scratch.

### Stage C: the database moves

- [ ] Timer stopped, newsroom at rest, the old front desk user unit stopped and disabled;
  nothing listens on `127.0.0.1:31420` any more.
- [ ] Backup made by the owner's account to `/var/lib/aiportal/aiportal.db` (owner: the owner; group `aiportal`, taken from
  the folder), then mode 660, and only then WAL mode (the companion files take the database's mode); integrity and the row count of every table equal
  the original's; the original and its companions renamed with `.before-d2`.
- [ ] `install -d -o aiportal-web -g aiportal -m 700 /var/lib/aiportal-web`; the cookie secret copied into it with
  `install -o aiportal-web -g aiportal -m 600` (the original stays for the way back, renamed with `.before-d2`); the owner's `settings.toml` written.
- [ ] Socket and service enabled and started; pages fetched over the socket as `caddy`; a connection as the owner is
  refused (G4).
- [ ] `aiportal newsroom-status` reads the new place; timer started; one firing watched; the front desk still writes
  after it. Backup unit and timer linked, `systemctl --user daemon-reload`, `enable --now aiportal-backup.timer`; one
  backup run by hand and checked (G8), its folder and file unreadable for `aiportal-web`.

### Stage D: Caddy

- [ ] The exact difference shown. The files under `/var/log/caddy` are `caddy`'s and writable by it. A dated copy beside the
  Caddyfile, at mode 644; the new file, also at 644 where `caddy` can read it, checked with
  `sudo -u caddy caddy validate --adapter caddyfile --config <file>`; the `aishelter` block compared byte for byte; installed; `systemctl reload caddy`.
- [ ] `aishelter` answers over https and redirects from http, before and after (G9).
- [ ] If any check of this stage fails: the dated copy back and a reload, at once, then the report.

### Stage E: checks at the public address

- [ ] Every page and the style sheet, the feed, `www` and http redirects with their paths kept (G1, G9, G10): from this
  machine, and from outside, for which the owner opens the site on a device on another network.
- [ ] One real skip, which must enter no ranking, with a forged address header: the stored digest is the true range's (G2).
- [ ] The marker test of design section 8, G3, including a host with a port, in other letters and with a final dot, a
  reader who leaves during a page, and a 502 with the front desk stopped: the marker and this machine's own address in
  none of the places the design names. `access-http.log` holds only requests that name neither aiportal name.
- [ ] The slow visitors once more at the public address, `aishelter` answering meanwhile (G6).
- [ ] Nothing listens on `127.0.0.1:31420` and the old user unit is still disabled (owner, 2026-12-26).
- [ ] The next day: `aiportal readers` (G7) and the backup timer's first own run (G8).

### Stage F: the old site

- [ ] Nothing else serves or reads `/var/www/html`: no other web server's configuration, unit, scheduled job or open file
  names it. The old access logs under `/var/log/caddy` are left alone.
- [ ] The file list of `/var/www/html`; an archive in the owner's home, listed back and compared with the folder.
- [ ] The owner looks at the new site and confirms. Only then are the folder's contents deleted.
- [ ] `TODO.md`: on 2027-01-25 ask the owner whether the three kept things may go.

## Stand-downs

- agy, four rounds on 2026-12-26: 26 findings, 25 folded. REJECTED: "a host with a final dot escapes the `exclude`": measured,
  it matches no site, never reaches the front desk and is answered 200 and empty with the backend down, so no line is written.
  That was measured over https only. On port 80 the same name fell into the `:80` block, whose access log held the address
  (found by Task 2's reviewer, measured, closed by a block of its own). Stage E tries it on both ports.
