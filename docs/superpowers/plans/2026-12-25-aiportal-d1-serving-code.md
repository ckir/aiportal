# Serving the public, the code (plan D1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the front desk fit to be served to strangers by gunicorn behind Caddy, with nothing
installed on the machine yet: that is plan D2.

**Architecture:** The Flask application is unchanged in shape. Around it: a settings file read
before the environment; a WSGI entry point and a gunicorn configuration that listens only on a
Unix socket and writes nothing from a request to its log; the reader's address taken from one
named header; page totals counted in the process and written to a file beside the database; a
backup command. Templates for D2 ship under `ops/public/`.

**Tech Stack:** Python 3.14, Flask 3.1.3, Werkzeug 3.1.9, gunicorn 27.0.1 (new), SQLite, pytest,
`uv`. httpx (already a dependency) drives the real-server tests over a Unix socket.

**Spec:** `docs/superpowers/specs/2026-12-25-aiportal-serving-design.md`, sections 5, 7 and the
D1 column of section 8. Section 6 (D2) is not built here; its fixed paths and names are used in
the templates of Task 9.

## Global Constraints

- Nothing in this plan needs root, changes the live machine, or runs against the live database.
  Never run `aiportal newsroom-run`, `db-upgrade`, `db-backup` or gunicorn from this branch
  without `AIPORTAL_DB_FILE` and `AIPORTAL_DATA_DIR` pointing at scratch, and
  `AIPORTAL_SETTINGS_FILE` unset or pointing at scratch.
- Implementers and reviewers never touch `~/.local/share/aiportal`, `~/.config/aiportal`,
  `~/.local/share/aiportal-runtime`, `/etc/caddy`, `/var/www`, and make no network call: the
  controller alone adds the gunicorn dependency, before Task 3 is dispatched. Ports
  3000 and 3001 are never used. No test listens on a network port: real-server tests use a Unix
  socket under pytest's `tmp_path`.
- The gateway key is never read, copied or logged by anything here.
- The database schema stays at version 3. `src/aiportal/db.py` changes only where a task says.
- A reader's address, and anything else a request carries (path, query string, header, cookie,
  form value), is never written to a log, an error message, a file or the database. Only the
  salted digest of the address's range is stored, as today.
- No GET sets a cookie; every page keeps `Cache-Control: no-store` and the existing security
  headers; no script, no new form.
- Gate, per task: `uv run pytest -q` passes with no failure, and the report states the count
  before and after and the number of tests added, which must add up; and
  `uv run ruff check --output-format concise <files the task touched>` shows no finding that was
  not there before the task. Known exception: test files that import the fixtures `app`, `db`,
  `clock` from `tests/test_frontdesk_matchup.py` show F401 on the import and F811 on each test
  naming them; those are expected. Baseline at the plan's base: `1219 passed`.
- gunicorn's behaviour, where this plan states it, was read in its source at tag 27.0.1
  (`github.com/benoitc/gunicorn`; a copy is in the session scratchpad as `gunicorn-src`). Each
  such statement cites `path:line` there; "measured" means the controller ran it on 2026-12-25
  against a scratch database. If an implementer sees gunicorn behave otherwise, they stop and
  report it.

## What gunicorn 27.0.1 does (read in its source; the tasks build on these)

- With no `bind` and no socket passed by systemd it listens on `127.0.0.1:8000`, or on
  `0.0.0.0:$PORT` when `PORT` is set (`gunicorn/config.py:708-711`). A socket passed by systemd
  (`LISTEN_FDS`, `LISTEN_PID`; `gunicorn/systemd.py:35-43`) replaces `bind` entirely
  (`gunicorn/sock.py:205-214`).
- A control socket is created by default under the user's runtime or home directory
  (`gunicorn/config.py:3331`, `gunicorn/ctl/server.py:210-226`); `control_socket_disable = True`
  turns it off.
- A repeated request header reaches the application joined with a comma
  (`gunicorn/http/wsgi.py:238-239`). A header whose name has an underscore is dropped
  (`gunicorn/config.py:2879`, `gunicorn/http/message.py:285-288`), except the names in
  `forwarder_headers`, default `SCRIPT_NAME,PATH_INFO` (`gunicorn/config.py:2858`), which a peer
  on a Unix socket may set, because such a peer is always trusted
  (`gunicorn/http/message.py:207`).
- On a Unix socket `REMOTE_ADDR` is the empty string and `REMOTE_PORT` is not set
  (`gunicorn/http/wsgi.py:248-249`; measured on Python 3.14.4).
- A name in the configuration file that gunicorn does not know is ignored without a word
  (`gunicorn/app/base.py`, "Ignore unknown names"), so a misspelt setting looks like a set one.
- `GUNICORN_CMD_ARGS` is applied after the configuration file (`gunicorn/app/base.py:171`) and wins over
  every line of it: measured, it moves the bind to a network port and puts gunicorn's own logger back.
- gunicorn uses passed sockets only when `LISTEN_PID` is its own process id, and then removes both
  variables from its environment (`gunicorn/systemd.py:35-43`). So the configuration file must make
  the same check, and a reload (SIGHUP), which runs the file again without them, ends the server
  with exit code 1 (measured). The service is restarted, never reloaded.
- The threaded worker puts no time limit on a client that has sent its first byte
  (`gunicorn/workers/gthread.py:532`, `gunicorn/http/unreader.py:100`), and `timeout` does not end
  a stuck thread (`gthread.py:417`). A silent client holds a thread for up to 5 seconds
  (`gthread.py:43, 524`). **Measured twice, 2026-12-25, 16 clients against 8 threads:** with
  silent clients an ordinary page took 9.5 s; with clients dripping headers or a body it was not
  answered within 40 s. The design's bar (5 s) is not met by gunicorn alone. Section 5.1 of the
  design allows this: D1 records it in a measurement file (Task 10) and D2 proves the bar through
  Caddy, which sends on only requests it has read whole.
- A POST with neither `Content-Length` nor `Transfer-Encoding` is accepted with an empty body
  (`gunicorn/http/message.py:996-997`); gunicorn enforces no maximum body size. The
  application's own 411 and 413 rules stay the guard. Measured on the socket: no length and
  chunked both give 411; a request line over the limit 414; a header over the limit or too many
  headers 431; a malformed request line or header 400; an unknown `Expect` 417. 413 appears only
  when the form is read, which is after the address and the matchup have been accepted.
- gunicorn writes request data to its error log in these places, all reachable on a Unix socket:
  `gunicorn/workers/base.py:273-274` (warning, `Invalid request from ip=...: <error>`, where the
  error text quotes the request line, a header line or chunk bytes);
  `gunicorn/workers/base.py:276-281` (error with traceback, `Error handling request <method>
  <uri>`, query string included); `gunicorn/http/wsgi.py:285-286` (warning quoting the path when
  a `SCRIPT_NAME` header is sent); `gunicorn/workers/gthread.py:567, 796, 804` (errors with
  exception text); and the logger `gunicorn.http.wsgi` (`gunicorn/http/wsgi.py:480, 540`), which
  a custom logger class does not cover. The access log is off by default
  (`gunicorn/config.py:1493`), but a non-empty `logconfig_dict` turns it on
  (`gunicorn/glogging.py:369-372`).
- `http_parser = "auto"` uses a C parser when one is installed (`gunicorn/http/message.py:35-42`);
  what its errors quote was not read. `"python"` selects the parser that was read.
- If importing the application fails the worker exits with code 3 or 4 and the master stops with
  that code; it does not respawn in a loop (`gunicorn/arbiter.py:681-686, 756-767`).
- Python 3.14 is not declared (classifiers stop at 3.13, `pyproject.toml:24`), though
  `requires-python = ">=3.10"` allows it. Measured: it starts, serves every case above and stops
  cleanly on Python 3.14.4.

## Decisions made here

1. gunicorn is locked at `27.0.1` exactly (`gunicorn==27.0.1` in `pyproject.toml`): every claim
   above is about that version, and an upgrade repeats the reading.
2. The application is loaded by gunicorn as `aiportal.frontdesk.wsgi:build_app()`. Nothing is
   built at import.
3. The socket's path comes from the environment variable `AIPORTAL_SOCKET` when systemd passes
   no socket to this very process. The gunicorn configuration file raises, and gunicorn does not
   start, when neither is present, when `LISTEN_PID` is another process's, when
   `AIPORTAL_SOCKET` is not an absolute path, or when `PORT` is set.
4. Eight threads: a page is one short database read, and eight slow votes at once is far above
   what the site expects. `keepalive = 5`, `timeout = 30`, `graceful_timeout = 30`,
   `limit_request_line = 2048`, `limit_request_fields = 50`, `limit_request_field_size = 4096`,
   `worker_connections = 256`.
5. gunicorn's log: fail closed. A warning, error or critical line is written only when its
   template, before formatting, is on a list in the logger class; every other line becomes one
   fixed text. Tracebacks are not written; the exception's type and the file name and line where
   it was raised are.
6. The address header setting is `client_address_header` in `config/frontdesk.toml`; `""` means
   the connection's address. Its production value is `X-Aiportal-Client-Address`. A name must
   match `[A-Za-z][A-Za-z0-9-]*`.
7. "No usable address" in the vote route means the address is empty: the header missing,
   repeated or unparseable, or (in development) no connection address. An IPv6 address is
   usable for the rate limiter and is then refused by the existing range rule, as today.
8. The application's own log line names the route (`request.endpoint`, or `-`), never the path.
   An unexpected exception's text is not written, only its type and where it was raised; the
   text of a database or file error is, since the system wrote it, cut at 300 characters.
9. Control characters are removed from every value a template prints, by Jinja's `finalize`
   hook: U+0000 to U+0008, U+000B, U+000C, U+000E to U+001F, and U+007F to U+009F.
