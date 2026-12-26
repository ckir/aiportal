# Capstone round 1 review: 6655e32..1af4fc9c89c4928e9d865bfc43b17f41038e0cb5

Full analysis of the committed diff (`src`, `ops`, `tests`, `config`, `pyproject.toml`), organised by seat, followed by the four open questions and the structured JSON findings.

## Seat findings

### Cascade Analyst (`ops/public/release.py`, `ops/public/undo.py`)
- **`ops/public/release.py:275`** (medium, defect): `_warn_of_other_units(places)` writes warnings to `sys.stderr` inside the main `try` block whose `except` catches `(StepFailed, OSError, KeyboardInterrupt)` at line 277. If `sys.stderr` is closed (`BrokenPipeError`, an `OSError`) after the release has already started the front desk (line 259), started the timers (line 262), and received HTTP 200 (line 272), `release()` catches it and reports `failed: comparing the installed units` together with full `_way_back` commands even though the release succeeded.
- **`ops/public/release.py:208`** (low, left out): `print("checking both checkouts and the commit", flush=True)` runs before the `try` at line 207's `except (StepFailed, KeyboardInterrupt)` (which does not catch `OSError`). A closed stdout exits with a raw traceback, though nothing was stopped yet.
- `stop_on_hangup()` ignores `SIGHUP`/`SIGTERM` once triggered so a second hang-up cannot cut `report()` short. `report()` catches `(OSError, ValueError)` on disk-full and closed stderr. `undo.py` keeps the old secret via `_keep_secret()` with `O_CREAT | O_EXCL` + `fchmod(0o600)` + `fsync` before `install` runs; a full disk there stops before overwriting the secret and reports failure.

### State Corruptor (`gateway.py`, `newsroom.py`, `backup.py`)
- **`src/aiportal/backup.py:118`** (medium, defect): `length = os.stat(db_file).st_size` followed by `if length % size:` runs on a live WAL database without holding a checkpoint lock. If another process is mid-checkpoint writing a page when `os.stat` executes, a partial-page length triggers a false `BackupError`. Conversely, truncation on a page boundary passes `% size` (caught only later on the copy).
- `gateway.py:254-306`: `_open_log()` still runs before `_send()`, so an unwritable log costs no call. `except OSError` only swallows when `attempt is not None`, preserving the paid answer and logging `error.strerror` via `_LOGGER.warning`. `httpx.ConnectTimeout` is now properly treated as `unreachable` before `TimeoutException`.
- `newsroom.py:184`: `day` is captured before `_on_duty()` and the chief call, so crossing local midnight does not steal the next day's edition slot. `started_at` and `deadline_at` still reflect when the edition is actually inserted.

### Boundary Smuggler (`fetch.py`, `frontdesk/config.py`)
- No reachable critical/high/medium bypass found in the diff.
- `fetch.py:123` percent-encodes spaces and non-ASCII (`[ \x80-\U0010ffff]`) via `quote()`, leaving control characters for `http.client` to reject.
- `fetch.py:144` converts raw latin-1 high bytes (`[\x80-\xff]`) in `Location` to `%XX` before `urljoin`/`_parse`.
- `fetch.py:170-208`: `_resolve` bounds `getaddrinfo` in a daemon thread joined for `_remaining(deadline)`, all returned addresses are checked with `address_ok` before any `connect()`, and each `connect()` gets `_remaining(deadline) / (len(answers) - tried)`, bounding total connect time to `deadline`. (Repeated timeouts on a hung DNS name can leave abandoned daemon threads, but `fetch.py` is only used by the finished trial today.)
- `frontdesk/config.py:66-90`: `_is_origin` rejects hex last labels (`0x[0-9a-f]*`), enforces `::ffff:{high:x}:{low:x}` for IPv4-mapped IPv6 addresses, and requires canonical `IPv4Address` string form when the last label is all digits.

### Privacy Auditor (`error_text()`, `server.py`, `cli.py`)
- **`src/aiportal/backup.py:90`** (medium, defect): `except (sqlite3.Error, UnicodeDecodeError) as error:` passes `error` to `error_text(error)`. In `src/aiportal/db.py:299`, `error_text()` only checks `isinstance(error, sqlite3.OperationalError) and str(error).startswith("Could not decode to UTF-8 column")`. For `UnicodeDecodeError`, it returns `str(error)` unchanged, which includes the offending byte value and position (unlike `db.py:310-316`, which replaces `UnicodeDecodeError` with a fixed message).
- **`ops/public/undo.py:216`** (medium, defect): `move_back` formats raw `{error}` (`raise StepFailed(f"the copy of {new} failed: {error}") from error`) for `sqlite3.Error`. Because `undo.py` does not call `error_text()`, a `"Could not decode to UTF-8 column ..."` error during `_copy` prints and writes the quoted stored text to stderr and `~/.local/state/aiportal/undo-*.txt`.
- `src/aiportal/frontdesk/server.py:19-33`: `_failed_outside` logs only the exception class name (or `"unknown"`), never the traceback, error text, or reader address.
- `src/aiportal/cli.py:564-566`: `sys.stdout.reconfigure(errors="surrogateescape")` only passes non-UTF-8 path bytes through to stdout instead of raising `UnicodeEncodeError`.
- `src/aiportal/cli.py:624-625`: re-raising `IntegrityError`/`ProgrammingError` prints a standard Python traceback (no local variables).

