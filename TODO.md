# Open items

Small things found while doing other work. Each stays here until fixed or ruled out.

- [x] `tests/test_fetch.py`: the test server now and then prints "Exception occurred during
  processing of request" to stderr while every test passes (1 run in 15 of
  `uv run pytest -q tests/test_fetch.py`, 2026-12-23). Find the request that is abandoned
  mid-flight and make the server quiet or the test wait for it.
  2026-12-26: not seen again in 360 runs. The test server is now silent about a connection the client closed.
- [x] Working with `rtk` on this machine (tool behaviour, not this code): `rtk git status --short`
  ends without a newline, so the next command's output is glued to it; the filter reports
  `uv run pytest --collect-only -q` as "No tests collected" when tests are collected. Use `rtk bypass`
  for both whenever it matters.
  Closed 2026-12-26: both were already reported (https://github.com/rtk-ai/rtk/issues/3303 and
  https://github.com/rtk-ai/rtk/issues/4178, where our example was added). That `grep -n` hid most matches was no
  fault of rtk: its settings on this machine allowed 3 matches per file; now 25, its default.
- [x] No test ties the stand-in gateway (`src/aiportal/testing/standin.py`) to what the real gateway
  sends. If the real shapes change (the 429 body, `X-Routed-Via`, `/v1/models`), every test stays
  green. Keep a few real responses, with the key and any text removed, and test the stand-in
  against them. Raised by the S0 test audit, 2026-12-24; decide in plan N1.
  Done 2026-12-26 (`tests/test_standin.py`) for the model list and an answer; a real 429 body is still to be recorded.
- [x] Untested, rated minor by the S0 test audit (2026-12-24): `GatewayClient._retry_at` ignoring a
  retry time too large to be a date (`src/aiportal/gateway.py`); `_read_line` dropping a poll log
  line whose `on_duty` is not a list of strings (`src/aiportal/poll.py`).

## Carried over from the S0 working notes

Minor points set aside during S0 and still open on 2026-12-24. A read-through checked each
against the code; four were checked a second time by hand (marked *). None was rated a defect
by the S0 code review.

Settings and roster
- [x] `tests/test_settings.py::test_defaults` does not pin the exact default roster path.*
- [x] `authorship_ok` (`src/aiportal/roster.py`) compares with `casefold()`, not an ASCII-only comparison.
- [x] The roster refusal tests use no `match=`, and have no fault-free control case.
- [x] `load_roster` has untested refusals: an editor entry that is not a table; a non-text `display_name` or `maker`.
- [x] `load_roster` builds the `Editor` before validating its fields.

Gateway client and commands
- [x] `GatewayClient.complete`: a call-log write that fails after the request discards the result.*
- [x] No test asserts directly that `complete` sends `messages` unchanged.
- [x] No test pins the prompt, `max_tokens=512` or purpose of the `probe` command's request.
- [x] `test_client_ignores_proxy_environment` reads the private `client._http.trust_env`.
- [x] No test covers `main` exiting 1 on `RosterError` or `GatewayUnreachable`.
- [x] No test covers `_gateway_version`, or that `models`, `poll-once` and `poll-report` output is free of the key.
- [x] `_send` does not enforce the overall time limit while waiting for headers; the worst case (about twice the limit) is unmeasured.
  Closed 2026-12-26, accepted: it can only make one call last about twice its limit, and the edition's deadline is hours.
- [x] No test covers the time-limit check made after the body is read in `_send`.
- [x] `_send` replaces `response.stream`, which leans on httpx behaviour; `pyproject.toml` does not pin httpx (the lock file does).
  Done 2026-12-26: `pyproject.toml` allows only httpx 0.29.

Page fetcher
- [x] Name resolution in `_connect` is not bounded by the fetch's time limit.
- [x] One unresponsive address can use the whole time limit before the next is tried.
- [x] A space or non-ASCII character in a path makes the fetch fail as `network` (the path is not percent-encoded).
- [x] No test completes a successful HTTPS fetch.
- [x] `extract_text` merges the text of following elements into an unclosed `<p>`.*
- [x] `extract_text` keeps paragraph text only; headings and lists are dropped. Decide in plan N2.
  Closed 2026-12-26, accepted: part of plan N2, which is parked.

Trial and poll. The six ticked points about the trial are closed without a change (owner, 2026-12-26): the trial is over.
- [x] The trial summary's "caught" counts include any unsupported verdict, whether or not it cites the planted sentence.
- [x] `run_trial` writes article sections only at the end; a killed run leaves only the header.
- [x] No test covers a timeout inside `run_trial`, or a refusal at the write or check stage.
- [x] `src/aiportal/trial.py` mixes running the trial and rendering its report.
- [x] `_Article.attempt` is typed `Attempt` but a re-check sets it to `None`.
- [x] The trial record writes the same value under `routed_via` and `routed_via_raw` (`_attempt_fields`).*
- [x] `poll_once` has no minimum interval, so a suspend and resume can give two ticks under 30 minutes apart.
  Closed 2026-12-26, accepted: the poll ends on 2026-12-30.

## From building plan N1 (the newsroom for prompt matchups), 2026-12-24

Found by the task reviews, the whole-branch review and the capstone; none blocks the merge.

- [x] `GatewayClient.complete` reports `httpx.ConnectTimeout` as `timeout`, not `unreachable`
  (`src/aiportal/gateway.py`), so a gateway slow to accept a connection is charged to the editor
  as a call that reached it.
- [x] `load_roster` accepts a whitespace-only `id` or `upstream_ids` entry (`_is_text` in
  `src/aiportal/roster.py` rejects only the empty string).
- [x] An editor-in-chief call that crosses local midnight dates the edition the next day
  (`start_edition` reads the day after the call; `run_once` checks it before).
- [x] `complete()` failing to open its call log after the attempt row is committed leaves one
  counted call and an attempt the next firing closes as interrupted.
  Closed 2026-12-26, accepted: rare, nothing is lost but one counted call.
- [x] `tests/test_db.py::test_second_note_of_a_kind_on_a_day_updates_the_first` runs its own copy
  of an older upsert; the real writer is tested in `tests/test_newsroom.py`.
- [x] `main` turns every `sqlite3.DatabaseError` from the newsroom commands into one line, so a
  programming error (an integrity or SQL error) shows no traceback.
- [x] Without a usable key, `newsroom-status` leaves out its two gateway lines rather than
  printing "not asked".
- [x] The fixture's consistency checks in `tests/test_newsroom.py` are themselves tested for one
  of six checks.
- [x] The naming check: all-capitals `GEMMA` and `MISTRAL` are not matched (they are ordinary
  words, matched only as `Gemma` and `Mistral`); `LLAMA` and `META` were added, these were not.
  Done 2026-12-26 in `config/roster.toml`.
- [x] The naming check: superscripts straight after a name, a name directly after CJK text, and
  deliberately odd spellings are not caught (accepted limits, plan N1 "Known limits").
  Closed 2026-12-26, accepted: the limits plan N1 states.
- [ ] A warning on how many models can write was deferred (owner, 2026-12-24): feed it from the
  availability poll's records once the roster is re-picked. The poll's timer stops itself on
  2026-12-30T04:00Z and its frozen checkout knows the old roster; both must change first.
- [x] The prompt `favourite-writing` invites a poem or song while every editor is told to write
  150 to 450 words of plain prose. Reworded to ask for prose (owner, 2026-12-26); it had not been used yet.

## Front desk (plan F): left open on purpose

For plan D2 (the installation), and before the site is public:

- [x] Sixteen slow or silent clients hold up every page when nothing stands before gunicorn's socket
  (`docs/measurements/2026-12-25-d1-gunicorn-on-a-socket.md`). Prove through Caddy that an ordinary page is
  answered within five seconds, with a body declared longer than 32 kB among the cases. Done on 2026-12-26: under a
  tenth of a second at the public address (`docs/measurements/2026-12-26-d2-cutover.md`, as for the next three).
- [x] Caddy writes a request that ends in a status of 500 or more to its own log, address included. Keep
  addresses out of it, and look for every way a reader can cause such an answer.
- [x] Try under systemd what a start that is refused does (exit code 3, for example a missing database): it is
  tried again every 60 seconds, so that the site comes back by itself once the cause is gone, and gunicorn says
  READY before the application is loaded. Look at what the socket unit does meanwhile.
- [x] The restore steps must put the database back into WAL mode: a backup is in `delete` mode, and the front
  desk does not change it. Done in `df52f01`: the restore that `ops/public/release.py` prints ends by setting WAL.
- [x] The two accounts must both be able to write the database's companion files, and the owner to read
  `page-totals.json` (mode 640).
- [x] The upgrade lock belongs to the data directory, not the database file. Left as it is (owner, 2026-12-26): it matters
  only when two setups with different data directories use one database, and the live setup has one.
- [x] Bring the design (`docs/superpowers/specs/2026-12-25-aiportal-serving-design.md`) in line with what plan D1
  settled: 6.1 says the account has no home (its home is `/var/lib/aiportal-web`, without a login), and 6.2 gives the
  backup umask 007 (it is 0077; the database's companion files take the database's own mode). Done in the commit
  `Design, notes and to-do list in line with plan D2`.

Small behaviour gaps:

- [x] The open/closed rule is written in `_visible`, `feed.build` and two statements in
  `store.py`; they agree today.
- [x] `list_matchups` counts votes for unpublished matchups and discards them; `load_matchup`
  reads counts and the reader's reaction in separate statements.
  The first half is done 2026-12-26. The second is accepted: shares are shown only after closing, when no vote can come in between.
- [x] `site_url` misjudges contrived IP spellings (`http://[::ffff:1.2.3.4]`, `http://0x7f000001`).
- [x] `fit` depends on the order of its input by about a millionth of a rating point, and its
  stated bound at a million votes on one pair has less than a factor of two to spare.
  Closed 2026-12-26, accepted: far below what a reader can see.
- [x] `vote_range_v4_bits` below 1 gets the generic wording, not "between 8 and 32".
  Closed 2026-12-26, accepted: it is refused either way.

Tests that could be tighter:

- [x] Nothing pins `matchup.state = 'published'` in the vote statement, `already` ahead of
  `closed`, or that a non-integrity database error reaches `record_reaction`'s caller.
- [x] "`list_matchups` does not read entry text" is pinned only by its result.
- [x] The closing-instant page test does not fetch `/models/<id>`; the returned-matchup test does
  not assert `range_v4_bits IS NULL`.
- [x] `test_the_shipped_file_loads` pins all nine shipped front desk values.
- [x] The matchup tests share a module-level `_APPS` dictionary.
  Closed 2026-12-26, accepted: `monkeypatch` puts it back after each test.

Tools:

- [x] The `rtk` output filter prints `Pytest: No tests collected` for
  `uv run pytest -q --collect-only`; `rtk bypass` of the same command lists the tests.
  The same as the first `rtk` item above.

Stale statements found while preparing plan N2:

- [x] The design (`docs/superpowers/specs/2026-12-22-aiportal-design.md`, sections 6.6 and 9)
  still speaks of nine roster models and says the roster is not yet changed; it was re-picked on
  2026-12-25 and has seven.
- [x] The header of `config/roster.toml` says each model comes through a different provider;
  three of the seven are served only by OVH through one key, as the file says further down.
- [x] `config/trial_sources.toml` calls the planted "212 members of the research staff" false by
  omission; the saved source says 94 researchers answered, so that plant is contradicted, not
  omitted. S0's result for that source measures a contradicted figure.

## From building plan I1 (interviews, newsroom side), 2026-12-25

- [x] `uv run ruff check .` reports 96 findings on the tree as of `270d67c` (70 of them in
  `tests/test_frontdesk_pages.py`; ruff 0.17.8 from `PATH`, no ruff section in `pyproject.toml`).
  The gate in use is "no new finding in the files a task touches"; "All checks passed!" is not
  reachable until these are cleared or a ruff configuration is added.
  Cleared 2026-12-26: no finding on the whole tree, so the gate is now "All checks passed!".
- [x] The `rtk` output filter condenses `uv run ruff check` to rule counts per file, without line
  numbers; with `--output-format concise` it still drops findings (1 of 4 shown for `tests/test_db.py`, 2026-12-26,
  the exit code unchanged). Only `rtk bypass uv run ruff check` can be trusted.
  The same as the first `rtk` item above.
- [x] The refusal wait is tested only with the default of 60 minutes, so a hardcoded 60 in place of
  `interview_refusal_wait_minutes` would pass (`src/aiportal/interview.py`, `_ask`).
- [x] `printable()` in `src/aiportal/interview_admin.py` is tested on answer and suggestion text
  only, not on a display name, maker, group title or question.

## From building plan I2 (interview pages), 2026-12-25. Before the site is public (plan D2)

- [x] The About test pins six of the new sentences, not the whole approved text
  (`tests/test_frontdesk_interviews.py`).
- [x] Install the real `site_url` (`ops/public/frontdesk.toml`) before the feed is public (every feed identifier contains it), keep
  the proxy from caching pages (withdrawal relies on `no-store`), and serve at the domain root
  (the navigation uses fixed paths).

## From building plan D1 (serving the public, the code), 2026-12-26

Rare faults; none blocks the merge.

- [x] A database whose schema text holds a byte that is not UTF-8 ends every database command, and the front desk's start
  (exit 1, not 3), in a traceback (`_version_of` in `src/aiportal/db.py`). Older than plan D1.
- [x] Python's `sqlite3` quotes the stored text in "Could not decode to UTF-8 column", and `main` in `src/aiportal/cli.py`
  prints SQLite's errors: a command on a damaged database could print a piece of what is stored.
- [x] `db-backup` into a folder whose name is not UTF-8 makes a good copy, then fails to print its path.
- [x] A NUL byte in a path of the settings file ends in a traceback (`src/aiportal/settings.py`).
- [x] The cookie secret's folder, when missing, is created with the default mode, not 700; the file itself is 600
  (`src/aiportal/frontdesk/identity.py`). In public, systemd makes the folder.
- [x] Under `aiportal frontdesk`, on this machine only, an exception that escapes the application is written by Werkzeug's
  `server.log` as a whole traceback with the error's text (`src/aiportal/frontdesk/server.py`).

Tools:

- [x] The `rtk` command hook breaks `B=<file>; grep -n "a\|b" $B` in one command ("No such file or directory"): give the
  path literally.
  The same as the first `rtk` item above.
- [x] `rtk git show <rev>:<file>` into a pipe or a file gives only the first part, and plain `cat` folds identical lines
  into "[x3]": use `rtk bypass` whenever the output is searched or stored.
  The same as the first `rtk` item above.
- [ ] Each `agy_ask` leaves about 50 files in `.clavity/scratch/agy-replies` and deletes the oldest, tracked ones too; the
  consult guard then reports a change by agy. Restore them by name with `git checkout`, or stop tracking that folder.
  Reported 2026-12-26: https://github.com/ckir/clavity/issues/166

## From building plan D2 (the installation), 2026-12-26

- [x] The served tests start gunicorn with `PYTHONPATH` naming only the test's folder (`environment` in `tests/served.py`), so
  the server imports the installed `aiportal`. A changed copy of the source tree is then not what is tested, and a
  mutation check on it passes falsely. Put the tree's own `src` on that path.
- [x] `run` in `ops/public/release.py`, which `undo.py` uses too, has no time limit: a command that hangs hangs the script.
- [x] After a second try of a failed release, the former commits that `release.py` prints may be those of the failed
  one.
- [x] The way back that `release.py` prints has an earlier line that begins with a single hash too
  (`# repeat the next two`): say "the single-hash lines below, up to End of the restore".
- [x] A closed terminal ends `release.py` or `undo.py` without the report of how far it came.
- [x] `undo.py` writes over the owner's cookie secret at its original name and does not keep what stood there (Stage C
  keeps the original as `cookie.secret.before-d2`).
