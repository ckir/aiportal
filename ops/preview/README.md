# The private preview

A copy of the site at `https://preview.kirgoussios.com`, behind a password, to try the next release on a phone
before it is released. It is temporary: a forgotten one stops by itself after 14 days, and a restart of the machine
removes its units, its settings and that end. It cannot open the live database, cookie secret or settings, and
nothing here changes them.

| File | What it is | Where it goes |
|---|---|---|
| `prepare_db.py` | makes the preview's database from the live one, which it only reads | stays in the checkout |
| `aiportal-preview.socket` | system unit: the socket `/run/aiportal-preview/frontdesk.sock`, which only Caddy can open | `/run/systemd/system` |
| `aiportal-preview.service` | system unit: gunicorn under an account that exists only while it runs | `/run/systemd/system` |
| `settings.toml`, `frontdesk.toml` | the preview's settings | `/run/aiportal-preview-conf`, with a copy of the server's `operator.toml` |
| `Caddyfile.part` | the block for the preview's name; `@PASSWORD_HASH@` is filled in | added to `/etc/caddy/Caddyfile` |

## What is in its database

Nothing of a duel whose voting is open or whose edition is unfinished: no text, no author, no vote, no painting, no
call. No reader's number, no digest of an address, no counted reader and no note. The votes of closed duels are there
without who gave them, as the site itself keeps them after a closing, so their results show. What was left out is never
written to the disk. The newest four closed duels that have a Greek translation and a portrait of every author are
there a second time, as new duels open for 7 days and without votes, so that there is something to vote on. The closed
originals stay, because the faces are painted from them, so their pages, their authors' pages and the lists tell who
wrote the same answers in the copies. The privacy page's "at most a day" about the voting cookie is not true on the
preview, where the cookie lives until those duels close.

Withdrawn portraits, interviews and translations are in the copy too, the portraits with their pictures; no page
shows them, and on the host only root can enter the folder.

The script refuses a database with a table or column it does not know. Then somebody has to decide what becomes of it,
in `TABLES` and `_DELETIONS`.

A preview is for a candidate whose schema version is that of the live database. With any other, step 2 stops, names
both versions and makes nothing. Do not run `db-upgrade` then, whatever the message says: it would stop the live site.

## Putting it up

