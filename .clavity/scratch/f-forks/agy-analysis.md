# Plan F (front desk): four design forks — agy-first round 1

## Fork 1 — Web framework and templates

**Choice:** **Flask 3.1.3 + Jinja2** (plus Waitress or Gunicorn in plan D for the Unix domain socket behind Caddy; Flask's built-in dev server is only for local Plan F).

**Packages:** `flask` (brings `jinja2`, `werkzeug`, `itsdangerous`, `click`, `markupsafe`, `blinker` — 7 packages total, per the brief's `uv pip compile` measurement). Note: I have not read Flask 3.1.3's source on Python 3.14, so compatibility and exact `itsdangerous` / `werkzeug` behavior below are marked as hypotheses.

**Why Flask + Jinja2:**
- `src/aiportal/db.py:122-176` uses the blocking stdlib `sqlite3` module with `PRAGMA busy_timeout = 5000` (`db.py:128`) and `BEGIN IMMEDIATE` (`db.py:168`). WSGI matches blocking `sqlite3` directly: one request per worker thread/process, no event loop to block, no `run_in_executor` wrapper needed.
- Jinja2 renders server-side HTML with autoescaping enabled by default (hypothesis: standard Jinja2 `Environment` default in Flask's `Flask` app) so pages work with zero JavaScript (`docs/superpowers/specs/2026-12-22-aiportal-design.md:493`) and untrusted model output is never emitted as raw markup (`design.md:310-311`).
- Signed cookies (`itsdangerous` / Flask's `session` or explicit `URLSafeSerializer` with `HttpOnly`, `SameSite=Lax`, `Secure` in production) and a CSRF form token (`hmac.compare_digest` over a per-session or stateless signed token) come without extra dependencies (hypothesis).
- Plan D connects Caddy over a local Unix socket (`design.md:389-391`). Gunicorn/Waitress/uWSGI all bind `unix:/path/to.sock` cleanly (Waitress does not natively bind Unix sockets on all configs—hypothesis—so **Gunicorn** is the standard choice on Linux).
- Why not the others: Starlette/FastAPI/Litestar are ASGI (async) over a blocking `sqlite3` layer with heavier dependency trees (9/16/22 packages); stdlib `http.server` + `string.Template` has no autoescaping, no routing helpers, and forces hand-rolling cookie signing and HTTP edge cases.

**Test that would show this wrong:** In plan D or load testing, Flask + Gunicorn fails to install/run cleanly on Python 3.14, fails to bind/serve over a Unix socket with Caddy stripping forged `X-Forwarded-For` headers, or leaks unescaped model HTML in a rendered matchup page.

---

## Fork 2 — Rating method and the minimum-votes rule

**Choice:** **Regularized Bradley-Terry (BT) fitted over all counted pairwise results with a virtual-draw / Laplace prior**, **plus** honest display of raw W–L record and vote counts alongside it (and no numeric rating shown until enough data exists).

**Unit of result:** **Each counted vote** in a closed, qualifying matchup produces `k - 1` pairwise wins for the chosen entry's model family over the other `k - 1` entries' model families (with `k = 3`, one vote = 2 pairwise wins). Wait: counting per vote matches `design.md:369-370` ("as pairwise results (the favourite beats each other entry in that matchup)"). Using only one "matchup winner" would discard margin of victory and take much longer to gather signal.

**Formula and constants (honestly uncalibrated):**
Let model $i$ have strength parameter $\theta_i \in \mathbb{R}$ (log-odds skill), with $\sum_i \theta_i = 0$ (or equivalently anchored with a Gaussian prior). Maximize the penalized log-likelihood:
$$\mathcal{L}(\theta) = \sum_{(i,j)} w_{ij} \log \sigma(\theta_i - \theta_j) - \frac{\lambda}{2} \sum_i \theta_i^2$$
where $w_{ij}$ is the count of counted pairwise wins of model $i$ over model $j$, $\sigma(x) = 1/(1+e^{-x})$, and $\lambda > 0$ is an L2 ridge prior pulling every model toward $\theta_i = 0$ (displayed as $R_i = 1500 + 400 \cdot \theta_i / \ln 10$).
- **Candidate starting constants (NOT justified by any data in this repo):**
  - Prior strength: $\lambda = 1.0$ (equivalent to roughly 1–2 prior virtual games per opponent pulling toward even odds).
  - Minimum counted votes for a matchup to count: **`min_votes_per_matchup = 5`** (as a configurable setting in `config/newsroom.toml` or `frontdesk.toml`, matching `design.md:367-368`).
  - Minimum qualifying matchups before a model shows a numeric rating on the leaderboard: **`min_matchups_for_rating = 3`**.
- **Order independence:** Unlike Elo applied in time order, Bradley-Terry is order-independent (deterministic given the database state) and does not reward appearing in more matchups: the ridge prior shrinks low-sample models toward 1500 instead of letting them spike or drift.
- **When there is too little data:** Show each model's name, qualifying matchups played, W–L pairwise record (or first-place votes), and the literal label **"Not enough votes yet"** (or "Pending") instead of a numeric score.

**Test that would show this wrong:** With synthetic vote histories (e.g., 1 strong model, 1 weak model, 1 low-appearance model, and 1 balanced matchup with 5 votes), either a single upset swings a model's rank wildly, or a model that appears in 2× as many matchups with the same win rate ranks systematically higher.

---

## Fork 3 — New tables, and the `entry` family rule

**Choice:**
1. **Separate `reaction` table with a `kind` column (`'vote'` or `'skip'`)** rather than separate `vote` and `skip` tables — because a single `UNIQUE (matchup_id, reader_id)` and a single `UNIQUE (matchup_id, net_digest)` then enforce **both** "one vote or skip per reader per matchup" **and** "skip uses up the network range's vote without casting it" (`design.md:330-331`) atomically inside SQLite with zero cross-table races.
2. **Store `reader_id` directly** (no separate `reader` table needed for Plan F, unless you want a `last_seen_day` table later; `design.md:459-460` can be computed directly from `reaction.created_at` grouped by `reader_id`).
3. **Conditional `INSERT ... SELECT` inside `BEGIN IMMEDIATE` + `CHECK` + `UNIQUE` indexes** (not triggers) for the late-vote / after-skip refusal (`design.md:320-321`). Triggers work too, but a conditional `INSERT ... SELECT ... WHERE matchup.state = 'published' AND matchup.voting_closes_at > ?` is easier to read, test, and inspect in Python with `cursor.rowcount`.
4. **Add `UNIQUE (matchup_id, family)` on `entry`** (`TODO.md:88-89`): yes, add it in the schema migration. `newsroom.py:416-418` and standby exclusion already enforce it in code; making the DB enforce it prevents a future bug from breaking the invariant.
5. **Schema migration (version 1 -> 2):** Explicit idempotent migration function in `src/aiportal/db.py` wrapped in `BEGIN IMMEDIATE ... PRAGMA user_version = 2; COMMIT;` that adds the new tables, adds the `entry_matchup_family` unique index (first checking no duplicate `(matchup_id, family)` exists), and leaves existing rows untouched.

**Proposed SQL (schema version 2):**
```sql
CREATE TABLE IF NOT EXISTS matchup_meta (
    matchup_id INTEGER PRIMARY KEY REFERENCES matchup,
    range_salt TEXT NOT NULL,
    ipv4_prefix INTEGER NOT NULL,
    ipv6_prefix INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS matchup_order (
    matchup_id INTEGER NOT NULL REFERENCES matchup,
    reader_id TEXT NOT NULL,
    entry_order TEXT NOT NULL,  -- JSON array of entry ids, shuffled once per reader
    created_at TEXT NOT NULL,
    PRIMARY KEY (matchup_id, reader_id)
);

CREATE TABLE IF NOT EXISTS reaction (
    id INTEGER PRIMARY KEY,
    matchup_id INTEGER NOT NULL REFERENCES matchup,
    reader_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('vote', 'skip')),
    entry_id INTEGER REFERENCES entry,
    net_digest TEXT NOT NULL,
    counted INTEGER NOT NULL CHECK (counted IN (0, 1)),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'vote' AND entry_id IS NOT NULL) OR (kind = 'skip' AND entry_id IS NULL)),
    UNIQUE (matchup_id, reader_id)
);

-- At most one counted reaction (vote OR skip) per network range per matchup.
CREATE UNIQUE INDEX IF NOT EXISTS reaction_counted_range
    ON reaction (matchup_id, net_digest) WHERE counted = 1;

-- Enforce one entry per family per matchup at the DB layer (TODO.md:88-89).
CREATE UNIQUE INDEX IF NOT EXISTS entry_matchup_family
    ON entry (matchup_id, family);
```

**Note on `reaction` insert semantics:**
- Inside `BEGIN IMMEDIATE`:
  1. Check `matchup` exists, `state = 'published'`, and `voting_closes_at > now_iso` (conditional `INSERT ... SELECT`).
  2. If `entry_id` is not null, verify `entry.matchup_id = matchup_id` (or enforce via composite FK `(matchup_id, entry_id)` referencing `entry(matchup_id, id)` with `UNIQUE(matchup_id, id)`).
  3. Set `counted = 1` if no row exists for `(matchup_id, net_digest)` with `counted = 1`; else `counted = 0`.
  4. If the partial unique index `reaction_counted_range` rejects the insert (should not happen under `BEGIN IMMEDIATE`, or if a race occurs on retry), re-read and fall back to `counted = 0` so the later voter from that range still gets `counted = 0` and sees the authors (`design.md:331-333`).
- Notice how `reaction_counted_range` cleanly handles the `design.md:330-331` rule: **even a skip** inserts with `counted = 1` if it is the first action from that range, permanently claiming the range slot so a subsequent vote from that range gets `counted = 0`.

**Test that would show this wrong:** Two concurrent requests (or sequential: skip then vote) from the same `net_digest` on an open matchup result in two rows with `counted = 1`, or a vote inserted 1 ms after `voting_closes_at` is accepted.

---

## Fork 4 — Two writers on one database

**Choice:** **Keep one SQLite file in WAL mode** with `PRAGMA busy_timeout = 5000` (`src/aiportal/db.py:128`) and short `BEGIN IMMEDIATE` transactions (`db.py:168`), **plus** fixing the first-open WAL race (`TODO.md:72-74`). No separate votes DB and no heavy retry framework.

**Details:**
- **Who creates/migrates the schema:** **Only the newsroom (or an explicit `aiportal db-migrate` operator CLI command)** creates or migrates the database file. The front desk must **never** create or migrate the schema (`design.md:470-476`).
- **Front desk startup/request behavior when DB is missing or at wrong version:** It uses a read/write open that checks `PRAGMA user_version == SCHEMA_VERSION` without calling `executescript(_SCHEMA)` or `PRAGMA journal_mode = WAL`. If the file does not exist or has an older/newer version, the front desk fails fast on startup with a clear error (or returns HTTP 503 on vote/write while serving nothing broken, never silently creating a fresh empty DB).
- **Fixing `TODO.md:72-74`:** In `open_db` (`src/aiportal/db.py:122-137`), set `PRAGMA busy_timeout = 5000` *before* calling `_is_new` or `PRAGMA journal_mode = WAL`, and wrap the initial `journal_mode = WAL` call in a short retry loop on `sqlite3.OperationalError: database is locked`. Right now, `_is_new` runs at line 127 *before* `busy_timeout = 5000` is set at line 128!
- **Why not a separate votes database:** A separate DB breaks cross-table atomicity and foreign keys (`reaction.matchup_id -> matchup.id`, `reaction.entry_id -> entry.id`), and breaks the atomic `INSERT ... SELECT ... WHERE matchup.voting_closes_at > ?` check.

**Test that would show this wrong:** Two processes opening a brand-new DB simultaneously fail with `database is locked`, or a stress test firing 20 concurrent vote POSTs while the newsroom runs `settle()` produces unhandled `OperationalError` 500s instead of completing within `busy_timeout`.

---

## Answers to the 4 open questions

1. **Per-fork choices, packages, SQL, rating formula, constants:** Given above with `path:line` citations (`src/aiportal/db.py:122-176`, `src/aiportal/newsroom.py:405-444`, `TODO.md:72-74,88-89`, `docs/superpowers/specs/2026-12-22-aiportal-design.md:310-391,470-493`). Unread library details (Flask 3.1.3 / Gunicorn / Jinja2 autoescaping on Python 3.14) are marked as hypotheses.
2. **Where is the weakest part? Is the brief's guess right?** **Partly, yes, but the sharper weak point is actually the `reaction` -> `entry` cross-matchup integrity + the `open_db` ordering bug (`db.py:127-129`).** Under SQLite `BEGIN IMMEDIATE` in WAL mode, two concurrent requests from one reader or one network range are strictly **serialized** — they cannot both commit `counted = 1` if `reaction_counted_range` is a partial unique index. The real concurrency bug waiting to bite is:
   - `db.py:127` runs `_is_new()` *before* `busy_timeout = 5000` (`db.py:128`).
   - In Fork 3, `entry_id REFERENCES entry` alone does **not** guarantee `entry.matchup_id == reaction.matchup_id` (a crafted POST could vote for an entry from a different matchup). That needs either a composite FK `(matchup_id, entry_id)` referencing `entry(matchup_id, id)` or the `INSERT ... SELECT` join.
3. **Missing option or whole fork the plan will trip over:**
   - **WSGI server / Unix socket runner for Plan D** (Gunicorn vs Waitress vs uWSGI) and how `REMOTE_ADDR` / Caddy's trusted proxy header is read so forged headers are ignored (`design.md:388-392`).
   - **Cookie secret generation, rotation, and `matchup_meta.range_salt` creation:** Who generates `range_salt` for each matchup (newsroom on `settle` when publishing, or front desk lazily on first view)? If the front desk creates it lazily, two first-hit requests can race unless `INSERT OR IGNORE` is used. Having the newsroom generate `range_salt` inside `settle()` (`newsroom.py:426-431`) avoids that race completely.
   - **Per-reader column shuffle (`matchup_order`):** If a reader has **not** voted yet and no cookie is allowed before acting (`design.md:458-461`: *"the cookie is set only when a reader votes, skips or appreciates"*), you **cannot** persist a per-reader `matchup_order` row in the database before they act! For un-acted visitors, shuffle deterministically or per-render in memory and avoid setting a cookie until they POST a vote or skip.
4. **Is "a rating" even the right thing to show while votes are this few?** **No.** With 1 matchup published, 7 families, 3 entries per matchup, and an unknown (likely handful) vote volume per matchup, **no** paired-comparison rating's constants ($\lambda$, `min_votes_per_matchup`) can be justified from anything measurable in this repository. Showing a number like `1512` from 4 votes creates false precision. Show **raw counted votes and W–L counts** with an explicit `"Not enough votes yet"` label until qualifying matchups actually accumulate, and keep the Bradley-Terry math ready behind a minimum-data threshold.
