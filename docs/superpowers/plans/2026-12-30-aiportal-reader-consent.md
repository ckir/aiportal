# Voting cookie, consent, privacy page and dates: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The site keeps about voters only what it needs and only while it needs it, counts returning readers only with their consent, names its operator, and dates its pages in its own time zone.

**Architecture:** Schema 6 lets a reaction lose its reader number and network digest, and adds two tables for consenting readers that share nothing with reactions. `erasure.py` erases what is past its end, first thing in every firing. `counting.py` holds the consenting readers. The front desk replaces the one cookie by two, reads the operator's details from a file beside its settings and serves `/privacy`.

**Tech Stack:** Python 3.14, uv, Flask 3.1 with Jinja2, itsdangerous, SQLite, pytest, ruff. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-29-reader-consent-design.md`

**Base:** branch `reader-consent` at `a3ade1c`; its `src/` equals the released `0ae017b`. Every `path:line` below was read there.

## Global Constraints

- **Live-site safety.** Implementers and reviewers never run the `aiportal` program outside pytest, and never touch `/var/lib/aiportal`, `/etc/aiportal`, `/opt/aiportal`, `~/.local/share/aiportal`, `~/.local/share/aiportal-runtime`, `~/.config/aiportal` or `~/.config/FreeLLMAPI`. No network, no gateway. Steps marked **Controller** are not theirs.
- **No operator's details** in code, tests, texts, commits, reports or consults. Tests use invented ones.
- Work only in `/home/user/Development/Python/aiportal-consent`.
- Only `db-upgrade` upgrades a database. `aiportal.cli` and `aiportal.newsroom` import without Flask.
- No settings file gets a new line: the former program refuses lines it does not know (`src/aiportal/settings.py:82`).
- The signing salts `form` and `reader` and the shape of the form token (`frontdesk/identity.py:125-133`) do not change.
- The Content-Security-Policy (`frontdesk/app.py:61`) does not change: no inline style, no script.
- Both cookies: signed, `HttpOnly`, `SameSite=Lax`, `path=/`, `Secure` when `config.cookie_secure`.
- A consenting number and a voting number never stand in one row, one log line or one table. No column holds what could match them: no time of day, no row number in order of arrival. The day itself is stored, and on a day with very few votes it can hint at one: the privacy page says so.
- Days in what is stored are UTC days. Days of publication on pages are in the site's zone.
- Test gate: `uv run pytest -q` passes (2477 at the base). Lint: `ruff check <touched files>` finds nothing new. No stricter flags.
- Commit after each task; do not push.

## Decisions made here

1. **Cookie names:** `aiportal_vote` and `aiportal_count`; the old one is `aiportal_reader`. New signing salts: `vote`, `count`, and an HMAC for the stop form.
2. **The end of a consent is a day, not a moment:** the UTC day of the tick plus 180. From 00:00 UTC of that day the number counts nothing. A stored moment would be the time of the vote plus 180 days, and so would tie the number to a reaction.
3. **`WITHOUT ROWID` tables** for the consenting readers: rows lie in the order of random numbers, not of arrival.
4. **A valid counting cookie whose number is not stored counts nothing** and the box is shown again: the reader stopped it, or the database was restored. Only a new tick starts a new number.
5. **After closing, everyone is told "Voting has closed."**, also a reader who had voted. This changes `store.py:90-96` and its test `test_a_reader_who_reacted_is_told_so_after_closing_too`.
6. **A vote stands when counting fails:** the error is logged by type, the counting cookie is not set.
7. **The time zone comes from the newsroom's settings** (`Settings.newsroom_file`), which lie in the same checkout. No second copy. A fault in that file therefore stops the front desk at its start; the release ends with a fetched page and would show it.
8. **The operator's file** is `operator.toml` in the folder of `Settings.frontdesk_file`: `/etc/aiportal/operator.toml` in public, `config/operator.toml` (the example) in development. An example value is one that contains `example` or `παράδειγμα`, in any case. It is refused when `site_url` begins with `https://`.
9. **`/privacy` is not counted** among the page totals: the former program may have to read that file again.

## Review Focus

1. A page opened before the release, its form sent after it, with and without a visit in between that removed the old cookie: one vote. Task 4.
2. A firing that erases while a reader has the duel's page open: the late vote gets "Voting has closed.", not an error. Task 2.
3. Two tabs: a tick in one, a form without the tick in the other; and "Stop counting me" in one while the other still shows the reader as counted. Tasks 5 and 7.
4. A forged, cut, foreign or much too long cookie of either kind: treated as none, never an error page. Tasks 3 and 4.
5. The gateway's key file missing, or the prompts file broken: what is due is erased all the same. Task 2.

---

### Task 1: Days in the site's time zone

**Files:**
- Modify: `src/aiportal/frontdesk/app.py` (`create_app`, l.492), `src/aiportal/frontdesk/wsgi.py` (`make_app`), templates `model.html:27,37`, `interviews.html:10`, `question.html:8`, `home.html:10,18,32`, `arena.html:8`, `interview.html:4`, `tests/conftest.py` (`app`), every other caller of `create_app` in `tests/`
- Test: `tests/test_frontdesk_pages.py`, `tests/test_frontdesk_served.py`

