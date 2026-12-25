# Adversarial Panel Review & Architecture Fork Consult: `aiportal` First-Version System Shape

- **Reviewed Artifacts:**
  - `README.md` (lines 1-23)
  - `.clavity/seams/architecture-first.md` (lines 1-75)
- **Closed Upstream Decisions (honored, not re-opened):**
  - Scope: open-ended prompt arena + one sourced news category ("Developments in AI"), English, text-only, model bylines, model profile pages, reader reactions, public model ranking, RSS feed; no login, comments, translation, or multimedia yet (`architecture-first.md:9-14`).
  - Orchestrator is a MODEL acting as editor-in-chief (chooses stories and prompts); plain code handles scheduling, calling models, standby substitution, and attribution (`architecture-first.md:15-16`).
  - Hand-kept 9-id editor roster (1 per model family); plain code checks every finished article (complete, long enough, not a refusal) and substitutes a standby (`architecture-first.md:17-18`).
  - 24-hour blind reveal rule on head-to-heads: anonymous for 24h; reacting or pressing `"skip and reveal"` reveals authors at once; at 24h voting locks and bylines become public everywhere; RSS carries an authorless head-to-head item while voting is open and a results item after (`architecture-first.md:19-21`).
  - Hosted on the owner's Linux machine (`8 cores, 23 GB RAM, 43 GB free disk, Python 3.14.4, uv, Caddy on 80/443, Docker; Postgres 18 on 5432 and Redis on 6379 belong to other work; FreeLLMAPI desktop app in owner's login session on 127.0.0.1:31415`), public from Day 1 (`architecture-first.md:22-32`).
- **Seats Convened:** State Corruptor, Cascade Analyst, Blindspot Auditor, Mechanism Gamer
- **Seats Consciously Dropped:** Axiom Breaker and Literal Implementer (used in earlier rounds; no plan text exists yet)

---

## Executive Recommendation

**Recommended Shape -- Option B (`Newsroom + Front Desk`), hardened with four concrete mechanisms `architecture-first.md:54-57` does not yet state:**
1. **No DB Server -- Dedicated Embedded SQLite WAL File (`data/aiportal.db`):** Isolate `aiportal` completely from the machine's unrelated PostgreSQL 18 and Redis instances (`architecture-first.md:27-28`). Stage all RSS fetches and `127.0.0.1:31415` LLM/standby calls in memory inside `newsroom` (under an OS `flock` single-flight lock), then commit an entire validated story or multi-entry head-to-head matchup in a single `<5ms` [HYPOTHESIS] `BEGIN IMMEDIATE` transaction (`journal_mode=WAL`, `busy_timeout=5000`).
2. **Clock-Derived 24h Lock & Reveal (`now >= reveal_at`) Instead of a Mutating Cron Job:** Persist immutable `published_at` and `reveal_at = published_at + 86400` on each matchup row. `front desk` derives lock state, public bylines (on matchup pages and `/models/<id>`), atomic SQL vote-cutoff (`WHERE reveal_at > unixepoch()`), AND the post-24h RSS results `<item>` purely from `now >= reveal_at` at read/vote time -- zero reveal cron job that can double-fire or stall when `newsroom`/gateway is down.
3. **Verified Gateway Attribution (`(c)`):** `newsroom` calls `127.0.0.1:31415` with `stream=false` and `X-FreeLLM-Cache: off` [unstated in `architecture-first.md`], reads the actual answering model from `X-Routed-Via` / `response.model`, and rejects any behind-the-scenes gateway failover to a non-roster model or duplicate matchup family onto a standby.
4. **Subnet-Capped Reaction Weighting (`(d)`) & `systemd` Supervision + Explicit Desktop Gap (`(e)`):** Run `front desk` (`127.0.0.1:<port>`, `systemd` `Restart=always`) behind Caddy (`trusted_proxies` client IP) and `newsroom` via `systemd` `.timer` + CLI hook; cap total effective ranking weight per `(/24 IPv4 or /48 IPv6 subnet, matchup_id)` to `1` vote equivalent [HYPOTHESIS] (so single-source bursts cannot move rankings arbitrarily without blocking legitimate NAT readers from seeing reveals); and explicitly document under `(e)` that the login-session FreeLLMAPI desktop app (`127.0.0.1:31415`) requires desktop login/autostart after an OS reboot while `front desk` returns automatically.

- **Main Tradeoff:** `front desk` renders HTML/RSS dynamically from SQLite on request (or behind a short micro-cache) rather than letting Caddy serve static files straight off disk as in Option C, trading C's zero-Python static read path for **eliminating C's 24-hour static-rewrite/blindness contradictions and A's single-process crash/hang blast radius**.

---

## Panel Findings

### Seat 1: State Corruptor
*Voice: Hunts torn writes, double/missed transitions, boundary clock races, and overlapping timers.*

#### Finding SC-1 [BLOCKING]: A job-driven 24-hour reveal (`architecture-first.md:19-21`) can fire never, late, or twice under Options A, B, and especially C
- **Section:** `architecture-first.md:19-21,41-43,50-62`
- **Defect:** None of Options A, B, or C states *what mechanism* executes `"at 24 hours voting locks and bylines become public everywhere. RSS carries a head-to-head without authors while voting is open and a results item after"` (`:20-21`).
- **Mechanism:**
  - Under **Option C** (`:59-62`), Caddy serves static HTML and feed files written by `newsroom`. At `t = 24h`, static files on disk do not update themselves: a background rewriter must run. If `newsroom` is mid-hang on slow gateway retries, crashed, or aborted because `127.0.0.1:31415` is offline (`(a)`), **the static HTML stays anonymous past 24h and the RSS results item never appears**; conversely, if a crash happens *between* rewriting the HTML file and updating a DB flag, the next retry emits a duplicate RSS results item or overwrites counts.
  - Under **Option B** as written (`:55-57`), `front desk` *"only reads articles and records reactions"*, implying only `newsroom` mutates article state. If `newsroom` owns a `UPDATE matchups SET revealed=1` sweep, any `newsroom` stall delays both the voting lock and the reveal.
- **Consequence:** Votes stay open past 24h while some surfaces show authors, or reveals never fire during gateway downtime. **Explicit mechanism required (not in fork file):** Eliminate the reveal job entirely; store `reveal_at = published_at + 86400` at creation and compute `is_locked_and_public = (now >= reveal_at)` deterministically on every read, RSS render, and vote write inside `front desk`.

#### Finding SC-2 [BLOCKING]: Votes arriving after lock (`:20`) via stale tabs, clock skew, or `"skip and reveal"` state promotion
- **Section:** `architecture-first.md:19-20,44-45`
- **Defect:** A reader opens a matchup at `23h59m` (or reads a cached page under C) and submits `POST /react` at `24h00m05s` after bylines are already public in `/feed.xml` and `/models/<id>`; or a reader clicks `"skip and reveal"` (`:19-20`), sees who wrote each entry, and then submits a scoring reaction on the same session.
- **Mechanism:** None of A, B, or C states server-side atomic cutoff enforcement or state transitions per voter token. Checking `if now < reveal_at:` in Python *before* executing an `INSERT` leaves a TOCTOU window and fails completely if `reveal_at` is only enforced in HTML templates. Similarly, if `"skip and reveal"` reveals authors via a stateless response without recording `(voter_token_hash, matchup_id, status='skipped_unblinded')`, the same browser can immediately `POST /react` with full author knowledge.
- **Consequence:** Unblinded post-lock and post-skip votes enter the blind ranking. **Explicit mechanism required (not in fork file):** Single-statement conditional insert (`INSERT INTO reactions ... SELECT ... FROM matchups WHERE id = ? AND reveal_at > unixepoch() AND NOT EXISTS (SELECT 1 FROM voter_actions WHERE voter_hash = ? AND matchup_id = ?)`).

#### Finding SC-3 [BLOCKING]: Overlapping timers and operator hooks (`README.md:5`, `architecture-first.md:51-62`) cause duplicate articles, torn static files, and multi-worker scheduler duplication
- **Section:** `README.md:5-6`; `architecture-first.md:15-18,42-43,50-62`
- **Defect:** Content production can be triggered *either* on a timer *or* by operator-defined hooks (`README.md:5`), and a single run across orchestrator + 9 models + standby retries (`:15-18`) can take many minutes under tight free-tier timeouts (`:32`). No option states an overlap guard.
- **Mechanism:**
  - In **Option A** (`:50-52`), running an in-process scheduler inside a standard multi-worker Python WSGI/ASGI server (e.g., `uvicorn --workers 4`) boots **4 independent schedulers** firing simultaneously at every tick!
  - In **Options B & C**, a manual operator hook (`README.md:5`) fired while a scheduled timer tick is still waiting on slow LLM standbys runs two `newsroom` processes concurrently: both pick the same top news URLs, race the single FreeLLMAPI key (`:30`), and under **Option C** (`:60`) overwrite static `.html` and `feed.xml` files concurrently -- serving torn, half-written HTML/XML directly through Caddy (violating `(b)`, `:42-43`, unless temp-file + `fsync` + `os.replace()` is used, which C does not state).
- **Consequence:** Duplicate stories, corrupted static files in C, and 4x quota exhaustion in multi-worker A. **Explicit mechanism required (not in fork file):** OS-level `flock -n` around `newsroom` (kernel-released on SIGKILL/OOM), unique DB index on `(edition_date, canonical_source_url)`, and whole-matchup transactions (never committing 1 entry of a head-to-head before the 2nd entry passes validation, `:18,42-43`).

#### Finding SC-4 [MATERIAL]: Long-lived write transactions in Option A/B block reactions (`SQLITE_BUSY`) or expose partial editions
- **Section:** `architecture-first.md:41-43,51-57`
- **Defect:** Option B says `newsroom` *"talks to the gateway, and writes finished articles as single transactions"* (`:55-56`), without stating the database engine or transaction scope around network I/O.
- **Mechanism:** In SQLite (if chosen to avoid shared Postgres 18), only one writer can hold a write lock at a time. If `newsroom` begins a transaction (or ORM unit-of-work flush) while still making gateway/feed calls or computing rankings slowly, `front desk`'s concurrent `POST /react` calls fail with `SQLITE_BUSY` after timeout -- violating Goal (`:36-37`, site stays correct while production is slow/failing).
- **Consequence:** Reaction drops during slow LLM runs unless **zero network calls ever occur inside a DB transaction** and WAL + `busy_timeout` + `BEGIN IMMEDIATE` are explicitly configured.

---

### Seat 2: Cascade Analyst
*Voice: Traces multi-component failure cascades across reboots, gateway death, disk exhaustion, and DB outages.*

#### Finding CA-1 [BLOCKING]: FreeLLMAPI is a login-session desktop app (`:29-31`) -- an unattended reboot leaves `127.0.0.1:31415` dead
- **Section:** `architecture-first.md:29-31,41-42,45-46`
- **Defect:** `127.0.0.1:31415` runs inside the owner's interactive desktop login session, *not* as a `systemd` system service (`:30-31`).
- **Mechanism:** After a power loss or kernel reboot (`(e)`), Linux boots to the display manager login prompt: Caddy and system `systemd` units start, **but FreeLLMAPI does NOT start until the owner logs into the desktop GUI** (nor does it restart automatically if the Electron/desktop process crashes mid-week unless supervised in the user session).
  - In **Option A** (`:50-52`), any startup check against `127.0.0.1:31415`, or synchronous/unbounded retry loop inside the shared process, takes down or starves the public web app right after reboot -- violating both `(a)` and `(e)`.
  - In **Options B & C**, `front desk` / Caddy comes right back via `systemd` (`(a)` holds!), while `newsroom` fails fast with `ECONNREFUSED` until desktop login. Under `(e)` (`:45-46`: *"brings everything back without hand work, or the part that cannot come back is named"*), none of A/B/C yet names `systemd` units for `aiportal` OR explicitly names the FreeLLMAPI desktop app as the non-auto-starting component.
- **Consequence:** Silent post-reboot production halt (or total site outage in naive A) unless `front desk` + `newsroom.timer` are `systemd` system/lingering units, `newsroom` fails fast (`<3s` connect timeout [HYPOTHESIS]) with zero impact on `front desk`, and the FreeLLMAPI desktop login-session dependency is explicitly named per `(e)`.

#### Finding CA-2 [MATERIAL]: Using the machine's existing PostgreSQL 18 (`5432`) or Redis (`6379`) couples public uptime to unrelated dev work
- **Section:** `architecture-first.md:27-28,36-37,51,55`
- **Defect:** Options A and B specify *"one database"* (`:51,55`) on a machine where PostgreSQL 18 and Redis *"both belong to other work on the machine"* (`:28`).
- **Mechanism:** On a personal workstation, other projects routinely restart Postgres/Redis containers/services, run heavy queries, exhaust `max_connections`, or upgrade schemas. If `aiportal` shares Postgres 18, another project's DB restart takes the live public `aiportal` down (`502/500`), violating Goal (`:36-37`). And if Postgres is unavailable mid-run in B, both `front desk` and `newsroom` go completely dark.
- **Consequence:** Give `aiportal` its own self-contained **SQLite WAL file** (zero shared DB daemon). If SQLite itself is locked/corrupted or read-only, `front desk` should serve reads with `mode=ro` fallback and return clean `503` only on `POST /react` rather than crashing.

#### Finding CA-3 [MATERIAL]: 43 GB free disk (`:26`) shared with workstation workloads + Docker + Postgres creates a full-disk cliff
- **Section:** `architecture-first.md:22,26-28,60`
- **Defect:** 43 GB free disk (`:26`) on an active dev workstation with Docker and Postgres 18 can drop to `0 B` from unrelated Docker pulls/builds or unbounded public scanner access logs.
- **Mechanism:** Under **Option C** (`:60`), rewriting `index.html` or `feed.xml` on `ENOSPC` without `write-temp + fsync + rename` truncates existing published pages to 0 bytes (destroying `(a)` and `(b)`!). Under **Options A & B**, `ENOSPC` causes `SQLITE_FULL` / Postgres WAL panic; worse, if `aiportal`'s own scraped-HTML logs or unrotated Caddy logs fill those 43 GB, `aiportal` wedges the owner's *entire workstation* (Postgres 18, desktop login!).
- **Consequence:** Store only bounded plain-text extracts (never raw HTML), cap Caddy/journald log sizes, cap DB reaction rows/rate, and pre-check `statvfs` free disk (`>= 2 GB` [HYPOTHESIS]) before `newsroom` runs.

#### Finding CA-4 [MATERIAL]: Gateway silent failover to an off-roster or duplicate-family model breaks `(c)` against `:17`
- **Section:** `architecture-first.md:17-18,29-30,43-44`
- **Defect:** Criterion `(c)` requires showing *"the model that the gateway reports actually answered"* (`:43-44`), while `:17` limits editors to the **9-id roster, one per model family**.
- **Mechanism:** FreeLLMAPI (`127.0.0.1:31415`) can fail over on 429s or return cached responses unless `stream=false` and `X-FreeLLM-Cache: off` are sent [unstated in `architecture-first.md`]. If `X-Routed-Via` / `response.model` reports an answering model *outside* the 9-id roster (or matching the other contestant's family), publishing it breaks `:17`, whereas publishing the requested ID breaks `(c)`.
- **Consequence:** Plain code (`:18`) must treat `(answering_model not in roster OR answering_family already in matchup)` identically to a refusal/incomplete draft: discard and substitute a standby!

---

### Seat 3: Blindspot Auditor
*Voice: Audits public exposure of a personal machine, irreversible leaks, and operator blindspots.*

#### Finding BA-1 [BLOCKING]: Public internet traffic hitting the owner's personal dev machine (`:22,26-31`) exposes localhost services via SSRF and browser XSS unless strictly sandboxed
- **Section:** `architecture-first.md:11-12,22,27-31,57`
- **Defect:** Running a public web app + automated URL scraper on the owner's daily login machine (`:22,30-31`) alongside `127.0.0.1:5432` (Postgres), `127.0.0.1:6379` (Redis), and `127.0.0.1:31415` (FreeLLMAPI with unified key).
- **Mechanism:**
  1. **News-fetcher SSRF to localhost:** `newsroom` fetches external source URLs (`:11-12`). A malicious feed link or HTTP `302` redirect to `http://127.0.0.1:6379/` or `http://127.0.0.1:31415/v1/...` turns `newsroom` into an internal probe against the owner's machine unless every DNS resolution and redirect blocks loopback, link-local, and RFC1918 addresses!
  2. **Stored XSS / unsafe schemes:** LLM-generated text and scraped source titles/URLs rendered without HTML-escaping and strict `https://`-only link validation inject persistent XSS into every visitor's browser.
  3. **Direct port & filesystem isolation:** `front desk` must bind `127.0.0.1` only (never `0.0.0.0`), run under an unprivileged dedicated Linux user (or rootless container/systemd `ProtectHome=yes`, `ProtectSystem=strict`, `PrivateTmp=yes` so a web RCE cannot read `/home/user` SSH keys, browser cookies, or `.claude`/`.gemini` credentials!), and enforce tight Caddy body-size limits (`<= 16 KB` [HYPOTHESIS] on `POST /react`).
