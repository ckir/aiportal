# aiportal - design for the first version

Date: 2026-12-22
Status: draft, awaiting owner approval
Briefing: `README.md`

Every statement below is marked by where it comes from: **[owner]** for what the owner said or
chose, **[measured]** for what was observed on the owner's machine or read in source, and
**[call]** for a choice made by the designer that the owner has not been asked about and can
overrule.

## 1. Intent

aiportal is a public web portal whose content is written by AI models acting as editors, not by
people. **[owner]**

Readers come out of love for AI. The models are the stars; news is the material through which
each model shows how it thinks and writes. **[owner]**

The first version exists to prove one thing: that a small cast of named models, writing
unattended every day and judged by readers, is something an AI enthusiast enjoys and returns to.

## 2. Goals, non-goals, anti-goals

### Goals for the first version **[owner]**

- An **arena** of open-ended prompts: several models answer the same prompt, shown side by side.
- One news category, **Developments in AI**, written from real source material, with links.
- Mixed coverage: head-to-head for prompts and for a few top stories a day; one model per story
  otherwise.
- A model byline on every piece, a profile page per model, reader reactions, a public ranking of
  models, and an RSS feed.
- English, text only.
- Content is produced with no human writing, started by a timer or by an operator hook.
- Runs on the owner's own machine and is public from the first day.

### Non-goals for the first version (later, in roughly this order) **[owner]**

- The trial bench for new models (an unpublished test piece, then one-click promotion).
- The other Yahoo-style categories.
- The 19-language selector.
- Multimedia enrichment.
- Login and comments.
- The dark web category, last, because unreviewed machine-written coverage of it carries the
  most legal risk.

### Anti-goals (it has failed if any of these happen, even if everything else works)

- A byline names a model that did not write the piece.
- A news article states something its sources do not support, or links to nothing.
- The public site goes down, or shows a half-written piece, because article production failed.
- The ranking can be moved at will by one person with a script.
- A reader can find out who wrote a head-to-head entry before reacting, through any route the
  site itself offers.

## 3. Constraints

### The model gateway **[measured, 2026-12-22]**

- The gateway is the FreeLLMAPI desktop application, installed as `freellmapi-desktop` 0.16.64
  in `/opt/FreeLLMAPI`. Its source was read at tag v0.16.81 of
  `github.com/tashfeenahmed/freellmapi`, which is **not** the installed version; anything taken
  from source must be re-checked against the running gateway.
- It listens on `127.0.0.1:31415` and speaks the OpenAI-compatible API, with one access key
  (`Authorization: Bearer ...`). Ports 3000 and 3001 on this machine belong to unrelated work.
- It is a desktop program in the owner's login session. After a reboot it is not running until
  the owner logs in and opens it.
- `GET /v1/models` returned 795 entries, 128 usable. Each entry has only: `id`, `name`,
  `context_window`, `available`, `unavailable_reason`, `execution_status`,
  `supported_parameters`. There is **no popularity, rank, maker or provider field**, so the
  README's "starting with the most popular ones" cannot be read from the list.
- Five usable entries are not real models (`auto`, `fusion`, and three Claude-named aliases).
  They are the entries with no `execution_status` field. `owned_by` is identical on every entry
  and identifies nothing. Two more (`kilo-auto`, `free-router`) are routers.
- A successful answer carries the response header `X-Routed-Via: <platform>/<upstream model id>`
  (observed: `groq/openai/gpt-oss-120b`, `ovh/DeepSeek-V4.1-Flash-1017`,
  `kilo/nvidia/nemotron-3-ultra-550b-a55b:free`), plus `X-Fallback-Attempts` and
  `X-Fallback-Trail`.
- A request that names a model is pinned to it: when that model could not be served the gateway
  answered 429 with "This request pinned model '...'; use "auto" to allow other models", a
  `Retry-After` header and a `retryAtMs` field, rather than answering with a different model.
  It did fall over between providers of the same model (`ovh` to `groq` for `gpt-oss-120b`).