**Interfaces:**
- Produces: `create_app(..., timezone: ZoneInfo, ...)`, keyword only, no default; Jinja filter `day(moment: datetime) -> str`, the ISO date in that zone. The test app uses `ZoneInfo("Europe/Athens")`.

- [ ] **Step 1: Failing tests** in `test_frontdesk_pages.py`. With `LATE = datetime(2026, 12, 24, 23, 12, tzinfo=UTC)`:
  - `test_a_duel_published_late_in_the_evening_in_utc_is_dated_in_the_site_s_zone`: `add_matchup(db, published_at=LATE)`. While open, `/`, `/arena` and `/matchup/<id>`; after closing, `/` and `/models/alpha-1`: each page holds `<time datetime="2026-12-25">2026-12-25</time>` and not `2026-12-24`.
  - `test_an_interview_published_late_in_the_evening_in_utc_is_dated_in_the_site_s_zone`: the same for `/`, `/interviews`, `/interviews/<id>`, `/questions/q01`, `/models/alpha-1`.
  - `test_the_feed_keeps_its_times`: the item's `pubDate` for `LATE` is what the base commit gives.
- [ ] **Step 2:** `uv run pytest -q tests/test_frontdesk_pages.py` fails with `2026-12-24`.
- [ ] **Step 3: Implement.** Templates write `{% set date = view.published_at | day %}`; `app.py:492` uses the same function. `make_app` passes `load_newsroom_config(settings.newsroom_file, roster).timezone`; its `ConfigError` is already handled in `build_app`.
- [ ] **Step 4:** `grep -rn "date().isoformat" src/aiportal/frontdesk` finds only the filter. The whole suite passes.
- [ ] **Step 5: Commit** `Front desk: days of publication in the site's time zone`

---

### Task 2: Schema 6 and erasing

**Files:**
- Create: `src/aiportal/erasure.py`, `tests/test_erasure.py`
- Modify: `src/aiportal/db.py` (`SCHEMA_VERSION`, `_SCHEMA`, `_UPGRADES`, `open_db`, `open_db_frontdesk`), `src/aiportal/cli.py` (`_newsroom_run` l.231, `_status_of_database`, `main`), `src/aiportal/frontdesk/store.py`, `src/aiportal/frontdesk/app.py` (`matchup`, `react`), `README.md` (commands table), every test that names schema version 5
- Test: also `tests/test_db.py`, `tests/test_cli.py`, `tests/test_frontdesk_store.py`, `tests/test_frontdesk_matchup.py`

**Interfaces:**
- Produces:
  - `erasure.Due(duels: int, readers: int)`, a frozen dataclass
  - `erasure.erase(db, now: datetime) -> Due`: erases in one transaction and says how much
  - `erasure.overdue(db, now: datetime) -> Due`: what was due two hours before `now` and is still there
  - `load_matchup(db, matchup_id, reader_id, now) -> MatchupView | None`: `reaction` is None once the duel is closed; `MatchupView.range_salt: str | None`
  - tables `counted_reader`, `counted_day`

Schema, the same text in `_SCHEMA` (with `IF NOT EXISTS`) and in the upgrade:

```sql
CREATE TABLE reaction (
    id INTEGER PRIMARY KEY,
    matchup_id INTEGER NOT NULL REFERENCES matchup,
    reader_id TEXT,                       -- null once voting has closed
    kind TEXT NOT NULL CHECK (kind IN ('vote', 'skip')),
    entry_id INTEGER,
    range_digest TEXT,                    -- null once voting has closed
    counted INTEGER NOT NULL CHECK (counted IN (0, 1)),
    entry_order TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK ((kind = 'vote') = (entry_id IS NOT NULL)),
    CHECK ((reader_id IS NULL) = (range_digest IS NULL)),
    FOREIGN KEY (matchup_id, entry_id) REFERENCES entry (matchup_id, id)
);
CREATE TABLE counted_reader (
    number TEXT PRIMARY KEY,
    end_day TEXT NOT NULL                 -- UTC, "2027-06-28": from this day on it counts nothing
) WITHOUT ROWID;
CREATE TABLE counted_day (
    number TEXT NOT NULL REFERENCES counted_reader ON DELETE CASCADE,
    day TEXT NOT NULL,                    -- UTC
    PRIMARY KEY (number, day)
) WITHOUT ROWID;
```

`_UPGRADE_FROM_5`, one statement each: drop both indexes of `reaction`; `ALTER TABLE reaction RENAME TO reaction_old`; create `reaction`; copy all rows with their ids, `reader_id` and `range_digest` null where the duel's `range_salt` is null; `DROP TABLE reaction_old`; create both indexes; create the two tables. Before all of these, `UPDATE matchup SET range_salt = NULL WHERE voting_closes_at <= strftime('%Y-%m-%dT%H:%M:%S.000000Z', 'now')`: the clock is read once, and the copy follows what it decided. (Renaming the old table, not the new one, keeps the stored text equal to a new file's.)

