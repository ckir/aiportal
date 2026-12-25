# Front Desk (plan F, 3 of 5) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A web application, run on this machine only, that shows the newsroom's published matchups, takes blind votes under the design's rules, and shows a ranking and model profiles.

**Architecture:** A Flask application in `src/aiportal/frontdesk/` opens the newsroom's SQLite file (schema version 2) once per request. Pure modules hold the rules (identity and tokens, the rating); one module holds every SQL statement the front desk runs; the application module only wires requests to them. The newsroom stays the only program that creates or upgrades the database.

**Tech Stack:** Python 3.14, `uv`, Flask 3.1 with Jinja2 and itsdangerous (both come with Flask), the standard `sqlite3`, `ipaddress`, `secrets`, `hashlib` and `xml.etree` modules, pytest.

**Spec:** `docs/superpowers/specs/2026-12-22-aiportal-design.md`, sections 6.1, 6.7, 6.8, 6.9, 6.10, 6.11 and 7.

## Scope

In: matchups, blind voting and skipping, the reveal rule, the ranking, model profiles with reliability, Home, Arena, Matchup, Models, Model profile, About, the RSS feed, the `aiportal frontdesk` command.

Out, with the plan that owns it:

- News articles and the "appreciate" reaction: plan N2.
- Caddy, the local socket, the forged-address test, system services, backups, going public, daily page totals and the count of returning readers, withdrawing an entry (and with it the feed's "ended without a result"): plan D.

## Decisions made here (owner confirmed 2026-12-25 unless marked)

- Flask with Jinja2. Flask has no form token of its own; this plan writes one with itsdangerous.
- Rating: Bradley-Terry with a ridge prior, fitted over all counted votes. `min_votes_per_matchup = 5`, `min_matchups_for_rating = 3`, `rating_prior = 1.0`. These are starting guesses, not calibrated.
- One `reaction` table for votes and skips. One database file, two writers, short `BEGIN IMMEDIATE` transactions, a 5 second wait.
- Only `open_db` (the newsroom's opener) creates or upgrades the schema. The front desk refuses a missing, empty or other-version file.
- No cookie before a reader acts, so the column order is shuffled afresh on each view until the reader votes or skips, then fixed.
- The newsroom creates each matchup's salt when it publishes.
- **[builder]** Models are ranked and profiled by `editor_id`, not by family: a family's model changes when the roster is re-picked, and the design speaks of a model's reputation.
- **[builder]** Only the IPv4 range width is a setting (`vote_range_v4_bits = 24`). The design names an IPv6 width too, but a reaction over IPv6 is refused (6.7), so that setting would have no reader.
- **[builder]** The form token is bound to the matchup, the shown order, the reader's network-range digest and its time of issue. A token another site obtained for itself therefore does not work in a visitor's browser. A reader who changes network between viewing and voting is asked to reload.
- **[builder]** The front desk ships no script. The design allows script "only to make voting smoother"; nothing here needs it.
- **[builder]** The rate limit is kept in memory, so the front desk must run as one process. Plan D must keep that or replace the limiter.

## Global Constraints

- Python `>=3.14`; run everything through `uv`. Test command: `uv run pytest -q`. The suite has 623 tests before this plan; every task ends with the whole suite passing.
- New runtime dependency: `flask` only. No other package is added.
- Never use ports 3000 or 3001. The front desk's default is `127.0.0.1:31420`.
- No test and no implementer calls the real gateway (`127.0.0.1:31415`) or touches `~/.local/share/aiportal/` or `~/.config/aiportal/`. Tests use `tmp_path`.
- **The live database must stay at schema version 1 until the owner says otherwise.** A timer runs the newsroom from a frozen checkout that knows version 1 only; upgrading the live file would stop it. Nothing in Tasks 1 to 7 opens the live file. Task 8 works on a copy. From Task 1 on, this branch's `aiportal newsroom-status` refuses the live file (it knows version 2); the live status is read with the frozen checkout's own command, `~/.local/share/aiportal-runtime/newsroom/.venv/bin/aiportal newsroom-status`. Never run `aiportal newsroom-run` or `aiportal db-upgrade` from this branch without `AIPORTAL_DB_FILE` pointing at a scratch file; for `db-upgrade` also point `AIPORTAL_DATA_DIR` at the scratch directory, because the command takes the newsroom's lock there.
- Times are stored with `aiportal.db.to_db` and read with `from_db`; never another format.
- Every page states that the content is written by AI models (6.10). Exact text: `Everything on this site is written by AI models.`
- No response to a `GET` sets a cookie. The reader cookie is set only when a vote or skip is recorded (6.11).
- An address is never stored or logged; only `range_digest` is stored (6.9).
- Model-written text reaches a page only through Jinja2 autoescaping. No `|safe`, no `Markup` on model text.
- Follow the repository's style: module docstring, small functions, comments only for a constraint the code cannot show. Plain English in every message a reader or operator sees.
- Commit after each task; never push.

## Review Focus

1. Two reactions for one matchup arriving together from one network range, or from one reader: exactly one is counted, none is lost, no error page. Pinned in Task 4 (`test_twenty_readers_of_one_range_at_once_give_one_counted_vote`, `test_one_reader_twice_at_once_gives_one_row`).
2. A vote arriving at the closing instant: refused at `now == voting_closes_at`, accepted one microsecond before. Pinned in Task 4 (`test_a_vote_at_the_closing_instant_is_refused`).
3. An entry whose text holds markup (`<script>`, `&`, a quote): shown as text on the matchup page, the profile and in the feed. Pinned in Tasks 6 and 7 (`test_model_text_is_escaped`, `test_feed_escapes_text`).
4. The database is missing, locked or unwritable while a reader votes: the reader is told the vote was not saved, with status 503, and reading still works. Pinned in Task 6 (`test_a_vote_that_cannot_be_saved_tells_the_reader`).
5. A tampered, expired or wrong-matchup form token, and a tampered reader cookie: the reaction is refused with status 400, nothing is written, no cookie is set; a bad cookie is treated as no cookie. Pinned in Tasks 3 and 6.

## File Structure

| File | Responsibility |
|---|---|
| `src/aiportal/db.py` (modify) | schema version 2, the 1-to-2 upgrade, the retrying opener, `open_db_frontdesk` |
| `src/aiportal/newsroom_config.py`, `newsroom.py` (modify) | `vote_range_v4_bits`; the salt written at publication |
| `src/aiportal/settings.py` (modify) | paths of the front desk's settings file and the cookie secret |
| `src/aiportal/frontdesk/__init__.py` | empty |
| `src/aiportal/frontdesk/config.py` | `FrontDeskConfig`, `load_frontdesk_config` |
| `src/aiportal/frontdesk/identity.py` | the cookie secret file, range digest, reader cookie, form token |
| `src/aiportal/frontdesk/store.py` | every SQL statement the front desk runs |
| `src/aiportal/frontdesk/rating.py` | the rating fit and the standings; no database, no clock |
| `src/aiportal/frontdesk/app.py` | `create_app`, routes, the reveal rule, the rate limiter, headers |
| `src/aiportal/frontdesk/feed.py` | the RSS document |
| `src/aiportal/frontdesk/templates/*.html`, `static/site.css` | pages |
| `config/frontdesk.toml` | the front desk's settings |
| `tests/test_frontdesk_*.py`, `tests/frontdesk_data.py` | tests and their shared database builder |

---

### Task 1: Schema version 2 and the openers

**Files:**
- Modify: `src/aiportal/db.py`, `src/aiportal/cli.py`, `tests/test_db.py`, `tests/test_cli.py`, `tests/test_newsroom.py`, `TODO.md`

**Interfaces:**
- Produces: `SCHEMA_VERSION == 2`; `open_db(path: Path) -> sqlite3.Connection` (creates version 2, upgrades version 1); `open_db_frontdesk(path: Path) -> sqlite3.Connection`; `open_db_readonly` unchanged in behaviour; command `aiportal db-upgrade`.

**What version 2 adds.** A new file gets all of it from `_SCHEMA`; a version 1 file gets it from one upgrade script, in one `BEGIN IMMEDIATE ... COMMIT` that ends with `PRAGMA user_version = 2`. The statements, exactly:

```sql
CREATE UNIQUE INDEX entry_matchup_family ON entry (matchup_id, family);
CREATE UNIQUE INDEX entry_matchup_id ON entry (matchup_id, id);
ALTER TABLE matchup ADD COLUMN range_salt TEXT;
ALTER TABLE matchup ADD COLUMN range_v4_bits INTEGER;
UPDATE matchup SET range_salt = lower(hex(randomblob(16))), range_v4_bits = 24 WHERE state = 'published';
CREATE TABLE reaction (
    id INTEGER PRIMARY KEY,
    matchup_id INTEGER NOT NULL REFERENCES matchup,
    reader_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('vote', 'skip')),
    entry_id INTEGER,
    range_digest TEXT NOT NULL,
    counted INTEGER NOT NULL CHECK (counted IN (0, 1)),
    entry_order TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK ((kind = 'vote') = (entry_id IS NOT NULL)),
    FOREIGN KEY (matchup_id, entry_id) REFERENCES entry (matchup_id, id)
);
CREATE UNIQUE INDEX reaction_matchup_reader ON reaction (matchup_id, reader_id);
CREATE UNIQUE INDEX reaction_counted_range ON reaction (matchup_id, range_digest) WHERE counted = 1;
```

In `_SCHEMA` the two `matchup` columns are written inside `CREATE TABLE matchup` (after `voting_closes_at`, same types), the `UPDATE` is left out, and every `CREATE` carries `IF NOT EXISTS` like its neighbours. `entry_order` is the entry ids in the order shown, joined by commas, for example `12,10,11`.

**Opener rules.**

- `open_db`: `PRAGMA busy_timeout = 5000` is the first statement, before anything is read. Everything up to and including the schema or upgrade script is retried while SQLite answers `database is locked`, for at most 5 seconds, sleeping 0.05 seconds between tries; any other error, or the same one after 5 seconds, is raised. Measured on this machine: eight simultaneous first opens fail 3 times in 60 rounds today and 0 in 60 with this rule.
- `open_db` on a version 1 file runs the upgrade. Two programs may both see version 1 and both start it, so the upgrade reads `PRAGMA user_version` again as its first step inside its `BEGIN IMMEDIATE` transaction and does nothing when it is already 2 (run the statements one by one inside `transaction()`; a script cannot branch). If it fails (two entries of one family in a matchup, for example) the file stays at version 1 and `DatabaseError(f"database {path} cannot be moved to schema version 2: {error}")` is raised.
- Any version other than 0-and-empty, 1 or 2 is refused with the existing message, which now ends `this program knows 2`.
- `open_db_readonly` refuses version 1 with that same message. It never upgrades.
- `open_db_frontdesk(path)`: opens for reading and writing without creating (`mode=rw` URI). Sets `busy_timeout = 5000`, `foreign_keys = ON`, `row_factory = sqlite3.Row`. Raises `DatabaseError(f"database {path} does not exist; the newsroom creates it")` for a missing file, and the existing version message for an empty file or any version but 2. It never creates, upgrades or changes the journal mode.
- `aiportal db-upgrade`: opens `settings.db_file` with `open_db`, prints `database <path> is at schema version 2`, exits 0. It takes the newsroom's lock (`<data_dir>/newsroom.lock`) without waiting and refuses while a run holds it: a run of older code could otherwise publish into the upgraded file.

- [ ] **Step 1: Write the failing tests** in `tests/test_db.py`. Change the three existing expectations of version 1 (`test_new_file_gets_schema_and_wal` asserts `== SCHEMA_VERSION == 2` and that `reaction` is among the tables; the two "unknown version" tests set `user_version = 3`). In `tests/test_cli.py` the wrong-version test sets 3 and expects `...has schema version 3; this program knows 2`. Add a module-level helper `version_1_file(path)` that builds a version 1 database by executing the version 1 schema text, kept verbatim in the test file as `_SCHEMA_V1` (copy today's `_SCHEMA` from `src/aiportal/db.py` before editing it). Add:

```python
def test_a_version_1_file_is_upgraded_and_keeps_its_rows(tmp_path):
    path = tmp_path / "a.db"
    version_1_file(path)  # holds one published matchup with two entries, one open matchup
    with closing(open_db(path)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 2
        salts = connection.execute("SELECT state, range_salt, range_v4_bits FROM matchup ORDER BY id").fetchall()
        assert [tuple(row) for row in salts][1] == ("open", None, None)
        assert salts[0]["state"] == "published" and len(salts[0]["range_salt"]) == 32
        assert salts[0]["range_v4_bits"] == 24
        assert count(connection, "entry") == 2

def test_an_upgrade_that_cannot_finish_leaves_version_1(tmp_path):
    path = tmp_path / "a.db"
    version_1_file(path, same_family_twice=True)
    with pytest.raises(DatabaseError, match="cannot be moved to schema version 2"):
        open_db(path)
    with closing(sqlite3.connect(path)) as raw:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 1
        assert raw.execute("SELECT count(*) FROM sqlite_master WHERE name = 'reaction'").fetchone()[0] == 0

def test_eight_first_opens_at_once_all_succeed(tmp_path):
    for round_number in range(20):
        path, errors = tmp_path / f"{round_number}.db", []
        def opener():
            try:
                open_db(path).close()
            except Exception as error:  # the test reports whatever it was
                errors.append(repr(error))
        threads = [threading.Thread(target=opener) for _ in range(8)]
        for thread in threads: thread.start()
        for thread in threads: thread.join()
        assert errors == []

def test_eight_upgrades_at_once_all_succeed(tmp_path): ...               # as above on a version 1 file, 20 rounds: no error, version 2
def test_two_entries_of_one_family_in_a_matchup_are_refused(c): ...      # sqlite3.IntegrityError
def test_a_vote_must_name_an_entry_of_its_own_matchup(c): ...           # IntegrityError: FOREIGN KEY
def test_a_vote_needs_an_entry_and_a_skip_must_have_none(c): ...        # IntegrityError: CHECK, both ways
def test_one_reaction_per_reader_per_matchup(c): ...                    # IntegrityError
def test_one_counted_reaction_per_range_per_matchup(c): ...             # second counted=1 refused, counted=0 accepted
def test_frontdesk_open_refuses_a_missing_file(tmp_path): ...           # DatabaseError "does not exist", no file created
def test_frontdesk_open_refuses_version_1_and_an_empty_file(tmp_path): ...
def test_frontdesk_open_can_write_and_enforces_foreign_keys(tmp_path): ...
def test_readonly_open_refuses_version_1(tmp_path): ...
```

Two existing tests in `tests/test_newsroom.py` put two entries of one family into a matchup by hand, which the new index refuses. Delete `test_two_entries_of_one_family_are_not_published`: the database now keeps that rule, `test_two_entries_of_one_family_in_a_matchup_are_refused` pins it, and `settle` keeps its `count(DISTINCT family)` unchanged. Change `test_fixture_invariants_catch_a_bad_database` to insert one entry instead of two, expect `match="fewer than two entries"`, and mend the fixture afterwards by setting the matchup back to `returned` in place of the `UPDATE entry SET family` line.

In `tests/test_cli.py` add `test_db_upgrade_moves_a_version_1_file` (exit 0, the printed line, version 2 afterwards) using `AIPORTAL_DB_FILE` as the neighbouring tests do.

- [ ] **Step 2: Run** `uv run pytest -q tests/test_db.py tests/test_cli.py`. Expected: the new and changed tests fail (no `open_db_frontdesk`, version is 1).
- [ ] **Step 3: Implement** the rules above in `src/aiportal/db.py` and the `db-upgrade` command in `src/aiportal/cli.py` (a parser line and a branch beside `newsroom-status`).
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass, 0 failed.
- [ ] **Step 5:** In `TODO.md` delete the entry that begins "First open of a brand-new database file can fail" and the entry that begins "`entry` has no database-level unique". Commit: `Move the database to schema version 2: reactions, the family rule, a retrying opener`.

### Task 2: The newsroom writes the salt at publication

**Files:**
- Modify: `src/aiportal/newsroom_config.py`, `src/aiportal/newsroom.py`, `config/newsroom.toml`, `tests/data/newsroom.toml`, `tests/test_newsroom_config.py`, `tests/test_newsroom.py`

**Interfaces:**
- Consumes: the `range_salt` and `range_v4_bits` columns of Task 1.
- Produces: `NewsroomConfig.vote_range_v4_bits: int` (declared after `voting_hours`); every matchup in state `published` has a 32-character lowercase hex `range_salt` and its `range_v4_bits`.

- [ ] **Step 1: Write the failing tests.** In `tests/test_newsroom_config.py`: the shipped and frozen files load with `vote_range_v4_bits == 24`; values `7` and `33` are refused with `vote_range_v4_bits must be between 8 and 32`. In `tests/test_newsroom.py`, make the existing helper `add_matchup` write `range_salt = 's' * 32` and `range_v4_bits = 24` when `state == "published"` (it inserts published matchups by hand, and the fixture checks the invariants after every test), and add to `check_invariants` the problem `"a published matchup has no salt"` (`SELECT id FROM matchup WHERE state = 'published' AND (range_salt IS NULL OR range_v4_bits IS NULL)`), and add:

```python
def test_a_published_matchup_gets_its_own_salt(newsroom, g):
    # publish two editions on two days with the file's existing helpers
    salts = [row["range_salt"] for row in rows(newsroom, "SELECT range_salt FROM matchup ORDER BY id")]
    assert len(salts) == 2 and salts[0] != salts[1]
    assert all(re.fullmatch(r"[0-9a-f]{32}", salt) for salt in salts)
    assert one(newsroom, "SELECT DISTINCT range_v4_bits AS bits FROM matchup")["bits"] == 24

def test_a_returned_matchup_has_no_salt(newsroom, g): ...   # range_salt IS NULL
```

- [ ] **Step 2: Run** `uv run pytest -q tests/test_newsroom.py tests/test_newsroom_config.py`. Expected: FAIL (unknown key, no salt).
- [ ] **Step 3: Implement.** Add `vote_range_v4_bits = 24` to both TOML files with the comment `# how much of a reader's IPv4 address makes one "network" for voting (design 6.7)`. In `settle` (`src/aiportal/newsroom.py`), the `UPDATE matchup SET state = ?, published_at = ?, voting_closes_at = ?` statement also sets `range_salt = ?` to `secrets.token_hex(16)` and `range_v4_bits = ?` to the setting.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit:** `Give each published matchup its vote salt and range width`.

### Task 3: Front desk settings, the cookie secret, digests and tokens

**Files:**
- Create: `src/aiportal/frontdesk/__init__.py` (empty), `src/aiportal/frontdesk/config.py`, `src/aiportal/frontdesk/identity.py`, `config/frontdesk.toml`, `tests/test_frontdesk_identity.py`, `tests/test_frontdesk_config.py`
- Modify: `pyproject.toml` and `uv.lock` (run `uv add flask`), `src/aiportal/settings.py`, `tests/test_settings.py`

**Interfaces:**
- Produces:

```python
# settings.py: two more fields on Settings
frontdesk_file: Path        # AIPORTAL_FRONTDESK_FILE, default <repository>/config/frontdesk.toml
cookie_secret_file: Path    # AIPORTAL_COOKIE_SECRET_FILE, default ~/.config/aiportal/cookie.secret

# frontdesk/config.py
@dataclass(frozen=True)
class FrontDeskConfig:
    host: str
    port: int
    site_url: str                # no trailing slash; used in feed links and the Origin check
    min_votes_per_matchup: int
    min_matchups_for_rating: int
    rating_prior: float
    reactions_per_minute: int
    form_token_hours: int
    cookie_secure: bool
def load_frontdesk_config(path: Path) -> FrontDeskConfig    # raises newsroom_config.ConfigError

# frontdesk/identity.py
def load_or_create_secret(path: Path) -> str
def new_reader_id() -> str                                   # secrets.token_hex(16)
def range_digest(address: str, salt: str, v4_bits: int) -> str | None
@dataclass(frozen=True)
class FormToken:
    matchup_id: int
    order: tuple[int, ...]
    digest: str
    reader: str                # the reader id this form will use when the browser has no cookie yet
class Signer:
    def __init__(self, secret: str) -> None
    def reader_cookie(self, reader_id: str) -> str
    def read_reader(self, cookie: str | None) -> str | None
    def form_token(self, token: FormToken, now: datetime) -> str
    def read_form_token(self, text: str | None, now: datetime, max_age: timedelta) -> FormToken | None
```

**Rules.**

- `config/frontdesk.toml`, exactly these keys and values: `host = "127.0.0.1"`, `port = 31420`, `site_url = "http://127.0.0.1:31420"`, `min_votes_per_matchup = 5`, `min_matchups_for_rating = 3`, `rating_prior = 1.0`, `reactions_per_minute = 10`, `form_token_hours = 12`, `cookie_secure = false`. One comment line above each, in the style of `config/newsroom.toml`.
- `load_frontdesk_config` refuses, with `ConfigError(f"{path}: {key} {problem}")`: a missing key (`is missing`), an unknown key (`is not a known key`), a whole-number setting that is not an `int` of 1 or more (`must be a whole number, 1 or more`; a `bool` is not an `int`), `port` 3000 or 3001 or outside 1024 to 65535 (`must be between 1024 and 65535, and not 3000 or 3001`), `rating_prior` not a finite number of 0.000001 or more (`must be a number from 0.000001 up`; smaller values make the rating's arithmetic fail), `cookie_secure` not a `bool` (`must be true or false`), `site_url` not starting `http://` or `https://` or ending with `/` (`must start with http:// or https:// and have no trailing slash`), `host` not a non-empty string (`must be a string`).
- `load_or_create_secret`: when the file is missing, create its directory and the file with mode `0o600` using `os.open(..., O_WRONLY | O_CREAT | O_EXCL, 0o600)` and write `secrets.token_urlsafe(48)`. Then read it with `settings.read_gateway_key(path)`, which already refuses a file readable by others, an empty file and odd characters; its `SettingsError` passes through unchanged.
- `range_digest`: parse with `ipaddress.ip_address`. An IPv6 address that is IPv4-mapped (`::ffff:203.0.113.7`) is treated as that IPv4 address. Any other IPv6 address, and text that is not an address, returns `None`. Otherwise the result is `hashlib.sha256(f"{salt}:{network}".encode()).hexdigest()`, where `network` is the address with all but the first `v4_bits` bits cleared, as text (`203.0.113.0` for `203.0.113.7` at 24 bits).
- `Signer` uses `itsdangerous.URLSafeSerializer(secret, salt="reader")` and `(secret, salt="form")`. The form payload is `{"m": matchup_id, "o": list(order), "d": digest, "r": reader, "t": to_db(now)}`. `read_form_token` returns `None` for missing text, a bad signature, a payload of another shape, a token issued in the future, or one older than `max_age`. `read_reader` returns `None` for a missing or bad cookie, or a payload that is not 32 lowercase hex characters.

- [ ] **Step 1: Write the failing tests.**

```python
# tests/test_frontdesk_identity.py
NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)

def flip(text):
    """`text` with its middle character changed. Not the last two: base64 leaves spare bits there,
    and about one such change in a thousand still verifies (measured)."""
    middle = len(text) // 2
    return text[:middle] + ("A" if text[middle] != "A" else "B") + text[middle + 1:]

TOKEN = FormToken(matchup_id=7, order=(12, 10, 11), digest="d" * 64, reader="b" * 32)

def test_one_range_gives_one_digest():
    assert range_digest("203.0.113.7", "salt", 24) == range_digest("203.0.113.250", "salt", 24)
    assert range_digest("203.0.113.7", "salt", 24) != range_digest("203.0.114.7", "salt", 24)
    assert range_digest("203.0.113.7", "salt", 24) != range_digest("203.0.113.7", "other", 24)
    assert range_digest("203.0.113.7", "salt", 24) == hashlib.sha256(b"salt:203.0.113.0").hexdigest()
    assert range_digest("203.0.113.7", "salt", 16) == hashlib.sha256(b"salt:203.0.0.0").hexdigest()

@pytest.mark.parametrize("address", ["2001:db8::1", "::1", "not an address", "", "203.0.113.7:80"])
def test_no_digest_without_an_ipv4_address(address):
    assert range_digest(address, "salt", 24) is None

def test_a_mapped_ipv4_address_counts_as_ipv4():
    assert range_digest("::ffff:203.0.113.7", "salt", 24) == range_digest("203.0.113.9", "salt", 24)

def test_form_token_round_trip_and_its_refusals():
    signer = Signer("secret-one")
    text = signer.form_token(TOKEN, NOW)
    twelve = timedelta(hours=12)
    assert signer.read_form_token(text, NOW + timedelta(hours=11, minutes=59), twelve) == TOKEN
    assert signer.read_form_token(text, NOW + timedelta(hours=12, seconds=1), twelve) is None
    assert signer.read_form_token(text, NOW - timedelta(seconds=1), twelve) is None
    assert signer.read_form_token(flip(text), NOW, twelve) is None
    assert signer.read_form_token(None, NOW, twelve) is None
    assert Signer("secret-two").read_form_token(text, NOW, twelve) is None
    assert signer.read_form_token(signer.reader_cookie("a" * 32), NOW, twelve) is None   # a cookie is not a token

def test_reader_cookie_round_trip_and_its_refusals():
    signer = Signer("secret-one")
    reader = new_reader_id()
    assert re.fullmatch(r"[0-9a-f]{32}", reader)
    assert signer.read_reader(signer.reader_cookie(reader)) == reader
    for bad in (None, "", "garbage", flip(signer.reader_cookie(reader)), signer.form_token(TOKEN, NOW)):
        assert signer.read_reader(bad) is None
    assert Signer("secret-two").read_reader(signer.reader_cookie(reader)) is None

def test_secret_file_is_created_private_and_reused(tmp_path):
    path = tmp_path / "conf" / "cookie.secret"
    first = load_or_create_secret(path)
    assert len(first) >= 48 and path.stat().st_mode & 0o777 == 0o600
    assert load_or_create_secret(path) == first

def test_secret_file_readable_by_others_is_refused(tmp_path): ...   # chmod 644 -> SettingsError
```

`tests/test_frontdesk_config.py`: the shipped file loads to the nine values above; one parametrised test per refusal listed in the rules (each asserts the message's key and problem). `tests/test_settings.py`: extend the two existing parametrised tests with `("frontdesk_file", "frontdesk.toml")` and `("frontdesk_file", "AIPORTAL_FRONTDESK_FILE")`, and add a test that `cookie_secret_file` defaults to `~/.config/aiportal/cookie.secret` expanded and follows `AIPORTAL_COOKIE_SECRET_FILE`.

- [ ] **Step 2: Run** `uv run pytest -q tests/test_frontdesk_identity.py tests/test_frontdesk_config.py tests/test_settings.py`. Expected: FAIL (modules missing).
- [ ] **Step 3: Implement.** `uv add flask`, then the three modules and the settings fields.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit:** `Add the front desk's settings, cookie secret, range digest and signed tokens`.

### Task 4: The store - saving a reaction, reading matchups

**Files:**
- Create: `src/aiportal/frontdesk/store.py`, `tests/frontdesk_data.py`, `tests/test_frontdesk_store.py`

**Interfaces:**
- Consumes: `open_db`, `open_db_frontdesk`, `transaction`, `to_db`, `from_db` from `aiportal.db`.
- Produces:

```python
Outcome = Literal["counted", "not_counted", "already", "closed", "unknown"]

@dataclass(frozen=True)
class EntryView:
    id: int
    editor_id: str
    family: str
    text: str
    votes: int                 # counted votes; the caller decides whether to show them

@dataclass(frozen=True)
class ReactionView:
    kind: Literal["vote", "skip"]
    entry_id: int | None
    counted: bool
    order: tuple[int, ...]

@dataclass(frozen=True)
class MatchupView:
    id: int
    prompt_text: str
    published_at: datetime
    voting_closes_at: datetime
    range_salt: str
    range_v4_bits: int
    entries: tuple[EntryView, ...]      # by entry id
    reaction: ReactionView | None       # this reader's, when a reader id was given

def record_reaction(db, *, matchup_id: int, reader_id: str, kind: Literal["vote", "skip"],
                    entry_id: int | None, range_digest: str, entry_order: tuple[int, ...],
                    now: datetime) -> Outcome
def load_matchup(db, matchup_id: int, reader_id: str | None) -> MatchupView | None   # published only
def list_matchups(db) -> list[MatchupView]          # published only, newest first, reaction None, every entry's text ""
def closed_entries_of(db, editor_id: str, now: datetime) -> list[tuple[int, str, datetime, str]]
    # this model's entries in closed matchups, newest first: (matchup id, prompt text, published_at, entry text)
def attempts_by_editor(db, now: datetime) -> dict[str, tuple[int, int]]   # editor_id -> (accepted, asked)
```

**Rules.**

- `record_reaction` runs inside `transaction(db)` and saves with this one statement, so the closing comparison and the one-per-reader and one-per-range rules are decided in the database (6.7). Measured: 20 threads of one range give 20 rows with exactly one counted.

```sql
INSERT INTO reaction (matchup_id, reader_id, kind, entry_id, range_digest, counted, entry_order, created_at)
SELECT matchup.id, :reader, :kind, :entry, :digest,
       NOT EXISTS (SELECT 1 FROM reaction WHERE matchup_id = matchup.id AND range_digest = :digest AND counted = 1),
       :order, :now
FROM matchup
WHERE matchup.id = :matchup AND matchup.state = 'published' AND :now < matchup.voting_closes_at
  AND NOT EXISTS (SELECT 1 FROM reaction WHERE matchup_id = matchup.id AND reader_id = :reader)
```

- When a row was inserted the outcome is `counted` or `not_counted`, read from the new row. When none was: `unknown` if no published matchup has that id, else `already` if this reader has a reaction, else `closed`. An `sqlite3.IntegrityError` (an entry of another matchup, a vote without an entry) is `unknown` and writes nothing. Any other `sqlite3.Error` is raised to the caller.
- A skip uses up its range's counted reaction exactly as a vote does (6.7).
- `list_matchups` does not read the `text` column: the lists, the ranking and the feed never show an entry's text, and reading every text ever published on every page view would grow without bound. Only `load_matchup` (one matchup) and `closed_entries_of` (one model) read text.
- `attempts_by_editor` counts rows of `attempt` with `purpose = 'answer'`, `outcome IS NOT NULL`, `outcome != 'unreachable'`, whose assignment's state is not `cancelled`, and whose matchup is `returned`, or `published` with `voting_closes_at <= now` (6.7: nothing about an open matchup moves a profile figure). `accepted` is the number of those with `accepted = 1`.
- `tests/frontdesk_data.py` is the shared builder for this and later test files. It writes rows directly with SQL through `open_db` (no newsroom, no gateway):

```python
T0 = datetime(2026, 12, 25, 6, 0, tzinfo=UTC)
def add_matchup(db, *, editors: Sequence[str] = ("alpha-1", "beta-2", "gamma-3"), published_at: datetime = T0,
                voting_hours: int = 24, texts: Sequence[str] | None = None, state: str = "published",
                prompt: str = "What would you change?") -> int:
    """One edition, matchup, and a delivered assignment, an accepted answer attempt and an entry per
    editor; family is the editor id's part before the dash, capitalised. Returns the matchup id.
    Each call uses the next day for its edition. Salt "s" * 32, 24 bits."""
def add_votes(db, matchup_id: int, votes: Mapping[str, int], *, at: datetime | None = None) -> None:
    """`votes[editor_id]` counted votes, each from its own reader and its own range digest."""
def entry_ids(db, matchup_id: int) -> dict[str, int]: ...     # editor_id -> entry id
```

- [ ] **Step 1: Write the failing tests** in `tests/test_frontdesk_store.py`, with a fixture `db` that opens `tmp_path / "a.db"` with `open_db`, and `OPEN = T0 + timedelta(hours=1)`:

```python
def vote(db, matchup, reader, entry, digest, now=OPEN, kind="vote"):
    return record_reaction(db, matchup_id=matchup, reader_id=reader, kind=kind, entry_id=entry,
                           range_digest=digest, entry_order=(3, 1, 2), now=now)

def test_first_vote_of_a_range_is_counted_and_the_second_is_not(db):
    m = add_matchup(db); e = entry_ids(db, m)
    assert vote(db, m, "r1", e["alpha-1"], "range-a") == "counted"
    assert vote(db, m, "r2", e["beta-2"], "range-a") == "not_counted"
    assert vote(db, m, "r3", e["beta-2"], "range-b") == "counted"
    assert {x.editor_id: x.votes for x in load_matchup(db, m, None).entries} == {"alpha-1": 1, "beta-2": 1, "gamma-3": 0}

def test_a_reader_reacts_once(db):                    # vote then vote, and skip then vote: "already", one row
def test_a_skip_uses_up_the_range(db):                # skip "counted"; a later vote of that range "not_counted", votes all 0
def test_a_vote_at_the_closing_instant_is_refused(db):
    m = add_matchup(db); e = entry_ids(db, m); closes = T0 + timedelta(hours=24)
    assert vote(db, m, "r1", e["alpha-1"], "a", now=closes) == "closed"
    assert vote(db, m, "r1", e["alpha-1"], "a", now=closes - timedelta(microseconds=1)) == "counted"
def test_unknown_or_unpublished_matchup(db):          # id 99, and state "open": "unknown", no row
def test_an_entry_of_another_matchup_is_unknown(db):  # "unknown", no row
def test_the_reader_s_reaction_and_order_come_back(db):
    # load_matchup(db, m, "r1").reaction == ReactionView("vote", e["alpha-1"], True, (3, 1, 2)); for "r9" it is None
def test_twenty_readers_of_one_range_at_once_give_one_counted_vote(db, tmp_path):
    # 20 threads, each its own open_db_frontdesk connection and reader id, one digest
    # afterwards: 20 rows, sum(counted) == 1, no thread raised
def test_one_reader_twice_at_once_gives_one_row(db, tmp_path):
    # 2 threads, one reader id, started together behind a threading.Barrier; outcomes sorted == ["already", "counted"]
def test_list_matchups_is_newest_first_and_leaves_out_unpublished(db): ...   # and every entry's text is ""
def test_closed_entries_of_one_model(db): ...   # two closed and one open matchup: the two closed, newest first, with their texts
def test_attempts_count_only_closed_matchups_and_reachable_calls(db):
    # matchup A closed with alpha accepted, beta one refused attempt then accepted, gamma one 'unreachable'
    # attempt then accepted; a fourth editor "delta-4" has a cancelled assignment in A (slot 4) with one
    # refused attempt and no entry; matchup B still open with all three accepted
    # at now = T0 + 25h: {"alpha-1": (1, 1), "beta-2": (1, 2), "gamma-3": (1, 1)}   (no key for delta-4)
```

- [ ] **Step 2: Run** `uv run pytest -q tests/test_frontdesk_store.py`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `store.py` and `tests/frontdesk_data.py`.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit:** `Add the front desk's store: one statement saves a reaction under the vote rules`.

### Task 5: The rating and the standings

**Files:**
- Create: `src/aiportal/frontdesk/rating.py`, `tests/test_frontdesk_rating.py`

**Interfaces:**
- Consumes: nothing from the database; the caller passes plain data.
- Produces:

```python
Result = Mapping[str, int]     # one closed matchup: editor_id -> counted votes, every entry present

@dataclass(frozen=True)
class Standing:
    editor_id: str
    rating: int | None         # None: fewer than min_matchups qualifying matchups
    matchups: int              # qualifying matchups this model was in
    won: int                   # of those, with strictly the most counted votes
    pair_wins: int             # counted votes for it, once per other entry in the matchup
    pair_losses: int           # counted votes for each other entry in its matchups

def fit(wins: Mapping[tuple[str, str], int], prior: float) -> dict[str, float]
def standings(results: Sequence[Result], *, min_votes: int, min_matchups: int, prior: float) -> list[Standing]
```

**Rules.**

- A result qualifies when its counted votes total `min_votes` or more. Only qualifying results are used, for every figure.
- In a qualifying result each vote for entry `a` is one win of `a` over every other entry of that matchup (6.8).
- `fit` maximises `sum over pairs of wins[a, b] * log(sigmoid(theta[a] - theta[b])) - prior / 2 * sum(theta ** 2)`. With `prior > 0` this has exactly one maximum, and `fit` must reach it: at the returned `theta` every model's gradient, `sum over b of (wins[a, b] - games[a, b] * sigmoid(theta[a] - theta[b])) - prior * theta[a]`, is below `1e-9` in absolute value. The method is Newton's, on all models at once, so that it is reproducible and fast whatever the shape of the data:
  1. Start with every `theta` at 0, models in sorted order.
  2. Compute the gradient `g` and the matrix `H` with `H[a][a] = prior + sum over b of c[a, b]` and `H[a][b] = -c[a, b]`, where `c[a, b] = games[a, b] * p * (1 - p)` and `p = sigmoid(theta[a] - theta[b])`.
  3. Stop when the largest `abs(g)` is below `1e-9`, or after 100 rounds.
  4. Solve `H d = g` by Gaussian elimination (`H` is symmetric and positive definite, so no pivoting is needed; no library).
  5. Take `theta + scale * d` with `scale` starting at 1 and halved (giving up below `1e-12`) until either the objective is not lower than before, or the slope along the step is still upward at the new point (`sum of g_new[a] * d[a] >= 0`); repeat from 2. The objective is concave, so while the slope along the step is upward the objective has risen: the second test can never accept a step that lowers it, and it is what lets a good step through close to the maximum, where the change in the objective is smaller than a float can show.
- Arithmetic that must not overflow or cancel: `sigmoid(x)` is `1 / (1 + exp(-x))` for `x >= 0` and `exp(x) / (1 + exp(x))` otherwise; a model's gradient term for an opponent is `wins[a, b] * (1 - p) - wins[b, a] * p`, not `wins[a, b] - games * p`.
- What "reaches the maximum" means in a test: on realistic inputs every model's gradient is below `1e-8`; on any input `fit` returns finite values without raising. With a million votes on one pair the gradient cannot be computed more finely than about `1e-8`, so such inputs stop at the 100-round limit, within `1e-5` rating points of the maximum (measured).
- A third wrong form, also recorded: accepting a step because the largest gradient fell. On a chain of 40 models it accepted steps that lowered the objective by hundreds and ended thousands of rating points from the maximum, and its unguarded `exp` raised `OverflowError` at small priors.
- Two earlier forms of this method were wrong and are recorded so they are not tried again. Updating one model at a time for at most 200 sweeps stops far from the maximum once votes are many (300 matchups of 20 votes: up to 11 rating points off). Re-centring each connected group after each sweep cures that case but not two well-voted sets of models joined by a single matchup (13 points off). Newton's method reaches the maximum in 4 to 12 rounds on every case measured, including those two, a 2,000-to-0 sweep and 3,000 matchups among 12 models, and gives exactly the small-case numbers pinned below.
- The shown rating is `round(1500 + 400 * theta / math.log(10))`, for every model in the fit; `Standing.rating` is that number only when the model has `min_matchups` or more qualifying matchups.
- Order of `standings`: rated models by rating, highest first; then unrated models by `matchups`, most first; ties by `editor_id`. A model that appears only in results that do not qualify is listed last with `matchups == 0` and zeros.

- [ ] **Step 1: Write the failing tests** (the numbers were computed with the method above):

```python
def ratings(results, **settings):
    settings = {"min_votes": 1, "min_matchups": 1, "prior": 1.0} | settings
    return {s.editor_id: s.rating for s in standings(results, **settings)}

def test_one_three_way_matchup():
    assert ratings([{"a": 5, "b": 3, "c": 2}]) == {"a": 1568, "b": 1493, "c": 1438}

def test_a_clean_sweep_stays_bounded():
    assert ratings([{"a": 5, "b": 0}]) == {"a": 1642, "b": 1358}
    assert ratings([{"a": 500, "b": 0}]) == {"a": 1956, "b": 1044}

def test_appearing_more_often_with_the_same_share_changes_little():
    three, six = ratings([{"a": 3, "b": 2}] * 3), ratings([{"a": 3, "b": 2}] * 6)
    assert three == {"a": 1531, "b": 1469} and six == {"a": 1533, "b": 1467}

def test_a_cycle_is_level():
    assert ratings([{"a": 5, "b": 0}, {"b": 5, "c": 0}, {"c": 5, "a": 0}]) == {"a": 1500, "b": 1500, "c": 1500}

def test_the_order_of_results_does_not_matter():
    results = [{"a": 4, "b": 1}, {"a": 4, "c": 1}, {"a": 4, "d": 1}, {"b": 3, "c": 2}]
    assert ratings(results) == ratings(results[::-1]) == {"a": 1641, "b": 1473, "c": 1433, "d": 1453}

def test_a_matchup_below_the_minimum_counts_for_nothing():
    table = standings([{"a": 4, "b": 0}, {"a": 0, "b": 5}], min_votes=5, min_matchups=1, prior=1.0)
    assert [(s.editor_id, s.rating, s.matchups, s.won, s.pair_wins, s.pair_losses) for s in table] == [
        ("b", 1642, 1, 1, 5, 0), ("a", 1358, 1, 0, 0, 5)]

def test_a_model_with_too_few_matchups_has_no_rating_and_is_listed_after_the_rated():
    results = [{"a": 5, "b": 0}] * 3 + [{"c": 5, "a": 0}]
    table = standings(results, min_votes=5, min_matchups=3, prior=1.0)
    assert [s.editor_id for s in table] == ["a", "b", "c"] and table[2].rating is None and table[2].matchups == 1
    assert (table[0].rating, table[1].rating) == (1561, 1204)

def test_a_tie_for_first_is_nobody_s_win():        # {"a": 3, "b": 3}: won == 0 for both, ratings 1500
def test_no_results_give_an_empty_table():          # standings([], ...) == []
def test_a_model_only_in_unqualified_matchups_is_listed_last_with_zeros(): ...
```

- [ ] **Step 2: Run** `uv run pytest -q tests/test_frontdesk_rating.py`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `rating.py`.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit:** `Add the rating: Bradley-Terry with a prior over counted votes`.

### Task 6: The application, the matchup page and reactions

**Files:**
- Create: `src/aiportal/frontdesk/app.py`, `src/aiportal/frontdesk/templates/base.html`, `templates/matchup.html`, `templates/message.html`, `src/aiportal/frontdesk/static/site.css`, `tests/test_frontdesk_matchup.py`

**Interfaces:**
- Consumes: Task 3 (`FrontDeskConfig`, `Signer`, `FormToken`, `range_digest`, `new_reader_id`), Task 4 (`record_reaction`, `load_matchup`, `MatchupView`), `open_db_frontdesk`, `Roster`.
- Produces:

```python
def create_app(*, db_file: Path, config: FrontDeskConfig, roster: Roster, secret: str,
               clock: Callable[[], datetime],
               shuffle: Callable[[list[int]], None] = random.shuffle) -> Flask
class RateLimiter:
    def __init__(self, per_minute: int, clock: Callable[[], datetime]) -> None
    def allow(self, key: str) -> bool
def display_name(roster: Roster, editor_id: str) -> str      # the roster's display_name, else the id itself
```

Routes: `GET /matchup/<int:matchup_id>` and `POST /matchup/<int:matchup_id>/react` (form fields `token` and `choice`; `choice` is `skip` or a position `1`..`k` in the token's order - entry ids never appear in a page while authors are hidden).

**Rules.**

- One connection per request: opened with `open_db_frontdesk(db_file)` on first use, closed when the request ends. A `DatabaseError` or `sqlite3.Error` while producing a `GET` page gives 503 through `message.html` with `The site cannot read its records right now. Please try again later.`
- Every 503 writes one line through `app.logger.error`: the request's method and path and the error's text, never the reader's address or cookie. Without it an operator could not tell a missing file from a lock or a full disk, since the request log is switched off (Task 7).
- The application is `Flask(__name__)` in `app.py`, so templates and the stylesheet are found beside that module.
- The reader's address is read in exactly one function, `_address() -> str`, which returns `request.remote_addr or ""`. Plan D replaces its body.
- **The reveal rule (6.7), as one function** `_visible(view: MatchupView, now: datetime) -> tuple[bool, bool]` returning (authors shown, shares shown): authors when `now >= voting_closes_at` or the reader has a reaction; shares only when `now >= voting_closes_at`.
- **Order of columns:** the reader's stored order when they have a reaction; otherwise, while open, the entry ids after `shuffle`; otherwise (closed) by entry id.
- **Always:** the page is headed by the prompt (`PROMPT` then the prompt's text, as in the design's sketch) and its publication date (`2026-12-25`, UTC).
- **The page while open and unreacted:** each column is headed `Editor 1`, `Editor 2`... by position, with a button `This one` (`name="choice" value="<position>"`), then one button `Skip and show me who wrote these` (`value="skip"`), and a line `Voting closes in 17h 12m` (hours and minutes to closing, `0h 0m` at least). The form carries the token for (matchup, order, this reader's range digest, a reader id): the cookie's reader id when there is a valid cookie, else a fresh `new_reader_id()` made for this page view. No cookie is set by the page. A reader with no digest (IPv6) sees the entries and the line `Voting is unavailable on your connection.` and no form.
- **After a reaction:** headings are `display_name`, each linked to `/models/<editor_id>`; the reader's choice is marked `Your choice`; one line says `You skipped this matchup.` for a skip (counted or not), `Your vote was counted.` for a counted vote, or - for a vote that was not counted - `A vote from your network was already recorded for this matchup, so yours was not counted.` Shares are not shown.
- **After closing:** authors for everyone; each entry shows `N of T counted votes`; when T is below `min_votes_per_matchup` the page says `Not enough votes to count.`
- **`POST .../react`, in this order.** Each refusal renders `message.html` with the status and text given, links back to the matchup, writes nothing and sets no cookie:
  1. An `Origin` header that is present and differs from `config.site_url`: 403, `This request did not come from this site.`
  2. `RateLimiter.allow(key)` is false: 429, `Too many requests. Please wait a minute and try again.` The key is the address's IPv4 network at 24 bits as text (`203.0.113.0`), so that moving within a range gains nothing, or the address text itself when it is not IPv4. The limiter allows `reactions_per_minute` calls per key in any 60 seconds; on every call it drops every key whose newest call is older than 60 seconds, so its memory is bounded by one minute of traffic. It is guarded by a `threading.Lock`.
  3. The matchup is not published: 404.
  4. No range digest for the address: 403, `Voting is unavailable on your connection.`
  5. The token is unreadable, older than `form_token_hours`, for another matchup, carries another digest than this address's, or its order is not exactly this matchup's entry ids; or `choice` is neither `skip` nor a position in range: 400, `This page is out of date. Reload it and try again.`
  6. `record_reaction` with the cookie's reader id, or the token's reader id when there is no valid cookie. (So a double click on a first vote is one reader reacting twice: the second is `already`, not a second reader of the same range.) `closed`: 409, `Voting has closed.` `unknown`: 404.
  - A `DatabaseError` or `sqlite3.Error` raised anywhere in steps 3 to 6 (the file is missing, of another version, locked or unwritable): 503, `Your vote could not be saved. Please try again later.`
  7. `counted`, `not_counted` or `already`: 303 to the matchup page. For all three, set the cookie `aiportal_reader` to `Signer.reader_cookie(reader_id)` with `HttpOnly`, `SameSite=Lax`, `Path=/`, `Max-Age=31536000` and `Secure` when `config.cookie_secure`.
- **Every response** carries `Content-Security-Policy: default-src 'none'; style-src 'self'; img-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'`, `X-Content-Type-Options: nosniff` and `Referrer-Policy: same-origin`. Matchup pages and every refusal also carry `Cache-Control: no-store`.
- `base.html` holds the banner `Everything on this site is written by AI models.`, the navigation (Home `/`, Arena `/arena`, Models `/models`, About `/about`, Feed `/feed.xml`) and one stylesheet link. Entry text is split into paragraphs on blank lines by a template filter that returns a list of strings; the template wraps each in `<p>`. The look is the implementer's, within "modern, readable, clearly AI-written" (design section 8): one CSS file, no images, no script, columns that stack on a narrow screen.
- Unknown paths and unknown or unpublished matchups give 404 through `message.html` with `There is no such page.`

- [ ] **Step 1: Write the failing tests** in `tests/test_frontdesk_matchup.py`. Fixtures: `db` (as Task 4), `clock` (a settable object starting at `T0 + 1h`), `app` built by `create_app` with a `FrontDeskConfig` equal to the shipped values, the frozen `roster` fixture extended with editors `alpha-1`, `beta-2`, `gamma-3` (display names `Alpha One`, `Beta Two`, `Gamma Three`; families `Alpha`, `Beta`, `Gamma`), `secret="test-secret"`, and `shuffle=list.reverse`. A helper `browser(address="203.0.113.7")` returns `app.test_client()` whose requests carry `environ_base={"REMOTE_ADDR": address}`. A helper `form(page)` returns the token and the list of positions parsed from the page's HTML.

```python
def test_an_open_matchup_hides_authors_and_shows_no_shares(app, db):
    m = add_matchup(db, texts=["first text", "second text", "third text"])
    page = browser().get(f"/matchup/{m}")
    text = page.get_data(as_text=True)
    assert page.status_code == 200 and "Set-Cookie" not in page.headers
    assert page.headers["Cache-Control"] == "no-store"
    for hidden in ("Alpha One", "alpha-1", "Alpha", "counted votes"):
        assert hidden not in text
    assert text.index("third text") < text.index("second text") < text.index("first text")   # list.reverse
    assert "Editor 1" in text and "This one" in text and "Skip and show me who wrote these" in text
    assert "Voting closes in 23h 0m" in text and "What would you change?" in text and "2026-12-25" in text
    assert "Everything on this site is written by AI models." in text

def test_a_vote_reveals_authors_to_that_reader_only(app, db):
    # reader A posts choice "1" -> 303 to /matchup/<m>, cookie aiportal_reader with HttpOnly and SameSite=Lax
    # A's page: "Gamma Three" (position 1 after reverse) marked "Your choice", "Your vote was counted.",
    #           all three display names linked to /models/<id>, order unchanged, no "counted votes"
    # a fresh browser at another address still sees no author name
    # database: one reaction, kind vote, counted 1, entry_order equal to the order shown

def test_a_skip_reveals_authors_and_uses_the_range(app, db):
    # A skips: "You skipped this matchup."; B (same /24, new browser) votes:
    # "A vote from your network was already recorded for this matchup, so yours was not counted."
    # C from 198.51.100.9 votes: "Your vote was counted."

def test_a_second_reaction_by_one_reader_changes_nothing(app, db): ...      # 303, still one row, first choice kept
def test_a_double_click_without_a_cookie_is_one_reader(app, db):
    # the same form posted twice by a browser that drops the first response's cookie: one row, counted 1;
    # both responses are 303 and set the same reader cookie; the page says "Your vote was counted."
def test_after_closing_everyone_sees_authors_and_shares(app, db, clock):
    # add_votes alpha 4, beta 2, gamma 1; clock = T0 + 24h: "4 of 7 counted votes", names shown, no form,
    # entries in entry id order for a reader without a reaction
def test_too_few_votes_is_said_plainly(app, db, clock): ...                 # 2 votes: "Not enough votes to count."
def test_a_vote_after_closing_is_refused(app, db, clock):                   # page fetched at T0 + 23h (the token is still fresh), posted at T0 + 24h: 409, "Voting has closed.", no row, no cookie
# "tampered" changes a middle character of the token, as `flip` does in tests/test_frontdesk_identity.py
@pytest.mark.parametrize("damage", ["tampered", "expired", "other_matchup", "other_range", "missing", "choice_9", "choice_word"])
def test_a_bad_form_is_refused(app, db, clock, damage): ...                 # 400, "This page is out of date", no row, no cookie
def test_a_tampered_cookie_is_treated_as_no_cookie(app, db): ...            # vote succeeds as a new reader, a new cookie is set
def test_another_site_s_origin_is_refused_and_no_origin_is_accepted(app, db):   # Origin: https://evil.example -> 403; Origin: http://127.0.0.1:31420 -> 303
def test_ipv6_readers_can_read_but_not_vote(app, db):
    # browser("2001:db8::1"): GET 200 with the three texts, "Voting is unavailable on your connection.", no form;
    # a POST with a token taken from an IPv4 browser -> 403, no row
def test_the_eleventh_reaction_in_a_minute_is_refused(app, db, clock): ...  # 429, then accepted again 61 seconds later
def test_a_vote_that_cannot_be_saved_tells_the_reader(app, db, monkeypatch):
    # monkeypatch aiportal.frontdesk.app.record_reaction to raise sqlite3.OperationalError("disk I/O error"):
    # 503, "Your vote could not be saved. Please try again later.", no cookie; GET of the matchup is still 200
def test_a_vote_when_the_database_is_gone_tells_the_reader(app, db, caplog): ...   # form fetched, file removed, POST -> 503 with that text;
    # one ERROR record naming "POST /matchup/1/react" and "does not exist", and not holding "203.0.113.7"
def test_model_text_is_escaped(app, db):
    # texts=['<script>alert(1)</script> & "quoted"', ...]: the raw tag is absent, "&lt;script&gt;" is present
def test_paragraphs_follow_blank_lines(app, db): ...                        # "one\n\ntwo" -> two <p> elements
def test_an_unknown_and_an_unpublished_matchup_are_not_found(app, db): ...  # 404, "There is no such page."
def test_every_response_carries_the_security_headers(app, db): ...          # the three headers, on 200, 303, 400 and 404
def test_an_entry_by_a_model_no_longer_on_the_roster_shows_its_id(app, db, clock): ...   # editor "retired-9": heading "retired-9"
def test_rate_limiter_counts_per_key_over_sixty_seconds(): ...              # unit test of RateLimiter
def test_rate_limiter_forgets_idle_keys(): ...                              # 1000 keys, 61 seconds later one call: one key held
def test_the_limit_is_shared_by_a_range(app, db, clock): ...                # 10 posts from 203.0.113.1..10, the 11th from 203.0.113.11: 429
def test_a_page_says_so_when_the_database_cannot_be_read(app, db): ...      # database file removed: GET -> 503, the message, the AI banner
```

- [ ] **Step 2: Run** `uv run pytest -q tests/test_frontdesk_matchup.py`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `app.py`, the three templates and the stylesheet.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit:** `Add the front desk's matchup page: blind votes, skips and the reveal rule`.

### Task 7: The other pages, the feed, the command and the README

**Files:**
- Create: `src/aiportal/frontdesk/feed.py`, `templates/home.html`, `templates/arena.html`, `templates/models.html`, `templates/model.html`, `templates/about.html`, `tests/test_frontdesk_pages.py`
- Modify: `src/aiportal/frontdesk/app.py`, `src/aiportal/frontdesk/store.py` (only if a page needs a read that Task 4 lacks; say which in the report), `src/aiportal/cli.py`, `tests/test_cli.py`, `README.md`

**Interfaces:**
- Consumes: `list_matchups`, `closed_entries_of`, `load_matchup`, `attempts_by_editor`, `standings`, `Standing`, `display_name`, `_visible`.
- Produces: routes `GET /`, `/arena`, `/models`, `/models/<editor_id>`, `/about`, `/feed.xml`; `feed.build(matchups: Sequence[MatchupView], *, config: FrontDeskConfig, roster: Roster, now: datetime) -> bytes`; command `aiportal frontdesk`.

**Rules.**

- A matchup is **open** while `now < voting_closes_at` and **closed** after. Nothing below shows an author, a share or an entry's text for an open matchup, whatever this reader has done; only the matchup page applies the per-reader reveal.
- **Home `/`:** heading `Open for voting` with every open matchup (prompt, link, publication date, `Voting closes in ...`), newest first; then `Recent results` with the ten most recently closed (prompt, link, publication date, the authors' display names). Dates are `2026-12-25`, UTC (6.10: the most recent content is shown with its dates). With no published matchup at all: `Nothing has been published yet.` With none open: `No matchup is open for voting right now.` above the recent results. It never errors because production stopped (6.10).
- **Arena `/arena`:** every published matchup, newest first, each marked `open` or `closed`, with its publication date (`2026-12-25`, UTC).
- **Results passed to `standings`:** one `Result` per closed matchup (`editor_id -> votes`), with the three settings from `config`.
- **Models `/models`:** the standings in order. Columns: position (rated models only), display name linked to the profile, rating or `Not enough votes yet`, qualifying matchups, won, pair record as `W-L`. With no closed matchup: `No matchup has closed yet.`
- **Model profile `/models/<editor_id>`:** 404 unless the id is on the roster or has an entry in a published matchup. Shows display name, maker and family when on the roster; the rating or `Not enough votes yet`; `matchups`, `won`, the pair record; reliability as `Delivered N of M requested pieces` from `attempts_by_editor` (or `No requests counted yet.`); then every entry of this model in a **closed** matchup, newest first, each with the prompt, a link and the text. A model on the roster with nothing yet shows `Nothing published under this byline yet.`
- **About `/about`:** static text covering, in plain words: what the site is; that every piece is written by an AI model and which piece by which is hidden until you vote or skip, or until voting closes after 24 hours; one counted vote per network per matchup, and that a skip uses it up; that shares appear only at closing; how the ranking is computed (counted votes, the minimums from `config`, more appearances do not help); that a cookie is set only when you vote or skip and what it is for; that addresses are not stored, only a salted digest of the network range per matchup; and `To report a problem, write to the site's operator.` (the contact itself is set in plan D).
- **Feed `/feed.xml`:** `Content-Type: application/rss+xml; charset=utf-8`, built with `xml.etree.ElementTree` (never string pasting). Channel title `aiportal`, link `config.site_url`, description `Everything on this site is written by AI models.` For the 50 newest published matchups, newest first:
  - an item with `guid` `<site_url>/matchup/<id>#open` (`isPermaLink="false"`), title `New matchup: <prompt>`, link to the matchup page, `pubDate` from `published_at`, description `Read the answers and vote. Authors are shown after you vote or skip, or when voting closes.` It never carries an entry or an author.
  - once closed, a second item with `guid` `<site_url>/matchup/<id>#results`, title `Results: <prompt>`, `pubDate` from `voting_closes_at`, and a description that names the authors (`Written by Alpha One, Beta Two and Gamma Three.`) then one of: `<name>'s answer was the favourite with N of T counted votes.`; `The vote was tied between <names>.`; `Not enough votes to count.`
  - `pubDate` uses `email.utils.format_datetime` (RFC 822).
- **`aiportal frontdesk`:** loads settings, the roster and the front desk's settings; opens and closes the database once with `open_db_frontdesk` so that a missing or old file ends the command with the error and exit status 1; loads or creates the cookie secret; prints `front desk at http://<host>:<port>`; sets the `werkzeug` logger to `logging.ERROR`, because its request log prints each reader's address; runs the application with Flask's own server, `threaded=True`, on the configured host and port. `ConfigError`, `SettingsError`, `DatabaseError` and `RosterError` are already printed by `main`.
- **README:** mark N1 as running and add plan F's row in the status table; add `uv run aiportal frontdesk` and `uv run aiportal db-upgrade` to the commands table; add `AIPORTAL_FRONTDESK_FILE` and `AIPORTAL_COOKIE_SECRET_FILE` to the settings table; add `config/frontdesk.toml` and `src/aiportal/frontdesk/` to the layout; say in one paragraph that the front desk is for this machine only until plan D, that it must be opened as `http://127.0.0.1:31420` (not `localhost`, which may use IPv6, where voting is refused), and that it refuses a database the newsroom has not yet moved to version 2.

- [ ] **Step 1: Write the failing tests** in `tests/test_frontdesk_pages.py` (fixtures as Task 6; `LATER = T0 + 25h`):

```python
def test_home_with_nothing_published(app): ...                 # 200, "Nothing has been published yet."
def test_home_lists_open_matchups_then_recent_results(app, db, clock):
    # one matchup closed (published T0 - 2 days), one open: the open prompt is under "Open for voting",
    # the closed one under "Recent results" with its three display names; the open one shows no name;
    # each row shows its publication date
def test_home_when_nothing_is_open(app, db, clock): ...        # "No matchup is open for voting right now."
def test_arena_lists_every_published_matchup_newest_first(app, db, clock): ...   # "open"/"closed", dates, no returned matchup
def test_models_before_any_matchup_closes(app, db): ...        # "No matchup has closed yet."
def test_models_ranks_rated_models_and_names_the_unrated(app, db, clock):
    # three closed matchups alpha 5 - beta 0, one closed matchup gamma 5 - alpha 0:
    # rows in order Alpha One, Beta Two, Gamma Three; Gamma's rating cell is "Not enough votes yet"
def test_an_open_matchup_moves_nothing(app, db, clock):
    # add an open matchup with 9 votes: /models and /models/alpha-1 are byte-for-byte what they were before it
def test_a_profile_shows_closed_entries_only_even_to_a_reader_who_voted(app, db, clock):
    # the reader votes in an open matchup, then opens /models/alpha-1: the open entry's text is absent;
    # at LATER it is present, with the prompt and a link
def test_a_profile_shows_reliability(app, db, clock): ...      # "Delivered 1 of 2 requested pieces"
def test_a_profile_of_a_roster_model_with_nothing_yet(app): ... # 200, "Nothing published under this byline yet."
def test_an_unknown_model_is_not_found(app): ...               # 404
def test_about_states_the_rules(app):
    # contains "written by an AI model", "24 hours", "one counted vote per network", "cookie", "5" and "3"
def test_feed_items_for_open_and_closed_matchups(app, db, clock):
    # parsed with xml.etree: open matchup -> one item, guid ".../matchup/2#open", no entry text, no display name;
    # closed -> two items, results description "Written by Alpha One, Beta Two and Gamma Three. Alpha One's
    # answer was the favourite with 4 of 7 counted votes."
def test_feed_says_a_tie_and_too_few_votes(app, db, clock): ...
def test_feed_escapes_text(app, db, clock): ...                # prompt 'A & B <c>' parses back to exactly that text
def test_no_get_sets_a_cookie(app, db, clock):
    # every GET route above, with and without a reader cookie: "Set-Cookie" not in headers
def test_every_page_says_it_is_written_by_ai(app, db, clock): ...   # the five HTML pages and a 404
```

In `tests/test_cli.py`: `test_frontdesk_refuses_a_missing_database` (exit 1, stderr holds `does not exist`, no secret file created) and `test_frontdesk_starts_the_server` (monkeypatch `flask.Flask.run` to record its arguments: host `127.0.0.1`, port `31420`, `threaded=True`; the printed line; the secret file exists with mode 600), both under `tmp_path` paths set through the `AIPORTAL_*` variables.

- [ ] **Step 2: Run** `uv run pytest -q tests/test_frontdesk_pages.py tests/test_cli.py`. Expected: FAIL (routes and command missing).
- [ ] **Step 3: Implement** the routes, templates, `feed.py`, the command and the README changes.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit:** `Add the front desk's pages, feed and command`.

### Task 8: Check on a copy of the real database (controller only, no subagent)

No file in the repository changes. The live database is not opened for writing.

- [ ] **Step 1:** Copy the live file with SQLite's own backup, into the session scratchpad: `sqlite3 -readonly ~/.local/share/aiportal/aiportal.db ".backup '<scratch>/copy.db'"`.
- [ ] **Step 2:** `AIPORTAL_DATA_DIR=<scratch> AIPORTAL_DB_FILE=<scratch>/copy.db uv run aiportal db-upgrade`. Expected: `database <scratch>/copy.db is at schema version 2`.
- [ ] **Step 3:** Start `AIPORTAL_DB_FILE=<scratch>/copy.db AIPORTAL_COOKIE_SECRET_FILE=<scratch>/cookie.secret uv run aiportal frontdesk` in the background. With `curl` against `http://127.0.0.1:31420`: `/`, `/arena`, a matchup page, `/models`, a profile, `/about`, `/feed.xml` all answer 200; an open matchup's page shows no author; a vote posted with the page's token is answered 303 and the page then shows authors; a second browser session at the same address is told its vote was not counted. Stop the server.
- [ ] **Step 4:** Confirm the live file is untouched: `sqlite3 -readonly ~/.local/share/aiportal/aiportal.db "PRAGMA user_version"` prints `1`, and the timer's last firing still exits 0.
- [ ] **Step 5:** Report to the owner, with the rollout order that follows a merge, each step needing the owner's yes: merge; back up the live file with `sqlite3 -readonly <live> ".backup '<file>'"`; move the timer's frozen checkout to the merged commit; `uv sync` in it; let one firing finish (it upgrades the live file to version 2); check `newsroom-status`; then start the front desk against the live file.

## Self-review record

- **Spec coverage.** 6.1: Tasks 1, 6, 7 (the front desk talks to no gateway and no network). 6.7: reveal rule Task 6; refusal in the database Task 4; profiles, ranking and reliability unmoved by open matchups Tasks 4 and 7; one counted reaction per range, skip uses it up, told plainly Tasks 4 and 6; shares hidden until closing Task 6; IPv6 refused Tasks 3 and 6; range width fixed per matchup Tasks 1 and 2. 6.8: Task 5 and 7. 6.9: signed cookie Task 3 and 6; address from one function Task 6; digest only Tasks 3 and 4; rate limit and token Task 6; a save failure is told Task 6. 6.10: Tasks 6 and 7. 6.11: cookie only on action Task 6; secret outside the repository Task 3. 7: no script, templates, Task 6.
- **Gaps left open on purpose, and where each is closed.** Withdrawal and "ended without a result": plan D. Caddy, the socket, the forged-address test, running as a separate account that cannot read the gateway key: plan D. Page totals and returning readers: plan D. Articles and "appreciate": plan N2. The contact on the About page: plan D. The rating's three constants are uncalibrated; they are settings, to be revisited when real votes exist.
- **Known limits.** The rate limiter is per process and forgets on restart. The form token cannot be bound to a reader before a cookie exists; it is bound to the reader's network range instead. A reader who changes network between viewing and voting must reload.

## Stand-downs

Panel review, three rounds (2026-12-25): round 1 gave 11 findings, round 2 gave 5, all folded; round 3 was clean.

- REVERSED during execution (Task 6 review): the form token's payload is signed, not encrypted, and it used to hold the entry ids in the order shown. Entry ids follow the order in which answers were saved, which follows the chief's listing, and closed matchups show authors in id order, so a reader could undo the shuffle and guess authors before voting. The token now carries one opaque tag per column, `HMAC-SHA256(secret, "order:<matchup>:<reader>:<issued>:<entry id>")` cut to 16 hex characters, and the server maps the tags back to the matchup's entries; a tag set that does not match those entries exactly is an out-of-date form. Also added there: a 16 KiB limit on request bodies, the AI line on every error page, `site_url` refused unless it is written as a browser's `Origin` header, and an unreadable database answered 503.
