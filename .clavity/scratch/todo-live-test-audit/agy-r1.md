# Test Audit: TODO Items (`6655e32..19bec66`)

**Scope:** Review-only test audit of branch `todo-live-site`, commit range `6655e32..19bec66`. No tests or mutations were run; all evidence is `reasoned`.

**Verdict:** `[VERDICT: GAPS FOUND]` (4 gaps: 3 medium, 1 low)

---

## Seats

### Mechanism Gamer
Checked for tests that pass without asserting the behavior in their name, counts where identity matters, matchers without near-misses, and substrings that could match paths or unrelated errors.
- `tests/test_roster.py` improved materially in this range: `_refused` anchors the entire error string with `$`, `test_malformed_roster_values_are_refused` now covers blank `id` and blank `upstream_ids`, and `test_authorship_ignores_the_case_of_ascii_letters_only` tests Kelvin sign and sharp s near-misses.
- `tests/test_fetch.py` checks all 39 tags in `_ENDS_PARAGRAPH` (both start and end tags), spaces/non-ASCII/control characters in paths, and TLS certificate mismatches.
- One minor test-level weakness discarded as too small: `tests/test_gateway.py:457` (`test_a_call_log_that_fails_keeps_the_answer`) parametrizes `failing` over `["write", "flush", "close"]`, but `Log` does not override `flush()` — both `"flush"` and `"close"` execute the same branch inside `close()`. Because `gateway._log` only calls `file.write()`, this does not hide a source bug today.
- No new JSON findings.

### Cascade Analyst
Checked failure paths of `ops/public/release.py`, `ops/public/undo.py`, and the gateway's call log (`src/aiportal/gateway.py`).
- `release.py`: timeout (`_RUN_SECONDS`), `OSError` on progress printing before and after stop, `suppress(OSError)` on the post-fetch unit warning and `"released "` line, and closed-terminal `SIGHUP`/`SIGTERM`/`BrokenPipeError` subprocess paths are all tested.
- `gateway.py`: `test_unwritable_call_log_costs_no_call` covers `attempt is None` (when `_open_log()` fails before the request); `test_a_call_log_that_fails_keeps_the_answer` and `/dev/full` cover `OSError` during/after logging.
- **`undo.py` (`_keep_secret`) — 2 medium gaps found:**
  1. `ops/public/undo.py:270` (`_sync(secret.parent)`): `tests/test_undo.py:380-400` (`test_the_owners_secret_is_kept_before_the_public_one_is_written_over_it`) collects inodes passed to `os.fsync` and asserts only `kept.stat().st_ino in synced`. It never asserts that `secret.parent`'s inode is synced, nor that directory fsync occurs before `sudo install` runs. Deleting `_sync(secret.parent)` leaves the suite green.
  2. `ops/public/undo.py:268` (`file.flush()`): the same test records only `st_ino` inside its `os.fsync` wrapper and reads `kept.read_bytes()` only after the `with` block exits (which flushes on close). Deleting `file.flush()` causes `os.fsync` to run on an un-flushed 0-byte file while leaving the suite green.