- **Consequence:** A single unguarded SSRF or path traversal on a personal workstation compromises the owner's personal files and local databases, not a disposable cloud VM.

#### Finding BA-2 [BLOCKING]: Irreversible pre-24h author leaks in Option C static files and RSS `<guid>` caches
- **Section:** `architecture-first.md:19-21,43-44,59-62`
- **Defect:** Option C writes static HTML pages served directly by Caddy (`:60`).
- **Mechanism:** Any author metadata shipped in static HTML (even hidden via CSS/JS) is permanently scrapable via `curl` at `t = 0`. Likewise, once `/feed.xml` emits an `<item>`, external RSS readers cache it forever -- a wrong `(c)` byline or premature head-to-head author leak cannot be undone.

#### Finding BA-3 [MATERIAL]: The "Silent Zombie Portal" blindspot -- `(a)` hides dead production from a solo operator
- **Section:** `architecture-first.md:36-37,41-42`
- **Defect:** Because `(a)` keeps all old pages, rankings, RSS, and reactions working when the gateway is dead (`:41-42`), a week-long FreeLLMAPI crash, expired API key, or 100% standby rejection rate produces **zero visible error on the homepage**.
- **Consequence:** The solo operator (`:37`) does not notice `aiportal` stopped publishing days ago unless the system exposes a secret-free health status (`last_published_at`, `last_newsroom_status`, `gateway_up`, `disk_free_gb`) and alerts when `now - last_published_at` exceeds the schedule SLA.