The owner runs the steps in this order, in the working repository, under the owner's own account. `COMMIT` in step 1
stands for the candidate's commit. Each step says at its end that it is done or that it stopped; go on only after
"done". Steps 1, 3 and 4 may be run again, steps 2 and 5 stop when they were done before. Step 1 stops while a preview
is running: a change begins with [Renewing it](#renewing-it).

First the name `preview.kirgoussios.com` must lead to this server, at the company where the domain is kept. Both lines
must show the same addresses:

```sh
getent ahosts kirgoussios.com | sort -u; echo; getent ahosts preview.kirgoussios.com | sort -u
```

**Step 1, the candidate.**

```sh
(umask 022 &&
  { ! systemctl -q is-active aiportal-preview.socket aiportal-preview.service ||
    { echo "the preview is running: first the command of \"Renewing it\""; false; }; } &&
  { test -d /opt/aiportal-preview ||
    sudo install -d -o "$(id -un)" -g "$(id -gn)" -m 755 /opt/aiportal-preview; } &&
  { test -e /opt/aiportal-preview/.git || git worktree add --detach /opt/aiportal-preview COMMIT; } &&
  git -C /opt/aiportal-preview checkout --detach COMMIT &&
  uv sync --locked --python /usr/bin/python3.14 --project /opt/aiportal-preview) &&
  echo "step 1: done" || echo "step 1: STOPPED, see above"
```

**Step 2, the database.** Run without `sudo`, as the backups are; `sudo` only puts the finished file in its place. The
painting takes minutes: fourteen faces took 161 seconds when it was measured. The password for `sudo` may be asked for
again after it. It stops if the preview's folder is there already, because a new database is never copied over a used
one. That is also so when this step broke off between its last two commands, or when step 4 was run before it: the
command of [Renewing it](#renewing-it) removes the folder, then run this step again.

```sh
(sudo sh -c 'for place in /var/lib/aiportal-preview /var/lib/private/aiportal-preview; do
    if test -e "$place" || test -L "$place"; then echo "$place is there already"; exit 1; fi; done' ||
    { echo "the way out: the command of \"Renewing it\", then this step again"; false; }) &&
  (new="$(mktemp -d)" && trap 'rm -rf -- "$new"' EXIT &&
  /opt/aiportal-preview/.venv/bin/python -I /opt/aiportal-preview/ops/preview/prepare_db.py \
    /var/lib/aiportal/aiportal.db "$new/aiportal.db" &&
  sudo install -d -o root -g root -m 700 /var/lib/aiportal-preview &&
  sudo install -o root -g root -m 600 "$new/aiportal.db" /var/lib/aiportal-preview/aiportal.db) &&
  echo "step 2: done" || echo "step 2: STOPPED, see above"
```

It says how many duels were opened again and how many answers were painted. `3 of 4` duels means that only three
closed ones have a Greek translation and a public portrait of every author; the preview works with those. Where an
answer painting is missing it shows the face. At its first start systemd moves the folder to
`/var/lib/private/aiportal-preview`, which on the host only root can enter, and leaves a link.

**Step 3, the settings.** `operator.toml`, who runs the site, is copied from the live settings on this server.

```sh
sudo install -d -o root -g root -m 755 /run/aiportal-preview-conf &&
  sudo install -o root -g root -m 644 /opt/aiportal-preview/ops/preview/settings.toml \
    /opt/aiportal-preview/ops/preview/frontdesk.toml /etc/aiportal/operator.toml /run/aiportal-preview-conf/ &&
  echo "step 3: done" || echo "step 3: STOPPED, see above"
```

**Step 4, the service.** The end in 14 days is set before the start, so that nothing runs without one; an older end is
taken away first.

```sh
sudo install -o root -g root -m 644 /opt/aiportal-preview/ops/preview/aiportal-preview.socket \
    /opt/aiportal-preview/ops/preview/aiportal-preview.service /run/systemd/system/ &&
  sudo systemctl daemon-reload &&
  { ! systemctl -q is-active aiportal-preview-end.timer || sudo systemctl stop aiportal-preview-end.timer; } &&
  { ! systemctl -q is-failed aiportal-preview-end.service ||
    sudo systemctl reset-failed aiportal-preview-end.service; } &&
  sudo systemd-run --unit=aiportal-preview-end --on-active=14d \
    systemctl stop aiportal-preview.socket aiportal-preview.service &&
  sudo systemctl start aiportal-preview.socket aiportal-preview.service &&
  test "$(sudo -u caddy curl -sS -o /dev/null -w '%{http_code}' \
    --unix-socket /run/aiportal-preview/frontdesk.sock http://localhost/)" = 200 &&
  echo "step 4: done" || echo "step 4: STOPPED, see above and: journalctl -u aiportal-preview.service -n 30"
```

**Step 5, the address and its password.** The step makes the password and shows it once, so write it down: only its
hash is stored, in the Caddyfile. The name becomes publicly known through its certificate, and the password is all that
keeps the preview private. It is random, about 70 bits, so it needs no slow hash, and somebody who guesses must not
cost the live site its processor. The step keeps a copy of the Caddyfile, and stops when the block is in it already or
when the placeholder is still there.

```sh
(! grep -n '^# aiportal-preview: ' /etc/caddy/Caddyfile &&
  password="$(python3 -c 'import secrets; print("-".join("".join(secrets.choice("acdefghjkmnprtuwxy347") for _ in range(4)) for _ in range(4)))')" &&
  test "${#password}" = 19 &&
  hash="$(printf '%s\n' "$password" | caddy hash-password --algorithm bcrypt --bcrypt-cost 8)" && test -n "$hash" &&
  new="$(mktemp -d)" && trap 'rm -rf -- "$new"' EXIT && chmod 755 "$new" &&
  { cat /etc/caddy/Caddyfile &&
    sed "s|@PASSWORD_HASH@|$hash|" /opt/aiportal-preview/ops/preview/Caddyfile.part; } > "$new/Caddyfile" &&
  chmod 644 "$new/Caddyfile" &&
  { ! grep -n '@PASSWORD_HASH@' "$new/Caddyfile" || { echo "the placeholder is still there"; false; }; } &&
  sudo -u caddy caddy validate --adapter caddyfile --config "$new/Caddyfile" &&
  old="/etc/caddy/Caddyfile.before-preview-$(date -u +%Y%m%dT%H%M%SZ)" &&
  sudo test ! -e "$old" && sudo cp -p /etc/caddy/Caddyfile "$old" && echo "kept: $old" &&
  echo "the user: preview   the password: $password" &&
  sudo install -o root -g root -m 644 "$new/Caddyfile" /etc/caddy/Caddyfile &&
  sudo systemctl reload caddy) &&
  echo "step 5: done" || echo "step 5: STOPPED, see above"
```

If it stopped at the last command, or the live site does not answer afterwards, take the block out again: the first
step of [Taking it down](#taking-it-down).

**The check.** The first number must be 401, without a password; the certificate can take a minute. The second command
asks for the password, and must show 200. The user's name is `preview`.

```sh
curl -sS -o /dev/null -w '%{http_code}\n' https://preview.kirgoussios.com/
curl -sS -o /dev/null -w '%{http_code}\n' -u preview https://preview.kirgoussios.com/
curl -sS -o /dev/null -w '%{http_code}\n' https://kirgoussios.com/
```

The third is the live site: 200.

## Renewing it

For another commit, a fresh database, or 14 more days. This stops the preview and deletes its database, with the votes
given there. Then steps 1 to 4 again; the block in the Caddyfile and the password stay. It also serves after a restart
of the machine, which left the database without its units: they are put back first, because systemd cleans up only
after a unit it knows.

```sh
{ test -e /run/systemd/system/aiportal-preview.service ||
    sudo install -o root -g root -m 644 /opt/aiportal-preview/ops/preview/aiportal-preview.socket \
      /opt/aiportal-preview/ops/preview/aiportal-preview.service /run/systemd/system/; } &&
  sudo systemctl daemon-reload &&
  { ! systemctl -q is-active aiportal-preview-end.timer || sudo systemctl stop aiportal-preview-end.timer; } &&
  { ! systemctl -q is-failed aiportal-preview-end.service ||
    sudo systemctl reset-failed aiportal-preview-end.service; } &&
  sudo systemctl stop aiportal-preview.socket aiportal-preview.service &&
  { ! systemctl -q is-failed aiportal-preview.service || sudo systemctl reset-failed aiportal-preview.service; } &&
  sudo systemctl clean --what=state aiportal-preview.service &&
  echo "stopped and emptied: done" || echo "STOPPED BEFORE THE END, see above"
```

For another password: take the block out, the first step below, then step 5 again.

## Taking it down

**First the address.** Everything between the block's first and last line goes, and nothing else, whatever has been
changed in the Caddyfile since. It stops when those two lines are not there once each and in their order. It keeps a
copy first.

```sh
({ test "$(grep -E '^# aiportal-preview: (begin|end)$' /etc/caddy/Caddyfile)" = \
    "$(printf '# aiportal-preview: %s\n' begin end)" ||
    { echo "the block is not there, or not whole: look into /etc/caddy/Caddyfile"; false; }; } &&
  new="$(mktemp -d)" && trap 'rm -rf -- "$new"' EXIT && chmod 755 "$new" &&
  sed '/^# aiportal-preview: begin$/,/^# aiportal-preview: end$/d' /etc/caddy/Caddyfile > "$new/Caddyfile" &&
  chmod 644 "$new/Caddyfile" &&
  sudo -u caddy caddy validate --adapter caddyfile --config "$new/Caddyfile" &&
  old="/etc/caddy/Caddyfile.with-preview-$(date -u +%Y%m%dT%H%M%SZ)" &&
  sudo test ! -e "$old" && sudo cp -p /etc/caddy/Caddyfile "$old" && echo "kept: $old" &&
  sudo install -o root -g root -m 644 "$new/Caddyfile" /etc/caddy/Caddyfile &&
  sudo systemctl reload caddy) &&
  echo "the address: done" || echo "the address: STOPPED, see above"
```

The way back, if the live site or the machine's other site does not answer afterwards. `CADDYFILE_COPY` is the file
named after `kept:` above:

```sh
sudo install -o root -g root -m 644 CADDYFILE_COPY /etc/caddy/Caddyfile &&
  sudo systemctl reload caddy
```

**Then the service and its database**: the command of [Renewing it](#renewing-it).

**Then the files.** It stops while the database is still there, and outside the working repository, which it knows by
the live site's work tree. The copies of the Caddyfile go too, so first see that both sites answer.

```sh
(trees="$(git worktree list --porcelain)" &&
  { grep -qx 'worktree /opt/aiportal' <<< "$trees" || { echo "this is not the working repository"; false; }; } &&
  { sudo sh -c 'test ! -e /var/lib/aiportal-preview && test ! -e /var/lib/private/aiportal-preview' ||
    { echo "the database is still there"; false; }; } &&
  sudo rm -f /run/systemd/system/aiportal-preview.socket /run/systemd/system/aiportal-preview.service &&
  sudo systemctl daemon-reload &&
  sudo rm -rf /run/aiportal-preview-conf /run/aiportal-preview /opt/aiportal-preview &&
  { ! grep -qx 'worktree /opt/aiportal-preview' <<< "$trees" ||
    git worktree remove --force /opt/aiportal-preview; } &&
  sudo sh -c 'rm -f /etc/caddy/Caddyfile.before-preview-* /etc/caddy/Caddyfile.with-preview-*') &&
  echo "the files: done" || echo "the files: STOPPED, see above"
```

Remove the name `preview.kirgoussios.com` where the domain is kept. Its certificate stays among Caddy's own files and
runs out by itself.

**Last, the look that nothing is left**, in the working repository too. It must say `nothing is left`, and only that:

```sh
(trees="$(git worktree list --porcelain)" &&
  { grep -qx 'worktree /opt/aiportal' <<< "$trees" || { echo "this is not the working repository"; false; }; } &&
  left=no &&
  if grep -qx 'worktree /opt/aiportal-preview' <<< "$trees"; then
    echo "left: git still lists /opt/aiportal-preview"; left=yes; fi &&
  sudo sh -c 'left="$1"
for place in /var/lib/aiportal-preview /var/lib/private/aiportal-preview /run/aiportal-preview-conf \
    /run/aiportal-preview /opt/aiportal-preview /run/systemd/system/aiportal-preview.service \
    /run/systemd/system/aiportal-preview.socket /etc/caddy/Caddyfile.before-preview-* \
    /etc/caddy/Caddyfile.with-preview-*; do
  if test -e "$place" || test -L "$place"; then echo "left: $place"; left=yes; fi
done
grep -q preview /etc/caddy/Caddyfile
if test "$?" != 1; then echo "left: the block in /etc/caddy/Caddyfile, or no such file"; left=yes; fi
for unit in aiportal-preview.socket aiportal-preview.service aiportal-preview-end.timer \
    aiportal-preview-end.service; do
  if systemctl -q is-active "$unit" || systemctl -q is-failed "$unit"; then echo "left: $unit"; left=yes; fi
done
if test "$left" = no; then echo "nothing is left"; fi' look "$left") ||
  echo "the look: STOPPED, see above"
```