### Mechanism Gamer (`tests/test_standin.py`, `tests/test_newsroom.py`, `tests/data/about.txt`)
- **`tests/test_standin.py:15`** (medium, defect): `misfits(made, recorded, path="body")` checks only extra keys (`made.keys() - recorded.keys()`) and type mismatches on shared keys. It does not check keys present in `recorded` that `made` omits. A stand-in that drops a field the real gateway sends still passes `test_the_stand_in_sends_nothing_the_real_gateway_did_not`. (Also `g.set_models(recorded_models())` only echoes back what the test passed in.)
- **`tests/test_newsroom.py:1147`** (medium, defect): `BREAKING` for `"an interview attempt has an assignment or an edition"` only runs `"UPDATE attempt SET edition_id = 1 WHERE purpose = 'interview'"`. It never sets `assignment_id`, so dropping `assignment_id IS NOT NULL` from the invariant leaves the test green.
- **`tests/test_frontdesk_pages.py:203`** (low, left out): `text_lines()` strips all HTML tags and attributes inside `<main>`, so broken links or altered heading levels on `/about` still match `tests/data/about.txt`.

### Axiom Breaker (comments, docstrings, README)
- No high-severity contradiction beyond the `backup.py:90` / `db.py:297` mismatch above: `error_text`'s docstring says it hides error text that would quote what is stored, and `backup.py:90` passes `UnicodeDecodeError` to it expecting protection it does not provide.
- `src/aiportal/fetch.py:35` comment says start or end tags of `_ENDS_PARAGRAPH` end an open paragraph as in the HTML standard; in HTML5, end tags of other block elements do not directly close `<p>` in isolation (minor).

## Open questions

1. **Weakest place**: Mostly agree that `release.py`'s error handling is sensitive, though its signal and failure-reporting paths are largely careful. Its two concrete weak spots are `_warn_of_other_units` writing to a closed `stderr` after a successful release (`release.py:275`) and `print()` at line 208 outside the `try` that catches `OSError`. Equally weak elsewhere are `undo.py:216` (raw `sqlite3.Error` bypassing `error_text`) and `backup.py:118` (unsynchronised `os.stat` modulo check).
2. **`backup.py` whole-pages check**: It is a reasonable cheap check for mid-page truncation without false-positiving on uncheckpointed WAL pages (unlike `st_size != page_count * page_size`, which would fail whenever `-wal` holds new pages). What is not named: `os.stat` is not atomic with respect to a concurrent checkpoint (possible false refusal on a live partial write), and whole-page truncation is not caught by `% size` (only later by the copy's `integrity_check` / `page_count * page_size`).
3. **Other errors quoting stored text**: I do not know an exhaustive list for CPython's `sqlite3`/SQLite. Beyond `"Could not decode to UTF-8 column"`, two concrete paths in this codebase are `UnicodeDecodeError` from damaged schema decoding (`db.py:310` redacts it, `backup.py:90` does not—it exposes the offending byte value and position), and `undo.py:216` which does not call `error_text()` at all.
4. **Unwritten live-site changes**:
   - `config/prompts.toml`: `favourite-writing` narrowed from poem/song/prose to a short passage of prose.
   - `config/roster.toml`: `MISTRAL` and `GEMMA` added to `other_names` and `ordinary_words`, and header note updated to reflect three of seven editors depending on OVH.
   - `pyproject.toml`: `httpx` pinned to `>=0.29,<0.30`.
   - `src/aiportal/cli.py`: `newsroom-status` now always prints the `roster on duty by the ready flag:` and `gateway:` lines (even without a usable key); `main()` reconfigures `sys.stdout` with `errors="surrogateescape"`.
   - `src/aiportal/frontdesk/store.py`: `list_matchups` filters `entry` rows to published matchups only.
   - `src/aiportal/frontdesk/identity.py`: newly created cookie secret parent directory gets mode `0o700`.
   - `src/aiportal/gateway.py`: `httpx.ConnectTimeout` is now classified as `unreachable` rather than `timeout`.