- [x] On 2026-12-27, after 03:20: the first backup that the timer made by itself, and `aiportal readers` (plan D2, the last
  step of Stage E). Done 2026-12-27: the backup of 03:20 is good, `aiportal readers` works.
- [ ] On 2027-01-25 ask the owner whether what was kept for the way back may go: the old database and cookie secret (names
  ending in `.before-d2`), `/etc/caddy/Caddyfile.before-d2`, and the archive of the old site in the owner's home.
- [x] `src/aiportal/backup.py` checks its copy's length, not the database's: a database cut short inside its last page gives a
  backup that passes, with zeros in place of the missing bytes. `undo.py` looks at the database's length first.
- [x] `move_back` in `ops/public/undo.py`, called alone, accepts a database cut short inside its last page; `undo` itself looks
  first (`_check`). Put the look at the length into `_copy`, so that every caller has it.
- [ ] The `agy_ask` tool (clavity-ls 0.21.1) can report a stall although agy is still working: when no new step appears for 120
  seconds after a finished tool step (seen twice, both times after 600 seconds in all, which is not the limit: other calls
  took up to 1280). Wait for its reply file; do not send the question again.
  Reported 2026-12-26: https://github.com/ckir/clavity/issues/166
- [ ] After 2027-01-10: judge the Gemini editor (gemini-3.5-flash-lite, added 2026-12-27) by its `answer` calls in the
  `attempt` table. Take it off the roster if fewer than 80% of its first tries were accepted, if two editions or more lost
  both it and its stand-in, or if an edition with it used up its calls; fewer than 8 calls decide nothing. Count the
  matchups that had both Gemini and Gemma. If it stays, ask the owner whether it may be interviewed.