10. The rate limiter keeps its keys in the order of their newest allowed call. Each call drops idle
    keys from the old end and stops at the first live one, so it never scans the rest; above
    10,000 keys the oldest go first. This replaces the design's "at most once a window", which
    had the same purpose.
11. A departed model's name: the roster's, else the display name stored with its newest visible
    interview, else its editor id. No display name is stored with a matchup entry (the only
    `display_name` columns are in the interview tables, `src/aiportal/db.py`), so a departed
    model with matchup entries only keeps its id.
12. Pages are counted only under gunicorn. The `frontdesk` command, which the live machine keeps
    running until D2, counts nothing and writes no new file. Page kinds are the application's
    endpoint names, except that `profile` is counted as `model` and `rss` as `feed`. The file is
    `page-totals.json` beside the database: `{"2026-12-25": {"home": 3, "matchup": 12}}`, days in UTC.
13. The backups folder is `AIPORTAL_BACKUP_DIR`, default `<data directory>/backups`, created with
    mode 700. A copy is named `aiportal-<UTC time as 20261225T183000Z>.db`.
14. `db-upgrade` refuses a database file that does not exist: after D2 a wrong path must not
    create an empty database (`open_db` creates the file and its folders). The newsroom's run still
    creates one, as today.
15. The settings file's two fixed places are module constants in `src/aiportal/settings.py`,
    and `tests/conftest.py` points both at paths that do not exist for every test, so that the
    owner's real settings file, once D2 writes it, cannot change a test run.

## Review Focus

- A request that carries the address header twice, or with a value like `1.2.3.4, 5.6.7.8`, or
  with spaces: no vote is accepted and no digest is stored (Task 2).
- The owner types a command in a shell after D2 with no environment set: it must use the
  database the settings file names, and a broken settings file must stop it, not be skipped
  (Task 1).
- gunicorn started by hand with no socket: it must refuse, not listen on `127.0.0.1:8000`
  (Task 3).
- A page-totals file that is damaged, unreadable or half-written at start, or a full disk while
  running: readers still get their pages and no earlier count is lost (Task 7).
- A backup taken while a vote is being written: the copy is a whole database and passes the
  integrity check (Task 8).

---

### Task 1: The settings file

**Files:**
- Modify: `src/aiportal/settings.py`, `src/aiportal/cli.py` (`_db_upgrade`), `tests/conftest.py`
- Test: `tests/test_settings.py`, `tests/test_cli.py`

**Interfaces:**
- Produces: `load_settings(env: Mapping[str, str] = os.environ) -> Settings` unchanged in
  signature; `Settings` gains `backup_dir: Path`; module constants `USER_SETTINGS_FILE`
  (`~/.config/aiportal/settings.toml`, expanded) and `SYSTEM_SETTINGS_FILE`
  (`/etc/aiportal/settings.toml`); `SETTING_NAMES: frozenset[str]` holding exactly
  `AIPORTAL_GATEWAY_URL`, `AIPORTAL_GATEWAY_KEY_FILE`, `AIPORTAL_DATA_DIR`,
  `AIPORTAL_ROSTER_FILE`, `AIPORTAL_DB_FILE`, `AIPORTAL_NEWSROOM_FILE`, `AIPORTAL_PROMPTS_FILE`,
  `AIPORTAL_FRONTDESK_FILE`, `AIPORTAL_INTERVIEW_FILE`, `AIPORTAL_COOKIE_SECRET_FILE`,
  `AIPORTAL_BACKUP_DIR`.

Rules (design 5.7). The file looked for: the one named by `AIPORTAL_SETTINGS_FILE` in `env`,
else `USER_SETTINGS_FILE`, else `SYSTEM_SETTINGS_FILE`; the first that exists is read and no
other. An empty or blank `AIPORTAL_SETTINGS_FILE` is unset, like every other variable. Only
`FileNotFoundError` and `NotADirectoryError` mean "no such file": a file that may be there
but cannot be looked at stops the command. Its keys are names from `SETTING_NAMES`; each value is a non-empty string. A value from
`env` wins over the file's. Each of these raises `SettingsError` naming the file and the reason,
never the file's contents: `AIPORTAL_SETTINGS_FILE` names a file that does not exist; a file that
exists cannot be read; is not TOML; holds a key not in `SETTING_NAMES` (including
`AIPORTAL_SETTINGS_FILE`); holds a value that is not a string or is empty or blank. With no file
anywhere the result is today's. `backup_dir` is `AIPORTAL_BACKUP_DIR`, default
`data_dir / "backups"`.

- [ ] **Step 1: Isolate the tests.** In `tests/conftest.py` add an autouse fixture that
  monkeypatches `aiportal.settings.USER_SETTINGS_FILE` and `SYSTEM_SETTINGS_FILE` to
  `tmp_path_factory.mktemp("no-settings") / "user.toml"` and `/ "system.toml"` (neither exists)
  and deletes `AIPORTAL_SETTINGS_FILE` from the environment.

- [ ] **Step 2: Write the failing tests** in `tests/test_settings.py`:

```python
def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True); path.write_text(text, encoding="utf-8"); return path

def test_the_named_file_gives_values_and_the_environment_wins(tmp_path):
    f = write(tmp_path / "s.toml", 'AIPORTAL_DB_FILE = "/var/lib/aiportal/aiportal.db"\nAIPORTAL_DATA_DIR = "~/d"\n')
    s = load_settings({"AIPORTAL_SETTINGS_FILE": str(f), "AIPORTAL_DATA_DIR": "/env"})
    assert s.db_file == Path("/var/lib/aiportal/aiportal.db") and s.data_dir == Path("/env")
    assert s.backup_dir == Path("/env/backups")

def test_the_user_file_is_read_before_the_system_file_and_they_are_not_merged(tmp_path, monkeypatch):
    user = write(tmp_path / "u.toml", 'AIPORTAL_DB_FILE = "/u.db"\n')
    system = write(tmp_path / "e.toml", 'AIPORTAL_DB_FILE = "/e.db"\nAIPORTAL_GATEWAY_URL = "http://e:1"\n')
    monkeypatch.setattr("aiportal.settings.USER_SETTINGS_FILE", user)
    monkeypatch.setattr("aiportal.settings.SYSTEM_SETTINGS_FILE", system)
    s = load_settings({})
    assert s.db_file == Path("/u.db") and s.gateway_url == "http://127.0.0.1:31415"
    user.unlink()
    assert load_settings({}).db_file == Path("/e.db")

def test_no_file_anywhere_is_as_before():
    assert load_settings({}).db_file == Path.home() / ".local/share/aiportal/aiportal.db"

@pytest.mark.parametrize("text, reason", [
    ("AIPORTAL_DB_FILE = [", "is not valid TOML"),
    ('AIPORTAL_NOPE = "x"\n', "AIPORTAL_NOPE"),
    ('AIPORTAL_SETTINGS_FILE = "/x"\n', "AIPORTAL_SETTINGS_FILE"),
    ("AIPORTAL_DB_FILE = 3\n", "AIPORTAL_DB_FILE"),
    ('AIPORTAL_DB_FILE = " "\n', "AIPORTAL_DB_FILE"),
    ('[table]\nAIPORTAL_DB_FILE = "x"\n', "table"),
])
def test_a_bad_file_stops_the_command(tmp_path, text, reason):
    f = write(tmp_path / "s.toml", text)
    with pytest.raises(SettingsError) as raised:
        load_settings({"AIPORTAL_SETTINGS_FILE": str(f)})
    assert str(f) in str(raised.value) and reason in str(raised.value)

def test_a_named_file_that_is_missing_or_unreadable_stops_the_command(tmp_path):
    with pytest.raises(SettingsError, match="does not exist"):
        load_settings({"AIPORTAL_SETTINGS_FILE": str(tmp_path / "none.toml")})
    f = write(tmp_path / "s.toml", 'AIPORTAL_DB_FILE = "/x"\n'); f.chmod(0)
    with pytest.raises(SettingsError, match="cannot read"):
        load_settings({"AIPORTAL_SETTINGS_FILE": str(f)})

def test_a_fixed_place_that_cannot_be_looked_at_stops_the_command(tmp_path, monkeypatch):
    user = write(tmp_path / "shut" / "u.toml", 'AIPORTAL_DB_FILE = "/u.db"\n')
    monkeypatch.setattr("aiportal.settings.USER_SETTINGS_FILE", user)
    user.parent.chmod(0)
    try:
        with pytest.raises(SettingsError, match="cannot read"):
            load_settings({})
    finally:
        user.parent.chmod(0o700)

def test_a_bad_file_in_a_fixed_place_is_not_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr("aiportal.settings.USER_SETTINGS_FILE", write(tmp_path / "u.toml", "x = ["))
    with pytest.raises(SettingsError):
        load_settings({})
```

  And in `tests/test_cli.py`:

```python
def test_db_upgrade_refuses_a_database_that_is_not_there(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(tmp_path / "none.db"))
    assert cli.main(["db-upgrade"]) == 1
    assert not (tmp_path / "none.db").exists()
    # not `open_db_frontdesk`'s wording: this command could have created it
    assert capsys.readouterr().err == f"there is no database at {tmp_path / 'none.db'}; the newsroom's first run creates it\n"

def test_a_command_reads_the_settings_file(monkeypatch, tmp_path, capsys):
    f = tmp_path / "s.toml"; f.write_text("AIPORTAL_DB_FILE = [", encoding="utf-8")
    monkeypatch.setenv("AIPORTAL_SETTINGS_FILE", str(f))
    assert cli.main(["newsroom-status"]) == 1
    assert str(f) in capsys.readouterr().err
```

- [ ] **Step 3: Run them.** `uv run pytest -q tests/test_settings.py tests/test_cli.py`.
  Expected: the new tests fail (`Settings` has no `backup_dir`; no file is read).

