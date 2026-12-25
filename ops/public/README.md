# Files for the public installation

Templates for serving the site at `https://kirgoussios.com`. **Nothing here is installed, and D1
(the plan that wrote these files) installs nothing: D2 is the plan that installs them.** Every
step that needs root is shown to the owner before it is applied.

| File | What it is | Where it goes |
|---|---|---|
| `gunicorn.conf.py` | gunicorn's settings for the front desk: a Unix socket only, nothing from a request in its log | stays in the checkout |
| `aiportal-frontdesk.socket` | system unit: the socket `/run/aiportal/frontdesk.sock`, which only Caddy can open | system units |
| `aiportal-frontdesk.service` | system unit: gunicorn as the account `aiportal-web`, group `aiportal` | system units |
| `aiportal-backup.service` | user unit of the owner: one `aiportal db-backup` from the newsroom's checkout | the owner's user units |
| `aiportal-backup.timer` | user unit of the owner: runs it daily | the owner's user units |
| `frontdesk.toml` | the front desk's settings in public | `/etc/aiportal/frontdesk.toml` |
| `settings-web.toml` | the front desk's settings file | `/etc/aiportal/settings.toml` |
| `settings-owner.toml` | the owner's settings file | `~/.config/aiportal/settings.toml` of the owner |
| `Caddyfile.site` | a proposal for this site's Caddy blocks, not yet tried | part of the machine's Caddyfile |

## What the units expect

- The checkout and its virtual environment in `/opt/aiportal`, readable by `aiportal-web` and not
  writable by it. The Python interpreter must be one that account can read with the home
  directories hidden.
- The database and the page totals in `/var/lib/aiportal`: group `aiportal`, group-writable, new
  files inheriting the group, and the database file itself at mode 660.
- **The home of the account `aiportal-web` must be `/var/lib/aiportal-web`.** Under `/home` the
  service's `ProtectHome` would hide it, and a settings file that cannot be looked at stops the
  program.
- The two files under `/etc/aiportal` readable by `aiportal-web`.
- The owner's account in the group `aiportal`: the newsroom and the backup work on the same database.
- The newsroom's checkout at a commit that has the `db-backup` command.

The one placeholder a template here may use is `@OWNER@`, the owner's account name, filled in at
installation. No file needs it at present.

## Not settled

- `Caddyfile.site` has been measured nowhere. It does not yet keep a reader's address out of
  Caddy's error log when a request fails with status 500 or more.
- The service's restrictions are those `aiportal-frontdesk.service` sets; whether to add more is to
  be measured.