- [ ] Small points left from the installation (plan D2), none of them harmful so far:
  - `release.py`: its printed restore meets an older `.replaced` file on a second restore (`mv -i` then asks); the message
    of a failed step shows the last 500 characters of the command's error output.
  - `undo.py`: `_report` knows the copy step by its function's name.
  - Untested: a front desk whose database folder and file both cannot be written; a database that is a symbolic link; a
    request with a port in its host name in the access-log test; that the folder is synced before the old names go.

## From the portal's first release, 2026-12-31

- [x] A script outside the fixtures of `tests/conftest.py` that calls the program opens the live database: `AIPORTAL_DB_FILE`
  of `/etc/aiportal/settings.toml` wins over a temporary `AIPORTAL_DATA_DIR` (`src/aiportal/settings.py`, `load_settings`).
  Happened twice (2026-12-28 with 48 minutes of 503, 2026-12-30 with no harm). Done 2026-12-31: a data folder named in the
  environment takes the database and the backups with it.
- [ ] Control characters in a translated line are stored and stripped only when printed (`src/aiportal/translation_text.py`):
  the pages and the strokes of the second release must not assume clean text.
- [ ] A streamed call can outlast its `timeout_s` by up to 95 seconds: the deadline is looked at only when a piece arrives
  (`src/aiportal/gateway.py`). Accepted for the first release: it fits within the newsroom's 115 minutes.