---

### Seat 4: Mechanism Gamer
*Voice: Attacks the unauthenticated reaction & reveal path (`(d)`) under each system shape.*

#### Finding MG-1 [BLOCKING]: Reverse-proxy IP handling behind Caddy (`:27,57`) creates either a 1-request global lockout or trivial `X-Forwarded-For` spoofing across A, B, and C
- **Section:** `architecture-first.md:13,27,44-45,50-62`
- **Defect:** With `"No login"` (`:13`) and Caddy fronting ports `80/443` (`:27`), every backend TCP connection originates from `127.0.0.1`. None of A, B, or C states how `"one source"` in `(d)` (`:44-45`) is identified.
- **Mechanism:**
  - If the Python app identifies sources by socket peer IP (`127.0.0.1`), **all visitors on the internet share one rate bucket** -- one attacker bursting 50 requests locks out legitimate readers (`(a)` broken).
  - If the Python app reads `X-Forwarded-For` without Caddy stripping/setting it and Python trusting *only* `127.0.0.1` for the rightmost Caddy-appended IP, **one script sends random `X-Forwarded-For` headers per request** and moves the ranking arbitrarily (`(d)` broken).

#### Finding MG-2 [BLOCKING]: The "1-Skip Unblind -> Cookie-less Subnet Flood" defeats naive per-cookie and per-IP reaction limits under all shapes
- **Section:** `architecture-first.md:13,19-20,44-45`
- **Defect:** `"reacting, or pressing 'skip and reveal', shows the authors at once"` (`:19-20`) with `"No login"` (`:13`).
- **Mechanism:** Under A, B, or C:
  1. Attacker makes **one** `"skip and reveal"` call to learn which anonymous slot belongs to their favored model.
  2. Attacker drops cookies on every subsequent `POST /react` (defeating cookie-only dedup) and rotates addresses across a single `/64` IPv6 allocation (`2^64` IPs on one home/VPS connection, defeating single-IP rate limits!).