- [ ] **Step 4: Implement** in `src/aiportal/settings.py`, with `tomllib`. In
  `src/aiportal/cli.py`, `_db_upgrade` calls `settings.db_file.stat()` before taking the lock:
  `FileNotFoundError` (the file or its folder is missing) prints the message above and returns 1;
  any other `OSError` goes to `_cannot_use`, so
  `test_db_upgrade_reports_a_database_it_cannot_reach` (its parent is a plain file) passes
  unchanged. `test_db_upgrade_holds_the_newsroom_lock_while_it_upgrades` starts from no database
  today; give it `version_1_file(...)` at the path it upgrades, and change nothing else in it.

- [ ] **Step 5: Run the whole suite.** `uv run pytest -q`. Expected: `1233 passed` (14 new).

- [ ] **Step 6: Commit** `Settings: one settings file, read before the environment`.

### Task 2: The reader's address from a header

**Files:**
- Modify: `src/aiportal/frontdesk/config.py`, `src/aiportal/frontdesk/app.py` (`_address`, the
  `react` route), `config/frontdesk.toml`, `tests/test_frontdesk_matchup.py` (the `CONFIG`
  constant gains `client_address_header=""`), any other test that builds a `FrontDeskConfig`
- Test: `tests/test_frontdesk_config.py`, new `tests/test_frontdesk_address.py`

**Interfaces:**
- Produces: `FrontDeskConfig.client_address_header: str`. `_address()` keeps its name and
  becomes a closure inside `create_app` (it needs `config`), returning the address as text or
  `""`.