`open_db` and `open_db_frontdesk` run `PRAGMA secure_delete = ON` right after the busy timeout, so before any upgrade, so that erased text is overwritten in the file. That alone leaves some texts in the index pages (measured: 16 of 60000), so an erasure that emptied reactions, and the upgrade, also run `REINDEX reaction` in the same transaction. After an erasure that changed something, and after an upgrade, `PRAGMA wal_checkpoint(TRUNCATE)` outside the transaction; a busy result is no error.

- [ ] **Step 1: Failing tests.**
  - `test_db.py`: `test_a_version_5_file_is_upgraded_and_erases_the_closed_duels`: a version 5 file with one closed and one open duel, two reactions each. After it: ids, kinds, entry ids, `counted`, `entry_order` and `created_at` of all four are the same; number, digest and salt are null for the closed and the same for the open one. `test_an_upgrade_from_5_that_cannot_finish_leaves_version_5` (block it with a table `counted_reader`). `test_an_erased_number_is_not_in_the_files_bytes`: after the upgrade and closing, neither the closed duel's number nor its digest nor its salt is found in the bytes of the database or its `-wal`. `test_a_reaction_loses_number_and_digest_together_or_not_at_all`. The existing schema comparison and the lists of versions gain version 5.
  - `test_erasure.py`: `test_a_closed_duel_loses_numbers_digests_and_salt_and_keeps_its_result` (`list_matchups` is equal before and after); `test_the_closing_moment_itself_is_due`; `test_an_open_duel_is_left_alone`; `test_a_reaction_saved_late_is_erased_by_the_next_run`; `test_a_counting_number_goes_with_all_its_days_on_its_end_day` (kept at 23:59:59 UTC the day before, gone at 00:00:00); `test_erasing_twice_changes_nothing`; `test_overdue_waits_two_hours`; `test_the_erased_text_is_not_in_the_files_bytes`.
  - `test_cli.py`: `test_a_firing_erases_first_even_without_a_key`, `..._with_a_broken_prompts_file`, `..._with_a_broken_roster`: exit 1 as today, and the closed duel is erased. `test_a_firing_that_finds_the_lock_taken_erases_all_the_same`. `test_a_firing_whose_database_cannot_be_looked_at_says_so`: a folder that cannot be entered gives one line and exit 1, no traceback. `test_erase_expired_says_what_it_did`: prints `erased the numbers of 1 closed matchup and 2 counting numbers`; with no database it prints to stderr and exits 1. `test_status_warns_of_what_is_overdue`: `WARNING: the numbers of 1 closed matchup are not erased` and `WARNING: 2 counting numbers are past their end`; neither line when nothing is overdue.
  - `test_frontdesk_store.py`: decision 5; `load_matchup` gives no reaction at the closing moment.
  - `test_frontdesk_matchup.py`: `test_after_closing_a_voter_is_not_shown_the_choice` (before any erasure: no "Your choice", no reaction line); `test_a_vote_after_closing_and_erasing_is_refused_as_closed`: 409 `Voting has closed.` for a form taken while open, after `erase`.
- [ ] **Step 2:** The new tests fail; the old ones pass.
- [ ] **Step 3: Implement.** `_newsroom_run` erases right after `_settings()`, before roster, prompts and lock, through `open_db_frontdesk`. Only a missing file and one of 0 bytes are passed over, by `stat`, as the firing creates them; every `DatabaseError` ends the firing as today, and an `OSError` here is answered by `_cannot_use(error, settings.db_file)`, as in `_db_upgrade`. It needs no lock: it is one short transaction. In `react`, `view.closed(now)` answers 409 before the digest is taken. `erase-expired` uses the same function.
- [ ] **Step 4:** The whole suite passes; `grep -rn "schema version 5\|is at schema version 5\|SCHEMA_VERSION == 5" src tests README.md ops` shows only what is about an older file.
- [ ] **Step 5: Commit** `Schema 6: numbers and scrambled addresses are erased when voting has closed`

---

### Task 3: The readers who agreed to be counted

**Files:**
- Create: `src/aiportal/counting.py`, `tests/test_counting.py`
- Modify: `src/aiportal/readers.py`, `src/aiportal/cli.py:_readers`, `src/aiportal/frontdesk/identity.py` (`Signer`), `README.md` (the `readers` row)
- Test: also `tests/test_readers.py`, `tests/test_frontdesk_identity.py`

**Interfaces:**
- Consumes: the tables of Task 2.
- Produces:
  - `counting.DAYS = 180`; `counting.Consent(number: str, end_day: date)`, frozen
  - `counting.agree(db, now) -> Consent`: a new number, stored with `end_day` = UTC day + 180 and with this day
  - `counting.act(db, consent, now) -> bool`: notes the UTC day; False, and nothing written, when the number is not stored or its stored end has come
  - `counting.is_counted(db, consent, now) -> bool`; `counting.stop(db, number) -> None`
  - `readers.by_day(db) -> dict[str, tuple[int, int]]`: UTC day to (votes, skips); `readers.agreed(db) -> tuple[int, int]`: (numbers, those with two days or more)
  - `Signer.vote_cookie(numbers: Mapping[int, str]) -> str`; `Signer.read_votes(cookie: str | None) -> dict[int, str]`
  - `Signer.count_cookie(consent) -> str`; `Signer.read_count(cookie: str | None, now) -> Consent | None`: None from its end day on
  - `Signer.stop_value(number: str) -> str`: hex HMAC-SHA256 of `stop:<number>`; `Signer.is_stop_value(value: str | None, number: str) -> bool`, compared with `hmac.compare_digest`