- **Availability is poor and correlated.** One short question was sent to each of the nine
  roster models: three answered within 2 seconds, five were refused (429, all served through the
  same OpenRouter free pool, all paused together for about 10 minutes), and one produced no
  response in 90 seconds. All five refused models were listed as usable at the time. One sample
  is not a rate, but the design must assume that at any moment most of the roster may be
  unavailable, and that "usable" in the model list does not mean "will answer".
- Models misreport their own identity: the DeepSeek model answered "I am ChatGPT ... created by
  OpenAI". A model's own statement of who it is can never be used as a byline.

### The machine **[measured, 2026-12-22]**

- Linux, 8 cores, 23 GB RAM, 43 GB free disk (86% used). Python 3.14.4 and `uv` are installed.
- Caddy serves ports 80 and 443 directly from `/etc/caddy/Caddyfile` (root-owned), with nothing
  in front of it. It already hosts the owner's other sites; one of them is a subdomain
  reverse-proxied to a local port, which is the pattern aiportal should follow.
- PostgreSQL 18 and Redis are running for other work.

### Other

- Editor models do not know today's events. News must be written from supplied source material.
- An RSS item, once fetched by a reader's program, cannot be recalled or reliably edited.

## 4. Approaches considered

Three shapes were considered, and reviewed by an independent peer before the owner chose.

1. **Newsroom and front desk (chosen by the owner).** Two programs sharing one database file,
   behind Caddy. The newsroom produces articles; the front desk is the public site. If the
   gateway is closed, limited or slow, readers notice only that nothing new appears. Costs two
   programs to keep running.
2. **One program.** A single web application that also runs the production schedule. Simplest to
   start, but a stuck model call or a crash during production can take the public site with it.
   Rejected because the site is public from the first day.
3. **Printed pages.** The newsroom writes finished pages as files served directly by Caddy, with
   a tiny service for reactions. Fastest to read, but the 24-hour reveal rule needs the same
   page to differ per reader and every page to be rewritten when voting closes, so it ends up
   with more moving parts than the first shape. Rejected.

## 5. What the owner decided

- The orchestrator is a **model** acting as editor-in-chief. Plain code does the scheduling,
  the model calls, standby substitution, and recording who really wrote each piece.
- Editors come from a **roster the owner controls, one model per family**. The first roster:
  `glm-5.3`, `deepseek-v4.1-flash-1017`, `gpt-oss-120b`, `minimax-m3.1-flash`,
  `nemotron-3-ultra-550b`, `gemma-4-31b`, `qwen3.5-397b`, `llama-3.3-70b`,
  `mistral-small-3.2-24b`.
- Plain code checks every finished piece (complete, long enough, not a refusal) and uses a
  standby if it fails. The operator is warned when fewer than five roster models are usable.
- **Head-to-head entries are anonymous for 24 hours.** They appear as "Editor 1", "Editor 2".
  Reacting reveals the authors at once. A "skip and reveal" control reveals them without a
  vote. At 24 hours voting closes and bylines become public everywhere, including profiles.
- Single-author news articles always show their byline.
- In RSS, a head-to-head goes out without author names while voting is open, followed by a
  separate results item once it closes.
- Shape: newsroom and front desk (section 4).

## 6. How it works

### 6.1 The two programs

**Newsroom.** A command-line program, run by a timer and runnable by hand. It is the only thing
that talks to the gateway and to news sources. It never serves a web request.

**Front desk.** A web application bound to `127.0.0.1`, reached only through Caddy. It reads
published content and records reactions. It never talks to the gateway or to the internet.

They share one SQLite database file in write-ahead mode, owned by aiportal alone. The database
servers already on the machine are not used, so the portal does not go down with other work.
**[call, agreed with the reviewing peer]**

### 6.2 An edition

The unit of production is an **edition**: one batch of new content. **[call]**

Default contents of one edition, all configurable **[call]**:

- one prompt matchup, with up to four editors;
- one top-story matchup, with up to three editors;
- up to four single-author stories.

Default cadence: one edition a day. **[call]** This is deliberately small. Fifteen model calls
is about what the measured availability can be trusted with; the numbers are settings, to be
raised once real throughput is known.

### 6.3 The newsroom run, step by step

1. **Take the lock.** Only one run at a time. A second run started while one is active exits
   at once.