Rules (design 5.2, decisions 6 and 7). With the setting empty: `request.remote_addr or ""`, as
today. With it set: the header's value, unchanged, must hold no `%` and be accepted by
`ipaddress.ip_address`; otherwise `""`. (Python takes anything after `%` in an IPv6 address as its scope, commas
included, so without the first rule `::ffff:203.0.113.7%x, 198.51.100.1` is an address.) No stripping. A header sent twice reaches the application as one value joined with
a comma (measured, under gunicorn and in Flask's test client), so it is refused by the same rule. The connection's address and every other header are never
consulted. In `react`, after the Origin check and before `limiter.allow`: an empty address
answers 403 with the existing `_UNAVAILABLE` text. In `matchup`, an empty address already gives
no form (`range_digest` returns `None`).

`config/frontdesk.toml` gains, after `site_url`:

```toml
# the header that carries the reader's address when a proxy stands in front; empty means the
# address of the connection, which is right on this machine. Only the proxy may set it.
client_address_header = ""
```

`load_frontdesk_config` refuses a value that is not a string, or is non-empty and does not match
`[A-Za-z][A-Za-z0-9-]*`, with the reason `must be empty or a header name of letters, digits and
hyphens`. It also refuses a `host` other than `127.0.0.1` or `::1`, with the reason `must be
127.0.0.1 or ::1: this command is for this machine only` (design 5.1); one that is not a string or is empty keeps today's
`must be a string`.

- [ ] **Step 1: Write the failing tests.** In `tests/test_frontdesk_config.py`, following that
  file's existing way of writing a settings file and expecting `ConfigError`: the header accepts
  `""` and `X-Aiportal-Client-Address`; refuses `3`, `"X_Under"`, `"Bad Name"`, `"-x"`; `host`
  accepts `127.0.0.1` and `::1`, refuses `0.0.0.0`, `localhost`, `192.168.1.5`. In
  `tests/test_frontdesk_address.py` (fixtures `app`, `db`, `clock`, `roster` and the helpers of
  `tests/test_frontdesk_matchup.py`; build the application with
  `dataclasses.replace(CONFIG, client_address_header="X-Aiportal-Client-Address")`):

```python
HEADER = "X-Aiportal-Client-Address"

@pytest.fixture
def header_app(db, tmp_path, clock, roster):
    return create_app(db_file=tmp_path / "a.db", config=replace(CONFIG, client_address_header=HEADER),
                      roster=roster, secret=SECRET, clock=clock, shuffle=list.reverse)

def client_of(application):
    client = application.test_client()
    client.environ_base["REMOTE_ADDR"] = "198.51.100.9"   # must never be used when a header is named
    return client

def digest_of(db, matchup_id, address):
    view = load_matchup(db, matchup_id, None)
    return range_digest(address, view.range_salt, view.range_v4_bits)

def test_the_header_is_the_address_and_the_connection_is_ignored(header_app, db):
    m = add_matchup(db)
    client, headers = client_of(header_app), {HEADER: "203.0.113.7"}
    token, _ = form(client.get(f"/matchup/{m}", headers=headers))
    assert react(client, m, token, "1", headers=headers).status_code == 303
    assert [row["range_digest"] for row in reactions(db)] == [digest_of(db, m, "203.0.113.7")]

@pytest.mark.parametrize("headers", [
    [], [(HEADER, "")], [(HEADER, "203.0.113.7, 198.51.100.1")], [(HEADER, " 203.0.113.7 x")],
    [(HEADER, "not-an-address")], [(HEADER, "203.0.113.7:443")],
    [(HEADER, "203.0.113.7"), (HEADER, "203.0.113.7")],
    [(HEADER, "::ffff:203.0.113.7%x"), (HEADER, "198.51.100.1")],
    [("X-Forwarded-For", "203.0.113.7")], [("X-Real-Ip", "203.0.113.7")],
])
def test_without_one_good_value_there_is_no_form_and_no_vote(header_app, db, headers):
    m = add_matchup(db)
    client = client_of(header_app)
    token, _ = form(client.get(f"/matchup/{m}", headers={HEADER: "203.0.113.7"}))   # a real token
    page = client.get(f"/matchup/{m}", headers=headers)
    assert page.status_code == 200 and UNAVAILABLE in text_of(page) and 'name="token"' not in text_of(page)
    refused = react(client, m, token, "1", headers=headers)
    assert refused.status_code == 403 and UNAVAILABLE in text_of(refused)
    assert reactions(db) == []

def test_a_post_without_an_address_is_refused_before_the_rate_limiter(header_app, db):
    m = add_matchup(db)
    client = client_of(header_app)
    assert [react(client, m, "x", "1").status_code for _ in range(15)] == [403] * 15   # 10 a minute are allowed

def test_with_no_header_named_the_connection_is_the_address(app, db):
    m = add_matchup(db)
    client, forged = browser(), {HEADER: "192.0.2.1"}
    token, _ = form(client.get(f"/matchup/{m}", headers=forged))
    assert react(client, m, token, "1", headers=forged).status_code == 303
    assert [row["range_digest"] for row in reactions(db)] == [digest_of(db, m, ADDRESS)]
```

  `form`, `react`, `reactions`, `text_of`, `browser`, `SECRET`, `ADDRESS`, `UNAVAILABLE` come from
  `tests/test_frontdesk_matchup.py`.

- [ ] **Step 2: Run them**: `uv run pytest -q tests/test_frontdesk_address.py tests/test_frontdesk_config.py`.
  Expected: failures (`FrontDeskConfig` has no `client_address_header`).

- [ ] **Step 3: Implement.** Also add `client_address_header = ""` to the copies of the front desk
  settings in `tests/test_cli.py` and to `GOOD` and `SHIPPED` in `tests/test_frontdesk_config.py`,
  and `client_address_header=""` to `CONFIG`. An existing test that gives `host` a value now
  refused is changed to the new rule and named in the report.

- [ ] **Step 4: Run the whole suite.** Expected: all pass.

- [ ] **Step 5: Commit** `Front desk: the reader's address from one named header`.

### Task 3: gunicorn serves the application

**Files:**
- Modify (controller, before dispatch): `pyproject.toml`, `uv.lock`, by `uv add gunicorn==27.0.1`,
  committed as `Dependency: gunicorn 27.0.1`
- Create: `src/aiportal/frontdesk/wsgi.py`, `src/aiportal/frontdesk/gunicorn_log.py`,
  `ops/public/gunicorn.conf.py`, `tests/served.py`, `tests/test_frontdesk_served.py`,
  `tests/test_gunicorn_log.py`
- Modify: `src/aiportal/cli.py` (`_frontdesk`)

**Interfaces:**
- Produces:
  - `aiportal.frontdesk.wsgi.make_app(settings: Settings, config: FrontDeskConfig) -> Flask`: loads
    the roster, opens and closes the database with `open_db_frontdesk`, loads the cookie secret,
    calls `create_app` with the clock `_frontdesk` uses today. It raises what those raise.
  - `aiportal.frontdesk.wsgi.build_app() -> Flask`: for gunicorn. `load_settings`,
    `load_frontdesk_config`, `make_app`. On `SettingsError`, `RosterError`, `ConfigError`,
    `DatabaseError`, `sqlite3.DatabaseError` or `OSError` it prints the error's text to stderr and
    calls `sys.exit(3)`, the code on which gunicorn's master stops instead of trying again
    (`gunicorn/arbiter.py:681-683`).
  - `aiportal.frontdesk.gunicorn_log.QuietLogger(gunicorn.glogging.Logger)`.
  - `tests/served.py`: `Served` with `.client` (`httpx.Client(transport=httpx.HTTPTransport(uds=...),
    base_url="http://frontdesk")`), `.raw(data: bytes, *, close: bool = False) -> bytes` (send, then
    with `close` shut down the writing side, read to the end or 5 s), `.output() -> str` (all the
    process has written to stdout and stderr), `.stop() -> int` (SIGTERM, then SIGKILL after 40 s;
    exit code; a second call returns the same); and
    `serve(folder: Path, *, frontdesk: str | None = None, app: str | None = None,
    env: Mapping[str, str] = {}) -> ContextManager[Served]`.
- `_frontdesk` keeps its messages and behaviour, `except OSError: return _cannot_use(error,
  settings.db_file)` included, now around `make_app`, and leaves the other errors to `main`; every existing
  `test_frontdesk_*` test in `tests/test_cli.py` passes unchanged, except that a name they
  monkeypatch may have moved: say which.

`ops/public/gunicorn.conf.py`, complete:

```python
"""gunicorn's settings for the front desk. Each line closes something found in the source of gunicorn
27.0.1: read there what a setting does before changing it. A misspelt name is ignored without a word."""

import os

if "PORT" in os.environ:
    raise SystemExit("PORT is set: the front desk listens on a Unix socket only")
if "GUNICORN_CMD_ARGS" in os.environ:  # read after this file, so it would win over every line of it
    raise SystemExit("GUNICORN_CMD_ARGS is set: it would override this file")
# gunicorn's own test (gunicorn/systemd.py): it uses a passed socket only under this process id, and
# would otherwise listen on 127.0.0.1:8000.
if os.environ.get("LISTEN_PID") != str(os.getpid()) or os.environ.get("LISTEN_FDS") != "1":
    _socket = os.environ.get("AIPORTAL_SOCKET", "")
    if not os.path.isabs(_socket):
        raise SystemExit("no socket passed by systemd, and AIPORTAL_SOCKET is not an absolute path")
    bind = [f"unix:{_socket}"]

wsgi_app = "aiportal.frontdesk.wsgi:build_app()"
workers = 1  # the vote rate limiter and the page totals live in this one process
worker_class = "gthread"
threads = 8  # a page is a few short reads; more would only queue for the database
worker_connections = 256
keepalive = 5
timeout = 30
graceful_timeout = 30
limit_request_line = 2048
limit_request_fields = 50
limit_request_field_size = 4096
reuse_port = False
preload_app = False
control_socket_disable = True
forwarder_headers = ""
http_parser = "python"
accesslog = None
errorlog = "-"
loglevel = "info"
logger_class = "aiportal.frontdesk.gunicorn_log.QuietLogger"
```

`QuietLogger` overrides `warning`, `error`, `exception` and `critical`, each `(msg, *args, **kwargs)`:

- `msg` in `_WITH_ARGUMENTS`: written with its arguments. The set, complete:
  `"Unhandled signal: %s"`, `"WORKER TIMEOUT (pid:%s)"`, `"Worker (pid:%s) was sent %s!"`,
  `"Worker (pid:%s) was sent %s! Perhaps out of memory?"`, `"Worker (pid:%s) exited with code %s."`,
  `"Connection in use: %s"`, `"Invalid address: %s"`, `"Can't connect to %s"`,
  `"Shutting down: %s"`, `"Reason: %s"`.
- `msg` in `_ALONE`: written without arguments. The set, complete:
  `"Exception in worker process"`, `"Unhandled exception in main loop"`,
  `"Socket error processing request."`, `"Error handling request"`,
  `"Error handling request (no URI read)"`, `"Exception in post_request hook"`,
  `"USR2 signal ignored. Child exists."`, `"USR2 signal ignored. Parent exists."`.
- `msg` equal to `"Error handling request %s %s"` or `"Error handling request %s"`: written as
  `Error handling request`.
- a `str` that starts with `"Invalid request from ip="`: written as `Invalid request`.
- anything else, an exception object included: `gunicorn reported a problem; its text is withheld`.

After any of these, while an exception is being handled, ` (<type name> at <file name>:<line>)` of
the traceback's last frame is added. `exc_info` and tracebacks are never passed on. `debug` and
`access` write nothing; `info` is not overridden; `log(level, msg, ...)` goes through the rules above from
WARNING up, to `info` at INFO, and nowhere below. In `__init__`, after the parent's, a
`logging.Filter` is added once to the logger `gunicorn.http.wsgi` that sets `record.msg` to
`gunicorn: a response body was sent where none is allowed` and `record.args` to `()`.

- [ ] **Step 1: Write `tests/served.py`.** The process is `[sys.executable, "-m", "gunicorn", "-c",
  "<repository>/ops/public/gunicorn.conf.py"]`, plus `app` as a last argument when given (it wins over
  the file's `wsgi_app`, `gunicorn/app/wsgiapp.py`, `load_config`). Its environment is written out in
  full, never copied from the test's: `PATH`; `HOME` and `XDG_RUNTIME_DIR` (folders made under
  `folder`); `PYTHONPATH=<folder>`; the four entries of `conftest.FROZEN_ENV`;
  `AIPORTAL_SETTINGS_FILE` naming an empty file under `folder`, so that no settings file of the machine
  is read; `AIPORTAL_DB_FILE=<folder>/a.db`; `AIPORTAL_DATA_DIR`; `AIPORTAL_COOKIE_SECRET_FILE`;
  `AIPORTAL_FRONTDESK_FILE` (written from `frontdesk`, default the text below); `AIPORTAL_SOCKET`; then
  `env`. The socket is in a folder made by `tempfile.mkdtemp(prefix="fd-")` and removed afterwards: a
  Unix socket's path may hold about 107 characters, and pytest's folders can be longer. It waits up to
  15 seconds for the socket to accept. Whatever the test raises, `serve` ends by stopping the process,
  closing the client and the output files and removing the socket's folder.
  The default front desk text is `GOOD` of `tests/test_frontdesk_config.py` with `site_url =
  "https://kirgoussios.com"`, `cookie_secure = true`, `client_address_header =
  "X-Aiportal-Client-Address"`.

- [ ] **Step 2: Write the failing tests** in `tests/test_frontdesk_served.py`. `HEADER =
  "X-Aiportal-Client-Address"`, `ORIGIN = "https://kirgoussios.com"`, `MARK = "zq9marker"`, `H =
  b" HTTP/1.1\r\nHost: frontdesk\r\nConnection: close\r\n"`. The database is made with `open_db`,
  `add_matchup(db, published_at=<one hour ago, real time>)` (the server's clock is real) and
  `add_interview(db)`.

```python
@pytest.fixture
def served(tmp_path): ...   # the database above, then `with serve(tmp_path) as server: yield server`

@pytest.mark.parametrize("path", ["/", "/arena", "/matchup/1", "/interviews", "/interviews/1", "/questions/q01",
                                  "/models", "/models/alpha-1", "/about", "/feed.xml", "/static/site.css"])
def test_every_page_is_served(served, path):
    answer = served.client.get(path)
    assert answer.status_code == 200
    if path != "/static/site.css":
        assert answer.headers["Cache-Control"] == "no-store"

def test_a_vote_with_the_production_origin_and_header(served, tmp_path):
    headers = {HEADER: "203.0.113.7", "Origin": ORIGIN}
    text = served.client.get("/matchup/1", headers=headers).text
    token = re.search(r'name="token" value="([^"]+)"', text).group(1)
    answer = served.client.post("/matchup/1/react", data={"token": token, "choice": "1"}, headers=headers)
    assert answer.status_code == 303 and "Secure" in answer.headers["Set-Cookie"]
    with closing(open_db_readonly(tmp_path / "a.db")) as db:
        view = load_matchup(db, 1, None)
        assert [row["range_digest"] for row in db.execute("SELECT range_digest FROM reaction")] == [
            range_digest("203.0.113.7", view.range_salt, view.range_v4_bits)]

@pytest.mark.parametrize("lines", [b"", 2 * b"X-Aiportal-Client-Address: 203.0.113.7\r\n",
                                   b"X_Aiportal_Client_Address: 203.0.113.7\r\n", b"X-Forwarded-For: 203.0.113.7\r\n"])
def test_no_usable_address_no_voting(served, lines):
    assert b"Voting is unavailable on your connection." in served.raw(b"GET /matchup/1" + H + lines + b"\r\n")

def test_a_socket_connection_has_no_address(tmp_path): ...
    # served with `client_address_header = ""`: /matchup/1 says voting is unavailable

VOTE = b"POST /matchup/1/react" + H + b"X-Aiportal-Client-Address: 203.0.113.7\r\n"
FORM = b"Content-Type: application/x-www-form-urlencoded\r\n"
BAD = {
    "no length": (VOTE + b"\r\n", 411),
    "chunked": (VOTE + FORM + b"Transfer-Encoding: chunked\r\n\r\n9\r\nzq9marker\r\n0\r\n\r\n", 411),
    "body over the limit": (VOTE + FORM + b"Content-Length: 20000\r\n\r\n" + b"zq9marker=" + b"a" * 19990, 413),
    "body cut short": (VOTE + FORM + b"Content-Length: 500\r\n\r\nchoice=zq9marker", 400),
    "long line": (b"GET /zq9marker" + b"a" * 3000 + H + b"\r\n", 414),
    "long header": (b"GET /" + H + b"X-Big: zq9marker" + b"a" * 5000 + b"\r\n\r\n", 431),
    "many headers": (b"GET /" + H + b"X-A: zq9marker\r\n" * 60 + b"\r\n", 431),
    "not a request": (b"NOT zq9marker REQUEST\r\n\r\n", 400),
    "header without a colon": (b"GET /" + H + b"Cookie zq9marker\r\n\r\n", 400),
    "unknown expectation": (b"GET /" + H + b"Expect: zq9marker\r\n\r\n", 417),
}

@pytest.mark.parametrize("name", BAD)
def test_bad_requests_are_refused_and_not_quoted_in_the_log(served, name):
    data, status = BAD[name]
    assert served.raw(data, close=name == "body cut short").split()[1] == str(status).encode()
    served.stop()
    assert MARK not in served.output() and "203.0.113.7" not in served.output()

def test_nothing_an_ordinary_request_carries_reaches_the_log(tmp_path):
    # `app="failing:build()"`: a module written into tmp_path that calls build_app() and adds the route
    # /boom/<text>, which raises RuntimeError(text). Each request carries MARK in the query string, a
    # Cookie, a User-Agent, a Referer, and HEADER 203.0.113.7:
    #   GET /matchup/1 200; GET /zq9marker 404; GET /models/zq9marker 404; GET /boom/zq9marker 500;
    #   POST /matchup/1/react with data token=zq9marker, choice=1 and Origin ORIGIN 400; then the database file is unlinked:
    #   GET /models/zq9marker 503; POST /matchup/1/react 503
    # After stop(): neither MARK nor 203.0.113.7 in output(); "RuntimeError" and "DatabaseError" are in it.

@pytest.mark.parametrize("env, said", [
    ({"AIPORTAL_SOCKET": ""}, "no socket passed by systemd"),
    ({"AIPORTAL_SOCKET": "relative.sock"}, "no socket passed by systemd"),
    ({"AIPORTAL_SOCKET": "", "LISTEN_FDS": "1", "LISTEN_PID": "1"}, "no socket passed by systemd"),
    ({"PORT": "8765"}, "PORT is set"),
    ({"GUNICORN_CMD_ARGS": "--log-level info"}, "GUNICORN_CMD_ARGS is set"),
])
def test_it_refuses_to_start_without_a_socket_of_its_own(tmp_path, env, said): ...
    # the process ends by itself within 10 s with code 1, its output has `said` and no "Listening at"

def test_a_missing_database_stops_the_server_once(tmp_path): ...
    # no a.db: ends within 15 s with a code other than 0; "does not exist; the newsroom creates it" is in
    # the output exactly once

@pytest.mark.skipif(shutil.which("systemd-socket-activate") is None, reason="needs systemd")
def test_it_serves_on_a_socket_passed_by_systemd(tmp_path): ...
    # ["systemd-socket-activate", "-l", <socket>, "--setenv=NAME=VALUE" for the environment above without
    # AIPORTAL_SOCKET, then the command]: GET / answers 200, and after SIGTERM the socket file still exists

def test_every_name_in_the_configuration_is_gunicorn_s(monkeypatch): ...
    # runpy.run_path with AIPORTAL_SOCKET set: every name that does not start with "_" and is not "os"
    # is in gunicorn.config.Config().settings
```

  A comment in place of a body fixes what the test does and asserts; write exactly that. The marker
  test needs the application's own log lines to change (Task 4): here it is marked
  `xfail(strict=True, reason="the application's own log lines still quote the path")`.

  `tests/test_gunicorn_log.py` drives `QuietLogger(gunicorn.config.Config())` directly with a handler
  that collects records on `gunicorn.error`: one case per rule above, each with `MARK` in the
  arguments, in an already formatted text or in a raised exception, asserting the exact line written.

- [ ] **Step 3: Run them.** `uv run pytest -q tests/test_frontdesk_served.py tests/test_gunicorn_log.py`.
  Expected: failures, no `wsgi` module.

- [ ] **Step 4: Implement**, then run the two files, then the whole suite twice. These tests start
  processes: one that fails in only one of the two runs is a defect to report, not to retry.
  Expected: all pass, 1 xfailed. If a status or a behaviour differs from the table above, STOP and
  report it; the table was measured.

- [ ] **Step 5: Commit** `Front desk: served by gunicorn on a Unix socket, with a log that quotes no request`.

### Task 4: The application's own log lines

**Files:**
- Modify: `src/aiportal/frontdesk/app.py` (`log_failure`, `failed`, a filter on its logger),
  `src/aiportal/frontdesk/server.py` (the length limit)
- Test: `tests/test_frontdesk_matchup.py`, `tests/test_cli.py`, `tests/test_frontdesk_served.py`

Rules (design 5.3, decision 8). A line is `<METHOD> <endpoint> : ...` with `-` when no route matched:

- `DatabaseError`, `sqlite3.Error`, `OSError` at the database: `GET matchup: DatabaseError: <text>`,
  the text through `printable` and cut at 300 characters.
- Any other exception: `GET matchup: RuntimeError (at <file name>:<line>)`, without its text.
- Flask writes two lines of its own with a traceback: `Exception on <path>` (`flask/app.py:875`), when
  something fails outside the error handlers, and `Request finalizing failed ...` (`:948`), when an
  `after_request` function fails on the error page too. One `logging.Filter`, a single module-level
  instance on `app.logger`, turns every record that carries `exc_info` into the second form and clears
  `exc_info`, so any other such line is covered as well.
- `METHOD` is written only when it is GET, HEAD, POST, PUT, DELETE, PATCH or OPTIONS, else `OTHER`: a
  client chooses that word too.
- `server.py`: `request failed outside the application: <ErrorType>`, without the error's text, which
  may quote the request.

- [ ] **Step 1: Write or change the tests.** Changed to the new shape, same purpose:
  `test_an_unexpected_error_is_a_plain_page_and_is_logged` (`GET matchup: RuntimeError (at ` in the
  line, `something odd` not), `test_a_path_cannot_forge_a_log_line` (the line starts `GET profile:
  DatabaseError: `, `forged` not in it), `test_an_unexpected_error_s_text_cannot_forge_a_log_line`
  (`oddforged` not in it), `test_an_unexpected_error_is_logged_with_where_it_was_raised` (ends
  `RuntimeError (at <file>:<line>)`), and the test in `tests/test_cli.py` that reads the
  `aiportal.frontdesk` records. New, in `tests/test_frontdesk_matchup.py`:
  `test_a_database_error_s_text_is_cut` (`load_matchup` raises `sqlite3.OperationalError("x" * 2000)`:
  300 `x`, not 301), `test_a_failure_outside_the_handlers_names_no_path` (`render_template` in
  `aiportal.frontdesk.app` raises `RuntimeError("zq9marker")` on its first two calls and is the real one
  after them, so the page fails, the error page fails, and Flask's own handling gets a page out;
  `app.config["PROPAGATE_EXCEPTIONS"] = False`; `GET /matchup/1?q=zq9marker`: status 500, two records, neither
  with `zq9marker` in its message or with `exc_info`. Prototyped: today the second is `Exception on
  /matchup/1 [GET]` with a traceback), `test_an_unknown_method_is_not_logged_as_sent` (the test registers a
  `before_request` that raises; method `ZQ9MARKER` on `/matchup/1`: the line starts `OTHER -: `), `test_a_failure_outside_the_handlers_names_the_route` (`render_template` fails once, `GET
  /models/zq9marker`: one record, it starts `GET profile: `, no `zq9marker`), `test_a_failure_after_every_request_is_not_quoted`
  (the test registers an `after_request` that always raises `RuntimeError("zq9marker")`: no record has `zq9marker` or
  `exc_info`), `test_a_database_error_s_text_stays_on_one_line` (`sqlite3.OperationalError("a\nb\x1b")`: `ab` in the
  line, neither character). Remove the `xfail`
  of Task 3.
- [ ] **Step 2: Run them, see them fail. Step 3: implement. Step 4: the whole suite passes, none xfailed.**
- [ ] **Step 5: Commit** `Front desk: log lines name the route, never the path`.

### Task 5: Departed models, control characters, numbers in addresses

**Files:**
- Modify: `src/aiportal/frontdesk/app.py`, `src/aiportal/frontdesk/feed.py`,
  `src/aiportal/frontdesk/interview_store.py`
- Test: `tests/test_frontdesk_pages.py`, `tests/test_frontdesk_interviews.py`

**Interfaces:**
- Produces: `interview_store.stored_names(db: sqlite3.Connection) -> dict[str, str]`, editor id to the
  display name of its newest visible interview (`_VISIBLE`, `_NEWEST_FIRST`).
  `feed.display_name(roster: Roster, editor_id: str, stored: Mapping[str, str]) -> str`: the roster's
  name, else the stored one, else the id. `feed.build` gains the keyword `stored: Mapping[str, str]`.

Rules (design 5.4, decisions 9 and 11).
- A profile answers 404 unless the model is on the roster, `closed_entries_of` gives an entry, or it
  has a visible interview.
- A matchup page links an author's name only when that profile answers 200; else the name stands without
  a link. Tested by `test_a_departed_model_is_not_linked_before_it_has_a_profile`: a reader who has voted on an
  open matchup with `old-1` sees `old-1` and no `/models/old-1`, and sees the link once the matchup has closed.
- All five uses of `display_name` in `app.py` and `feed.py` (`_columns`, `home`, `models`, `profile`,
  `_results`) pass the stored names, read once per request. In `profile` this replaces the special
  case that reads `newest.display_name`.
- `app.jinja_env.finalize` is a function that returns a value that is not a `str` unchanged, and a
  `str` through `.translate(...)` without the characters of decision 9. `Markup.translate` returns
  `Markup` (measured), so escaped text is not escaped twice.
- `app.url_map.converters["int"]` is a subclass of `werkzeug.routing.IntegerConverter` with
  `regex = "[0-9]+"` (Werkzeug 3.1.9 has `\d+`), set before the first route.

- [ ] **Step 1: Write the failing tests:**

```python
def test_a_departed_model_has_a_profile_once_a_matchup_has_closed(app, db, clock):
    add_matchup(db, editors=("old-1", "alpha-1", "beta-2"))
    assert browser().get("/models/old-1").status_code == 404
    clock.now = T0 + timedelta(hours=24)
    assert browser().get("/models/old-1").status_code == 200

@pytest.mark.parametrize("path", ["/", "/models", "/models/old-1", "/matchup/1", "/feed.xml"])
def test_a_departed_model_goes_by_its_stored_name(app, db, clock, path):
    m = add_matchup(db, editors=("old-1", "alpha-1", "beta-2"), texts=["One.", "Two.", "Three."])
    add_votes(db, m, {"old-1": 5})
    add_interview(db, editor_id="old-1", display_name="Older Name")
    add_interview(db, editor_id="old-1", display_name="Old One", group_id="g2", published_at=T0 + timedelta(days=1))
    add_interview(db, editor_id="old-1", display_name="Hidden", group_id="g3", published_at=T0 + timedelta(days=2),
                  withdrawn=True)   # one published interview per model and group: a unique index
    clock.now = T0 + timedelta(days=3)
    text = text_of(browser().get(path))
    assert "Old One" in text and "Hidden" not in text
    assert "old-1" not in text.replace("/models/old-1", "")   # today: "old-1, Alpha One" at home, "Written by old-1" in the feed

def test_a_departed_model_without_an_interview_goes_by_its_id(app, db, clock):
    m = add_matchup(db, editors=("old-1", "alpha-1", "beta-2"))
    clock.now = T0 + timedelta(hours=24)
    assert ">old-1</a>" in text_of(browser().get(f"/matchup/{m}"))

@pytest.mark.parametrize("path", ["/", "/arena", "/matchup/1", "/models/alpha-1", "/interviews", "/interviews/1", "/questions/q01"])
def test_control_characters_are_not_sent(app, db, clock, path):
    bad = "A<\x00\x07\x1b\x7f\x85>B\tC"
    add_matchup(db, texts=[bad] * 3, prompt=bad)
    add_interview(db, display_name=bad, group_title=bad, texts=[bad, bad])
    clock.now = T0 + timedelta(hours=24)
    text = browser().get(path).get_data().decode()
    assert "A&lt;&gt;B\tC" in text and not re.search("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", text)

@pytest.mark.parametrize("path", ["/matchup/١", "/matchup/１", "/interviews/١"])
def test_only_the_digits_0_to_9_make_a_number(app, db, path):
    add_matchup(db); add_interview(db)
    assert browser().get(path).status_code == 404
    assert browser().post("/matchup/١/react", data={"choice": "1"}).status_code == 404   # with a body: without one 411 comes first
```

  `add_votes` needs the matchup's editors only; the interview helper stores each `display_name` as
  given. If a page does not show any of the bad fields, drop that path from the list and say so.
- [ ] **Step 2: Run them, see them fail. Step 3: implement. Step 4: the whole suite passes.**
- [ ] **Step 5: Commit** `Front desk: departed models, control characters, ASCII numbers in addresses`.

### Task 6: The rate limiter's bound, the cookie secret, the About text

**Files:**
- Modify: `src/aiportal/frontdesk/app.py` (`RateLimiter`), `src/aiportal/frontdesk/identity.py`
  (`load_or_create_secret`), `src/aiportal/frontdesk/templates/about.html`
- Test: `tests/test_frontdesk_matchup.py`, `tests/test_frontdesk_identity.py`,
  `tests/test_frontdesk_pages.py`

**Interfaces:**
- Produces: `RateLimiter(per_minute: int, clock: Callable[[], datetime], max_keys: int = 10_000)`;
  `allow(key: str) -> bool` and the dictionary `_calls` keep their meaning, and `_calls` is in the
  order of each key's newest allowed call. `load_or_create_secret(path: Path) -> str` unchanged.

Rules (design 5.4, decision 10).
- `allow`: from the front of `_calls`, drop keys whose newest call is older than the window, stopping
  at the first that is not. An allowed call moves its key to the end. Above `max_keys`, the front key
  is dropped; it starts afresh if it returns, which is accepted. `_calls` is a `collections.OrderedDict`:
  finding the first key of a plain `dict` steps over every entry removed before it (measured with 10,000
  keys: 11 to 21 microseconds a call against 3, and 93 to 100 ms against 7 to 10 for the call that expires all).
- `load_or_create_secret`: a missing file is written under a temporary name in the same folder,
  created with mode 600, and given its name by `os.link`, which fails when another process was first
  (that one's secret is then read). So a crash can no longer leave an empty file. A file that is
  empty or blank holds nothing to protect, so it is replaced whatever its mode, with `os.replace`
  from the same kind of temporary file. The temporary name is removed in every
  case. Either creation logs, at warning level on the logger `aiportal.frontdesk`, `created a new
  cookie secret at <path>`; readers' cookies from an older secret stop being recognised. The mode
  and character rules of `read_gateway_key` still apply, and every message says `cookie secret file`
  where it said `key file`; the gateway key's own messages do not change.
- `about.html`: the paragraph that begins `Addresses are not stored.` becomes the text the owner
  approved on 2026-12-25, exactly: `When you vote, the site does not store your address. It stores a
  scrambled fingerprint of the network range your address belongs to, so that one range gets one
  counted vote per matchup. Someone holding the site's database could work out which range a
  fingerprint stands for; they could not see your exact address.` After it, a paragraph of its own:
  `The site counts how many pages it serves each day. The count includes visits by robots and says
  nothing about who visited.` An apostrophe is written `&#39;`, as elsewhere in that file.

- [ ] **Step 1: Write the failing tests.**
  - `test_rate_limiter_keeps_no_more_keys_than_its_ceiling`: `RateLimiter(1, clock, max_keys=100)`;
    `allow` for 1,000 keys gives 100 keys, the last 100 in order; key `999` is still refused, key `0`
    allowed again.
  - `test_rate_limiter_does_not_look_at_every_key`: 1,000 keys, then `limiter._calls` is replaced by a
    `dict` subclass holding the same items whose `items`, `values`, `keys` and `copy` raise and whose
    iterator counts what it gives: one `allow("new")` takes at most 2.
  - `test_a_refused_call_does_not_keep_a_key_alive`: a key refused at 59 s is dropped at 61 s.
  - `test_an_allowed_call_puts_its_key_last`: `allow` for `a`, `b`, `a` leaves the keys in the order `b`, `a`,
    and `_calls` is an `OrderedDict`.
  - `test_a_secret_file_that_cannot_be_read_is_not_replaced`: a secret in a file of mode 0: `SettingsError`
    with `cookie secret file`; after chmod the file holds the same bytes, and the folder nothing else.
  - in `tests/test_settings.py`, the gateway key's messages begin with `key file` or `cannot read key file`.
  - `test_an_empty_secret_file_is_replaced` (`""` and `" \n"`; modes 600 and 640 before): a secret of 64
    characters comes back, the file holds it, its mode is 600, the folder holds nothing else, one
    warning names the path, and the secret is in no record.
  - `test_two_processes_creating_a_secret_agree`: `os.link` monkeypatched to first write another
    secret at the path, then call the real one: the other's secret is returned.
  - `test_secret_errors_say_cookie_secret`: mode 640, not UTF-8, a space inside: `SettingsError` with
    `cookie secret file` and without `key file`.
  - `test_about_says_what_is_kept_about_a_voter`: both new paragraphs, whole, in `page("/about")`;
    `salted digest` is not.
- [ ] **Step 2: Run them, see them fail. Step 3: implement. Step 4: the whole suite passes.**
- [ ] **Step 5: Commit** `Front desk: a bounded rate limiter, a cookie secret that heals, About on what is kept`.

### Task 7: Page totals and the readers command

**Files:**
- Create: `src/aiportal/page_totals.py` (outside `frontdesk/`: the command must run without Flask),
  `src/aiportal/readers.py`
- Modify: `src/aiportal/frontdesk/app.py`, `src/aiportal/frontdesk/wsgi.py`, `src/aiportal/cli.py`
  (command `readers`), `README.md` (the command table)
- Test: new `tests/test_page_totals.py`, new `tests/test_readers.py`, `tests/test_frontdesk_served.py`

**Interfaces:**
- Produces, in `page_totals.py`: `Totals = dict[str, dict[str, int]]`; `KINDS = ("home", "arena",
  "matchup", "interviews", "interview", "question", "models", "model", "about", "feed")`;
  `totals_file(db_file: Path) -> Path` (`page-totals.json` beside it); `class TotalsError(Exception)`;
  `read_totals(path: Path) -> Totals` (`{}` when there is no file; `TotalsError` for a wrong shape or
  text that is not JSON; `OSError` let through); `PageTotals(path: Path, clock: Callable[[],
  datetime], interval: timedelta = timedelta(seconds=60))` with `count(kind: str) -> None`, `flush() ->
  None`, `snapshot() -> Totals`.
- `create_app` gains the keyword `count_page: Callable[[str], None] | None = None`. `build_app` passes
  `PageTotals(...).count` and registers `flush` with `atexit`; `_frontdesk` passes nothing.
- In `readers.py`: `by_day(db: sqlite3.Connection) -> dict[str, int]` (UTC day of `created_at`, distinct
  `reader_id`) and `returning(db: sqlite3.Connection) -> int` (readers with reactions on two or more days).

Rules (design 5.5, decision 12).
- Counted: a GET (not HEAD) answered 200 whose endpoint, after the two renames, is in `KINDS`.
- Every warning here goes to the logger `aiportal.frontdesk` and names the file and the error type.
- `PageTotals` has one lock, held through a write as well: two writers would share the temporary
  name, and the file is a few kilobytes written once a minute. On construction: a good file is the starting state; no
  file, empty; `TotalsError`, the file is renamed to `page-totals.json.unreadable-<20261225T183000Z>`
  with a warning; an `OSError` in reading or renaming, one warning, and it counts in memory and never
  writes.
- `count` writes when `interval` has passed since construction or the last attempt; `flush` writes if
  anything is unwritten. A write goes to `page-totals.json.tmp`, created with mode 640, then
  `os.replace`. A failed write logs one warning, removes the temporary file, keeps the counts, and the
  next attempt is an interval later. `count` never raises, and the application also guards the call:
  an exception from it is logged by type and the page is sent.
- Shape: an object; keys that are a day as `date.isoformat` writes it (so not `2026-W52-5`); values
  objects with keys in `KINDS` and whole numbers of zero or more (`true` is not a number).
- `aiportal readers` opens the database with `open_db_readonly` and prints, newest day first, a line
  for each day found in either source, then the returning readers:

```
2026-12-25  15 pages (home 3, matchup 12)  2 readers acted
2026-12-24  0 pages  1 reader acted
1 reader acted on more than one day
```

  Kinds are in the order of `KINDS`, only those above zero. The words are singular for exactly 1
  (`1 page`). With no totals file the first line is `no page
  totals yet: <path>`. With `TotalsError` or `OSError`, `cannot read page totals: <text>` goes to stderr,
  the readers' figures are still printed, and the command returns 1. A missing database ends it as in
  `newsroom-status`.

- [ ] **Step 1: Write the failing tests.** In `tests/test_page_totals.py`, with a clock that can be moved:
  - `test_counts_by_utc_day_and_kind`: 23:59:59 and 00:00:00 UTC fall on two days, also when the clock
    gives the time with offset +02:00.
  - `test_it_adds_to_the_file_it_finds`; `test_writes_are_an_interval_apart`: at 59 s no file, at 60 s
    a file; `test_flush_writes_only_what_is_new`: a second `flush` leaves the file's `st_ino` alone.
  - `test_a_file_of_the_wrong_shape_is_moved_aside`, for `[`, `[]`, `{"2026-13-01": {}}`,
    `{"20261225": {}}`, `{"2026-W52-5": {}}`, `{"2026-12-25": []}`, `{"2026-12-25": {"nope": 1}}`, and `{"home": -1}`,
    `{"home": true}`, `{"home": 1.5}` under a good day: the bytes are kept under the new name, and
    counting starts from empty and is written.
  - `test_a_file_that_cannot_be_opened_is_left_alone`: mode 0; counts are in `snapshot`, `flush` changes
    neither its bytes (read after chmod) nor the folder's list of names.
  - `test_a_bad_file_that_cannot_be_moved_is_left_alone`: the rename raises `PermissionError`, and, as a second
    case, the name it would get exists already: counts are in `snapshot`, and `flush` changes no file's bytes.
  - `test_counts_from_several_threads_add_up`: four threads, each 500 times `count` under a
    `sys.setswitchinterval(1e-6)` that is restored: the total is 2,000. It must fail without the lock.
  - `test_a_failed_write_is_tried_again`: `os.replace` fails once: one warning, no temporary file, no
    exception; an interval later the file holds every count.
  - `test_a_reader_never_sees_half_a_file`: one thread calls `count` 2,000 times with
    `interval=timedelta(0)` while `read_totals` is called 500 times; none raises, and the end total is
    2,000.
  - `test_the_file_is_mode_640`, under umask 007.
  - `test_only_whole_pages_are_counted`, through `create_app(..., count_page=seen.append)`: the ten
    kinds each once, in order, for their ten addresses; nothing for a HEAD, a 404, a 303, a 403,
    `/static/site.css`.
  - `test_a_failure_to_count_does_not_fail_the_page`: `count_page` raises: 200, and one log record.

  In `tests/test_readers.py`: a database with two matchups and three reactions inserted by
  `record_reaction` (reader A on 24 and 25 December, reader B on the 25th) and a totals file, giving
  exactly the block above, but for reader B acting twice on the 25th, once in each matchup, still one reader;
  a day with one page (`1 page`); the no-file and wrong-shape cases; that the command leaves the folder's list
  of names as it was, the two companion files aside. In `tests/test_frontdesk_served.py`:
  `test_the_totals_are_written_when_the_server_stops`: three pages, `stop()`, the file holds three. In
  `tests/test_page_totals.py`, `test_the_frontdesk_command_counts_nothing`: `make_app` without `count_page`
  serves a page: no `page-totals*` in the database's folder.
- [ ] **Step 2: Run them, see them fail. Step 3: implement. Step 4: the whole suite passes.**
- [ ] **Step 5: Commit** `Front desk: page totals, and a command for readers who came back`.

### Task 8: The backup command

**Files:**
- Create: `src/aiportal/backup.py`
- Modify: `src/aiportal/cli.py` (command `db-backup`, `BackupError` in `main`'s list), `README.md` (the
  command and settings tables)
- Test: new `tests/test_backup.py`, `tests/test_cli.py`

**Interfaces:**
- Consumes: `Settings.backup_dir`, `Settings.db_file` (Task 1).
- Produces: `class BackupError(Exception)`; `backup.run(db_file: Path, folder: Path, now: datetime,
  keep: int = 14) -> Path`; `backup._problem(copy: sqlite3.Connection, version: int) -> str | None`,
  the check, and `backup._copied(status: int, remaining: int, total: int) -> None`, which does nothing:
  both are functions of their own so that a test can replace them.

Rules (design 5.6, decision 13), in this order:
0. `now` is an aware time, written in UTC (`to_db` refuses a naive one the same way).
1. The source is opened with `open_db_readonly`; a source at schema version 0 (an empty file) is refused.
2. The folder is created with mode 700 when missing. One that group or others can write is refused:
   `backup folder <path> can be written by group or others; run chmod go-w`. The folder itself is then locked
   (`fcntl.flock` on its descriptor, without waiting) until the run ends; a second run is refused:
   `a backup is in progress`. Only then is a `.partial` left by a killed run removed.
3. The final name is `aiportal-<20261225T183000Z>.db`; if it exists, refused, nothing changed.
4. The copy is made by `source.backup(copy, pages=-1, progress=_copied)` into the final name plus `.partial`, created with mode
   600, and set to `PRAGMA journal_mode = DELETE`, so that it is one file. In one step: between steps a write to
   the source starts the copy again, so under steady votes a copy in steps never ends. In WAL mode the one step
   holds up no writer. The connection that wrote the copy is then closed.
5. The check, on a new connection to the `.partial` opened with `mode=ro` (the one that wrote it answers from its
   memory, and passes a file whose first page is damaged): `PRAGMA integrity_check` gives the one row `ok`, `user_version` is the source's, and the
   file is `page_count` times `page_size` bytes long (`integrity_check` can pass a file cut short in its last page).
6. `os.rename` to the final name and `os.fsync` of the folder; then all but the newest `keep` files matching
   `aiportal-????????T??????Z.db` are deleted, by name, but never the copy just made (after a clock set back its
   name can be the oldest, and fifteen stay). No other file is touched.

A failure at 4 or 5 removes the `.partial` file and its companions, deletes nothing else and raises
`BackupError`, in one line; damage found by the check is said of the copy, not of the database. Both connections are closed before a rename or a removal. `aiportal
db-backup` prints `backed up to <path>` and returns 0; an error goes to stderr and returns 1. A missing database's
message names its path: the command runs from a timer, where a wrong path must be seen.

- [ ] **Step 1: Write the failing tests** in `tests/test_backup.py`:
  - `test_a_backup_is_a_whole_database`: its rows equal the source's; file mode 600, folder 700; the
    folder holds that one file.
  - `test_votes_during_the_copy_do_not_hold_it_up`: five matchups of 9,000-character texts (over 60 pages), and
    `_copied` replaced by one that records a reaction of a new reader through a second connection at each call and
    raises after twenty calls. The run ends; the copy passes `PRAGMA integrity_check`; every reaction is in it or
    in the next one. (Tried 2026-12-25: with `pages=16` the copy starts again at every call.)
  - `test_a_damaged_copy_is_refused`: with fourteen copies present, `_problem` replaced by one that first writes
    zeros over bytes 100 to 3999 of the `.partial` and then calls the real one: `BackupError`, the same fourteen
    names. It must fail when the check uses the connection that wrote the copy, and when `integrity_check` is skipped.
  - `test_what_the_check_reports_is_believed`: damage for which `integrity_check` returns rows and does not raise
    (the test asserts that it does so): refused, in one line. It must fail when the rows are ignored.
  - `test_a_copy_cut_short_is_refused`: 100 bytes cut off the end before the check: `BackupError`.
  - `test_a_copy_of_another_version_is_refused`: the real `_problem` on a good copy gives `None` for its version and
    a text naming both versions for another.
  - `test_the_copy_has_no_final_name_until_it_is_checked`: seen from a `_problem` that calls the real one, the
    folder holds only `<final name>.partial`, mode 600.
  - `test_the_name_is_utc`: `now` at UTC+5 gives the UTC name; a naive `now` raises `ValueError`, no folder made.
  - `test_after_a_clock_set_back_the_new_copy_stays`: fourteen later names present: the new copy is there too.
  - `test_fourteen_are_kept`: fifteen runs a day apart leave the newest fourteen, and leave
    `notes.txt`, `aiportal-v2-backup-20261225T110118Z.db` and a folder named
    `aiportal-20200101T000000Z.db.d` alone.
  - `test_a_copy_that_fails_the_check_is_removed`: `_problem` returns `"row 1 missing"` with fourteen
    copies present: `BackupError` naming it, the same fourteen names afterwards.
  - `test_refusals`, each leaving no new file: a folder of mode 770 and one of 707; a missing
    database; an empty database file; the same second twice.
  - `test_what_a_killed_run_left_is_removed`: an old `.partial` is gone after a good run.
  - `test_two_runs_at_once`: with the folder locked by the test and a `.partial` in it, `BackupError`,
    and the `.partial` is still there.

  In `tests/test_cli.py`: `test_db_backup_prints_where` and `test_db_backup_reports_a_missing_database`
  (the message on stderr with the path in it, 1, no database created).
- [ ] **Step 2: Run them, see them fail. Step 3: implement. Step 4: the whole suite passes.**
- [ ] **Step 5: Commit** `A backup command that checks its copy and keeps fourteen`.

### Task 9: The files D2 installs, and the documents

**Files:**
- Create: `ops/public/aiportal-frontdesk.socket`, `ops/public/aiportal-frontdesk.service`,
  `ops/public/aiportal-backup.service`, `ops/public/aiportal-backup.timer`,
  `ops/public/frontdesk.toml`, `ops/public/settings-web.toml`, `ops/public/settings-owner.toml`,
  `ops/public/Caddyfile.site`, `ops/public/README.md`, `tests/test_ops_public.py`
- Modify: `README.md` (status, the plans table row `D1`, "Serving": gunicorn, the settings
  file), `tests/test_db.py` (the companion-file test)

What each file fixes (design 5.8, 6.1, 6.2, 6.4). Paths: `/opt/aiportal` (checkout),
`/opt/aiportal/.venv/bin/gunicorn`, `/var/lib/aiportal/aiportal.db`,
`/etc/aiportal/frontdesk.toml`, `/etc/aiportal/settings.toml`,
`/var/lib/aiportal-web/cookie.secret`, the socket `/run/aiportal/frontdesk.sock`. Account
`aiportal-web`, group `aiportal`. The one placeholder is `@OWNER@`.

- `aiportal-frontdesk.socket`: `ListenStream=/run/aiportal/frontdesk.sock`, `SocketUser=caddy`,
  `SocketGroup=caddy`, `SocketMode=0600`, `DirectoryMode=0755`, `WantedBy=sockets.target`.
- `aiportal-frontdesk.service`: `Requires=aiportal-frontdesk.socket`, `Type=notify`,
  `User=aiportal-web`, `Group=aiportal`, `UMask=0007`, `WorkingDirectory=/opt/aiportal`,
  `ExecStart=/opt/aiportal/.venv/bin/gunicorn -c /opt/aiportal/ops/public/gunicorn.conf.py`,
  `StateDirectory=aiportal-web`, `StateDirectoryMode=0700`, `ProtectHome=yes`,
  `ProtectSystem=strict`, `ReadWritePaths=/var/lib/aiportal`, `NoNewPrivileges=yes`,
  `PrivateTmp=yes`, no `ExecReload` (a reload ends the server), `Restart=on-failure`, `RestartSec=60`, `WantedBy=multi-user.target`. The
  exact set of further restrictions is D2's to measure; none is added here.
- `aiportal-backup.service` and `.timer`: user units of the owner, like `ops/dev/`: `Type=oneshot`,
  `UMask=0077`, `ExecStart=%h/.local/share/aiportal-runtime/newsroom/.venv/bin/aiportal db-backup`;
  `OnCalendar=*-*-* 03:20:00`, `Persistent=true`, and `[Install]` with `WantedBy=timers.target`, without which it
  cannot be enabled.
- `frontdesk.toml`: the shipped `config/frontdesk.toml` with `site_url =
  "https://kirgoussios.com"`, `cookie_secure = true`, `client_address_header =
  "X-Aiportal-Client-Address"`; every other value equal to the shipped file's.
- `settings-web.toml`: `AIPORTAL_DB_FILE`, `AIPORTAL_DATA_DIR = "/var/lib/aiportal"`,
  `AIPORTAL_FRONTDESK_FILE`, `AIPORTAL_COOKIE_SECRET_FILE`. `settings-owner.toml`:
  `AIPORTAL_DB_FILE` only.
- `Caddyfile.site`: the three site blocks of design 6.4 as a proposal D2 measures and may
  change; the head of the file says that nothing in it is measured yet, and no line repeats it: the https block
  with `request_header -Incremental` (with `request_buffers` set, Caddy v2.11.9 refuses a request that has a body
  and `Incremental: ?1` with 501, `modules/caddyhttp/reverseproxy/reverseproxy.go:828` and `:1937`, and logs it
  with the reader's address, `modules/caddyhttp/server.go:780`: any reader could cause that),
  with `reverse_proxy unix//run/aiportal/frontdesk.sock`, `request_buffers 32k`, `header_up
  X-Aiportal-Client-Address {remote_host}`, a keep-alive to the socket shorter than gunicorn's 5
  seconds (so that Caddy does not reuse a connection gunicorn is closing), the `Strict-Transport-Security` header
  (`max-age=31536000`), no `log`; the `www` redirect; the two port-80 blocks.
- `ops/public/README.md`: what each file is, that the home of the account `aiportal-web` must be
  `/var/lib/aiportal-web` (under `/home` the service's `ProtectHome` would hide it, and a settings
  file that cannot be looked at stops the program), that nothing here is installed by D1, and that D2
  is the plan that installs them.

- [ ] **Step 1: Write the failing tests** in `tests/test_ops_public.py`: each `.toml` parses;
  `frontdesk.toml` loads through `load_frontdesk_config` (with `host` and `port` as shipped) and
  differs from `config/frontdesk.toml` in exactly the three keys above; both settings files load
  through `load_settings({"AIPORTAL_SETTINGS_FILE": ...})`; `gunicorn.conf.py` compiles and,
  executed with `LISTEN_FDS=1` and `LISTEN_PID` set to the test's own process id, defines no
  `bind` and the values of decision 4; the unit files, read as text, hold in each section exactly the expected
  directives, in order, and nothing else; every template but the README holds only printable ASCII,
  tabs and line feeds, and no backslash, comments included (in a Caddyfile one inside a comment joins the next line
  to it, `caddyconfig/caddyfile/lexer.go:231`); the folder's tracked files are exactly the ten; no file under `ops/public/` contains `@` followed by capitals and `@` other
  than `@OWNER@`; no unit has a line starting `ExecReload` or `Environment`; in `Caddyfile.site`, comments
  removed, the lines equal the expected ones; its socket is the socket unit's, and its header the one
  `frontdesk.toml` names. And in
  `tests/test_db.py`: `test_companion_files_take_the_database_files_mode`: under `os.umask(0o077)`
  (restored in a `finally`), a database made by `open_db`, chmod 660, companions removed, opened
  again and written: the `-wal` and `-shm` files are mode 660.
- [ ] **Step 2 to 4:** run (fail), write the files, whole suite passes.
- [ ] **Step 5: Commit** `Templates for the public installation, and the README on serving`.

### Task 10: Measurement (the controller, not a subagent)

**Files:**
- Create: `docs/measurements/2026-12-25-d1-gunicorn-on-a-socket.md`

On a scratch copy of a database with at least one matchup and one interview, gunicorn started by
hand with `ops/public/gunicorn.conf.py` on a socket in the scratchpad:

- [ ] Every page and the style sheet answer; a skip with the production settings is stored with
  the header address's digest.
- [ ] Slow clients (design 5.1's bar, G6), with nothing else running and no tool call made
  meanwhile, two runs, the range quoted: 16 connections that send nothing, 16 that drip a header
  one byte a second, 16 that drip a body; for each, the time of an ordinary `GET /` with a
  40-second limit. The figures of 2026-12-25 above came from a scratch configuration; these are
  the ones of record. The file says in plain words that the bar is not met on the socket and is
  D2's to prove through Caddy, and that background load was not controlled.
- [ ] The whole output of the server process during all of the above is searched for the
  tester's header address and for a marker sent in a path, a query string and a header.
- [ ] `aiportal readers` and `aiportal db-backup` against the scratch copy.
- [ ] What was not checked, stated: Caddy, systemd, two accounts, real traffic.

Commit `Measurement: gunicorn on a socket (plan D1, Task 10)`.

## Rollout

D1 changes what the live front desk runs only through the ordinary release: after the merge the
runtime checkout moves to the new commit with `uv sync` (which now installs gunicorn), the
timer is stopped and waited for first, the old front desk unit is restarted (it still runs
`aiportal frontdesk`, the development server, until D2), and `/`, `/about` and a matchup page
are fetched. `config/frontdesk.toml` gains one key with a default that changes nothing. No
database change, no backup needed. These things change on the live machine at once: every command looks
for a settings file (there is none in either place, checked 2026-12-25); the front desk refuses a
`host` other than this machine (the shipped value is allowed); its log names the error's type and place
where it used to carry the error's text; `db-upgrade` no longer creates a database; the About page has its new
sentences on privacy; an address with digits of another script, or of a departed model whose only entry is in an open
matchup, answers 404; departed models appear under their stored names, and control characters are left out of
pages; a blank cookie secret is replaced, where the start used to be refused. The backup timer and everything under `ops/public/` wait for
D2. Each step needs the owner's yes.

## Self-review notes

- Spec coverage: 5.1 Tasks 3, 10; 5.2 Task 2; 5.3 Tasks 3, 4; 5.4 Tasks 5, 6; 5.5 Task 7;
  5.6 Task 8; 5.7 Tasks 1, 9 (the companion-file test); 5.8 Task 9; section 8's D1 column: G1
  Task 3, G2 Task 2 and 3, G3 Tasks 3 and 4, G4 Task 3 (refuses without a socket), G6 Task 10,
  G7 Task 7, G8 Task 8, G10 Tasks 5 and 6. G5 and G9 have no D1 check, as the design says.
- `TODO.md`, "For plan D" and "Before the site is public": `host` Task 2; socket timeout and
  request lengths Tasks 3 and 10; limiter scan, digest wording, cookie secret Task 6; log lines
  Task 4; departed models, control characters, digits Task 5; `site_url`, caching, domain root
  D2. The upgrade lock's place stays open, as the design says. The controller ticks the closed
  ones in the last commit.
- Changes to what exists that the design does not spell out, for the owner's eye: an unexpected
  error's text is no longer logged, only its type and place (Task 4); `db-upgrade` no longer
  creates a database (Task 1); the About page's sentence on robots is worded here (Task 6).
- Left for D2 by the design, not built here: accounts, places, moving the database, Caddy, the
  release and undo scripts.
- The design's "no command creates a database where none exists except the newsroom's first
  run": Task 1 (`db-upgrade`). `db-backup` and `readers` open read-only and cannot create one.

## Stand-downs

- Two server processes replacing the same empty cookie secret at the same moment, each keeping its own
  (panel round 2): unreachable in use, because the service has one worker (`workers = 1` in the
  configuration of Task 3) and Task 6 no longer leaves an empty file after a crash; the cost would be
  cookies unrecognised after the next start.
