# aiportal: serving the public (plan D)

Date: 2026-12-25. Status: approved by the owner on 2026-12-25.

Markers: **[owner]** the owner ruled it; **[measured]** read or run on this machine on the date
given; **[call]** the designer's choice, which the owner can overrule; **[to measure]** a
behaviour this document depends on and has not checked, with where it gets checked.

This document builds on `docs/superpowers/specs/2026-12-22-aiportal-design.md` (sections 6.7,
6.9 and the operations list in section 6) and changes it in one place, stated in section 4.

## 1. Intent

The front desk runs today on the owner's machine and answers on that machine only. Plan D puts
it in front of readers at `https://kirgoussios.com/`, which is the test the first version was
built for: do readers come back.

Going public changes what a mistake costs. A reader's address now exists; the site promises not
to store or log it. A stranger can now send any request; the server must not fall over or leak.
And the same web server carries the owner's other sites, which must not notice.

## 2. Goals, non-goals, anti-goals

Goals. Each is checkable, and section 8 says how.

- G1. Readers reach every page of the front desk at `https://kirgoussios.com/`.
- G2. A vote is counted once per network range, using the address Caddy observed. An address a
  reader claims in a header is ignored.
- G3. No reader address is stored or logged by anything that serves this site: the application,
  its server, and Caddy.
- G4. The front desk accepts connections from Caddy alone.
- G5. The public-facing process cannot read the gateway key or the owner's home directory.
- G6. A slow or idle client cannot exhaust the server.
- G7. The owner can read daily page totals, and how many readers acted on more than one day.
- G8. The database is backed up daily without losing votes.
- G9. The owner's other sites keep working, and the cutover can be undone.
- G10. The defects listed under "before the site is public" in `TODO.md` are fixed first.

Non-goals.

- News articles (plan N2a, parked).
- Voting over IPv6. A reader on IPv6 reads and cannot vote, as today (design 6.7).
- Moving the newsroom, the availability poll or the model gateway out of the owner's account.
- Monitoring, alerting, a content delivery network, a staging copy of the site.
- Counting visitors who did not act. No cookie is set on a reader who only reads.
- Withstanding a deliberate flood of ordinary page requests. Reading is not rate-limited; every
  page reads the database. G6 is about clients that hold connections, not about volume.
  **[owner, accepted 2026-12-25]**

Anti-goals: outcomes that would make this a failure even if the site answers.

- A reader's address in any file on this machine because of this site.
- A vote accepted with an address the reader chose.
- Another of the owner's sites down, or its configuration lost, because of the cutover.
- Votes lost in moving the database.

## 3. What exists **[measured, 2026-12-25]**

- The front desk is a Flask application served by Flask's development server
  (`src/aiportal/cli.py`, the `frontdesk` command), on `127.0.0.1:31420`, as a systemd user unit
  of the owner (`aiportal-frontdesk.service`), from the frozen checkout
  `~/.local/share/aiportal-runtime/newsroom`.
- It takes the reader's address from the connection (`_address` in
  `src/aiportal/frontdesk/app.py`). Its vote rate limiter is kept in memory, in the process
  (`RateLimiter`, same file).
- A voting request whose `Origin` header is not exactly `site_url` is refused (same file, the
  `react` route). `site_url` is `http://127.0.0.1:31420` and `cookie_secure` is false
  (`config/frontdesk.toml`).
- The newsroom timer, the availability poll and the model gateway are user units of the same
  account, with lingering on. Data is in `~/.local/share/aiportal/` (SQLite in write-ahead
  mode, schema version 3); the gateway key and the cookie secret are in `~/.config/aiportal/`,
  mode 600. Dependencies: flask and httpx.
- Caddy 2.11.9 runs as the account `caddy` from `/etc/caddy/Caddyfile` (root-owned). That file
  serves, from one shared snippet with `root * /var/www/html`: `kirgoussios.com` and
  `www.kirgoussios.com` over https; the machine's Contabo name over https; and anything arriving
  on port 80 that is not redirected. It also proxies `aishelter.kirgoussios.com` to a local
  port. The https sites write a JSON access log to `/var/log/caddy/access.log`, and port 80 to
  `/var/log/caddy/access-http.log`; both record the reader's address.