- **Consequence:** Arbitrary ranking manipulation from one source (`(d)` violated). **Explicit mechanism required (not in fork file):**
  1. Deduplicate individual ballots by signed `HttpOnly` voter cookie (`1` action per `(cookie, matchup_id)`, where `"skip and reveal"` consumes the blind-ballot slot so that cookie cannot subsequently cast a blind vote).
  2. **Cap effective ranking weight per network prefix (`1 / N_prefix` weighting per `/24` IPv4 or `/48` IPv6 subnet per matchup, max `1-2` effective votes per subnet [HYPOTHESIS]):** Every real human behind a shared office/campus NAT still has their reaction accepted (`(a)`) and sees the instant reveal (`:20`), while a 100,000-request flood from one IP or `/48` IPv6 source moves the model's Bradley-Terry/Elo score by **at most 1 vote equivalent**, satisfying `(d)` mathematically!
  3. Require a server-signed page-render timestamp token aged `>= 3s` [HYPOTHESIS] on scoring `POST /react` requests to block zero-dwell `curl` spam.

#### Finding MG-3 [MATERIAL]: Option C's split static/dynamic plane (`:59-62`) leaks blind authorship via live count/ranking polling
- **Section:** `architecture-first.md:19-20,59-62`
- **Defect:** Option C's small service *"accepts reactions and serves counts and the ranking; pages fetch those with script"* (`:60-62`).
- **Mechanism:** If the JSON endpoint serves live per-model rankings or win counts immediately after each reaction, an attacker clicks once on `Slot A` and polls `/api/ranking` to see which model's score moved -- learning authorship across the whole site even if reveal HTML was gated, and hammering the small dynamic service directly while bypassing Caddy's static file serving entirely. Batching public ranking recalculations (e.g. every 15-60m or on reveal lock [HYPOTHESIS]) closes this delta leak across all shapes.

