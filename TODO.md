# Open items

Small things found while doing other work. Each stays here until fixed or ruled out.

- [ ] `tests/test_fetch.py`: the test server now and then prints "Exception occurred during
  processing of request" to stderr while every test passes (1 run in 15 of
  `uv run pytest -q tests/test_fetch.py`, 2026-12-23). Find the request that is abandoned
  mid-flight and make the server quiet or the test wait for it.
- [ ] Working with `rtk` on this machine (tool behaviour, not this code): `rtk git status --short`
  ends without a newline, so the next command's output is glued to it; the filter reports
  `uv run pytest --collect-only -q` as "No tests collected" when tests are collected; the filter
  hides most `grep -n` matches. Use `rtk bypass` for collect-only and grep whenever a count
  matters. Report upstream to rtk.
- [ ] No test ties the stand-in gateway (`src/aiportal/testing/standin.py`) to what the real gateway
  sends. If the real shapes change (the 429 body, `X-Routed-Via`, `/v1/models`), every test stays
  green. Keep a few real responses, with the key and any text removed, and test the stand-in
  against them. Raised by the S0 test audit, 2026-12-24; decide in plan N1.
- [ ] Untested, rated minor by the S0 test audit (2026-12-24): `GatewayClient._retry_at` ignoring a
  retry time too large to be a date (`src/aiportal/gateway.py`); `_read_line` dropping a poll log
  line whose `on_duty` is not a list of strings (`src/aiportal/poll.py`).

## Carried over from the S0 working notes

Minor points set aside during S0 and still open on 2026-12-24. A read-through checked each
against the code; four were checked a second time by hand (marked *). None was rated a defect
by the S0 code review.

Settings and roster
- [ ] `tests/test_settings.py::test_defaults` does not pin the exact default roster path.*
- [ ] `authorship_ok` (`src/aiportal/roster.py`) compares with `casefold()`, not an ASCII-only comparison.
- [ ] The roster refusal tests use no `match=`, and have no fault-free control case.
- [ ] `load_roster` has untested refusals: an editor entry that is not a table; a non-text `display_name` or `maker`.
- [ ] `load_roster` builds the `Editor` before validating its fields.

Gateway client and commands
- [ ] `GatewayClient.complete`: a call-log write that fails after the request discards the result.*
- [ ] No test asserts directly that `complete` sends `messages` unchanged.
- [ ] No test pins the prompt, `max_tokens=512` or purpose of the `probe` command's request.
- [ ] `test_client_ignores_proxy_environment` reads the private `client._http.trust_env`.
- [ ] No test covers `main` exiting 1 on `RosterError` or `GatewayUnreachable`.
- [ ] No test covers `_gateway_version`, or that `models`, `poll-once` and `poll-report` output is free of the key.
- [ ] `_send` does not enforce the overall time limit while waiting for headers; the worst case (about twice the limit) is unmeasured.
- [ ] No test covers the time-limit check made after the body is read in `_send`.
- [ ] `_send` replaces `response.stream`, which leans on httpx behaviour; `pyproject.toml` does not pin httpx (the lock file does).

Page fetcher
- [ ] Name resolution in `_connect` is not bounded by the fetch's time limit.
- [ ] One unresponsive address can use the whole time limit before the next is tried.
- [ ] A space or non-ASCII character in a path makes the fetch fail as `network` (the path is not percent-encoded).
- [ ] No test completes a successful HTTPS fetch.
- [ ] `extract_text` merges the text of following elements into an unclosed `<p>`.*
- [ ] `extract_text` keeps paragraph text only; headings and lists are dropped. Decide in plan N2.

Trial and poll
- [ ] The trial summary's "caught" counts include any unsupported verdict, whether or not it cites the planted sentence.
- [ ] `run_trial` writes article sections only at the end; a killed run leaves only the header.
- [ ] No test covers a timeout inside `run_trial`, or a refusal at the write or check stage.
- [ ] `src/aiportal/trial.py` mixes running the trial and rendering its report.
- [ ] `_Article.attempt` is typed `Attempt` but a re-check sets it to `None`.
- [ ] The trial record writes the same value under `routed_via` and `routed_via_raw` (`_attempt_fields`).*
- [ ] `poll_once` has no minimum interval, so a suspend and resume can give two ticks under 30 minutes apart.