Payloads: votes `{"<matchup id>": "<32 hex>"}`, count `{"n": "<32 hex>", "e": "2027-06-28"}`. Any other shape is no cookie: an id not written as `[1-9][0-9]{0,18}`, more than 16 duels, a wrong type.

- [ ] **Step 1: Failing tests.**
  - `test_counting.py`: `test_agreeing_stores_a_number_its_end_and_the_day` (now 2026-12-30T23:30Z: day `2026-12-30`, end `2027-06-28`); `test_acting_twice_on_a_day_is_one_row`; `test_later_days_do_not_move_the_end`; `test_nothing_is_noted_from_the_end_day_on`; `test_a_number_that_is_not_stored_is_not_brought_back`; `test_stopping_removes_the_number_and_its_days_and_no_other`; `test_nothing_stored_holds_a_time_of_day_a_matchup_or_a_choice` (columns of both tables are exactly those of Task 2, every value is a number of 32 hex digits or a day, and `SELECT rowid` fails on both).
  - `test_frontdesk_identity.py`: round trip of each cookie; refused as each other's kind and as the old reader cookie; every wrong shape above; `None`, a lone surrogate, 100 kB of text; the count cookie at the last moment and at its end; a stop value of another number, `None`, and text that is not ASCII are refused.
  - `test_readers.py`: a day's line ends in `3 votes, 1 skip` (`1 vote, 0 skips`); the last line is `2 readers agreed to be counted, 1 of them acted on more than one day (a lower bound)`.
- [ ] **Step 2:** They fail. **Step 3: Implement.** **Step 4:** The whole suite passes.
- [ ] **Step 5: Commit** `Counting returning readers rests on their consent`

---

### Task 4: The voting cookie and the change-over

**Files:**
- Modify: `src/aiportal/frontdesk/app.py`, `src/aiportal/frontdesk/store.py`, `tests/frontdesk_app.py` (`COOKIE`)
- Test: `tests/test_frontdesk_cookies.py` (new), `tests/test_frontdesk_matchup.py`

**Interfaces:**
- Consumes: `Signer.vote_cookie`, `read_votes`, `read_reader`.
- Produces: `store.open_until(db, matchup_ids: Collection[int], now) -> dict[int, datetime]`: closing times of those still open; `store.reactions_in_open(db, reader_id, now) -> list[int]`: open duels in which this number reacted; in `create_app`, `keep_votes(response, numbers: dict[int, str], now) -> None`: drops the closed duels, sets the cookie with `max_age` = the seconds to the latest closing, rounded up and at least 1 (0 would delete it), and removes it when none is left.

Rules:
- The number of a vote: the voting cookie's for that duel, else the old cookie's, else the form's (`app.py:535`).
- A duel's page shows the reaction of the voting cookie's number for that duel, else of the old cookie's.
- A form's token carries the voting cookie's number for that duel, else a new one; never the old cookie's.
- An answer to an accepted vote removes the old cookie. So does the first HTML page answered 200 to a GET (`after_request`; not pictures, the feed or files); both first move the old number into the voting cookie for every open duel in which it reacted and which the voting cookie does not hold.
- `DatabaseError`, `sqlite3.Error` and `OSError` are caught inside the hook, for Flask's error handlers do not cover it: logged by type, the page is served unchanged and the old cookie stays for the next time.

- [ ] **Step 1: Failing tests** in `test_frontdesk_cookies.py`.
  - `test_reading_sets_no_cookie`: every HTML page, the feed and a portrait, without a cookie: no `Set-Cookie`.
  - `test_a_vote_sets_one_cookie_that_ends_with_the_duel`: only `aiportal_vote`; `Max-Age` is the seconds to closing, and 1 when half a second is left; `HttpOnly`, `SameSite=Lax`, `Path=/`; `Secure` with `cookie_secure`.
  - `test_two_open_duels_have_different_numbers_and_the_later_end`; `test_a_closed_duel_leaves_the_cookie_at_the_next_vote`.
  - `test_the_old_cookie_becomes_a_voting_cookie_at_the_next_page`: voted before with the old cookie; GET `/about` sets `aiportal_vote` and removes `aiportal_reader`; the duel's page shows the names; a second vote changes nothing.
  - `test_a_vote_with_the_old_cookie_keeps_its_other_open_duel`: voted in A with the old cookie, then a POST in B with no page in between: the voting cookie holds both, the old one is removed, A's page shows the names.
  - `test_an_old_cookie_without_an_open_vote_is_only_removed`; `test_pictures_and_the_feed_leave_the_old_cookie`; `test_an_old_cookie_is_kept_when_the_database_cannot_be_read`.
  - `test_a_form_opened_before_the_release_cannot_vote_again`: form token made with the old number, the vote stored under it, the old cookie present, then also removed by a visit in between, then absent: each time one reaction.
  - `test_two_forms_opened_without_a_cookie_give_one_reaction`; `test_a_forged_or_overlong_voting_cookie_is_no_cookie`.