---

## Divergence Vectors (Evaluated Against `(a)-(e)` & Tradeoffs)

1. **Vector 1 -- A shape with NO database server (Adopted into Hardened Option B):**
   - *Design:* Use a single embedded **SQLite 3 file in WAL mode** (`data/aiportal.db`) shared locally by `front desk` (read-mostly + `<1ms` [HYPOTHESIS] reaction inserts) and `newsroom` (in-memory LLM generation + `<5ms` [HYPOTHESIS] `BEGIN IMMEDIATE` batch commits), leaving the machine's PostgreSQL 18 and Redis daemons (`:27-28`) completely untouched.
   - *Tradeoff:* Cannot scale writers horizontally across multiple servers later without migrating to Postgres, **in exchange for** zero DB daemon maintenance, zero cross-project outage coupling with the owner's Postgres 18 work, and single-file atomic `.backup` snapshots.

2. **Vector 2 -- A shape with NO long-running program of our own at all ("`systemd` Timer + `systemd` Socket-Activated Transient Handler Behind Caddy"):**
   - *Design:* `newsroom` is a `systemd` `.timer` oneshot writing SQLite WAL. Reader/reaction HTTP traffic goes from Caddy (`:27`) to a `systemd` **socket unit** (`127.0.0.1:<port>`) that spawns an on-demand Python ASGI process (`aiportal-web.service`) which exits automatically after e.g. 5 minutes of idle traffic (or CGI/FastCGI per request). At zero traffic, **zero `aiportal` processes run continuously on the machine**.
   - *Tradeoff:* Zero idle RAM footprint and immune to slow memory leaks, **at the cost of** ~200-600ms [HYPOTHESIS] cold-start latency on the first visitor after idle periods and non-standard `systemd` socket-passing setup in Python ASGI servers.