- `/var/www/html` holds a static site, "CMS2 Studio": 260 files, 1.7 MB.
- `kirgoussios.com` and `www` have an A record to this machine and no AAAA record. The machine
  has a global IPv6 address and Caddy listens on it.
- With no `trusted_proxies` set, which is the case in this Caddyfile, Caddy's reverse proxy
  replaces a client's `X-Forwarded-For` with the address of the connection
  (`modules/caddyhttp/reverseproxy/reverseproxy.go`, lines 1010-1020 at tag v2.11.9, in
  `github.com/caddyserver/caddy`).
- The stored reactions already hold what "readers who acted on more than one day" needs: a
  reader's identifier and the time of each vote or skip (table `reaction`, `src/aiportal/db.py`).
- Parked plan N2a expects to take schema version 4 (taken on 2026-12-27 by `suggestion.handled_at`; N2a
  takes the next one).

## 4. Approaches

Five decisions shaped this design. The live review peer (agy) was consulted on each before the
owner was asked; its recommendation and the designer's were the same on all five.

**The server.** Flask's development server has no timeouts and is not meant for strangers.
Considered: gunicorn with one process and threads; waitress; hardening the development server.
Chosen **[call]**: gunicorn, one worker process with threads. One process, because the rate
limiter lives in memory and two processes would each allow the full rate. Gunicorn over
waitress because it accepts a socket handed over by systemd, which lets systemd, not the
application, decide who may connect. Hardening the development server adds no dependency and is
fragile exactly where the internet presses.

**How far to separate accounts.** The first design said two accounts, with the running copy and
the data outside the owner's home directory. Considered: that, in full; only the front desk in
its own account; no new account, with systemd restrictions. Chosen **[owner, 2026-12-25]**: only
the front desk gets its own account and a system service; the newsroom stays a user unit of the
owner. This meets G5. It changes the first design: the newsroom is not moved, and one directory
holding the database is writable by both. The cost accepted there stays the same: a break-in to
the front desk could alter published content.

**The reader's address, and Caddy's log.** Chosen **[call]**, following design 6.9: Caddy
reaches the front desk over a local socket that only Caddy's account may open, and passes the
address it observed in one header. Caddy keeps no access log for this site. A local port was
rejected again: any program on the machine could connect to it and claim any address.

**Counting.** Considered: counting into the database (a schema change); counting in the
application into a file; reading a Caddy access log with the address fields removed. Chosen
**[call]**: no schema change. Returning readers are computed from stored reactions; page totals
are counted in the application and written to a small file. A Caddy log was rejected because a
log that is one configuration slip from recording addresses is the anti-goal waiting to happen.
Version 4 stayed free for N2a until `suggestion.handled_at` took it on 2026-12-27.

**One plan or two.** Chosen **[owner, 2026-12-25]**: two. D1 changes code and is tested without
root. D2 installs and cuts over on this machine; every change that needs root is shown to the
owner before it is applied.

**The old site [owner, 2026-12-25].** It is removed from every name, and its files are deleted,
after the file list has been shown and an archive taken.

## 5. Plan D1: the code

Nothing in D1 needs root, and nothing in it changes what the live machine serves. It is merged
and rolled out like earlier plans; the front desk keeps running the old way until D2.

### 5.1 The production server

- gunicorn becomes a dependency. The application is exposed as a WSGI object gunicorn can load,
  built from the same settings and files as the `frontdesk` command, with the same refusal of a
  missing or old database.