- [ ] **Step 2:** They fail. **Step 3: Implement.** `_COOKIE_SECONDS` goes. Existing tests keep their meaning; only the cookie's name and life change in them.
- [ ] **Step 4:** The whole suite passes. **Step 5: Commit** `A voting cookie that ends with the duel`

---

### Task 5: The box beside the vote

**Files:**
- Modify: `src/aiportal/frontdesk/app.py` (`matchup`, `react`), `templates/matchup.html`, `static/site.css`
- Test: `tests/test_frontdesk_cookies.py`

**Interfaces:**
- Consumes: `counting.*`, `Signer.count_cookie`, `read_count`.
- Produces: form field `count` with the value `yes`; in `create_app`, `consent(now) -> Consent | None`: the cookie's, when it is valid and stored.

Copy, exact, below the skip button inside the form:
- not counted: an unticked checkbox with the label `Remember this browser, so the site can count how many readers come back. You can vote without this.` and a link `Privacy` to `/privacy`
- counted: `This browser is counted among the readers who come back.` and the same link

Enter on the checkbox must not vote: a browser sends the form by its first button. So the first button in the form is one that is moved out of sight by the stylesheet (not `hidden` or `display: none`, which some browsers pass over), `tabindex="-1"`, `aria-hidden="true"`, `name="choice" value="stay"`; `react` answers it first of all with 204 and nothing else, so the page stays as it is, tick included. When the counting tables cannot be read, the page is shown as for a reader who is not counted, and the error is logged by type.

Rules: on `counted`, `not_counted` and `already`: a stored consent gets this day (`act`), ticked or not; without one, a tick makes a new one and sets `aiportal_count` with `max_age` = whole seconds to 00:00 UTC of its end day. A later vote does not set the cookie again. On any refusal nothing is counted. `sqlite3.Error` here is logged by type and the vote stands.

- [ ] **Step 1: Failing tests:** `test_the_box_is_not_ticked`; `test_voting_without_the_tick_counts_nobody` (no row, no second cookie); `test_the_tick_sets_a_cookie_that_ends_after_180_days` (at 12:00 UTC: 179.5 days in seconds); `test_the_tick_counts_with_a_skip_a_second_vote_and_a_vote_of_a_used_network`; `test_the_tick_does_not_count_when_the_form_is_refused_or_voting_has_closed`; `test_a_form_without_the_tick_withdraws_nothing`; `test_a_second_tick_keeps_the_first_number_and_end` (in both, the answer sets no `aiportal_count`); `test_whoever_is_counted_sees_that_and_no_box`; `test_after_the_end_the_box_is_back`; `test_a_stopped_number_is_not_brought_back_by_another_tab`; `test_a_vote_stands_when_counting_fails`; `test_no_counting_number_stands_in_a_reaction`; `test_any_other_value_of_the_field_is_no_tick`.
- [ ] **Step 2:** They fail. **Step 3: Implement.** **Step 4:** The whole suite passes.
- [ ] **Step 5: Commit** `The reader is asked before being counted`

---

### Task 6: The operator's details

**Files:**
- Create: `src/aiportal/frontdesk/operator.py`, `config/operator.toml`, `tests/test_frontdesk_operator.py`
- Modify: `src/aiportal/frontdesk/wsgi.py`, `src/aiportal/frontdesk/app.py` (`create_app(..., operator: Operator, ...)`), `ops/public/release.py`, `ops/public/README.md`, `README.md`, `tests/conftest.py`, `tests/served.py` (`environment` writes an invented `operator.toml` beside its `frontdesk.toml`)
- Test: also `tests/test_release.py`, `tests/test_frontdesk_served.py`, `tests/test_ops_public.py`

**Interfaces:**
- Produces: `Operator(name: str, name_el: str, address: str, address_el: str, email: str, host: str, host_el: str)`, frozen; `host` is the company the server is rented from; `load_operator(path: Path, *, public: bool) -> Operator`, raising `ConfigError`; `OPERATOR_FILE = "operator.toml"`; `Places.operator: Path` = `/etc/aiportal/operator.toml`.

`config/operator.toml`:

```toml
# Who runs the site, for the privacy page. This is the example: the public site refuses it.
# The real file stands only on the server, as /etc/aiportal/operator.toml. Never write real details here:
# this repository is public.
name = "Example Operator"
name_el = "Παράδειγμα Υπευθύνου"
address = "1 Example Street, 100 00 Example Town"
address_el = "Οδός Παράδειγμα 1, 100 00"
email = "operator@example.org"
# the company the server is rented from, and where it is
host = "Example Hosting, Example Town"
host_el = "Παράδειγμα Φιλοξενίας, Παράδειγμα"
```