3. **Vector 3 -- The version one person could build in a weekend ("Single `uv` Repo, Two Entrypoints, One SQLite WAL File, Zero Reveal Cron"):**
   - *Design:* ~600 lines of Python (`FastAPI`/`Starlette` + `Jinja2` + stdlib `sqlite3` + `httpx` + `feedparser`, managed by `uv` on Python 3.14.4 `:26`). Entrypoint 1 (`frontdesk.py`, `systemd` service under locked-down user): renders HTML + `/feed.xml` + `POST /react`, deriving all 24h locks, public reveals, and `:results` RSS items straight from `now >= reveal_at`. Entrypoint 2 (`newsroom.py`, `systemd` timer + CLI hook with `flock`): pulls allowlisted feeds, calls `127.0.0.1:31415` (`stream=false`), checks `X-Routed-Via`, validates text, and commits atomic matchups.
   - *Tradeoff:* No client-side SPA interactivity or static CDN edge hosting, **in exchange for** shipping cleanly in one weekend with one schema, zero JS build toolchain, zero background reveal daemon, and full `(a)-(e)` compliance.

4. **Vector 4 -- Cross-domain analogy ("Printing Press vs. Coin-Op Newsstand & Timestamped Ballot Box"):**
   - *Analogy:* A newspaper's **Printing Press** (`newsroom` + FreeLLMAPI desktop app) stalls whenever a press jams or the press operator hasn't unlocked the shop after a power outage. The **Street Newsstand & Mechanical Ballot Box** (`front desk` + SQLite WAL) needs zero power from the printing press: readers still read every edition already on the rack and drop timestamped ballots into the box, whose mechanical shutter (`WHERE reveal_at > unixepoch()`) closes automatically at 24h without anyone from the newsroom visiting.
   - *Tradeoff:* Fresh editions pause whenever the printing press (`FreeLLMAPI` desktop session) is offline, trading live on-demand AI responses for 100% reader-facing uptime (`(a)`).

