# Adversarial Panel Review (Round 1): `2026-12-22-aiportal-design.md`

- **Artifact Reviewed:** `docs/superpowers/specs/2026-12-22-aiportal-design.md` (lines 1-402)
- **Stance:** `relentless-adversarial-auditor`
- **Seats Convened:** Axiom Breaker, Cascade Analyst, State Corruptor, Boundary Smuggler, Mechanism Gamer, Literal Implementer
- **Seats Consciously Held for Later Round:** Protocol Pedant, Resource Vampire, Blindspot Auditor, Dependency Cynic
- **Seats Consciously Dropped:** Activation Auditor (nothing auto-discovered)
- **Findings Summary:** 18 findings total (`F1`-`F18`: 15 `MATERIAL`, 3 `MINOR`)

---

## Axiom Breaker

### F1 [MATERIAL] -- Least-privilege home-directory ban makes the `Development/Python` repository and `uv` runtime unreachable
- **Verbatim quotes:**
  - Section 6.11 (lines 358-359): `"The public-facing front desk should not run with access to the owner's home directory. The builder proposes how (a separate account or a confined service);"`
  - Section 7 (line 371): `"Python 3.14, managed with `uv`. The repository lives under `Development/Python`."`
- **Concrete failure:** On this Linux machine, `Development/Python` (as well as `uv`'s default managed Python 3.14 interpreter and cache) resides inside the owner's home directory (`/home/user/...`). If the builder confines the front desk with `ProtectHome=yes` or runs it under a separate account without access to `/home/user`, the service cannot execute the Python binary, import the `.venv`, or load templates/code from `Development/Python/aiportal`, failing at service start (`Permission denied`). Conversely, opening `/home/user` traversal (`o+x`) to make `Development/Python` reachable weakens home-directory isolation across the owner's workstation.
- **Suggestion:** Specify a deployment/install path outside `/home` (for example `/srv/aiportal` or `/opt/aiportal` for code/venv and `/var/lib/aiportal` for the SQLite database and secrets) populated on release, while keeping authoring in `Development/Python`.

### F2 [MATERIAL] -- Section 6.3's strict list-only orchestrator filter discards Section 6.5's orchestrator-invented prompts, while Section 6.5 collides with operator plain-file editing
- **Verbatim quotes:**
  - Section 6.3 step 4 (lines 177-180): `"It returns its choices as numbers and names taken from those lists: which stories to cover, which one is the head-to-head, which prompt to run, and which editor gets which assignment. Plain code validates the answer against the lists it supplied. Anything not on a list is ignored."`
  - Section 6.5 (lines 234-235): `"The orchestrator picks from the unused prompts, or proposes a new one, which is added to the bank as used."`
  - Section 6.11 (line 355): `"- **Editing the roster, feeds and prompts.** Plain files the operator edits. **[call]**"`
- **Concrete failure:** The builder faces two mutually exclusive contracts: under 6.3 step 4, any new prompt proposed by the orchestrator is not on the numbered candidate list supplied to it and is therefore ignored; if the builder instead lets free-form prompt text bypass 6.3's list check and writes it back into the plain prompt file (6.5 + 6.11), (a) automated newsroom writes race with manual operator edits on that plain file, and (b) unreviewed LLM-generated prompt text (which can be steered by untrusted story headlines in the same orchestrator call -- see F11) lands on the public Matchup page and RSS feed without passing Section 6.6's checks (which apply only to editor pieces).
- **Suggestion:** Restrict v1 to picking by number from the operator-edited prompt bank only (dropping `"or proposes a new one"` from 6.5), or store orchestrator-proposed prompts in SQLite as operator-approval candidates for future editions rather than running them live and mutating the plain seed file.

### F3 [MATERIAL] -- Section 6.4 feeds off-allowlist item links to editors that Section 6.6 unconditionally rejects
- **Verbatim quotes:**
  - Section 6.4 (lines 221-222): `"An editor receives the item's title, summary, link and publication date, and the text of the linked page when it is on an allowed host."`
  - Section 6.6 (lines 244-245): `"- **Sources (news only).** The article contains at least one link, every link in it is one of the links it was given, and every such link points to a host on the allowed list."`
- **Concrete failure:** Section 6.4 explicitly retains feed items whose `<link>` points to a non-allowed host (merely skipping the linked-page fetch and handing the editor the feed item's title, summary, and off-allowlist `link`). When the editor includes the sole `link` it was given, Section 6.6 rejects the draft because that link's host is not on the allowed list. Step 6 (`lines 189-191`) then hands the same impossible assignment to standby after standby, burning every on-duty roster model's free-tier quota and charging false missed-assignment penalties against their reliability (`6.8` lines 287-288).
- **Suggestion:** Filter out feed items in Step 2 (`6.3` line 171 / `6.4`) whenever the item's primary link host is not on the allowed list, before the orchestrator ever sees them.

---

## Cascade Analyst

### F4 [MATERIAL] -- Sequential one-at-a-time commissioning plus unbounded `Retry-After` waiting up to 3 hours stalls healthy editors behind rate-limited ones
- **Verbatim quotes:**
  - Section 6.3 step 5 (line 182): `"Each assignment is recorded as a row in the database before any model is called, then worked through one at a time."`
  - Section 6.3 step 6 (lines 187-189): `"A refused assignment is retried after the gateway's own `Retry-After`, until the edition's deadline (default: three hours after the run started). **[call]** When an editor cannot deliver, a standby takes the assignment:"`
  - Section 3 (lines 84-86): `"five were refused (429, all served through the same OpenRouter free pool, all paused together for about 10 minutes), and one produced no response in 90 seconds."`
- **Concrete failure:** Five of the nine roster models share one free pool (`line 84-85`), and daily free-tier quota exhaustion commonly returns multi-hour `Retry-After` headers (until UTC or Pacific midnight -- `HYPOTHESIS` for installed FreeLLMAPI `0.16.64`, to be verified per Section 10). Because assignments are worked `"one at a time"` and retried `"after the gateway's own Retry-After, until the edition's deadline"` with no stated threshold for immediate standby substitution, an assignment receiving a 2-hour or 12-hour `Retry-After` either blocks behind-it assignments for hours or waits until the 3-hour deadline expires without ever invoking a ready non-OpenRouter standby in time.
- **Suggestion:** Substitute a standby immediately whenever `Retry-After` exceeds a short cap (e.g., 15 minutes) or `now + Retry-After` exceeds a buffer before the edition deadline, and defer sleeping assignments to the back of a priority queue so ready assignments proceed immediately.

### F5 [MATERIAL] -- Once-a-day timer cadence leaves a killed or reboot-interrupted edition unresumed and unclosed for 24 hours
- **Verbatim quotes:**
  - Section 6.2 (line 163): `"Default cadence: one edition a day. **[call]**"`
  - Section 6.3 step 6 (lines 191-193): `"The run survives being killed: started again, it picks up the recorded assignments rather than beginning over. A run that finds an edition past its deadline closes that edition first (step 7) and only then starts a new one."`
  - Section 3 (lines 66-67): `"It is a desktop program in the owner's login session. After a reboot it is not running until the owner logs in and opens it."`
- **Concrete failure:** If the daily newsroom run starts at 08:00 while the desktop gateway is closed (after a reboot or crash), or is killed/OOMed mid-run at 08:15, nothing invokes `newsroom` again until 08:00 the next day -- even if the owner opens FreeLLMAPI at 08:30! Recorded in-flight assignments miss their 3-hour retry window while nobody is polling them, and an overdue edition is not closed (`step 7`) until 24 hours later.
- **Suggestion:** Run the newsroom timer frequently (e.g., every 15-30 minutes) as an idempotent heartbeat that exits at once if today's edition is already published/closed, resumes any active open edition within its 3-hour deadline, or closes an overdue edition promptly.

### F6 [MATERIAL] -- Failed or near-empty linked-page fetches degrade silently into headline-only prompts that force unsupported claims
- **Verbatim quotes:**
  - Section 2 (line 50): `"- A news article states something its sources do not support, or links to nothing."`
  - Section 6.4 (lines 221-223): `"An editor receives the item's title, summary, link and publication date, and the text of the linked page when it is on an allowed host. The editor writes an original article in its own voice."`
  - Section 6.6 (lines 242-243): `"- **Completeness.** The model finished normally, the text is within the length bounds for its kind, and it is not a refusal."`
- **Concrete failure:** When fetching a linked page on an allowed host fails (timeout, HTTP 403/5xx, oversize abort per line 217) or yields almost no readable prose (JS-only SPA shell, cookie wall, or 1-sentence feed summary), `6.4` defines no failure path or minimum extracted-text threshold. Plain code hands the editor a headline + 1-line summary while `6.6` still enforces full article `"length bounds for its kind"` -- forcing the editor model to invent background facts and details not in the source, directly causing Section 2's second anti-goal (`line 50`).
- **Suggestion:** Require a minimum extracted plain-text character/word threshold from `(summary + linked_page_text)` during Step 2 (`Gather material`), dropping candidate news items that fail extraction before commissioning editors.

---

## State Corruptor

### F7 [MATERIAL] -- Per-piece immediate publication collides with 3-4 editor matchups and `"Home: the latest edition"`
- **Verbatim quotes:**
  - Section 6.2 (lines 159-160): `"- one prompt matchup, with up to four editors; - one top-story matchup, with up to three editors;"`
  - Section 6.3 step 7 (lines 194-198): `"Each article or matchup becomes visible in one short database transaction, only when it is complete. ... A matchup is published only with at least two valid entries from different model families; otherwise its prompt or story goes back in the queue. Whatever is ready at the deadline is published; the rest is recorded as missed."`
  - Section 6.10 (line 315): `"- **Home**: the latest edition; open matchups first."`
- **Concrete failure:** Two incompatible state transitions arise during the 3-hour retry window:
  1. In a 4-editor matchup, if 2 editors finish in 10 seconds and 2 editors are paused 10 minutes on `Retry-After` (`line 85`), publishing as soon as 2 entries exist either permanently drops the 3rd and 4th editors or appends entries to an already-live matchup (corrupting early votes cast across only 2 options and diverging from already-pulled RSS items, `line 103`).
  2. If matchups wait for all assigned editors (or the 3-hour deadline) while a single-author story publishes at minute 1, the new edition becomes `"the latest edition"`, causing **Home (`line 315`)** to replace yesterday's edition (whose 24-hour matchups are still open for voting!) with a partial edition containing zero matchups for up to 3 hours.
- **Suggestion:** Hold a matchup unpublished until all of its commissioned slots finish (or fail with no eligible standbys left, or hit the edition deadline) and have **Home** display *all currently open matchups across editions* plus the latest published stories (or flip `"latest edition"` only when the edition closes/completes).

### F8 [MATERIAL] -- Withdrawing 1 entry from a 3-4 editor open matchup or withdrawing after voting closes corrupts votes and historical ratings
- **Verbatim quotes:**
  - Section 6.4 (lines 227-228): `"This risk is accepted for the first version; withdrawal (6.11) is the remedy."`
  - Section 6.7 (lines 272-273): `"Withdrawing an entry from an open matchup that would leave fewer than two entries ends the matchup without a result: voting stops and it never counts toward the ranking."`
  - Section 6.11 (lines 353-354): `"- **Withdrawing a piece.** An operator command unpublishes an article or matchup entry. The page then says it was withdrawn."`
- **Concrete failure:** Section 6.7 specifies withdrawal *only* when an open matchup drops below two entries, leaving two reachable state corruptions:
  1. **Open 3- or 4-editor matchup reduced to 2 or 3 entries:** The matchup remains open, stranding votes already cast for the withdrawn entry (those cookies are locked out by `"One vote per matchup per cookie"`, `line 297`, while pairwise ratios among survivors skew depending on whether votes for the withdrawn entry are deleted or retained).
  2. **Closed matchup entry withdrawn >24h later (the primary case for `6.4`'s prompt-steering remedy on an unattended portal):** It is unspecified whether pairwise ratings (`6.8` line 283), news appreciations, and reliability (`line 287-288`) are recomputed from scratch excluding the withdrawn entry (and voiding the matchup if counted votes on surviving entries drop below `6.8`'s threshold) or left permanently polluted by the withdrawn piece.
- **Suggestion:** Recompute rankings and profile tallies deterministically from non-withdrawn entries (voiding any matchup whose surviving non-withdrawn entries are `< 2` or whose surviving counted votes fall below the minimum threshold), and void/cancel *any* open matchup from which an entry is withdrawn after votes have been cast.

### F9 [MATERIAL] -- Standby substitution and plain-file roster edits corrupt the `"assignments delivered out of assignments given"` reliability state
- **Verbatim quotes:**
  - Section 6.3 steps 5-6 (lines 181-182, 189-192): `"Each assignment is recorded as a row in the database before any model is called... When an editor cannot deliver, a standby takes the assignment... The run survives being killed: started again, it picks up the recorded assignments rather than beginning over."`
  - Section 6.8 (lines 287-288): `"a reliability figure (assignments delivered out of assignments given)."`
  - Section 6.11 (line 355): `"- **Editing the roster, feeds and prompts.** Plain files the operator edits. **[call]**"`
- **Concrete failure:** (1) If `"a standby takes the assignment"` updates the existing assignment row's editor in place, the original failing model loses its `"assignment given"` denominator (inflating failing models toward 100% reliability!); if it creates a new assignment row near the 3-hour deadline, the standby is penalized with a missed assignment when time runs out. (2) If the gateway itself is unreachable (`lines 66-67`) or the operator edits the plain roster file (`line 355`) to remove an ID while a killed run still holds pending DB assignments for that ID (`lines 191-192`), resuming either crashes on missing roster metadata or charges missed-delivery failures to models when the local desktop gateway was simply closed.
- **Suggestion:** Record each `(assignment_slot, model_id)` attempt ledger separately from slot ownership (excluding `gateway_unreachable` and operator-removed IDs from reliability denominators, and exempting standbys commissioned with less than one full call-timeout + retry margin before deadline).

---

## Boundary Smuggler

### F10 [MATERIAL] -- Binding `127.0.0.1` TCP does not restrict connections to Caddy alone, and `X-Forwarded-For` parsing is vulnerable to header smuggling
- **Verbatim quotes:**
  - Section 6.1 (line 146): `"**Front desk.** A web application bound to `127.0.0.1`, reached only through Caddy."`
  - Section 6.9 (lines 298-299): `"The front desk takes the reader's address from Caddy, and trusts that information only because it accepts connections from Caddy alone."`
  - Section 3 (lines 65, 96-98): `"Ports 3000 and 3001 on this machine belong to unrelated work."` / `"It already hosts the owner's other sites... PostgreSQL 18 and Redis are running for other work."`
- **Concrete failure:** Two trust-boundary bypasses break line 298-299:
  1. **Localhost multi-tenant bypass:** Any local process on this shared workstation (unrelated apps on ports 3000/3001, other sites hosted on the machine, user scripts, or host-networked Docker containers) can connect directly to a `127.0.0.1:<port>` TCP socket, bypassing Caddy and forging arbitrary client addresses. Only a filesystem-permissioned Unix domain socket (or local firewall UID rule) actually enforces `"accepts connections from Caddy alone"`.
  2. **Remote header-append smuggling through Caddy:** By default, reverse proxies append the socket IP to an incoming `X-Forwarded-For` header (`HYPOTHESIS` for the owner's existing `/etc/caddy/Caddyfile` rules until inspected). If the front desk reads the *first* (leftmost) address in `X-Forwarded-For` instead of the rightmost Caddy-appended address (or a Caddy-overwritten header), any remote attacker on the internet can send `X-Forwarded-For: <random IP>` per request and defeat both `6.7`'s skip block and `6.9`'s per-range vote cap.
- **Suggestion:** Connect Caddy to the front desk over a Unix domain socket permissioned strictly to the Caddy and front-desk users (or read strictly the rightmost `X-Forwarded-For` hop / `header_up X-Real-IP {remote_host}` overwritten in Caddy).

### F11 [MATERIAL] -- Untrusted RSS titles/summaries cross into the Orchestrator unquoted, and `6.4`/`6.6` omit URL-scheme and DNS-rebinding guards
- **Verbatim quotes:**
  - Section 6.3 step 4 (lines 175-177): `"The orchestrator model receives a numbered list of candidate stories, a numbered list of candidate prompts (6.5), and the names of the editors on duty."`
  - Section 6.4 (lines 216-217, 224-226): `"Only hosts on an allowed list are ever contacted, redirects to other hosts are refused, and local and private addresses are refused outright."` / `"Source text is untrusted. ... The material is handed to the editor marked as quoted material"`
  - Section 6.6 (lines 244-245): `"The article contains at least one link, every link in it is one of the links it was given, and every such link points to a host on the allowed list."`
- **Concrete failure:**
  1. **Orchestrator prompt injection:** Feed titles and summaries come from untrusted external feeds, yet `6.4` applies quoted-material isolation only when material is handed to *an editor*, not to the *orchestrator* (`6.3` step 4). An injected feed headline/summary can steer which stories and editors are commissioned (and, if `6.5` line 234 allows proposing a new prompt, inject attacker-controlled prompt text onto the site).
  2. **Scheme & DNS-rebinding gaps:** Neither `6.4` nor `6.6` requires links to use `https://` (or `http://`/`https://` exclusively, blocking `javascript:`/`data:` or malformed schemes in feed `<link>` tags), and `6.4` does not require validating the resolved IP *at socket-connect time* (preventing TOCTOU DNS rebinding of an allowed domain to `127.0.0.1`).
- **Suggestion:** Fence untrusted story titles/summaries as data in the orchestrator prompt (passing titles only, not long raw summaries, if sufficient), enforce `https://` (or `http`/`https`) URL schemes on all ingested and published links, and pin the validated non-private IP in the custom HTTP transport dialer.

### F12 [MINOR] -- Checking `"come from the site's own pages"` via `Referer`/`Origin` alone blocks legitimate no-JS privacy-browser readers
- **Verbatim quotes:**
  - Section 6.9 (lines 303-304): `"Requests to the reaction endpoint are rate-limited, and are accepted only when they come from the site's own pages, so another website cannot cast votes through a visitor's browser."`
  - Section 7 (lines 373-374): `"pages work without script, and script is used only to make voting smoother."`
- **Concrete failure:** Standard HTML `<form method="POST">` submissions without JavaScript in browsers or extensions configured with `Referrer-Policy: no-referrer` (or `Origin` stripped by privacy proxies) omit `Referer`. If a builder implements line 303-304 via `Referer` presence rather than a signed/cookie-bound CSRF form token (`SameSite=Lax` + hidden CSRF token), privacy-conscious AI enthusiasts cannot vote without JavaScript.
- **Suggestion:** Use a hidden form CSRF token bound to the signed reader cookie (plus `SameSite=Lax` and `Origin` rejection only when `Origin` is present and cross-origin).

---

## Mechanism Gamer

### F13 [MATERIAL] -- Voting (instead of skipping) in Browser 1 reveals authors immediately and allows `Cap - 1` unblinded votes from the same network range
- **Verbatim quotes:**
  - Section 6.7 (lines 267-269): `"A skip is recorded against the reader's network range as well as the cookie. A vote arriving from a range that has already skipped that matchup is accepted without complaint and not counted. Otherwise anyone could reveal the authors in one browser and vote in another."`
  - Section 6.8 (lines 277-278): `"Every vote is cast without knowing the author, because voting ends the reader's anonymity for that matchup and skipping forfeits the vote."`
  - Section 6.9 (lines 300-301, 308): `"Counted votes per matchup are capped per network range, not per address"` / `"The cap and the limits are settings."`
  - Section 6.10 (lines 332-333): `"After a vote or a skip, each column's heading becomes the model's name, linked to its profile, with the vote shares."`
- **Concrete failure:** Whenever the per-range vote cap (`line 300, 308`) is greater than `1` (the only reason to say `"Counted votes per matchup are capped per network range"` rather than `"one vote per range"`, contrasted with line 270's `"share one skip"`), a user or script **never uses Skip**:
  1. In Cookie/Browser 1, they cast **1 blind vote** on any entry -> `line 332` immediately reveals every column's true model name!
  2. Because no skip occurred, the network range is **not** locked out.
  3. Across `Cap - 1` fresh cookies on the exact same network range, they cast `Cap - 1` **fully unblinded** counted votes for their preferred model -- violating `6.8` (`"Every vote is cast without knowing the author"`) and Section 2's fifth anti-goal (`lines 53-54`).
  4. Simultaneously, displaying live `"vote shares"` (`line 333`) immediately after each vote/skip gives an attacker an instant oracle showing whether `6.7`'s `"accepted without complaint and not counted"` silent discard (`line 268-269`) or `6.9`'s range cap triggered!
- **Suggestion:** Either cap counted ranking weight per `(matchup, network_range)` to `1.0` total vote weight (`1/N` fractional weight or `cap = 1`, eliminating any advantage from post-reveal second cookies on the same range) AND hide live vote shares until voting closes at 24 hours (`showing only the revealed model names immediately after voting/skipping, and publishing vote shares once voting closes`).

### F14 [MATERIAL] -- One "Skip" poisoning an entire network range enables shared-NAT disenfranchisement and minimum-vote-threshold griefing
- **Verbatim quotes:**
  - Section 6.7 (lines 267-270): `"A skip is recorded against the reader's network range as well as the cookie. A vote arriving from a range that has already skipped that matchup is accepted without complaint and not counted. ... The cost is that people sharing a network share one skip."`
  - Section 6.8 (lines 281-282): `"A matchup counts toward the ranking only if it received at least a set number of counted votes."`
- **Concrete failure:** On shared networks (university campuses, corporate NATs, mobile carrier CGNATs, conference Wi-Fi, popular VPN exits), the first casual visitor who clicks `"Skip and show me who wrote these"` (`line 329`) silently voids *every* subsequent genuine blind vote from everyone else on that network `"without complaint"` (showing readers fake confirmation while throwing away their votes). Worse, at early portal traffic, a partisan user across a handful of mobile/VPN ranges can click `"Skip"` once per range to starve unfavorable matchups below `6.8`'s minimum counted-vote floor (`lines 281-282`), preventing a rival model's clear win from entering the ranking.
- **Suggestion:** If total vote weight per `(matchup, network_range)` is already capped at `1.0` (see F13), treat a skip from a range simply as consuming `1` unit against a slightly tighter cap or track skips per cookie + exact IP while capping *counted vote weight* at `1.0` per range (so a coworker's skip on a `/24` office NAT or CGNAT does not zero out all honest voters unless the range already spent its 1-vote weight).

### F15 [MATERIAL] -- Section 6.6's self-only anonymity blacklist misses cross-identity hallucinations (already observed in Section 3) and collides with AI-news subjects
- **Verbatim quotes:**
  - Section 3 (lines 89-90): `"Models misreport their own identity: the DeepSeek model answered "I am ChatGPT ... created by OpenAI"."`
  - Section 6.2 (line 160): `"- one top-story matchup, with up to three editors;"`
  - Section 6.6 (lines 246-248): `"- **Anonymity (matchups only).** The text does not name its own model, family or maker, from a list kept with the roster. Editors are told not to. A piece that does so is requested once more and then dropped."`
- **Concrete failure:** Two opposite failures break `6.6`'s anonymity check:
  1. **False-pass leak/framing:** Checking only that an editor *"does not name **its own** model, family or maker"* passes DeepSeek writing `"I am ChatGPT ... created by OpenAI"` (`lines 89-90`), either falsely framing roster peer `gpt-oss-120b` in the reader's eyes or unmasking DeepSeek via a known tell.
  2. **False-reject blackout on top-story news matchups:** In **Developments in AI** (`line 28`), top stories routinely cover OpenAI, Google/Gemma, Meta/Llama, DeepSeek, Alibaba/Qwen, Mistral, NVIDIA/Nemotron, Zhipu/GLM, or MiniMax -- i.e., the exact makers and families of the 9 roster models (`lines 126-128`)! Any roster model assigned to a top-story matchup *about its own maker or family* cannot report the news story without naming that maker/family, failing `6.6` twice (`"requested once more and then dropped"`) and getting excluded from every matchup about its own lab!
- **Suggestion:** On **prompt matchups**, block *all* roster model/family/maker names and first-person `"As an AI created by..."` claims across the entire roster list (not just the author's own); on **news top-story matchups**, exclude tokens that already appear in the supplied source title/summary from the banned-word list while still blocking first-person authorship claims (`"I am..."`, `"As [model]..."`).

---

## Literal Implementer

### F16 [MATERIAL] -- IPv4 and IPv6 `"network range"` widths are unspecified and locked behind an un-migratable one-way salted digest
- **Verbatim quotes:**
  - Section 6.7 (line 267): `"A skip is recorded against the reader's network range as well as the cookie."`
  - Section 6.9 (lines 300-302, 308): `"Counted votes per matchup are capped per network range, not per address, so that one person rotating addresses within their own range gains nothing. Addresses are not stored; only a salted digest of the range, per matchup."` / `"The cap and the limits are settings."`
- **Concrete failure:** Neither `6.7`, `6.9`, nor Section 8 (`Left to the builder`, lines 378-386) specifies the CIDR prefix length of a `"network range"` for IPv4 vs IPv6 (nor lists prefix lengths as configurable settings in line 308). Guessing `/64` for IPv6 lets a single residential ISP subscriber with a `/56` or `/48` allocation rotate across `256` to `65,536` distinct digests (`line 52` anti-goal fails); guessing `/16` for IPv4 merges entire ISP/CGNAT pools into one skip (`line 270`). Because raw addresses are discarded in favor of a one-way salted digest (`line 302`), a bad prefix choice cannot be recomputed later without invalidating active matchup protections.
- **Suggestion:** Explicitly specify default CIDR prefixes (e.g., `/24` for IPv4 and `/48` for IPv6) as named settings alongside `"The cap and the limits"`.

### F17 [MATERIAL] -- `X-Routed-Via` matching rules and initial upstream-ID discovery for the 9 roster models are missing
- **Verbatim quotes:**
  - Section 3 (lines 68-70, 75-77): `"`GET /v1/models` returned 795 entries, 128 usable. Each entry has only: `id`, `name`, `context_window`, `available`, `unavailable_reason`, `execution_status`, `supported_parameters`."` / `"A successful answer carries the response header `X-Routed-Via: <platform>/<upstream model id>` (observed: `groq/openai/gpt-oss-120b`, `ovh/DeepSeek-V4.1-Flash-1017`, `kilo/nvidia/nemotron-3-ultra-550b-a55b:free`)"`
  - Section 5 (lines 125-128): `"The first roster: `glm-5.3`, `deepseek-v4.1-flash-1017`, `gpt-oss-120b`, `minimax-m3.1-flash`, `nemotron-3-ultra-550b`, `gemma-4-31b`, `qwen3.5-397b`, `llama-3.3-70b`, `mistral-small-3.2-24b`."`
  - Section 6.6 (lines 240-241): `"Each roster entry lists the upstream model ids that count as that editor. If the header is missing or names something else, the piece is discarded."`
- **Concrete failure:** Three concrete ambiguities force the builder to guess: (1) `X-Routed-Via` contains multiple slashes (`kilo/nvidia/nemotron-3-ultra-550b-a55b:free`), mixed case (`DeepSeek-V4.1-Flash-1017`), and tier suffixes (`:free`), so splitting on the wrong `/` or matching case-sensitively discards real answers; (2) `GET /v1/models` does **not** return upstream per-provider IDs (`lines 68-70`), and only 3 of the 9 roster models were observed answering in Section 3 (`lines 76-77, 84`), so the builder has **no source** from which to populate the required upstream model ID list for the other 6 roster models (or alternate failover providers like `ovh` vs `groq` in line 82)!
- **Suggestion:** Specify splitting `X-Routed-Via` on the *first* `/` only (`<platform>` vs `<upstream_model_id>`), matching case-insensitively (or via documented canonical normalization), and add discovering/seeding all 9 roster models' upstream provider IDs from the gateway configuration/measurements to Section 10 before launch.

### F18 [MINOR] -- Ambiguous `"usable"` field on `/v1/models` and unspecified RSS body/ordering contract for open and below-threshold matchups
- **Verbatim quotes:**
  - Section 3 (lines 68-70, 72-73): `"Each entry has only: `id`, `name`, `context_window`, `available`, `unavailable_reason`, `execution_status`, `supported_parameters`."` / `"Five usable entries are not real models ... They are the entries with no `execution_status` field."`
  - Section 6.3 step 3 (lines 173-174): `"Plain code asks the gateway for the model list and keeps the roster members currently marked usable."`
  - Section 5 (lines 135-136): `"In RSS, a head-to-head goes out without author names while voting is open, followed by a separate results item once it closes."`
- **Concrete failure:** (1) `/v1/models` carries both `available` and `execution_status` (`ready` vs `exhausted` vs `needsKey` in FreeLLMAPI v0.16.81 source -- `HYPOTHESIS` for installed `0.16.64`), and prose `"usable"` does not state which predicate Step 3 and Section 6.11's `< 5 usable` warning evaluate (`execution_status == "ready"` excludes models paused for 10 minutes that could succeed within the 3-hour retry window; `available == true` includes models whose keys are exhausted all day). (2) For RSS matchups, the builder must guess whether the open item includes all entry texts (fixing a single non-shuffled column order for all RSS readers, unlike `line 333`) or links to the web ballot, and what the post-close `"results item"` states when a matchup received fewer votes than `6.8`'s minimum counted-vote threshold (`line 281`) or ended without a result (`line 272`).
- **Suggestion:** Define `"on duty"` as `available == true` with `execution_status` present (preferring `execution_status == "ready"` first, while keeping `exhausted` roster models eligible for `Retry-After` within the 3h window), and define the open RSS item + below-threshold/voided closed RSS behavior explicitly.

---

## Answers to the Four Open Questions

### 1. Which anti-goal in section 2 is least protected by sections 6.1 to 6.11, and by what route would it happen?
The first clause of the second anti-goal -- `"A news article states something its sources do not support, or links to nothing"` (`line 50`) -- has virtually no protection in sections 6.1 to 6.11 against **stating things its sources do not support**. Section 6.6 (`lines 242-245`) verifies only normal termination, length bounds, non-refusal, and presence of an allowed given link; nothing checks factual grounding against the source text. It happens by an ordinary, everyday route without any attacker: Section 6.4 (`lines 221-223`) hands an editor an RSS item whose linked page either failed extraction, rendered an empty JS/cookie shell, or contained only a brief 2-sentence announcement, while requiring the editor to write `"an original article in its own voice"` meeting `6.6`'s article length floor. To hit the length floor from a thin source packet, free-tier models routinely pad with stale pretraining claims, invented details, or confident extrapolations, include the valid given URL, pass every check in `6.6`, and publish straight to the site and irreversible RSS feed. (Second-least protected is the fifth anti-goal, `lines 53-54`, whenever `6.9`'s per-range vote cap exceeds 1: casting one real vote in Cookie 1 reveals all authors via `line 332` without triggering `6.7`'s skip lock, letting subsequent cookies on that range vote with full author knowledge.)

### 2. What does this document take for granted that it never states?
Four silent premises carry real weight across the design:
1. **Readable HTML-to-prose extraction (`6.4` lines 221-222):** Calling for `"the text of the linked page"` takes for granted that arbitrary allowed AI news sites yield clean article prose over plain HTTP GET, ignoring SPA client rendering, boilerplate nav/footer noise, and thin extraction validation.
2. **Cross-feed story deduplication (`6.3` step 2 lines 171-172):** Keeping `"the items not yet covered"` takes for granted that a news event has one obvious identifier, whereas multiple allowed feeds report the same AI release under different URLs and titles (causing duplicate coverage across single-author stories or editions unless deduplicated).
3. **Host wakefulness and monotonic wall-clock accuracy (`6.7` lines 254-260, `6.11` lines 345-347):** Because this runs on the owner's personal desktop workstation (`lines 66-67, 94`), the design never states that desktop suspend/sleep must be disabled (or accounted for) and NTP clock sync maintained so the machine does not sleep straight through editions and 24-hour voting windows.
4. **Deployment separation from `/home` (`6.11` line 358 vs `7` line 371) and proxy header sanitization (`6.9` line 298):** It assumes a service denied access to the owner's home directory can still run a `uv`/Python project located under `Development/Python` in `/home`, and assumes binding TCP `127.0.0.1` prevents non-Caddy local processes or forged `X-Forwarded-For` prefixes from spoofing client addresses.

### 3. Is there a statement marked `[measured]` whose wording claims more than the measurement described could show?
Three statements under `### The model gateway **[measured, 2026-12-22]**` (`lines 58-91`) state general behavioral rules broader than the single-shot probe described (as Section 10 `lines 398-399` partially acknowledges):
1. **General model-pinning invariance (`lines 79-81`):** `"A request that names a model is pinned to it: when that model could not be served the gateway answered 429 with 'This request pinned model ...' ... rather than answering with a different model."` Observing five 429 refusals on one short test prompt shows how `0.16.64` behaved on that rate-limit path; it does not establish that `0.16.64` never substitutes a sibling/slug-matched model or drops `X-Routed-Via` on other failure classes (5xx, timeout hedging, context overflow, or non-OpenRouter relays).
2. **Shared-pool dependency across five roster models (`lines 84-85` and repeated in `9` line 393):** `"five were refused (429, all served through the same OpenRouter free pool, all paused together for about 10 minutes)"`. Because failed 429 responses carry no `X-Routed-Via` header (`line 75` scopes `X-Routed-Via` to *"A successful answer"*), a single burst of 5 refused requests shows that OpenRouter refused them together at that instant, not that all five models lack other configured/Fallback providers or permanently depend on one pool unless the gateway's key/model database was separately audited.
3. **Unconditional `owned_by` uniformity (`lines 73-74`):** `"`owned_by` is identical on every entry and identifies nothing."` That accurately describes the observed `GET /v1/models` payload under the current `0.16.64` settings snapshot, rather than a guaranteed invariant across gateway upgrades or settings changes.

### 4. Name what you examined LEAST in this artifact.
We examined **Section 6.8's paired-comparison rating stability math (`lines 283-286`) and Section 6.11's SQLite live-backup mechanics (`lines 361-362, 372`)** least: because Section 8 (`lines 381-382`) leaves the database schema, backup implementation, and exact paired-comparison rating algorithm to the builder, we did not model specific rating volatility curves near the minimum vote threshold on 2- vs 4-way matchups, nor audit failure modes of naive file-copy backups against an active SQLite WAL database (`cp` without `sqlite3 .backup` / `VACUUM INTO` can corrupt or lose uncheckpointed WAL votes -- a clean round here reflects `'not looked at deeply / deferred to implementation plan'` for those delegated mechanics, not `'verified bug-free'`).
