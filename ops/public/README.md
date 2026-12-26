# Files for the public installation

Templates and scripts for serving the site at `https://kirgoussios.com`. **Nothing here is installed
yet.** Plan D2 (`docs/superpowers/plans/2026-12-26-aiportal-d2-installation.md`) installs it, and
every step that needs root is shown to the owner before it is applied.

| File | What it is | Where it goes |
|---|---|---|
| `gunicorn.conf.py` | gunicorn's settings for the front desk: a Unix socket only, nothing from a request in its log | stays in the checkout |
| `aiportal-frontdesk.socket` | system unit: the socket `/run/aiportal/frontdesk.sock`, which only Caddy can open | system units, `/etc/systemd/system` |
| `aiportal-frontdesk.service` | system unit: gunicorn as the account `aiportal-web`, group `aiportal` | system units, `/etc/systemd/system` |
| `aiportal-backup.service` | user unit of the owner: one `aiportal db-backup` from the newsroom's checkout | linked into the owner's user units |
| `aiportal-backup.timer` | user unit of the owner: runs it daily | linked into the owner's user units |
| `aiportal.tmpfiles.conf` | the database's folder and its access rules; `@OWNER@` is filled in | applied with `systemd-tmpfiles --create` on that file alone |
| `frontdesk.toml` | the front desk's settings in public | `/etc/aiportal/frontdesk.toml` |
| `settings-web.toml` | the front desk's settings file | `/etc/aiportal/settings.toml` |
| `settings-owner.toml` | the owner's settings file | `~/.config/aiportal/settings.toml` of the owner |
| `Caddyfile` | the machine's whole Caddyfile: this site and the other site on the machine | `/etc/caddy/Caddyfile` |
| `release.py` | moves both running copies to one commit | stays in the checkout; run from the working repository |
| `undo.py` | takes the installation back | stays in the checkout |

## What the units expect

- The checkout and its virtual environment in `/opt/aiportal`, readable by `aiportal-web` and not
  writable by it. The interpreter is the system's, `/usr/bin/python3.14`.
- The database and the page totals in `/var/lib/aiportal`: the owner's folder, group `aiportal`,
  mode 2770, with the default access rules of `aiportal.tmpfiles.conf`, and the database file itself
  at mode 660.
- `aiportal-web` writes there through the group `aiportal`. The owner is **not** in that group: the
  access rules name the owner, so nothing of the owner's session has to restart.
- The front desk refuses to start on a database, folder or companion file that it may not write, and
  names the path.
- **The home of the account `aiportal-web` must be `/var/lib/aiportal-web`, without a login.** Under
  `/home` the service's `ProtectHome` would hide it, and a settings file that cannot be looked at
  stops the program.
- The two files under `/etc/aiportal` readable by `aiportal-web`.
- The newsroom's checkout at a commit that has the `db-backup` command, and the newsroom's unit with
  `UMask=0007` (`ops/dev/aiportal-newsroom.service`).

The one placeholder a template here may use is `@OWNER@`, the owner's account name, filled in at
installation. `aiportal.tmpfiles.conf` uses it.

## Installing

Not done yet. The plan's Part 2 holds the steps and checks in full. Each stage will first show the
owner its root commands and file texts and wait for a yes. A failed check stops the plan.

- **Stage A, preparation:** the account and group, `/opt/aiportal`, the two files in `/etc/aiportal`,
  the tmpfiles rule, the system units (not started), and the newsroom's checkout at the same commit.
- **Stage B, proof on a copy:** two real accounts writing a copy of the database, the service's
  restrictions, slow visitors through a private Caddy, and one run of `undo.py`, all on scratch places.
- **Stage C, the database moves:** the old front desk is stopped and disabled, the database and the
  cookie secret move, and the new units and the backup timer are started.
- **Stage D, Caddy:** the difference is shown, the old Caddyfile is kept beside the new one, the new
  one is validated and Caddy reloaded.
- **Stage E, checks at the public address:** the pages, the reader's address in no log, slow visitors.
- **Stage F, the old site:** archived, and deleted only after the owner has seen the new one.

The installation ends with nothing listening on `127.0.0.1:31420`.

## Releasing

After the installation a release goes this way and no other. The owner runs, from the working
repository, in a shell that sets no `AIPORTAL_*` variable:

```sh
python3 -I ops/public/release.py COMMIT
```

It checks that both checkouts (the newsroom's and `/opt/aiportal`) are clean and agree on what
`COMMIT` is. It stops the newsroom and backup timers, waits for their services to come to rest and
stops the front desk. It takes a backup, checks the commit out in both, synchronises both
environments, runs `db-upgrade`, and starts the front desk and the timers. It then compares the two
commits and fetches a page. It does not install units or the Caddyfile; it warns when an installed
system unit differs from the checkout's.

If a step fails, nothing after it runs, and the script prints the way back as commands to type. When
a backup was made, they include the commands that restore it, commented out, and the test that says
whether to use them.

## Going back

To take the whole installation back, the owner runs, with the Caddyfile copy of Stage D:

```sh
python3 -I ops/public/undo.py CADDYFILE_BACKUP
```

It presumes that Stage C is complete. It lists its steps and waits for the word `undo`. It puts the
old Caddyfile back, stops and disables the front desk's system units, copies the current database
to its old place, copies the cookie secret back, points the owner's settings file there, and starts
the timers and the private front desk on `127.0.0.1:31420` again. The old Caddyfile serves the old
site, so this is for the time before that site's files are deleted.

What stood at the old database place (the database and its companion files) and the owner's earlier
settings file are kept under `.left-` names, so the script may be run again. The owner's earlier
cookie secret is not kept.

## Not settled

- The Caddyfile has been tried on private sockets only. Stage E checks at the public address that a
  reader's address reaches no log.
- The service's restrictions are those `aiportal-frontdesk.service` sets. They have not been tried
  under systemd yet (Stage B), and whether to add more is to be measured.