---

## Direct Answers to the Four Open Questions (`.clavity/seams/architecture-first.md:64-73`)

### 1. Weakest point of each option (and whether Claude is wrong)
**Claude is wrong to call the login-session desktop gateway B's weakest point.** FreeLLMAPI being a login-session desktop app (`:30-31`) is an environment fact shared identically by **A, B, and C** -- and B actually handles it *gracefully* (`front desk` reboots unattended via `systemd` to satisfy `(a)`, while `(e)` explicitly permits naming the part that cannot auto-start!).

The **real weakest points** of each option as described are:
- **Option A (`one program`, `:50-52`):** **Shared failure & worker-duplication blast radius.** Running untrusted feed scraping, multi-minute LLM failover waits, and live HTTP serving in one runtime means an OOM, unhandled parser crash, blocked thread/event-loop, or routine prompt redeploy takes down the public site; and running `>1` web worker duplicates the in-process scheduler unless external locking is added.
- **Option B (`newsroom and front desk`, `:54-57`):** **Unstated shared-DB lock discipline + orphaned 24h reveal ownership.** Sharing *"one database"* without naming SQLite-WAL short-transaction rules risks either coupling uptime to the machine's unrelated PostgreSQL 18 (`:28`) or hitting `SQLITE_BUSY` lock errors on reactions if `newsroom` holds transactions across slow gateway calls; and describing `front desk` as *"only reads articles and records reactions"* leaves the 24h lock/reveal/RSS-results transition stranded if built as a `newsroom` mutation job instead of a `now >= reveal_at` read-time projection.
- **Option C (`printed pages`, `:59-62`):** **Direct structural clash with the 24-hour blind-reveal & RSS-results rule (`:19-21`).** Static HTML served directly by Caddy either embeds authors in page source (breaking pre-reaction blindness) or forces the "very small service" + client JS to dynamically serve reveals, counts, rankings, and profile updates anyway -- while *also* needing a background file-rewriter at `t = 24h` to republish static HTML and RSS without torn writes (`(b)`), creating two rendering stacks and more failure modes than B.