- A gunicorn configuration file ships in the repository. It fixes: one worker; threads (count
  is the builder's choice, with the reason written beside it); no access log; errors to standard
  error; a worker timeout; a keep-alive limit; limits on the request line and header sizes.
- It listens on a socket passed by systemd when there is one, and otherwise on the path the
  operator names. It never listens on a network port, and it fails closed: started with neither
  a passed socket nor a named path, or with a network address, it ends with a message and
  listens on nothing. **[to measure, D1]** gunicorn's own default when no address is given,
  read in its source, so that the refusal is written against what gunicorn really does.
- **[to measure, D1]** What bounds a client that connects and sends nothing, or sends its
  headers or its body a byte at a time, under gunicorn's threaded worker: which setting ends
  each case, read in gunicorn's source and then measured.
- The bar for G6: with twice as many idle or slow connections held open as the server has
  threads, an ordinary page request is still answered within five seconds **[call]**. In
  public the first line of defence is Caddy, which reads a request's headers itself before it
  connects to the front desk (its default limit for that is set in `modules/caddyhttp/app.go`
  at v2.11.9) and can be told, in this site's block alone, to read the whole body first
  (`request_buffers`, `modules/caddyhttp/reverseproxy/caddyfile.go`); a vote's body is at most
  16 KiB. D2 uses that. If gunicorn alone cannot meet the bar on its socket, D1 says so in a
  measurement file and the bar is proved through Caddy in D2; no other server is chosen without
  the owner.
- The `frontdesk` command stays for development and refuses any `host` that is not this machine
  (`127.0.0.1` or `::1`). **[call]**
- **[to measure, D1]** How gunicorn treats a request with no length, with a wrong length and
  with a body over the limit: the 411 and 413 rules were measured on the development server
  only. The rules are re-tested against a real gunicorn on a socket in a temporary directory.
- **[to measure, D1]** That gunicorn, at the version locked, runs on Python 3.14 and writes no
  line containing a request's headers on any error path. Its source is read at the locked
  version before the plan relies on either.

### 5.2 The reader's address

- A new setting names the header that carries the reader's address. Empty, the default, means
  the address of the connection, which is right for development.
- When it is set, the address is the value of that header and nothing else. A missing, repeated
  or unparseable value is treated as "no usable address": the reader can read, and a vote or
  skip gets the existing "voting is unavailable on your connection" answer. There is no fallback
  to the connection or to any other header.
- The same value feeds the rate limiter. A request with no usable address is refused before
  the rate limiter is asked: today the limiter runs first (the `react` route), so every such
  request would share one bucket and the eleventh in a minute would be told "too many requests"
  instead.
- The header is a name of the site's own, set by Caddy with a replacing rule (section 6.4), not
  `X-Forwarded-For` **[call]**: Caddy's treatment of `X-Forwarded-For` depends on a global
  option another site might one day need, and this must not change with it.
- The header's value is never written to a log, an error message or the database. Only the
  salted digest of its range is stored, as today.

### 5.3 Logs

- The line `request failed outside the application` belongs to the development server's
  handler and is not written under gunicorn. It gets a length limit for development; what
  gunicorn itself writes when a request fails before or outside the application is
  **[to measure, D1]**, read in its source at the locked version, and silenced or replaced
  wherever it would quote the request.
- Flask's own `Exception on <path>` line is replaced by one that names the route and the error
  type, without the path the reader sent.
- No log line of the front desk, at any level, contains a request's path, query string, header,
  cookie or form value. A test sends requests with a marker in the path, the query string, every
  header and the form, forces each error path (a failing page, a failing vote, a malformed
  request line, an oversized header, a body with no length, a body over the limit), and searches
  everything the server process wrote.

### 5.4 Defects fixed before the site is public

From `TODO.md`:

- A model that has left the roster: its profile exists only once it has an entry in a closed
  matchup or a visible interview. Everywhere such a model is named (matchup columns, results on
  the home page, the ranking) its stored display name is used when there is one.
  **[to measure, D1]** whether a display name is stored for a departed model that has only
  matchup entries; if none is, the editor id stays, as today.
- Control characters in stored text are not sent in HTML. They are removed when the page is
  built, as the feed already does; stored text is not rewritten.
- An address containing digits other than 0 to 9 answers 404, on every route that takes a
  number (`/matchup/١`, `/interviews/١`, and any other).
- The rate limiter no longer scans every key on every call, and stays bounded: idle keys are
  still dropped, at most once a window, and the number of keys has a ceiling above which the
  oldest are dropped first. A test floods it with distinct keys and measures its size.
- An error about the cookie secret calls it the cookie secret, and an empty secret file left by
  a crash is replaced instead of blocking every later start: the new secret is written to a
  temporary file of mode 600 and moved into place, and the log says that a secret was created,
  without the secret.
- The About page says what the site keeps about a voter. Text **[owner, approved 2026-12-25]**: "When you vote, the site does not store your address. It stores a
  scrambled fingerprint of the network range your address belongs to, so that one range gets one
  counted vote per matchup. Someone holding the site's database could work out which range a
  fingerprint stands for; they could not see your exact address."

Left in `TODO.md` on purpose: the upgrade lock's location; contrived spellings of `site_url`;
the rating's sensitivity to input order; the About test's partial pin.

### 5.5 Counting

- **Page totals.** The front desk counts each answered page request by UTC day and by kind of
  page: home, arena, matchup, interviews, interview, question, models, model, about, feed. Only
  a GET answered with 200 is counted. The counts are held in memory and written to one file in
  the database's folder at most once a minute and when the server stops; the file is
  replaced whole, never appended to, so a crash cannot leave half a file. A crash can lose up to
  a minute of counts **[call]**. The file holds days, kinds and numbers, and nothing about any
  reader. On start the server reads the existing file and adds to it. A file it cannot parse is
  moved aside under a name carrying the time to the second, and reported in the log. A file it
  cannot open or move is reported and left alone, and the server then counts in memory only and
  writes nothing. Existing counts are never overwritten with fewer. There is one server process,
  so one writer; the command only reads, and reads a whole file because the file is replaced by
  a rename. A file that parses but does not have the expected shape (a day that is not a
  date, a kind the program does not know, a count that is not a whole number of zero or more)
  is treated as unparseable. A write that fails while the server is running is logged once per
  failure, leaves no temporary file behind, is tried again at the next interval, and never
  makes a reader's request fail. The file
  is `page-totals.json` in the folder that holds the database, for the server and for the
  command alike: the two run under different accounts with different data directories, and the
  database's folder is the one place both are pointed at.
- **Readers who acted.** Computed when asked, from stored reactions: per UTC day, how many
  distinct readers voted or skipped; and how many readers did so on two or more different days.
- A new command prints both, newest day first. It reads; it writes nothing. With no
  page-totals file it says so and still prints the readers' figures.
- The About page and this document say plainly that page totals include robots.

### 5.6 Backup

- A new command copies the database with SQLite's own backup facility into a backups folder,
  named by UTC time, checks the copy's integrity, and deletes all but the newest
  fourteen **[call]**. If the copy fails or fails the check, the command removes that copy, deletes nothing else
  and ends with an error. A copy is written under a temporary name and given its final name
  only after the check.
- The backups folder is not beside the database: after D2 the database's folder is writable by
  the public-facing account, and a break-in there must not reach the backups. The folder is
  `backups` under the owner's data directory by default, with a setting to name another, and
  the command refuses a folder that group or others can write.
- A timer unit that runs it daily ships in the repository. It is a user unit of the owner, like
  the newsroom's.

### 5.7 Two accounts, one database

- The front desk and the newsroom must both write the database, its two companion files and
  their folder, from two accounts. The database and its companion files, whichever account creates
  them, must be writable by both: `aiportal-web` reaches them through the group `aiportal`, the
  owner through access rules that name the owner (section 6.2). The front desk refuses to start on
  a database, folder or companion file it may not write, and names it, because a read-only file
  would otherwise fail only at a write.
- SQLite gives the companion files the database file's permissions whatever the umask
  **[measured, 2026-12-25: database at mode 660, umask 077, SQLite 3.46.1: both companion files
  came out 660]**. So the mechanism is the database file's own mode: 660, in a folder whose new
  files inherit the group `aiportal`. D1 pins this with a test under umask 077. The units' `UMask` does
  not help there: in a folder with default access rules Linux ignores it for new files
  **[measured, 2026-12-26]**. Two real accounts cannot be tested without root; that is D2's check (sections 6.2 and 8).
- The front desk's settings let the database, the page-totals file and the cookie secret live
  outside any home directory. The existing environment variables already allow it
  (`src/aiportal/settings.py`); D1 adds none unless the page-totals file needs one.
- **One source for the database's place.** After D2 the database is no longer where the program
  looks by default. A variable set only inside the units would leave a command the owner types
  in a shell (`aiportal interviews`, `interview-withdraw`, `newsroom-status`, `db-upgrade`)
  reading or creating a file at the old place, silently. D1 therefore adds one settings file
  that the program reads on every start. Looked for in this order, first found wins:
  the file named by `AIPORTAL_SETTINGS_FILE`; `~/.config/aiportal/settings.toml`;
  `/etc/aiportal/settings.toml`. Only the first file found is read; files are not merged. Its
  keys are the environment variables' own names (`AIPORTAL_DB_FILE = "..."`), and any setting
  the environment can give may be given there, except `AIPORTAL_SETTINGS_FILE` itself, which
  is refused in a file. Every value is a non-empty string; an empty one, which the environment
  treats as unset (`load_settings` in `src/aiportal/settings.py`), is refused in a file. A variable in the environment still wins over
  the file. A file that exists and cannot be read or parsed, or names a setting the program does
  not know, stops the command with a message; so does `AIPORTAL_SETTINGS_FILE` naming a file
  that does not exist. Nothing is skipped silently. With no file anywhere the program behaves as
  today.
- Three rules bind the move. No command creates a database where none exists except the
  newsroom's first run at a place the settings name. After D2's move the old database file is
  kept under another name (section 6.3), so that anything still pointing at the old place
  fails loudly instead of reading stale records. And the only files in the database's folder
  are the database, its two companions, which take its mode (above), and the page-totals file,
  which only the front desk writes, at mode 640: the owner only reads it, through the access rule
  of section 6.2. Apart from the page-totals file's temporary and moved-aside copies (section 5.5),
  the programs create nothing else there, though a restore by hand can leave the replaced files
  there under `.replaced` names, and the way back from a Stage C that stopped leaves the new
  database under `.stopped-` names. `db-upgrade` makes no copy of its own (no code under
  `src/aiportal` writes one); the release procedure of section 6.2 takes a backup first.

### 5.8 Files D1 ships for D2

Kept in the repository under one folder, as templates with nothing machine-specific filled in
except what this document fixes and the other site's block in the Caddyfile: the gunicorn
configuration; the system units for the front desk (socket and service); the backup service and timer; the production front desk settings
(`site_url = "https://kirgoussios.com"`, `cookie_secure = true`, the address header); the
Caddy site block, which D2 replaced with the whole Caddyfile because the log filter of section 6.4
is a global option. D2 adds the folder's tmpfiles rule and the release and undo scripts. Fixed in
the templates: the paths of section 6.1, the socket's path, the
account and group names, `site_url`. One placeholder only, written `@OWNER@`: the owner's
account name, which D2 fills in. A test parses each template that has a parser in Python
(TOML), checks that the units name the paths section 6.1 fixes, and fails on any other `@...@`.

## 6. Plan D2: installation and cutover

D2's line-by-line plan is written only after D1 is merged, against the code that then exists.
What follows is the contract. Every step that needs root is shown to the owner, with the exact
command or file text, before it is applied.

### 6.1 Accounts and places **[call]**

- Account `aiportal-web`: a system account with no login. Its home is `/var/lib/aiportal-web`,
  because a home under `/home` would be hidden from the service and a settings file that cannot be
  looked at stops the program. Group `aiportal`, whose one member is `aiportal-web`; the owner is
  not in it (section 6.2).
- `/opt/aiportal`: the running copy for the front desk, owned by the owner **[call]**, readable
  by `aiportal-web` and not writable by it. Owned by the owner, not root, so that a release can
  be rolled out without root except for restarting the service; someone who has the owner's
  account already has everything this site has. It holds a checkout at a named commit and its
  virtual environment. The interpreter is the system's, `/usr/bin/python3.14`, because the one `uv`
  installed is under the owner's home, which this account cannot read.
  **[to measure, D2]** that the service starts with the home directories hidden.
- `/var/lib/aiportal`: the database, its companion files and the page-totals file (a restore can
  leave `.replaced` files beside them; an undo's `.left-` files are at the old place). Owned by the
  owner, group `aiportal`, group-writable, with new files inheriting the group, and with default
  access rules that name the owner (section 6.2). Backups are not here (section 5.6).
- `/etc/aiportal/settings.toml`: the front desk's paths (section 5.7), readable by
  `aiportal-web`. The owner's own `~/.config/aiportal/settings.toml` names the same database after
  the move. It is written first, naming the present database, before anything is put in
  `/etc/aiportal`, because otherwise the newsroom and the private front desk would read the file
  there and work on the new, empty place.
- `/etc/aiportal/frontdesk.toml`: the production settings, readable by `aiportal-web`.
- The cookie secret: in a state folder only `aiportal-web` can read. The existing secret is
  copied there and the original renamed with `.before-d2`, so a cookie issued before the cutover
  stays valid.
- The gateway key stays where it is. `aiportal-web` cannot read it.

### 6.2 Services

- `aiportal-frontdesk.socket` (system): a socket under `/run`, owned by `caddy`, mode 600.
- `aiportal-frontdesk.service` (system): gunicorn as `aiportal-web`, group `aiportal`, umask
  007, with the home directories hidden, the file system read-only except `/var/lib/aiportal`
  and its own state folder, no new privileges, a private temporary folder. Both the socket and the service are enabled, so
  the service is started at boot and not only by the first reader **[call]**: a start that fails
  (a missing database, a bad settings file) then shows in the system's state at once.
- The owner's user unit for the newsroom gains umask 007 and nothing else. The backup's unit has
  umask 0077, so that its copies stay the owner's alone; the database's companion files take the
  database file's own mode, so the backup needs no group write. The database's new place reaches
  them, and every command the owner types, through the owner's settings file alone (section 5.7);
  no unit sets it in its environment, so there is one thing to change and one thing to undo. The
  newsroom's other data stays in the owner's home.
- At boot the socket unit creates the socket and its folder under `/run`. Caddy is not ordered
  against it: a request arriving before the socket exists, or while the service is down, gets
  a 502 from Caddy. Section 6.4 says how the reader's address stays out of Caddy's log then.
- The old user unit `aiportal-frontdesk.service` is stopped and disabled, so that nothing listens
  on `127.0.0.1:31420` when the installation ends.
- **The owner's access.** Default access rules on the database's folder name the owner, and the
  owner does not join the group `aiportal` **[owner, 2026-12-26]**. Programs already running do not
  gain a new group, and restarting the owner's user manager to give it to them would end the
  desktop program that is the model gateway. The cutover does not proceed until a file created by
  each account has been written by the other **[to measure, D2]**.
- **Releases after D2.** There are two running copies, the newsroom's and the front desk's, and
  a schema change makes a front desk left on old code refuse the database. D2 delivers one
  written procedure, with a script (`ops/public/release.py`), that moves both copies to the same
  commit in this order: the newsroom and backup timers stopped and their services waited for until
  at rest, because both use the database; the front desk stopped; a backup taken (section 5.6);
  both checkouts moved to the commit and each environment synchronised; `db-upgrade` run, every
  time; the front desk started; the timers started. It ends by comparing the commit of each
  checkout and fetching a page. If any step fails it stops there and says how to return both copies
  to the previous commit and, once a backup was made, how to restore it if the schema versions of
  the two files differ (the files tell, the commits may not). From then on no release is rolled out
  any other way.

### 6.3 Moving the database

With the newsroom timer stopped and its service at rest, and the old front desk stopped: the
database is copied to `/var/lib/aiportal` with SQLite's backup facility, the copy's integrity
and rows are compared with the original, and the original is then renamed in place (its `-wal` is
first folded into it, so that one file and one rename carry every row) and kept until the owner says to remove it. The rename is what makes a
command still pointing at the old place fail loudly (section 5.7). The newsroom is started against the new path only after the front desk
answers from it.

### 6.4 Caddy

The whole new Caddyfile is shown to the owner as a difference against the current one. Before
the change the current file is copied to a timestamped backup beside it; the new file is checked
with `caddy validate`; Caddy is reloaded, not restarted.

- `https://kirgoussios.com`: everything goes to the front desk's socket, with the request's
  body read whole first (section 5.1). One header carries `{remote_host}`, set so that it
  replaces whatever the reader sent. No access log: its `log` directive discards what it gets, and
  only names the site's error logger so that the default log can exclude it (below). A
  `Strict-Transport-Security` header of one year, without subdomains and without preload
  **[call]**.
  **[measured, 2026-12-26]** `header_up` with a plain name replaced two forged copies of the
  header; still to be proved live (section 8).
- `https://www.kirgoussios.com`: a permanent redirect to the same path on `kirgoussios.com`. No
  access log, in the same way.
- Port 80: `kirgoussios.com`, `www` and `aishelter` are redirected to https as today. The two
  aiportal names get a site block of their own on port 80, with no access log, so that keeping
  their requests out of `access-http.log` does not rest on the order of directives in a shared
  block **[call]**. The same two names with a final dot have a block of their own there too,
  because they match no other name and would reach the `:80` block's access log. Anything else
  answers 404 with no body.
- **Caddy's own log.** Having no access log is not enough. When a request fails with a status of
  500 or more, for example a 502 while the front desk is down, Caddy writes a line to its own log
  with the whole request attached, the reader's address included, whether or not the site has a
  `log` directive (`modules/caddyhttp/server.go`, lines 650-660 and 780-790, at v2.11.9). That
  would break G3. An error route for this site is not enough: a reader who leaves during a page
  puts their address into the `error` field of a line that is written after the answer has begun
  (`modules/caddyhttp/reverseproxy/reverseproxy.go`, line 1378), where no error route acts.
  Chosen **[owner, 2026-12-26]**: a filter on Caddy's default log that deletes five request fields
  (`remote_ip`, `client_ip`, `remote_port`, `headers`, `uri`) and `error`, for the whole server, so
  the other sites' lines lose them too. The filter cannot change `msg`, so this site's error logger
  (`http.log.error.aiportal`) is also excluded from that log. **[measured, 2026-12-26: on private
  sockets the filter removed the address from every line]** D2 proves it at the public address by
  stopping the front desk, fetching a page, and reading Caddy's journal.
- The Contabo name's https block and the shared `(site)` snippet are removed. That name then
  has no site **[owner, 2026-12-25]**; its certificate is no longer renewed.
- `aishelter.kirgoussios.com` is not changed by a single character.
- Server timeouts are a global Caddy option and would touch the owner's other sites. D2
  proposes values only if section 8's slow-client check fails without them, and then as a
  separate change for the owner. **[call]**

### 6.5 The old site **[owner]**

After the new site answers and the owner has looked at it: the file list of `/var/www/html` is
shown; an archive of the folder is written to the owner's home and its contents listed back;
the owner confirms; the folder's contents are deleted. D2 first checks that nothing else on the
machine serves or reads that folder. The old access logs under `/var/log/caddy` belong to the
old site and are left alone.

### 6.6 Undoing it

Until the old site's files are deleted, the site is taken back to the old arrangement by, in this
order: validating the Caddyfile backup, restoring it and reloading; stopping the newsroom and backup
timers; waiting for their services to be at rest; stopping and disabling the system units; copying
the new database to the old place with SQLite's backup facility, always, since it began as a copy of
the old one and, at the first undo, holds everything written since (the renamed old file is kept
beside it, and whatever stands at the old place, companion files included, is kept under `.left-`
names); copying the cookie secret back to the owner's configuration folder; changing the owner's
settings file so that it names the old place outright, because removing the file would let the
program fall through to the one in `/etc`; enabling and starting the old user unit and the timers.
The old user unit listens on `127.0.0.1:31420` again. D2 writes this as a script
(`ops/public/undo.py`), which presumes that the database has moved (section 6.3), and runs it once,
on a scratch copy, before the cutover.

The account, `/opt/aiportal`, `/etc/aiportal`, the disabled units and the database in
`/var/lib/aiportal` stay, and the backup timer keeps running, on the old place. An undo that broke
off may be run again. Once the old user unit has been started again, a further run puts the older
copy over the live database; votes given since are then only in the `.left-` file.

Not undoable: feed identifiers. They contain `site_url`, so every item's identifier changes
once when the site takes its real address. No one has subscribed yet. They must not change
again.

## 7. Constraints

- Ports 3000 and 3001 are never used. The gateway key is never read, copied or logged by
  anything in this plan.
- The front desk is served at the root of the domain; its links are fixed paths.
- Caddy must not cache pages: withdrawal takes effect because every page says `no-store`.
- The live database is at schema version 3 and stays there.
- A reader's address appears in memory only, for the length of one request.
- Root-level changes are applied by the owner or with the owner's yes for each, after seeing
  them.

## 8. How each goal is checked

| Goal | D1 (tests, no root) | D2 (on this machine) |
|---|---|---|
| G1 | every page and the style sheet through a real gunicorn on a socket; a vote with the production `Origin` | every page and the style sheet at the public address, from this machine and from outside; one real skip, which enters no ranking |
| G2 | header set, missing, repeated, malformed; no fallback | a skip sent through Caddy with a forged copy of the header naming an address in a different range from the tester's: the stored digest is the true range's, not the forged one's |
| G3 | the marker test of 5.3 | after requests over http and https, to both names, each carrying a marker in its path, query string and a header, including a forced 400, 411, 413, 500 and a 502 with the front desk stopped: the marker and the tester's own address searched for in the front desk's journal, in Caddy's journal, in every file under `/var/log/caddy` changed since the cutover, and in `/var/lib/aiportal` |
| G4 | the server refuses to listen on a network port | the socket's owner and mode; a connection attempt as the owner's account is refused |
| G5 | none possible | from inside the service's own restrictions (a one-off command run by systemd with the unit's settings, not a plain switch of account): reading the gateway key, listing the owner's home and writing outside `/var/lib/aiportal` and the state folder all fail |
| G6 | twice as many idle and slow connections as threads against gunicorn's socket; the bar of 5.1, or a measurement file saying it is not met there | the same number through Caddy, slow in the headers and slow in the body; the bar of 5.1 met, and `aishelter` answering meanwhile |
| G7 | the command's output on a prepared database and totals file | the command run after a day of traffic |
| G8 | backup, integrity check, keeping fourteen; a vote cast during the copy is in it or in the next | the timer's first run: the copy passes an integrity check, sits outside `/var/lib/aiportal`, and neither it nor its folder is readable by `aiportal-web` |
| G9 | none possible | `aishelter` answers over https and redirects from http, before and after; `www` redirects and keeps the path; the Caddyfile backup passes `caddy validate`; the undo script has run once on a scratch copy |
| G10 | a test per defect | the same pages fetched live |

## 9. What is left to the builder

Thread count and timeouts, with reasons written down. File and setting names. The page-totals
file's exact shape. How the marker test forces each error path. The order of D1's tasks.

## 10. Open, with the owner, in D2

- When the old database file, the Caddyfile backup and the archive of the old site may be removed:
  they will be kept 30 days **[owner, 2026-12-26]**, then the owner is asked.
- Settled by the owner on 2026-12-26: access rules, with no restart of the owner's user services
  (section 6.2); Caddy's global log will be changed (section 6.4).

## Stand-downs

From the review of this document (panel round 1 and the builder's check, 2026-12-25). Set aside
below the floor, on a guard that makes each unreachable or harmless:

- A request repeating the address header in different letter case: header names are
  case-insensitive in HTTP and Caddy keeps them in one canonical form, so "replace" covers every
  spelling; section 6.4 records that the rule replaced two forged copies, still to be proved live.
- gunicorn on Python 3.14 and the interpreter outside the home directory were raised as
  unverified: they are already marked to measure, in 5.1 and 6.1.
- Two server processes overlapping on a restart and losing one's page totals: there is one
  worker process and systemd stops it before starting the next; a worker killed at its timeout
  loses at most the minute section 5.5 already accepts.
- The page-totals file growing without bound: about ten kinds a day, well under 100 KB a year.