## From building plan N1 (the newsroom for prompt matchups), 2026-12-24

Found by the task reviews, the whole-branch review and the capstone; none blocks the merge.

- [ ] `GatewayClient.complete` reports `httpx.ConnectTimeout` as `timeout`, not `unreachable`
  (`src/aiportal/gateway.py`), so a gateway slow to accept a connection is charged to the editor
  as a call that reached it.
- [ ] `load_roster` accepts a whitespace-only `id` or `upstream_ids` entry (`_is_text` in
  `src/aiportal/roster.py` rejects only the empty string).
- [ ] An editor-in-chief call that crosses local midnight dates the edition the next day
  (`start_edition` reads the day after the call; `run_once` checks it before).
- [ ] `complete()` failing to open its call log after the attempt row is committed leaves one
  counted call and an attempt the next firing closes as interrupted.
- [ ] `tests/test_db.py::test_second_note_of_a_kind_on_a_day_updates_the_first` runs its own copy
  of an older upsert; the real writer is tested in `tests/test_newsroom.py`.
- [ ] `main` turns every `sqlite3.DatabaseError` from the newsroom commands into one line, so a
  programming error (an integrity or SQL error) shows no traceback.
- [ ] Without a usable key, `newsroom-status` leaves out its two gateway lines rather than
  printing "not asked".
- [ ] The fixture's consistency checks in `tests/test_newsroom.py` are themselves tested for one
  of six checks.
- [ ] The naming check: all-capitals `GEMMA` and `MISTRAL` are not matched (they are ordinary
  words, matched only as `Gemma` and `Mistral`); `LLAMA` and `META` were added, these were not.
- [ ] The naming check: superscripts straight after a name, a name directly after CJK text, and
  deliberately odd spellings are not caught (accepted limits, plan N1 "Known limits").
- [ ] A warning on how many models can write was deferred (owner, 2026-12-24): feed it from the
  availability poll's records once the roster is re-picked. The poll's timer stops itself on
  2026-12-30T04:00Z and its frozen checkout knows the old roster; both must change first.
- [ ] The prompt `favourite-writing` invites a poem or song while every editor is told to write
  150 to 450 words of plain prose. For the owner.

## Front desk (plan F): left open on purpose

For plan D (serving the public):

- [ ] `config/frontdesk.toml` accepts any `host`, so `0.0.0.0` would serve Flask's development
  server beyond this machine.
- [ ] The development server sets no socket timeout: an idle client holds a thread until it
  disconnects (2,500 idle connections gave 2,501 threads). A failure in the server itself, outside
  the request handler, would still print the client's address.