### Protocol Pedant
Checked exact texts, exit codes, file modes, encodings, and outcome names.
- `release.py`: `test_a_report_is_written_to_a_new_private_file_and_printed` checks exact `release-YYYYMMDDTHHMMSSZ.txt` collision naming, `0o700` dir mode, `0o600` file mode, and stderr text.
- `gateway.py`: `test_only_a_connect_timeout_is_unreachable` checks exact outcome names for all four httpx timeout subclasses (`ConnectTimeout` -> `"unreachable"`, `ReadTimeout`/`WriteTimeout`/`PoolTimeout` -> `"timeout"`).
- `cli.py`: `test_newsroom_status_without_a_key_still_reports_the_database` checks exact missing-key lines.
- **2 gaps found:**
  1. `ops/public/release.py:86` (`errors="backslashreplace"`, `medium`): `test_release.py` only writes ASCII strings to `release.report`. If a message contains a lone surrogate (e.g., from a non-UTF-8 backup directory name via `cli.py`'s `surrogateescape`), removing `errors="backslashreplace"` causes `file.write()` to raise `UnicodeEncodeError` (caught by `except (OSError, ValueError)`), dropping the report file entirely while leaving the suite green.
  2. `src/aiportal/frontdesk/server.py:23` (`"unknown" if kind is None else kind.__name__`, `low`): `test_cli.py:1221` tests `_failed_outside` only while a `RuntimeError` is active. Replacing `"unknown" if kind is None else kind.__name__` with `kind.__name__` leaves the suite green.

### State Corruptor
Checked midnight rollover, closing instant, unpublished/returned matchups, and second runs after broken ones.
- `newsroom.py`: `test_an_edition_is_dated_the_day_its_start_began` advances the clock across local midnight during the chief call and checks `day`, `started_at`, and `deadline_at`.
- `frontdesk/store.py`: `test_a_matchup_is_closed_from_its_closing_instant` tests `closes - 1us`, `closes`, and `closes + 1us`. `test_list_matchups_reads_no_entry_of_an_unpublished_matchup` corrupts an unpublished matchup's entry to non-UTF-8 so dropping the `WHERE` clause fails.
- `release.py`: `test_a_former_commit_that_is_the_released_one_is_said_to_be_no_way_back` covers newsroom, front desk, both, and neither standing at `full` on a second run.
- `undo.py`: `test_a_database_cut_short_in_its_last_page_is_not_copied` covers `move_back`, and `test_undo.py:585` (`("cut row", "bytes long")`) covers `_check`.
- No new findings.

### Boundary Smuggler
Checked external origins, hosts, redirects, model names, and settings values.
- `frontdesk/config.py`: `test_frontdesk_config.py` tests IPv4-mapped IPv6 (`[::ffff:1.2.3.4]` rejected, `[::ffff:102:304]` accepted) and trailing hex octets (`0x7f000001`, `0x7f000001.`, `0x`, `example.0x1f` rejected; `0xg`, `0x1.example` accepted).
- `settings.py`: `test_settings.py` tests NUL bytes in both environment variables and TOML files.
- `fetch.py`: `test_fetch.py` tests path encoding, `Location` high-byte encoding, non-ASCII hosts in `Location`, and all `_ENDS_PARAGRAPH` tags.
- `roster.py`: `test_roster.py` tests ASCII-only lowercasing against Kelvin sign and sharp s.
- No new findings.

### Fixture Skeptic
Checked fixtures moved to `tests/conftest.py`, `tests/frontdesk_app.py`, `tests/served.py`, and `tests/test_standin.py`.
- `tests/served.py` puts `SOURCE_TREE` on `PYTHONPATH` and `test_frontdesk_served.py` verifies the served process imports from this tree's `src/`.
- `tests/test_standin.py`: note that `misfits(made, recorded)` checks only extra keys (`made.keys() - recorded.keys()`) and type mismatches, not missing keys (`recorded.keys() - made.keys()`), and indexes `recorded[0]` without checking non-emptiness. Because this is test-helper code (not a source rule under `src/` or `ops/`), it is noted here rather than emitted as a JSON row.
- No new JSON findings.

---

## Discarded (Too Small / Floor)

1. `os.fchmod(file.fileno(), 0o600)` in `ops/public/release.py:87` and `ops/public/undo.py:266`: both tests set `os.umask(0)`, under which `os.open(..., 0o600)` already creates mode `0o600`. Dropping `fchmod` leaves the suite green, but `os.open(..., 0o600)` can never grant group/other bits under any umask anyway (only a restrictive umask like `0o277` would lose owner bits).
2. `tests/test_gateway.py:457` (`test_a_call_log_that_fails_keeps_the_answer`): the `"flush"` parameter does not override `flush()` and runs the same `close()` path as `"close"`. Left out because `gateway._log` only calls `file.write()` and never `flush()`.

---

## Open Questions

1. **Where are the weakest tests?** I think you are mostly wrong about the `release.py`/`undo.py` report-string tests — those are among the strongest tests in this range (exact modes, collision suffixes, signal handlers, closed-terminal subprocesses, and exact `_way_back` lines). The weakest spots are: (a) **durability/fsync ordering** in `undo.py._keep_secret` (`file.flush()` before `os.fsync` and `_sync(secret.parent)` are not asserted), (b) **non-UTF-8 report writing** in `release.py.report` (`errors="backslashreplace"` never exercised with a surrogate), and (c) **one-sided drift checking** in `tests/test_standin.py`'s `misfits()`.
2. **Which whole kind of test is missing here, one not named?** **Crash-consistency / write-ordering tests** that inspect the exact sequence and state at each durability barrier (`flush` with non-zero file size -> `fsync(file)` -> `fsync(parent)` -> overwrite/install).
3. **What does proving each fix by undoing it on a copy hide?** It verifies only that *some* test fails for the whole-fix revert. It hides (a) **line-level omissions** inside a multi-line fix (e.g., removing `_sync(secret.parent)` or `file.flush()` inside `_keep_secret`), (b) **redundant parameters or checks** masked by test setup (e.g., `fchmod(..., 0o600)` under `umask(0)`, or `"flush"` sharing `close()`), and (c) **unexercised input classes** (e.g., lone surrogates in `release.report`).
4. **What did I not read?** I did not read the full unchanged bodies of: `src/aiportal/cli.py` (only diff and lines 420–475), `src/aiportal/db.py` (only diff and lines 290–360), `src/aiportal/backup.py` (only diff and lines 75–155), `src/aiportal/newsroom.py` (diff only), `src/aiportal/chief.py` (diff only), `src/aiportal/settings.py` (diff only), `src/aiportal/frontdesk/app.py` (diff only), `src/aiportal/frontdesk/feed.py` (diff only), `src/aiportal/frontdesk/identity.py` (diff and lines 1–45), `src/aiportal/frontdesk/wsgi.py` (diff only), `tests/newsroom_data.py`, `tests/test_poll.py`, `tests/test_interview.py`, `tests/test_interview_admin.py`, `tests/test_trial.py`, and `tests/test_frontdesk_served.py` (diff only). I did not run the test suite or apply mutations (`evidence: "reasoned"` throughout).

---

## Findings JSON

```json
[
  {
    "seat": "Cascade Analyst",
    "id": "undo-keep-secret-parent-fsync",
    "file": "ops/public/undo.py",
    "line": 270,
    "quoted_line": "    _sync(secret.parent)  # the new name is on the disk before the secret is written over",
    "claim-type": "gap",
    "evidence": "reasoned",
    "missing_test": "test_the_owners_secret_is_kept_before_the_public_one_is_written_over_it asserts that secret.parent's inode is passed to os.fsync after kept's inode and before sudo install runs.",
    "severity": "medium",
    "detail": "Delete `_sync(secret.parent)` on line 270 of ops/public/undo.py; test_undo.py:398 only checks `kept.stat().st_ino in synced`, so the suite stays green."
  },
  {
    "seat": "Cascade Analyst",
    "id": "undo-keep-secret-flush-before-fsync",
    "file": "ops/public/undo.py",
    "line": 268,
    "quoted_line": "        file.flush()",
    "claim-type": "gap",
    "evidence": "reasoned",
    "missing_test": "test_the_owners_secret_is_kept_before_the_public_one_is_written_over_it records os.fstat(descriptor).st_size during os.fsync and asserts it equals len(b\"the owner's own\").",
    "severity": "medium",
    "detail": "Delete `file.flush()` on line 268 of ops/public/undo.py; test_undo.py:386 records only st_ino at fsync time and reads kept.read_bytes() after close flushes the buffer, so the suite stays green."
  },
  {
    "seat": "Protocol Pedant",
    "id": "release-report-surrogate-encoding",
    "file": "ops/public/release.py",
    "line": 86,
    "quoted_line": "        with os.fdopen(descriptor, \"w\", encoding=\"utf-8\", errors=\"backslashreplace\") as file:",
    "claim-type": "gap",
    "evidence": "reasoned",
    "missing_test": "test_a_report_with_a_surrogate_is_written calls release.report with a message containing '\\udcff' and asserts the report file is created with the escaped text.",
    "severity": "medium",
    "detail": "Change `errors=\"backslashreplace\"` to `errors=\"strict\"` on line 86 of ops/public/release.py; test_release.py only passes ASCII strings to report(), so the suite stays green."
  },
  {
    "seat": "Protocol Pedant",
    "id": "server-failed-outside-no-exc",
    "file": "src/aiportal/frontdesk/server.py",
    "line": 23,
    "quoted_line": "        \"request failed outside the application: %s\", \"unknown\" if kind is None else kind.__name__",
    "claim-type": "gap",
    "evidence": "reasoned",
    "missing_test": "test_failed_outside_without_active_exception_logs_unknown calls _failed_outside() outside an except block and asserts it logs 'request failed outside the application: unknown'.",
    "severity": "low",
    "detail": "Replace `\"unknown\" if kind is None else kind.__name__` with `kind.__name__` on line 23 of src/aiportal/frontdesk/server.py; test_cli.py:1221 only invokes _failed_outside during an active RuntimeError, so the suite stays green."
  }
]
```