Rules: `operator.py` reads the file itself, not through `read_settings`, whose message on broken TOML quotes the file (`newsroom_config.py:49-54`). Exactly the seven keys; each value a string, not blank, one printable line of at most 200 characters; `email` matches `[^@\s]+@[^@\s]+\.[^@\s]+`. A message names the file and the key, never the value, and for a file that is no TOML or no UTF-8 nothing of its text.

Release: among the checks before the stop, `sudo -u aiportal-web cat /etc/aiportal/operator.toml`; the output must pass every rule of `load_operator(public=True)`, written again in the script, which can import nothing of the program. A failure says `nothing was stopped`, names the file and the key, and never prints a value.

- [ ] **Step 1: Failing tests.** `test_frontdesk_operator.py`: a good file; each key missing, blank, of another type, with a line break; an unknown key; a missing file; broken TOML whose message does not hold the file's text; an example value refused in public and taken in development; the shipped file is wholly examples. `test_frontdesk_served.py`: the server ends with exit 3 and one line without a complete file. `test_release.py`: the exact list of commands gains the reading; unreadable, incomplete, example and broken files stop nothing, with no value in the output; `test_the_script_and_the_program_refuse_the_same_files`: one table of good and bad files, among them each bad file of `test_frontdesk_operator.py`, goes through both and gets the same answer.
- [ ] **Step 2:** They fail. **Step 3: Implement.** `ops/public/README.md` gains "Before the first release with the privacy page": make the file with mode 0644, owner root, before the release; and the note that copies of the database kept by hand hold the old numbers, with the command that lists files in the backups folder not named `aiportal-*.db`.
- [ ] **Step 4:** The whole suite passes. **Step 5: Commit** `The operator's details come from a file on the server`

---

### Task 7: The privacy page

**Files:**
- Create: `src/aiportal/frontdesk/templates/privacy.html`, `tests/data/privacy.txt`, `tests/test_frontdesk_privacy.py`
- Modify: `src/aiportal/frontdesk/app.py`, `templates/base.html` (a `<footer>` with the link `Privacy`), `templates/about.html` (Privacy, Problems), `static/site.css`, `tests/data/about.txt`

**Interfaces:**
- Consumes: `Operator`, `consent(now)`, `Signer.stop_value`, `is_stop_value`, `counting.stop`.
- Produces: `GET /privacy` (endpoint `privacy`), `POST /privacy/stop` (endpoint `stop_counting`).

The stop form is shown, once in each language, only to a counted reader; its hidden field is `value`. Order of checks in the POST: a foreign `Origin` 403, as for a vote; the vote's limiter, by `_rate_key(address)`, all requests without a usable address sharing one key. `_rate_key` now cuts an IPv6 address to its /64 network, so that the page's words about memory are true and one network cannot pass as many; then the cookie and the value: a missing, false or foreign one 400 `This page is out of date. Open the Privacy page again.` with a link `Privacy` to `/privacy` Then the number is erased, `aiportal_count` removed, and 303 to `/privacy`. No IPv4 address is needed.

The bold words that open a paragraph are headings, without their full stop or colon: `h2` in English; the Greek title is an `h2`, its parts `h3`. "Only if you tick the box beside the vote:" and the like stay as text. Under the `h1` stands a link `Ελληνικά` (`lang="el"`) to the Greek section.