- [ ] How a production server or proxy passes request lengths is unchecked (the 411 and 413 rules
  were probed on werkzeug's own server only).
- [ ] The rate limiter scans every key on each call, under its lock.
- [ ] The line `request failed outside the application` has no length limit, and Flask's own
  `Exception on <path>` line is unfiltered if something fails after dispatch.
- [ ] The upgrade lock belongs to the data directory, not the database file.
- [ ] A salted digest of a /24 can be reversed by anyone holding the database (the salt is beside
  it; about 16 million ranges). The design accepts this; say so on the About page or change it.

Small behaviour gaps:

- [ ] Errors about the cookie secret file call it a "key file" (`load_or_create_secret` reads it
  with `read_gateway_key`). A crash while creating it leaves an empty file that blocks later
  starts until it is deleted.
- [ ] `/models/<id>` answers 200 for a model that has left the roster and whose only published
  entries are in open matchups.
- [ ] The open/closed rule is written in `_visible`, `feed.build` and two statements in
  `store.py`; they agree today.
- [ ] `list_matchups` counts votes for unpublished matchups and discards them; `load_matchup`
  reads counts and the reader's reaction in separate statements.
- [ ] `site_url` misjudges contrived IP spellings (`http://[::ffff:1.2.3.4]`, `http://0x7f000001`).
- [ ] `fit` depends on the order of its input by about a millionth of a rating point, and its
  stated bound at a million votes on one pair has less than a factor of two to spare.
- [ ] `vote_range_v4_bits` below 1 gets the generic wording, not "between 8 and 32".

Tests that could be tighter:

- [ ] Nothing pins `matchup.state = 'published'` in the vote statement, `already` ahead of
  `closed`, or that a non-integrity database error reaches `record_reaction`'s caller.
- [ ] "`list_matchups` does not read entry text" is pinned only by its result.
- [ ] The closing-instant page test does not fetch `/models/<id>`; the returned-matchup test does
  not assert `range_v4_bits IS NULL`.
- [ ] `test_the_shipped_file_loads` pins all nine shipped front desk values.
- [ ] The matchup tests share a module-level `_APPS` dictionary.

Tools:

- [ ] The `rtk` output filter prints `Pytest: No tests collected` for
  `uv run pytest -q --collect-only`; `rtk bypass` of the same command lists the tests.

Stale statements found while preparing plan N2:

- [ ] The design (`docs/superpowers/specs/2026-12-22-aiportal-design.md`, sections 6.6 and 9)
  still speaks of nine roster models and says the roster is not yet changed; it was re-picked on
  2026-12-25 and has seven.
- [ ] The header of `config/roster.toml` says each model comes through a different provider;
  three of the seven are served only by OVH through one key, as the file says further down.
- [ ] `config/trial_sources.toml` calls the planted "212 members of the research staff" false by
  omission; the saved source says 94 researchers answered, so that plant is contradicted, not
  omitted. S0's result for that source measures a contradicted figure.

## From building plan I1 (interviews, newsroom side), 2026-12-25

- [ ] `uv run ruff check .` reports 96 findings on the tree as of `270d67c` (70 of them in
  `tests/test_frontdesk_pages.py`; ruff 0.17.8 from `PATH`, no ruff section in `pyproject.toml`).
  The gate in use is "no new finding in the files a task touches"; "All checks passed!" is not
  reachable until these are cleared or a ruff configuration is added.
- [ ] The `rtk` output filter condenses `uv run ruff check` to rule counts per file, without line
  numbers; a before-and-after comparison needs `rtk bypass` or `--output-format concise`.
- [ ] The refusal wait is tested only with the default of 60 minutes, so a hardcoded 60 in place of
  `interview_refusal_wait_minutes` would pass (`src/aiportal/interview.py`, `_ask`).
- [ ] `printable()` in `src/aiportal/interview_admin.py` is tested on answer and suggestion text
  only, not on a display name, maker, group title or question.

## From building plan I2 (interview pages), 2026-12-25. Before the site is public (plan D)

- [ ] A model that has left the roster: its profile answers 200 when its only published entry is
  in a matchup still open for voting, which shows it as an author before the reveal; interview
  pages now link such models' profiles. Count only closed matchups in the profile's 404 rule
  (`src/aiportal/frontdesk/app.py`, `profile`). The same model shows its raw editor id in matchup
  columns, home results and the ranking, but its stored name on its profile and interviews.
- [ ] Stored control characters (NUL and others) reach HTML pages unchanged: the newsroom's
  `_clean` replaces lone surrogates only and the `paragraphs` filter strips nothing, while the
  feed strips them (`_NOT_XML` in `frontdesk/feed.py`). Applies to matchup and interview text.
- [ ] Flask's `int` route converter accepts non-ASCII digits, so `/matchup/١` and `/interviews/١`
  answer as aliases of id 1 (no hidden page is shown; one page gets several addresses).
- [ ] The About test pins six of the new sentences, not the whole approved text
  (`tests/test_frontdesk_interviews.py`).
- [ ] Set the real `site_url` before the feed is public (every feed identifier contains it), keep
  the proxy from caching pages (withdrawal relies on `no-store`), and serve at the domain root
  (the navigation uses fixed paths).
