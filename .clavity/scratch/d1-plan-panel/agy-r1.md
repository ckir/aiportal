# Panel Round 1 Analysis: Plan D1 (`docs/superpowers/plans/2026-12-25-aiportal-d1-serving-code.md`)

HEAD: `7dc8e1c` (branch `main`). Review-only; no repository files modified.
Agreed with dropping Blindspot Auditor, Resource Vampire, and Activation Auditor for D1.

---

## Axiom Breaker

### AB-1 (Task 3 / premise table, lines 92–93): false factual claim about `gunicorn/http/wsgi.py:285-286`
- **What is wrong:** "What gunicorn 27.0.1 does" says `gunicorn/http/wsgi.py:285-286` is `(warning quoting the path when a SCRIPT_NAME header is sent)`.
- **Evidence:** READ `gunicorn/http/wsgi.py:283-286` (tag `27.0.1`): it does not log a warning — it raises `ConfigurationProblem("Request path %r does not start with SCRIPT_NAME %r" % (path_info, script_name))`.
- **Concrete consequence:** The mitigation still holds (`forwarder_headers = ""` drops `SCRIPT_NAME`, and `QuietLogger` withholds `ConfigurationProblem`'s text if raised into `handle_error`), but the premise statement misrepresents the source line and could mislead future maintainers reading why `forwarder_headers = ""` is set.
- **What settles it:** Correct line 92–93 to describe the `ConfigurationProblem` exception rather than a warning.

### AB-2 (Task 5, lines 689–691): `test_a_departed_model_goes_by_its_stored_name` violates `interview_published_once`
- **What is wrong:** The test calls `add_interview` three times with `editor_id="old-1"` and omits `group_id`:
  ```python
  add_interview(db, editor_id="old-1", display_name="Older Name")
  add_interview(db, editor_id="old-1", display_name="Old One", published_at=T0 + timedelta(days=1))
  add_interview(db, editor_id="old-1", display_name="Hidden", published_at=T0 + timedelta(days=2), withdrawn=True)
  ```
- **Evidence:**
  - READ `tests/frontdesk_data.py:88`: `group_id: str = "existence"` is the default.
  - READ `src/aiportal/db.py:151-152`: `CREATE UNIQUE INDEX IF NOT EXISTS interview_published_once ON interview (editor_id, group_id) WHERE state = 'published';`.
  - READ `tests/frontdesk_data.py:148` (`db.py:148`): `withdrawn=True` requires `state = 'published'`.
- **Concrete consequence:** The second `add_interview` call will raise `sqlite3.IntegrityError: UNIQUE constraint failed: interview.editor_id, interview.group_id` before any route is requested, so the test cannot pass as written.
- **What settles it:** Pass three distinct `group_id` values (e.g., `"g1"`, `"g2"`, `"g3"`) in the three `add_interview` calls.

---

## Cascade Analyst

### CA-1 (Task 7, lines 799–806): `PageTotals` lock scope across disk writes
- **What is wrong:** The plan says "`PageTotals` holds a lock around its state" and "`count` writes when `interval` has passed since construction or the last attempt", but does not specify whether the lock is held across the file write (`page-totals.json.tmp` + `os.replace`) or released after taking a snapshot.
- **Evidence:** READ plan lines 799–806 (`docs/superpowers/plans/2026-12-25-aiportal-d1-serving-code.md`).
- **Concrete consequence:** With 8 worker threads, holding the state lock during a slow or failing disk write blocks every concurrent `GET` that calls `count()` until the write finishes or fails. Conversely, releasing the state lock without a separate flush lock risks concurrent writers racing on the fixed `page-totals.json.tmp` name (see SC-1).
- **What settles it:** State explicitly whether the lock is held during writes (accepting brief contention once a minute) or whether a snapshot is taken under the state lock and flushed under a separate `_write_lock`.

---

## Boundary Smuggler

### BS-1 (Task 3, lines 468–489): `QuietLogger` does not override `Logger.log()`
- **What is wrong:** `QuietLogger` overrides `warning`, `error`, `exception`, and `critical`, and filters `gunicorn.http.wsgi`, but does not override `log(lvl, msg, *args, **kwargs)`.
- **Evidence:** READ `gunicorn/glogging.py:298-300` (tag `27.0.1`): `log()` writes directly to `self.error_log.log(lvl, msg, *args, **kwargs)`, bypassing the four overridden methods.
- **Concrete consequence:** In gunicorn 27.0.1 only `gunicorn/instrument/statsd.py` calls `log()` (READ via `git grep`), so no request-path leak is reachable today. Still, for a logger whose contract is "fail closed", leaving `log()` unguarded leaves a bypass if a future caller or plugin emits warnings/errors via `log()`.
- **What settles it:** Override `log(self, lvl, msg, *args, **kwargs)` in `QuietLogger` to drop `DEBUG`, pass `INFO` through (or suppress if desired), and route `WARNING` and above through the same allowlist.

---

## State Corruptor

### SC-1 (Task 7, lines 803–805): single fixed temp file `page-totals.json.tmp` assumes serialized writes
- **What is wrong:** Task 7 writes to a single fixed filename `page-totals.json.tmp` before `os.replace`.
- **Evidence:** READ plan lines 803–805.
- **Concrete consequence:** Safe only while a single lock serializes all writers (both interval flushes from `count()` and `atexit`/explicit `flush()`). If an implementer drops the lock during I/O to fix CA-1 without introducing a dedicated write lock or unique temp filename, two threads can interleave writes/unlinks on `page-totals.json.tmp` and lose or corrupt a flush (or hit `FileNotFoundError` on `os.replace`).
- **What settles it:** Explicitly require write serialization (either keeping the lock held or using a separate `_write_lock`) or use a per-write temporary file name created with `O_EXCL` / `tempfile.mkstemp`.

---

## Protocol Pedant

### PP-1 (Task 1 line 262 vs Task 3 line 583 vs `src/aiportal/db.py:386`): two distinct missing-database error messages
- **What is wrong:** `_db_upgrade` prints `there is no database at <path>; the newsroom's first run creates it` (Task 1, line 262), while `open_db_frontdesk` raises `database <path> does not exist; the newsroom creates it` (`src/aiportal/db.py:386`, READ), which Task 3 line 583 asserts verbatim.
- **Concrete consequence:** Both tests specify their own exact wording; if an implementer attempts to "reuse" the existing `db.py` message inside `_db_upgrade`, Task 1's test fails.
- **What settles it:** Either unify on one wording across both commands or add a one-line note in Task 1 confirming the two strings are intentionally distinct.

---

## Dependency Cynic

no new findings

(Checked gunicorn `27.0.1` source for `config.py`, `systemd.py`, `arbiter.py`, `workers/base.py`, `workers/gthread.py`, `http/wsgi.py`, `http/message.py`, `glogging.py`, and `ctl/server.py`; `forwarder_headers`, `http_parser`, `reuse_port`, `control_socket_disable`, `LISTEN_PID`/`LISTEN_FDS`, `APP_LOAD_ERROR=3`, `gthread.handle_exit` → `sys.exit(0)` for `atexit`, and `gunicorn.http.wsgi` logger warning all match the plan, aside from AB-1 and BS-1 already reported above.)

---

## Literal Implementer

### LI-1 (Task 3, line 569): `POST /matchup/1/react` in `test_nothing_an_ordinary_request_carries_reaches_the_log` omits `choice` and `Origin`
- **What is wrong:** Line 569 states `POST /matchup/1/react with token=zq9marker 400`.
- **Evidence:** READ `src/aiportal/frontdesk/app.py:387-410`. Without `Origin` it is accepted (line 388), and with a bad `token` it returns 400 (line 404) regardless of `choice` — *provided* the caller supplies `HEADER` (otherwise 403 once Task 2 lands) and a `Content-Length` (httpx sets it).
- **Concrete consequence:** Minor ambiguity: the prose says "Each request carries ... and HEADER 203.0.113.7", so if implemented literally with httpx `data={"token": MARK}` it passes, though stating `Origin` and `choice` explicitly avoids guessing.
- **What settles it:** Note `data={"token": MARK, "choice": "1"}` (and `Origin: ORIGIN`) in the test specification.

### LI-2 (Task 3, lines 423–425 vs `tests/test_cli.py:641-647`): `_frontdesk` must still catch `OSError` around `make_app`
- **What is wrong:** Task 3 states `make_app` opens and closes the database with `open_db_frontdesk` and "raises what those raise", and `_frontdesk` "calls `make_app`" while keeping its messages and behaviour. It does not explicitly say `_frontdesk` must wrap `make_app` (or `open_db_frontdesk`) in `try ... except OSError as error: return _cannot_use(error, settings.db_file)`.
- **Evidence:** READ `src/aiportal/cli.py:229-232` and `tests/test_cli.py:641-647`: `test_frontdesk_reports_a_database_it_cannot_reach` requires `cli.main(["frontdesk"]) == 1` with stderr starting `"cannot use "` and no traceback.
- **Concrete consequence:** An implementer who moves `open_db_frontdesk` into `make_app` without keeping the `except OSError` handler in `_frontdesk` lets `sqlite3.OperationalError` or `OSError` escape (or print the wrong message), failing `test_frontdesk_reports_a_database_it_cannot_reach`.
- **What settles it:** State explicitly in Task 3 that `_frontdesk` catches `OSError` around `make_app` (returning `_cannot_use(error, settings.db_file)`), leaving `SettingsError`/`RosterError`/`DatabaseError` to `main()`.

---

## Mechanism Gamer

### MG-1 (Task 8, lines 886–888): `test_a_vote_cast_during_the_copy` mutates the source *after* the copy finishes
- **What is wrong:** The test wraps `backup._problem` to insert a reaction through a second connection before calling the real `_problem`, asserting "the copy is good without it, the next backup has it".
- **Evidence:** READ plan lines 873–875: step 4 (`source.backup(copy)`) completes *before* step 5 (`_problem(copy, version)`) is called.
- **Concrete consequence:** The reaction is inserted *after* the copy has already finished, not during it. This test would pass identically even if `backup.run()` used a raw `shutil.copy2` of a WAL database instead of SQLite's online `source.backup(copy)`.
- **What settles it:** Either use `source.backup(copy, pages=1, progress=...)` with a hook that writes from a second connection mid-backup (proving snapshot consistency while writes happen during copying), or rename/reframe the test so it does not claim to verify concurrent writes during the copy.

---

## Answers to the Four Questions

1. **Least sure can pass:** Task 5's `test_a_departed_model_goes_by_its_stored_name` (lines 685–694). It calls `add_interview` three times for `editor_id="old-1"` without varying `group_id`; the helper defaults to `"existence"` (`tests/frontdesk_data.py:88`), hitting `UNIQUE` index `interview_published_once` (`src/aiportal/db.py:151-152`).
2. **Weakest check for design sections 5 & 8 (D1 column):** G8's concurrent-write requirement ("a vote cast during the copy is in it or in the next"). `test_a_vote_cast_during_the_copy` (Task 8, lines 886–888) hooks `_problem`, which runs *after* `source.backup(copy)` has already finished (MG-1).
3. **Split, merge or reorder:** No task needs splitting or merging; Task 1–10 order is sound. One small clarification in Task 7: decide the `PageTotals` lock scope (CA-1/SC-1) before implementing.
4. **What I did not read or could not determine:** Did not read `tests/test_db.py`, `tests/test_settings.py`, `tests/test_frontdesk_interviews.py` in full (only grepped `About`), `src/aiportal/frontdesk/rating.py`, `src/aiportal/newsroom_config.py`, `src/aiportal/roster.py`, `README.md`, `ops/dev/*`, or gunicorn's C HTTP parser / `gunicorn/sock.py` / `gunicorn/ctl/server.py` outside lines 205–230. Did not run pytest, ruff, or gunicorn (review-only).