### 2. Is there a shape not on the list?
**Yes -- two useful ones, one a zero-daemon variant and one a data-model refinement of B:**
1. **Zero-Daemon Socket-Activated Shape (`systemd .timer` + `systemd .socket` transient ASGI worker + SQLite WAL behind Caddy):** Zero continuously running `aiportal` processes at idle; `systemd` spawns the reader/reaction worker on-demand when Caddy connects and lets it exit after idle timeout (~200-600ms cold-start tradeoff [HYPOTHESIS]).
2. **Immutable-Clock Two-Entrypoint SQLite WAL Shape (`Hardened B`):** `newsroom` (`systemd .timer` oneshot + `flock`) stages all network/LLM work in memory and writes immutable editions (`reveal_at = published_at + 24h`) to a dedicated SQLite WAL file; `front desk` (`systemd` service under `ProtectHome=yes`, bound to `127.0.0.1`) serves SSR HTML, `/feed.xml`, and subnet-weighted `POST /react`, projecting all 24h locks, public bylines, and `:results` RSS items **purely from `now >= reveal_at`** with zero mutating reveal job and zero database server.

### 3. Is "split by process" the right axis, or does another decision really determine the shape?
**"Split by process" is NOT the primary axis** -- moving `newsroom` from an async background task in A to a `systemd .timer` oneshot in B is a small deployment boundary (worth doing for blast-radius & `ProtectHome` sandboxing, not architecture-defining).

**Three deeper decisions actually determine the shape and whether `(a)-(e)` hold:**
1. **Time-Derived Projection vs. State-Mutation Job for the 24h Reveal (`:19-21`):** Making 24h lock, byline visibility, and the RSS `:results` item a pure read/vote-time function of `now >= reveal_at` eliminates an entire class of background-rewriter and static-file architecture (killing C and drastically simplifying B).
2. **In-Memory Network Staging + Embedded SQLite WAL Isolation:** Keeping all slow HTTP/LLM calls outside `<5ms` [HYPOTHESIS] `BEGIN IMMEDIATE` commits on a dedicated SQLite WAL file (rather than the machine's shared Postgres 18) is what actually makes `front desk` impervious to slow/failing production (`Goal :36-37`).
3. **Reaction Identity & Weighting Formula behind Caddy (`(d)`):** Because there is no login (`:13`), `(d)` is decided entirely by proxy-IP hygiene + subnet-capped vote weighting (`1/N_subnet`), which is identical across A, B, and C.

### 4. Which of criterion points `(a)` to `(e)` CANNOT be met by any option as described, and why?
- **`(d)` CANNOT be met by ANY option (A, B, or C) as described:** With `"No login"` (`:13`), none of `:50-62` specifies any rate limit, voter token, Caddy `X-Forwarded-For` trust boundary, or per-source/per-subnet ranking weight cap. As described, one `curl` loop from one source moves rankings arbitrarily under A, B, and C alike.
- **`(c)` and `(e)` are ALSO unmet by A, B, and C as described in `:50-62` until missing contracts are stated:**
  - For **`(c)`**, `:50-62` specifies no mechanism to read the gateway's actual answering model (`X-Routed-Via` / `response.model` with `stream=false` and cache disabled) or to reject off-roster/duplicate-family gateway failovers.
  - For **`(e)`**, `:50-62` neither names boot supervision (`systemd` units) for `aiportal`'s own processes nor explicitly names the login-session FreeLLMAPI desktop app (`:30-31`) as the piece that cannot auto-recover on an unattended reboot without GUI login.
- **`(a)` and `(b)` cannot be certified without unstated implementation rules:** `(b)` fails in A and C as described (no atomic transaction or temp-file-rename stated) and holds in B only if `"single transactions"` (`:56`) wrap an entire multi-entry head-to-head matchup after all network I/O finishes; `(a)` fails in A if gateway retries/checks block web workers, and degrades in B/C on 24h RSS results items unless reveal is projected lazily on read rather than gated on `newsroom`/gateway runs.