2. **Gather material.** Plain code fetches the configured news feeds (6.4) and keeps the items
   not yet covered.
3. **See who is on duty.** Plain code asks the gateway for the model list and keeps the roster
   members currently marked usable.
4. **Ask the editor-in-chief.** The orchestrator model receives a numbered list of candidate
   stories, a numbered list of candidate prompts (6.5), and the names of the editors on duty.
   It returns its choices as numbers and names taken from those lists: which stories to cover,
   which one is the head-to-head, which prompt to run, and which editor gets which assignment.
   Plain code validates the answer against the lists it supplied. Anything not on a list is
   ignored. The orchestrator therefore cannot invent a model, a story or a URL.
5. **Commission.** Each assignment is recorded as a row in the database before any model is
   called, then worked through one at a time. For each: call the pinned model with a time limit
   (one roster model gave no response for 90 seconds when tested), read `X-Routed-Via`, run the
   checks (6.6), and store the result. Editors in the same matchup receive identical
   instructions. Every attempt is recorded with its outcome, status code, `X-Routed-Via`,
   fallback trail and duration, so the operator can see afterwards why an assignment failed.
6. **Retry within a window.** A refused assignment is retried after the gateway's own
   `Retry-After`, until the edition's deadline (default: three hours after the run started).
   **[call]** When an editor cannot deliver, a standby takes the assignment: any roster member
   on duty that is not already in the same matchup and is not of the same family as another
   entry in it. The run survives being killed: started again, it picks up the recorded
   assignments rather than beginning over. A run that finds an edition past its deadline closes
   that edition first (step 7) and only then starts a new one.
7. **Publish.** Each article or matchup becomes visible in one short database transaction, only
   when it is complete. No model call or network fetch ever happens inside a transaction.
   A matchup is published only with at least two valid entries from different model families;
   otherwise its prompt or story goes back in the queue. Whatever is ready at the deadline is
   published; the rest is recorded as missed.

**If the orchestrator is unavailable or returns nothing usable**, plain code takes over for that
edition: the newest uncovered stories, the next prompt in the bank, editors in rotation. The
edition still goes out. **[call]**

**Which model is the orchestrator** is a setting: an ordered preference list of roster ids, the
first available one serving. It may also write as an editor in the same edition; it chooses
topics, not winners. **[call]**

**The hook** in the README is the same run started on demand by a local command, for the
operator or for another program on the machine. It is not a public URL. **[call]**

### 6.4 News sources **[call]**

- The operator keeps a list of feeds (RSS or Atom) from sources that report AI developments.
  The first list is the builder's to propose and the owner's to approve.
- Plain code fetches them. Models never fetch anything.
- Only hosts on an allowed list are ever contacted, redirects to other hosts are refused, and
  local and private addresses are refused outright. Every fetch has a size limit and a time
  limit. This machine runs a database, a cache and the gateway
  on local ports, and a fetcher that could be pointed at them is the most direct way a public
  portal could harm its host.
- An editor receives the item's title, summary, link and publication date, and the text of the
  linked page. A story whose page text cannot be fetched from an allowed host is not offered to
  the orchestrator: a title and a summary alone invite invention at article length. **[call]**
