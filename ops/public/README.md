# Files for the public installation

Templates and scripts for serving the site at `https://kirgoussios.com`. They were installed on 2026-12-26
by plan D2 (`docs/superpowers/plans/2026-12-26-aiportal-d2-installation.md`); what was measured is in
`docs/measurements/2026-12-26-d2-cutover.md`. A change to an installed file is shown to the owner before it is applied.

| File | What it is | Where it goes |
|---|---|---|
| `gunicorn.conf.py` | gunicorn's settings for the front desk: a Unix socket only, nothing from a request in its log | stays in the checkout |
| `aiportal-frontdesk.socket` | system unit: the socket `/run/aiportal/frontdesk.sock`, which only Caddy can open | system units, `/etc/systemd/system` |
| `aiportal-frontdesk.service` | system unit: gunicorn as the account `aiportal-web`, group `aiportal` | system units, `/etc/systemd/system` |
| `aiportal-backup.service` | user unit of the owner: one `aiportal db-backup` from the newsroom's checkout | linked into the owner's user units |
| `aiportal-backup.timer` | user unit of the owner: runs it daily | linked into the owner's user units |
| `aiportal.tmpfiles.conf` | the database's folder and its access rules; `@OWNER@` is filled in | `/etc/tmpfiles.d/aiportal.conf`, so it is applied again at every start of the machine |
| `frontdesk.toml` | the front desk's settings in public | `/etc/aiportal/frontdesk.toml` |
| `settings-web.toml` | the front desk's settings file | `/etc/aiportal/settings.toml` |
| `settings-owner.toml` | the owner's settings file | `~/.config/aiportal/settings.toml` of the owner |
| `Caddyfile` | the machine's whole Caddyfile: this site and the other site on the machine | `/etc/caddy/Caddyfile` |
| `release.py` | moves both running copies to one commit | stays in the checkout; run from the working repository |
| `undo.py` | takes the site back to the old arrangement | stays in the checkout |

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
- The three files under `/etc/aiportal` readable by `aiportal-web`. The third is `operator.toml`, who runs the
  site, for the privacy page. It has no template here, because this repository is public: see
  [below](#before-the-first-release-with-the-privacy-page).
- The owner's own `~/.config/aiportal/settings.toml` must exist whenever `/etc/aiportal/settings.toml`
  does: without it, the owner's programs read the file in `/etc`.
- The newsroom's checkout at a commit that has the `db-backup` command, and the newsroom's unit with
  `UMask=0007` (`ops/dev/aiportal-newsroom.service`).

The one placeholder a template here may use is `@OWNER@`, the owner's account name, filled in at
installation. `aiportal.tmpfiles.conf` uses it.

## Installing

Done on 2026-12-26. The plan's Part 2 holds the steps and checks in full. Each stage first showed the
owner its root commands and waited for a yes. This is the order, for another time:

- **Stage A, preparation:** first the owner's own `~/.config/aiportal/settings.toml`, naming the
  present database, before anything is put in `/etc/aiportal`; otherwise the newsroom and the
  private front desk would read `/etc/aiportal/settings.toml` and work on the new, empty place.
  Then the account and group, `/opt/aiportal`, the tmpfiles rule, the two files in `/etc/aiportal`,
  the system units (not started), and the newsroom's checkout at the same commit.
- **Stage B, proof on a copy:** two real accounts writing a copy of the database, the service's
  restrictions, slow visitors through a private Caddy, and one run of `undo.py`, all on scratch places.
- **Stage C, the database moves:** the old front desk is stopped and disabled, the database and the
  cookie secret move, and the new units and the backup timer are started.
- **Stage D, Caddy:** the difference is shown, the old Caddyfile is kept beside the new one, the new
  one is validated and Caddy reloaded.
- **Stage E, checks at the public address:** the pages, the reader's address in no log, slow visitors.
- **Stage F, the old site:** archived, and deleted only after the owner has seen the new one.

After the installation nothing listens on `127.0.0.1:31420`.

## Releasing

A release goes this way and no other. The owner runs, from the working
repository, in a shell that sets no `AIPORTAL_*` variable:

```sh
python3 -I ops/public/release.py COMMIT
```

Begin a release while `aiportal-newsroom.service` is inactive
(`systemctl --user show aiportal-newsroom.service -p ActiveState --value` says so): a firing can now last
nearly two hours, and a `sudo` password asked for once may have run out after the wait.

It checks that both checkouts (the newsroom's and `/opt/aiportal`) are clean and agree on what
`COMMIT` is, and that the front desk's account can read `/etc/aiportal/operator.toml` and would accept it. A
message about that file names the key at fault, if it is one of the seven, and never what is written there. Then it stops the newsroom and backup timers, waits for their services to come to rest and
stops the front desk. It takes a backup, checks the commit out in both, synchronises both
environments, runs `db-upgrade`, and starts the front desk and the timers. It then compares the two
commits and fetches a page. It does not install units or the Caddyfile; it warns when an installed
system unit differs from the checkout's.

A shell that sets an `AIPORTAL_*` variable is refused, and a failure in the opening checks ends the
run: both print the reason and that nothing was stopped, and no way back. If a later step fails, nothing after it runs, and the
script prints the way back as commands to type. When a backup was made, they include the commands
that restore it, commented out, and the test that says whether to use them.

The report of a run that failed or was interrupted, by Ctrl-C or by a closed terminal, is also written
to a file of its own in `~/.local/state/aiportal`; `undo.py` does the same. A command that does not end
within 10 minutes fails its step, and may still be running.

The environments are synchronised while the site is down, so a release that adds a package (Pillow,
for the portraits) must not depend on the network then. Before it, the owner fetches the package into
uv's cache: in the working repository, with `COMMIT` checked out, run

```sh
(scratch="$(mktemp -d)" && trap 'rm -rf -- "$scratch"' EXIT &&
  UV_PROJECT_ENVIRONMENT="$scratch" uv sync --locked --python /usr/bin/python3.14)
```

It uses the interpreter the release uses and leaves the working environment alone, and it removes its
temporary environment afterwards, also when it fails. The release runs `uv` as the owner too, so it
reads the same cache.

### Before the first release with portraits

The release does not install the Caddyfile, and the portraits need its `response_buffers` line. As in
Stage D, the owner looks at the difference, keeps the old file beside the new one, validates the new
one, installs it and reloads Caddy. In the working repository, with `COMMIT` checked out, first the
difference:

```sh
diff /etc/caddy/Caddyfile ops/public/Caddyfile
```

The only difference must be one added line, `response_buffers 4MiB` under `request_buffers 32k`. If
there is anything else, or nothing, stop here. Otherwise:

```sh
old="/etc/caddy/Caddyfile.before-portraits-$(date -u +%Y%m%dT%H%M%SZ)" &&
  new="$(mktemp -d)" && chmod 755 "$new" && install -m 644 ops/public/Caddyfile "$new/Caddyfile" &&
  sudo test ! -e "$old" && sudo cp -p /etc/caddy/Caddyfile "$old" && echo "kept: $old" &&
  sudo -u caddy caddy validate --adapter caddyfile --config "$new/Caddyfile" &&
  sudo install -o root -g root -m 644 "$new/Caddyfile" /etc/caddy/Caddyfile &&
  sudo systemctl reload caddy &&
  rm -rf -- "$new"
```

The way back, if the site or the machine's other site does not answer afterwards. `CADDYFILE_COPY` is
the file named after `kept:` above:

```sh
sudo install -o root -g root -m 644 CADDYFILE_COPY /etc/caddy/Caddyfile &&
  sudo systemctl reload caddy
```

Once a portrait is public, the check of slow visitors (Stage E) is repeated on a picture: while
sixteen readers take `https://kirgoussios.com/portraits/NUMBER` slowly, an ordinary page still
answers within 5 seconds.

### Before the first release with the privacy page

The privacy page names who runs the site. The details stand only on the server, in
`/etc/aiportal/operator.toml`; the front desk does not start without them, and the release stops nothing until
the file is right. Make it before the release: the version that runs until then does not look at it. In the
working repository, with `COMMIT` checked out:

```sh
sudo sh -c 'test -e /etc/aiportal/operator.toml || install -o root -g root -m 644 config/operator.toml /etc/aiportal/operator.toml'
sudoedit /etc/aiportal/operator.toml
```

If the file is there already, nothing is installed over it, and the last command opens it as it is.

Fill in all seven values, each on one line of at most 200 characters. The front desk refuses a value that
still holds the word "example" or "παράδειγμα". Never write the details into `config/operator.toml`: this
repository is public. A later change of the file needs a restart of the front desk:
`sudo systemctl restart aiportal-frontdesk.service`.

The upgrade erases the voters' numbers of closed duels from the live database only. The program's own backups
from before it are gone after fourteen newer ones. Copies of the database kept by hand hold the old numbers
until you delete them, in the backups folder or outside it. This lists the files with `.db` in their names in both
data folders, and every file in the backups folder, without the program's own backups. A copy with another name or in
another place is not listed:

```sh
find ~/.local/share/aiportal /var/lib/aiportal -type f \( -name '*.db*' -o -path '*/backups/*' \) ! -name 'aiportal-????????T??????Z.db'
```

`/var/lib/aiportal/aiportal.db` with its `-wal` and `-shm` is the live site and must stay. A copy's `-wal` and
`-shm` go with it. The name left out is the exact form of the program's own backups. After `undo.py` the live site is
`~/.local/share/aiportal/aiportal.db` instead, and that one must stay.

### Going back to a version from before this release

The program of such a version refuses the upgraded database, so the backup that the release took is restored.
Everything written since then is lost: votes, duels, articles, interviews and portraits. The old numbers of voters come back with the backup, and a reader whose
cookie was changed in between sees the form of an open duel again.

### After restoring a backup

An older backup can bring back the counting number of a reader who has since pressed "Stop counting me". After a
restore, erase every counted reader; their days go with them. Those readers are asked again at their next vote.

```sh
python3 -c 'import sqlite3; db = sqlite3.connect("file:/var/lib/aiportal/aiportal.db?mode=rw", uri=True); db.execute("PRAGMA foreign_keys = ON"); db.execute("PRAGMA secure_delete = ON"); db.execute("DELETE FROM counted_reader"); db.commit(); db.close()'
```

On a database from before this release the command answers `no such table: counted_reader`, which is harmless.
After `database is locked`, run it again.

A restore also leaves the replaced database beside the live one. It holds what the live one held, so delete it
once the site is right:

```sh
rm -f /var/lib/aiportal/aiportal.db.replaced /var/lib/aiportal/aiportal.db.replaced-wal /var/lib/aiportal/aiportal.db.replaced-shm /var/lib/aiportal/aiportal.db.replaced-journal
```

### Before the release with the gallery

If a preview is up, first take it down ([Taking it down](../preview/README.md#taking-it-down)): the live Caddyfile
then holds the preview's block too, and installing the shipped file would silently remove the preview's address.

The site's texts travel compressed: one line of the Caddyfile, which the release does not install. In the working
repository, with `COMMIT` checked out, first the difference:

```sh
diff /etc/caddy/Caddyfile ops/public/Caddyfile
```

The only difference must be one added line, `encode zstd gzip` under `request_header -Incremental`, in the block of
`https://kirgoussios.com`. If there is anything else, or nothing, stop here. Otherwise:

```sh
(old="/etc/caddy/Caddyfile.before-gallery-$(date -u +%Y%m%dT%H%M%SZ)" &&
  new="$(mktemp -d)" && trap 'rm -rf -- "$new"' EXIT && chmod 755 "$new" &&
  install -m 644 ops/public/Caddyfile "$new/Caddyfile" &&
  sudo test ! -e "$old" && sudo cp -p /etc/caddy/Caddyfile "$old" && echo "kept: $old" &&
  sudo -u caddy caddy validate --adapter caddyfile --config "$new/Caddyfile" &&
  sudo install -o root -g root -m 644 "$new/Caddyfile" /etc/caddy/Caddyfile &&
  sudo systemctl reload caddy)
```

If the reload fails, the running Caddy keeps its old settings, but the new file already lies on disk and would be
read at the next start. Put the kept copy back first, with the commands of the way back below, then look at why:
`sudo journalctl -u caddy -n 50 --no-pager`.

The way back, if the reload fails, or if the site or the machine's other site does not answer afterwards.
`CADDYFILE_COPY` is the file named after `kept:` above:

```sh
sudo install -o root -g root -m 644 CADDYFILE_COPY /etc/caddy/Caddyfile &&
  sudo systemctl reload caddy
```

That the texts now travel compressed shows in a `content-encoding: zstd` line of the answer to:

```sh
curl -sSI -H 'Accept-Encoding: zstd' https://kirgoussios.com/about
```

### After the release with the gallery

The gallery paints faces another way, and until a face is painted anew it stands without its close view. So do this
at once after the release, which has started the timers again. `faces-repaint` does not run beside a firing: the step
stops the newsroom's timer, waits until its service is at rest (a firing under way can take nearly two hours), paints,
and starts the timer again, also when the painting fails or you break it off. The painting itself takes about three
minutes and calls no model. In a shell that sets no `AIPORTAL_*` variable:

```sh
(trap 'systemctl --user start aiportal-newsroom.timer' EXIT &&
  trap 'exit 130' INT TERM &&
  systemctl --user stop aiportal-newsroom.timer &&
  while state="$(systemctl --user show aiportal-newsroom.service -p ActiveState --value)" &&
      test "$state" != inactive && test "$state" != failed; do echo "waiting, the newsroom is $state"; sleep 30; done &&
  { test "$state" = inactive || test "$state" = failed; } &&
  ~/.local/share/aiportal-runtime/newsroom/.venv/bin/aiportal faces-repaint) &&
  systemctl --user is-active --quiet aiportal-newsroom.timer &&
  echo "the faces: done" || echo "the faces: STOPPED, see above"
```

It says one line for each model and language: `painted`, `nothing to paint`, or `failed:` with the reason. A failed
face stays as it was, without its close view; run the step again, or leave it to the firings, which try it from the
next day on. The program does not report which way a stored face was painted (`newsroom-status` only counts faces),
so these lines are what shows it. If the last line is not there, look that the timer runs:
`systemctl --user is-active aiportal-newsroom.timer` says `active`, and otherwise
`systemctl --user start aiportal-newsroom.timer` starts it.

## Going back

To take the site back to the old arrangement, the owner runs:

```sh
python3 -I ops/public/undo.py CADDYFILE_BACKUP
```

`CADDYFILE_BACKUP` is the Caddyfile copy of Stage D, `/etc/caddy/Caddyfile.before-d2`. After a complete Stage C and before Stage D, a
copy of the present Caddyfile serves; the account `caddy` must be able to read it. The script presumes
that Stage C is complete. For a Stage C that stopped before its end there is a separate way back,
`c-back.sh`, which was kept with the plan's written-out commands during the installation.

Run it only when the last release ended well or was taken back: after one that stopped halfway, the
newsroom's checkout and the database may differ in schema version, and its programs would refuse the database.

It lists its steps and waits for the word `undo`. It puts the old Caddyfile back, stops and disables
the front desk's system units, copies the current database to its old place, keeps a copy of the
cookie secret that stands there, copies the public one over it, points the owner's settings file there, and starts the timers and the private front desk on
`127.0.0.1:31420` again. The old Caddyfile serves the old site, whose files Stage F
deleted, so unpack their archive first:
`sudo tar -C /var/www/html -xzf ~/old-site-2026-12-26.tar.gz`.

It does not remove the account, `/opt/aiportal`, `/etc/aiportal`, the tmpfiles rule, the disabled
units or the database in `/var/lib/aiportal`. The backup timer keeps running, on the old place.

What stood at the old database place (the database and its companion files) and the owner's earlier
settings file are kept under `.left-` names, and so is a copy of the cookie secret that stood at its
original name. Stage C's own copy, `cookie.secret.before-d2`, is not touched.

Nothing erases any more what is in the database left under `/var/lib/aiportal` (`aiportal.db` with its `-wal`
and `-shm`) or in the kept files. Delete them once the site is right and
you need no votes from them (see the paragraph after this list). `STAMP` below is the UTC time at which that file was
kept, such as `20261230T120000Z` (they may differ), followed by `.2`, `.3` and so on if the name was taken:

- `~/.local/share/aiportal/aiportal.db.left-STAMP`, and beside it the same name ending in `-wal`, `-shm` or
  `-journal`
- `~/.local/share/aiportal/aiportal.db.RANDOM.partial`, a copy that a run which broke off can leave
- `~/.config/aiportal/settings.toml.left-STAMP`
- `~/.config/aiportal/cookie.secret.left-STAMP`

A run that broke off may be run again. But once the private front desk has been started again, a
further run puts the older copy from `/var/lib/aiportal` over the live database, and votes given since
are then only in the `.left-` file. The script says so before it asks for the word.

## Not settled

- The service's restrictions are those `aiportal-frontdesk.service` sets, tried under systemd in Stage B.
  Whether to add more is to be measured.
