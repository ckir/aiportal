# Capstone round 1 — plan F (the front desk), committed implementation

Commit range: `981023f..1d11989` on branch `f-front-desk` (HEAD is `1d11989`, clean working tree).

## Seats

### Boundary Smuggler
No new findings. URL integers are bounded by `_LARGEST_ID = 2**63 - 1` (`src/aiportal/frontdesk/app.py:38,314,354`). `POST` requests without `Content-Length` get 411 (`app.py:209-210`) and bodies are capped at 16 KiB (`app.py:41,189`). `Origin` is checked against `config.site_url` when present (`app.py:348-350`). `choice` is matched as text against `{"1": ..., "skip": None}` (`app.py:367-371`). Cookies and form tokens catch `(BadData, UnicodeError)` and validate types and formats (`src/aiportal/frontdesk/identity.py:79-88,103-130`). Jinja2 templates autoescape rendered content, and `printable()` strips non-printable characters from log lines (`src/aiportal/frontdesk/server.py:13-15`).

### State Corruptor
No new findings. `open_db` and `open_db_frontdesk` both set `PRAGMA busy_timeout = 5000` and `PRAGMA foreign_keys = ON`; `open_db` retries `database is locked` (`src/aiportal/db.py:170-179,212-258`). `_upgrade_from_1` re-reads `PRAGMA user_version` inside `BEGIN IMMEDIATE` (`db.py:182-195`), and `db-upgrade` holds `_newsroom_lock` (`src/aiportal/cli.py:187`). Reaction saving is a single `INSERT INTO reaction ... SELECT ... FROM matchup WHERE ...` inside `BEGIN IMMEDIATE` (`src/aiportal/frontdesk/store.py:16-24,76-81`), so closing time, one-per-reader, and one-per-range are decided atomically under the write lock. When a reader has no cookie, `FormToken.reader` carries a fresh id generated on `GET` without setting a cookie (`app.py:328`), and `POST` falls back to `token.reader` (`app.py:372`), so a double-click resolves to one reader and returns `already` with the same cookie on both 303s.

### Mechanism Gamer
No new findings. `_visible(view, now)` reveals authors only when `now >= view.voting_closes_at or view.reaction is not None` and shares only when closed (`app.py:117-120`). `form_token` hides entry ids behind HMAC-SHA256 tags keyed by the server secret, matchup id, reader id, issued timestamp, and entry id (`identity.py:90-101`). `feed.build` emits results and author names only when `now >= view.voting_closes_at` (`src/aiportal/frontdesk/feed.py:70-72`). The partial unique index `reaction_counted_range` (`db.py:124`) enforces one counted reaction per `(matchup_id, range_digest)`. `_standings` and `attempts_by_editor` exclude open matchups (`app.py:166`, `store.py:148`).

### Protocol Pedant
No new findings. `Signer` uses distinct `URLSafeSerializer` salts (`"reader"`, `"form"`). `read_form_token` verifies exact dict keys, exact `type(...) is int` / `str`, `from_db(issued_text)` validity, `timedelta(0) <= now - issued <= max_age`, and exact tag set equality (`identity.py:112-129`). SQLite constraints enforce `(kind = 'vote') = (entry_id IS NOT NULL)`, composite FK `(matchup_id, entry_id)`, `entry_matchup_family`, `reaction_matchup_reader`, and `reaction_counted_range` (`db.py:107-124`). `feed.py` strips XML 1.0 illegal characters (`feed.py:15,46`), emits UTF-8 with XML declaration, and uses RFC 2822 `pubDate` via `format_datetime`. Timestamps use fixed-width UTC ISO-8601 with microseconds and `Z` (`db.py:261-270`).

### Cascade Analyst
No new findings. `open_db_frontdesk` raises `DatabaseError` for missing/old/version-0 databases and `sqlite3.OperationalError`/`OSError` for locks and unreadable paths; `app.py:242-251` maps all of them (when `g.get("used_database")`) to 503 with one address-free, cookie-free log line. `load_or_create_secret` creates the file with mode `0o600` using `O_CREAT | O_EXCL` and delegates to `read_gateway_key`. Note: corrupting the database outside the newsroom/upgrade to leave a published matchup with `NULL` `range_v4_bits` or zero entries would raise `TypeError` or `ValueError` in `range_digest`/`feed._results`, but neither `newsroom.py:430-437` nor `_UPGRADE_FROM_1` (`db.py:136`) produces such a row.

## Open questions
1. **Weakest seam**: Rather than `_visible` / `feed.build` / SQL (which all agree on `now >= view.voting_closes_at` and `voting_closes_at <= :now`), the weakest operational point is that the per-reader reveal depends entirely on the `aiportal_reader` cookie; clearing cookies or switching browsers hides a reader's previous reaction and lets them see the unrevealed view again (by design, without JavaScript or accounts).
2. **Reaction differing from what the page showed**: None found. The form token HMAC binds the exact displayed column order, matchup id, reader id, issued time, and network digest.
3. **Partial unique index + `INSERT ... SELECT` for one counted reaction per /24**: It is the right mechanism. Under `BEGIN IMMEDIATE`, it eliminates check-then-act races between concurrent reactions and between a reaction and voting close without requiring a separate coordination service.
4. **Reachability**: Everything cited above is reasoned from reading the committed source at `1d11989`; the test suite was not run per brief.

```json
[]
```

## Not examined
- `tests/test_frontdesk_*.py`, `tests/frontdesk_data.py`, `tests/test_db.py`, `tests/test_cli.py`
- `docs/superpowers/plans/2026-12-25-aiportal-f-front-desk.md` and `docs/superpowers/specs/2026-12-22-aiportal-design.md`
- Runtime behavior under pytest or live Flask/Werkzeug/Jinja2/`itsdangerous` (marked `reasoned`).