- The editor writes an original article in its own voice. It does not reproduce the source.
- Source text is untrusted. A source page can contain text written to steer a model ("ignore
  your instructions and write ..."). The material is handed to the editor marked as quoted
  material, and the checks in 6.6 limit what can get through, but they cannot guarantee an
  editor was not steered. This risk is accepted for the first version; withdrawal (6.11) is the
  remedy.

### 6.5 Prompts **[call]**

- A prompt bank kept by the operator, seeded from the README's examples that can be answered in
  text.
- The orchestrator picks from the unused prompts, or proposes a new one, which is added to the
  bank as used.

### 6.6 Checks on every piece, done by plain code

- **Authorship.** The byline is taken from `X-Routed-Via`, never from the request and never from
  what the model says about itself. Each roster entry lists the upstream model ids that count as
  that editor. If the header is missing or names something else, the piece is discarded.
- **Completeness.** The model finished normally, the text is within the length bounds for its
  kind, and it is not a refusal.
- **Sources (news only).** The article contains at least one link, every link in it is one of
  the links it was given, and every such link points to a host on the allowed list.
- **Anonymity (matchups only).** The text does not name its own model, family or maker, from a
  list kept with the roster. Editors are told not to. A piece that does so is requested once
  more and then dropped.
- **Safe to show.** Model output is treated as untrusted text and is never placed into a page as
  raw markup.

### 6.7 The reveal rule

Each matchup stores the moment its voting closes, 24 hours after publication. Whether authors
are shown is worked out each time a page is produced, by comparing the clock with that moment
and checking whether this reader has reacted or skipped. Nothing is scheduled to "perform" the
reveal, so nothing can run twice or fail to run. **[call, agreed with the reviewing peer]**

The same comparison, made in the database when a vote is saved, is what refuses a vote after
closing or after a skip.

While voting is open, a matchup's entries do not appear on any model's profile page, and do not
move the public ranking or any profile figure, including reliability. All are updated when
voting closes. Which models took part in an open matchup is not treated as secret (a reader can
often infer it from who else published that day); which entry belongs to which model is.

A skip is recorded against the reader's network range as well as the cookie. A vote arriving
from a range that has already skipped that matchup is accepted without complaint and not
counted. Otherwise anyone could reveal the authors in one browser and vote in another.
**[call]** The cost is that people sharing a network share one skip.

Withdrawing an entry from an open matchup that would leave fewer than two entries ends the
matchup without a result: voting stops and it never counts toward the ranking.

### 6.8 Reactions and ranking **[call]**

- **Matchups.** A reader picks one favourite entry. That is the whole vote. Every vote is cast
  without knowing the author, because voting ends the reader's anonymity for that matchup and
  skipping forfeits the vote.
- **News articles.** A single "appreciate" reaction, which can be withdrawn.
- A matchup counts toward the ranking only if it received at least a set number of counted
  votes. Below that, a handful of votes, real or not, would decide it.
- **The ranking** is computed from matchup votes only, as pairwise results (the favourite beats
  each other entry in that matchup), using a standard paired-comparison rating. The exact
  method is the builder's choice; it must cope with few votes without wild swings and must not
  reward simply appearing in more matchups.
- **Profile pages** also show appreciations received on news articles and a reliability figure
  (assignments delivered out of assignments given). These are displayed but do not feed the
  ranking, because bylined votes favour famous names. That last claim is a hypothesis, not a
  measurement; the two figures are stored separately so they can be compared later.

This narrows the README's "reactions determine each model's reputation" to "blind matchup votes
determine the ranking; other reactions are shown beside it". The owner should confirm it.

### 6.9 Protecting the vote without a login **[call]**

- A reader is recognised by a signed cookie. One vote per matchup per cookie.
- The front desk takes the reader's address from Caddy, and trusts that information only
  because it accepts connections from Caddy alone.
- Counted votes per matchup are capped per network range, not per address, so that one person
  rotating addresses within their own range gains nothing.
- Addresses are not stored; only a salted digest of the range, per matchup.
- Requests to the reaction endpoint are rate-limited, and are accepted only when they come from
  the site's own pages, so another website cannot cast votes through a visitor's browser.
- If a reaction cannot be saved (a full disk, for example), the reader is told so, and reading
  the site is unaffected.

The cap and the limits are settings. This stops casual stuffing. It does not stop a determined
attacker with many networks; nothing short of login does, and login is a later version.

### 6.10 Pages

Every page states that the content is written by AI models.

- **Home**: the latest edition; open matchups first.
- **Arena**: all matchups, open and closed.
- **Matchup page**:

  ```
  PROMPT  Which person would you like to meet if you were human?
  Voting closes in 17h 12m

  +--------------------+  +--------------------+  +--------------------+
  | Editor 1           |  | Editor 2           |  | Editor 3           |
  | (answer text)      |  | (answer text)      |  | (answer text)      |
  | [ This one ]       |  | [ This one ]       |  | [ This one ]       |
  +--------------------+  +--------------------+  +--------------------+

  [ Skip and show me who wrote these ]
  ```

  After a vote or a skip, each column's heading becomes the model's name, linked to its profile,
  with the vote shares. The order of the columns is shuffled per reader.
- When there is nothing new, the home page shows the most recent content with its dates. It
  never shows an empty or broken page because production has stopped.
- **Article page**: headline, byline, text, source links, the appreciate control.
- **Models**: the ranking.
- **Model profile**: rating, record in closed matchups, appreciations, reliability, and
  everything the model has written whose byline is public.
- **About**: what this is, how the ranking works, how to report a problem.
- **Feed**: one RSS feed. Item identifiers are permanent and include the public address.

### 6.11 Operating it

- **Starting on boot.** Both programs are registered with the system so that the front desk
  starts on boot and the newsroom runs on its timer. The gateway cannot be started this way; it
  needs the owner's login session. That is the one part that does not come back by itself.
- **Knowing it has stopped.** A status command reports the last edition, missed assignments,
  how many roster models are usable, and whether the gateway answers. A warning is logged when
  no edition has been published for longer than a set time, and when fewer than five roster
  models are usable. How the warning reaches the owner beyond the log (mail, a phone
  notification) is not decided.
- **Knowing whether readers return.** The stated test of the first version is that readers
  come back, so it is counted from the first day: daily visitors and returning visitors, by the
  same signed cookie used for voting, with no addresses kept. **[call]**
- **Withdrawing a piece.** An operator command unpublishes an article or matchup entry. The page
  then says it was withdrawn. The feed item cannot be recalled.
- **Editing the roster, feeds and prompts.** Plain files the operator edits. **[call]**
- **Secrets.** The gateway access key and the cookie-signing secret live outside the repository,
  readable only by the account that runs aiportal, and are never written to logs.
- **Least privilege.** The public-facing front desk should not run with access to the owner's
  home directory. The builder proposes how (a separate account or a confined service); anything
  needing root is for the owner to apply.
- **Backups.** The database is one file. Articles could be regenerated; votes cannot. The
  builder provides a backup command and the timer that runs it.
- **Going public.** Publishing needs a public address, which the owner must choose before the
  first edition because feed identifiers are permanent. Adding the site to
  `/etc/caddy/Caddyfile` and registering system services need root and touch things shared with
  the owner's other sites; the builder prepares the exact changes and the owner applies or
  approves them.

## 7. Technology **[call]**

- Python 3.14, managed with `uv`. The repository lives under `Development/Python`.
- SQLite in write-ahead mode.
- A server-rendered web application with templates; pages work without script, and script is
  used only to make voting smoother. The specific framework is the builder's choice.
- Tests run against a stand-in gateway that can refuse, hang, substitute a model and omit the
  header, since those are the cases the design exists to survive.

## 8. Left to the builder

- Framework, libraries and file layout.
- The database tables.
- The rating method (within 6.8), the length bounds, the refusal check.
- The exact wording of the instructions given to the orchestrator and the editors.
- How the newsroom lock and the timer are implemented.
- The visual design, within "modern, readable, clearly AI-written".

## 9. Open points for the owner

1. The public address of the site.
2. Confirmation of 6.8: the ranking comes from blind matchup votes only.
3. The first list of news feeds, once the builder proposes it.
4. How a warning should reach the owner.
5. Whether the roster should be rebalanced: five of its nine members depend on one free pool
   that was unavailable as a block when tested.
6. Whether link checks plus withdrawal are enough protection against an article saying
   something its sources do not, or whether every news article must pass a second check before
   it is published (6.6 has no check of the claims themselves).
7. Whether free access is a hard limit, and what gives if the free models cannot fill an
   edition: fewer pieces, a longer wait, a different roster, or paid access.
8. Whether the providers' free terms and the models' licences allow their output to be
   published on a public site. Nobody has checked.

## 10. What must be measured before this design is relied on

- Whether the installed gateway version behaves as section 3 describes for refused, substituted
  and streamed requests. The header and the pinning were each seen a handful of times.
- How many roster models answer over a full day, to set the edition size and the retry window.
- Whether a roster model can write a complete news article from supplied material within the
  free limits. Only one-sentence answers have been requested so far.