English copy, exact (`{...}` from the operator's file):

> # Privacy
> **Who runs this site.** {name}, {address}. E-mail: {email}. There is no company behind it, and no advertising, no tracking and no cookie of anybody else.
>
> **Reading.** Reading the site sets no cookie and stores nothing about you. The site counts how many pages it serves each day, not who asked for them. It writes no reader's address to its logs.
>
> **Voting or skipping.** The site needs the following so that each reader votes once:
> - A cookie, `aiportal_vote`, with a random number for each matchup still open in which you voted or skipped. It ends when the last of them closes, at most a day later.
> - Beside your vote or skip: that number and a scrambled form of the network your address belongs to. Your address itself is not stored. Someone who holds the site's database could work out the network from the scrambled form. Both are erased shortly after voting has closed, normally within a quarter of an hour.
> - What stays: the vote or skip itself, its time, whether it counted, and the order in which you saw the answers. It then carries neither the number nor the network.
> - Your network's address is also held in memory, to limit how many requests one network can send in a minute. It is dropped at the first request the site gets after that minute.
>
> The legal ground is the operator's legitimate interest in a fair vote (GDPR, article 6(1)(f)). The cookie is needed for the vote you ask for, so the law does not require your consent for it (Greek law 3471/2006, article 4(5)).
>
> **Being counted as a returning reader.** Only if you tick the box beside the vote:
> - A second cookie, `aiportal_count`, with another random number. It ends 180 days after you ticked the box at the latest, and later visits do not lengthen it.
> - On the server: that number, the day it ends, and the days on which you sent a vote or skip. Not what you voted, on which matchup, or from where. On a day with very few votes, the day alone can hint at which vote was yours. All of it is erased when you press the button on this page, otherwise shortly after the 180 days, normally within a quarter of an hour. Deleting the cookie yourself does not erase it.
>
> The legal ground is your consent (GDPR, article 6(1)(a); law 3471/2006, article 4(5)). You can take it back here at any time, and you can vote without it.
>
> [counted: `This browser is counted.` and the button `Stop counting me`] [not counted: `This browser is not counted.`] [the database cannot be read: `The site cannot tell right now whether this browser is counted.`]
>
> **Backups.** The site keeps its fourteen latest daily backups, so erased data is normally gone from them after 14 days.
>
> **Who else handles this.** The site runs on a server rented from {host}. That company holds the data on the operator's behalf. Nobody else receives it.
>
> **Your rights.** You may ask the operator for access to your data, for its correction, erasure or restriction, and for a copy, and you may object to its use. The site cannot tell which numbers are yours unless you send the cookie's content. You may complain to the Hellenic Data Protection Authority, www.dpa.gr.

Greek copy, exact, in a `<section lang="el">` under it:

> # Απόρρητο
> **Ποιος έχει την ευθύνη του ιστοτόπου.** {name_el}, {address_el}. E-mail: {email}. Δεν υπάρχει εταιρεία πίσω από αυτόν, ούτε διαφημίσεις, παρακολούθηση ή cookies τρίτων.
>
> **Ανάγνωση.** Όταν απλώς διαβάζετε, ο ιστότοπος δεν τοποθετεί κανένα cookie και δεν αποθηκεύει τίποτα για εσάς. Μετρά πόσες σελίδες εμφανίζει κάθε μέρα, όχι ποιος τις ζήτησε. Δεν γράφει διευθύνσεις αναγνωστών στα αρχεία καταγραφής του.
>
> **Ψήφος ή παράλειψη.** Για να ψηφίζει ο κάθε αναγνώστης μία φορά, ο ιστότοπος χρειάζεται τα εξής:
> - Ένα cookie, `aiportal_vote`, με έναν τυχαίο αριθμό για κάθε ανοιχτή αναμέτρηση στην οποία ψηφίσατε ή επιλέξατε παράλειψη. Λήγει όταν κλείσει η τελευταία από αυτές, το πολύ μία ημέρα αργότερα.
> - Δίπλα στην ψήφο ή την παράλειψη: αυτόν τον αριθμό και μια κωδικοποιημένη μορφή του δικτύου στο οποίο ανήκει η διεύθυνσή σας. Η ίδια η διεύθυνση δεν αποθηκεύεται. Όποιος έχει στα χέρια του τη βάση δεδομένων του ιστοτόπου θα μπορούσε να βρει το δίκτυο από την κωδικοποιημένη μορφή. Και τα δύο διαγράφονται λίγο μετά το κλείσιμο της ψηφοφορίας, συνήθως μέσα σε ένα τέταρτο της ώρας.
> - Τι μένει: η ίδια η ψήφος ή η παράλειψη, η ώρα της, το αν μέτρησε, και η σειρά με την οποία είδατε τις απαντήσεις. Από τότε δεν συνοδεύεται ούτε από τον αριθμό ούτε από το δίκτυο.
> - Η διεύθυνση του δικτύου σας κρατιέται επίσης στη μνήμη, ώστε να περιορίζεται το πόσα αιτήματα στέλνει ένα δίκτυο το λεπτό. Σβήνεται με το πρώτο αίτημα που δέχεται ο ιστότοπος μετά από αυτό το λεπτό.
>
> Νομική βάση είναι το έννομο συμφέρον του υπευθύνου για μια δίκαιη ψηφοφορία (ΓΚΠΔ, άρθρο 6 παρ. 1 στ΄). Το cookie είναι απαραίτητο για την ψήφο που ζητάτε, γι' αυτό ο νόμος δεν απαιτεί τη συγκατάθεσή σας (ν. 3471/2006, άρθρο 4 παρ. 5).
>
> **Μέτρηση όσων επιστρέφουν.** Μόνο αν σημειώσετε το τετραγωνάκι δίπλα στην ψήφο:
> - Ένα δεύτερο cookie, `aiportal_count`, με έναν άλλο τυχαίο αριθμό. Λήγει το αργότερο 180 ημέρες αφότου σημειώσατε το τετραγωνάκι, και οι επόμενες επισκέψεις δεν το παρατείνουν.
> - Στον διακομιστή: αυτός ο αριθμός, η ημέρα λήξης του και οι ημέρες στις οποίες στείλατε ψήφο ή παράλειψη. Όχι τι ψηφίσατε, σε ποια αναμέτρηση ή από πού. Σε μια ημέρα με πολύ λίγες ψήφους, η ημέρα από μόνη της μπορεί να δείχνει ποια ψήφος ήταν η δική σας. Όλα διαγράφονται όταν πατήσετε το κουμπί αυτής της σελίδας, αλλιώς λίγο μετά τις 180 ημέρες, συνήθως μέσα σε ένα τέταρτο της ώρας. Αν σβήσετε εσείς το cookie, δεν διαγράφονται.
>
> Νομική βάση είναι η συγκατάθεσή σας (ΓΚΠΔ, άρθρο 6 παρ. 1 α΄· ν. 3471/2006, άρθρο 4 παρ. 5). Μπορείτε να την ανακαλέσετε εδώ όποτε θέλετε, και μπορείτε να ψηφίζετε χωρίς αυτήν.
>
> [`Αυτός ο browser μετριέται.` και το κουμπί `Μη με μετράτε πια`] [`Αυτός ο browser δεν μετριέται.`] [`Ο ιστότοπος δεν μπορεί να πει αυτή τη στιγμή αν αυτός ο browser μετριέται.`]
>
> **Αντίγραφα ασφαλείας.** Ο ιστότοπος κρατά τα δεκατέσσερα τελευταία ημερήσια αντίγραφα, οπότε όσα διαγράφονται φεύγουν κανονικά και από αυτά μετά από 14 ημέρες.
>
> **Ποιος άλλος τα διαχειρίζεται.** Ο ιστότοπος λειτουργεί σε διακομιστή που νοικιάζεται από την εταιρεία {host_el}. Η εταιρεία φυλάσσει τα δεδομένα για λογαριασμό του υπευθύνου. Κανείς άλλος δεν τα λαμβάνει.
>
> **Τα δικαιώματά σας.** Μπορείτε να ζητήσετε από τον υπεύθυνο πρόσβαση στα δεδομένα σας, διόρθωση, διαγραφή ή περιορισμό τους, καθώς και αντίγραφό τους, και μπορείτε να αντιταχθείτε στη χρήση τους. Ο ιστότοπος δεν μπορεί να γνωρίζει ποιοι αριθμοί είναι δικοί σας, αν δεν στείλετε το περιεχόμενο του cookie. Μπορείτε να υποβάλετε καταγγελία στην Αρχή Προστασίας Δεδομένων Προσωπικού Χαρακτήρα, www.dpa.gr.

About, section Privacy, becomes: `Reading the site sets no cookie. Voting or skipping sets one that ends when voting closes, and a second one only if you agree to be counted among the readers who come back. The Privacy page says what is kept, for how long, and who runs this site.` ("Privacy page" is the link.) Section Problems becomes: `To report a problem, write to the site's operator. The address is on the Privacy page.`

- [ ] **Step 1: Failing tests:** `test_the_page_says_this` (the text equals `tests/data/privacy.txt`, as for About); `test_every_page_leads_to_it`; `test_the_operator_s_details_are_escaped`; `test_reading_it_sets_no_cookie`; `test_only_a_counted_reader_sees_the_button`; `test_stopping_erases_the_number_its_days_and_the_cookie` (the voting cookie and today's names stay); `test_an_ipv6_reader_can_stop`; `test_a_reader_without_a_usable_address_can_stop`; `test_a_foreign_origin_cannot_stop`; `test_stopping_needs_the_value_of_this_cookie` (missing, false, another reader's); `test_the_eleventh_request_in_a_minute_is_refused`; `test_stopping_when_the_database_fails_keeps_the_cookie` (503, `The site could not do this right now. Please try again later.`, not the words about a vote); `test_ipv6_readers_of_one_network_share_a_limit`.
- [ ] **Step 2:** They fail. **Step 3: Implement.** **Step 4:** The whole suite passes.
- [ ] **Step 5: Commit** `A privacy page, and a way to stop being counted`

---

### Task 8: Acceptance (Controller)

- [ ] Go through the design's acceptance table line by line and name the test for each; write what is missing.
- [ ] **The former program:** a scratch clone at `0ae017b`, its own settings, data folder and database (proved isolated first), with an `operator.toml` beside its `frontdesk.toml`: it starts and answers 200.
- [ ] **The way over and back:** a copy of the latest backup, in the scratch folder, is upgraded: results of all duels equal before and after, no number of a closed duel left, `quick_check` ok.
- [ ] The site from the branch in Claude in Chrome with invented details: vote with and without the tick, the cookies, `/privacy` in both languages, stop, phone width.
- [ ] The owner reads the box, `/privacy` and About.
- [ ] A search of all commits to be pushed for the operator's details finds nothing (the search words stay outside the repository and the reports).
- [ ] agy-capstone until green, the owner confirms; then the test audit.
- [ ] With the owner's yes: merge, push, `/etc/aiportal/operator.toml`, release. Then live: duel 1 dated 25 December, one real vote with the owner's agreement, no number of a closed duel left after the first firing, `/privacy` 200 in public.
- [ ] The owner decides on the hand-kept copy of the database.

## Stand-downs

Panel round 1 (own pass 1 finding, agy 10): all folded. Two fixes differ from the proposed ones: the upgrade reads the clock once instead of erasing a second time, and the whole newsroom file stays checked at the front desk's start (decision 7).
Panel round 2 (agy, 3 findings, all MINOR): all folded, two of them as tests.
Review of Task 7 (18:13): the copy now names what stays with a vote, the stored end day, what deleting the cookie does not do, and when the network's address is dropped; the owner reads the changed sentences.
