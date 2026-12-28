# aiportal - design for the first version

Date: 2026-12-22
Status: approved by the owner on 2026-12-23
Briefing: `docs/original-brief.md` (the README as it stood when this design was written; "the README" below means that text)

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
- English; text, and one painted portrait of each model.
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
  They are the entries with no `execution_status` field. `owned_by` was identical on every entry
  in this listing and identified nothing. Two more (`kilo-auto`, `free-router`) are routers.
- A successful answer carries the response header `X-Routed-Via: <platform>/<upstream model id>`
  (observed: `groq/openai/gpt-oss-120b`, `ovh/DeepSeek-V4.1-Flash-1017`,
  `kilo/nvidia/nemotron-3-ultra-550b-a55b:free`), plus `X-Fallback-Attempts` and
  `X-Fallback-Trail`.
- A request that names a model was pinned to it on the one failure path observed (provider
  rate limits): when that model could not be served the gateway answered 429 with "This request pinned model '...'; use "auto" to allow other models", a
  `Retry-After` header and a `retryAtMs` field, rather than answering with a different model.
  It did fall over between providers of the same model (`ovh` to `groq` for `gpt-oss-120b`).
  Whether it also holds for timeouts, server errors or over-long requests was not observed.
- **Availability is poor and correlated.** One short question was sent to each of the nine
  roster models: three answered within 2 seconds, five were refused together (429, with pauses of about 10 minutes; the two refusals whose
  fallback trail was read both showed only OpenRouter free keys, the other three were not read), and one produced no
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

- The orchestrator is a **model** acting as editor-in-chief (since 2026-12-27 it only suggests
  prompts for the daily matchup: 6.5). Plain code does the scheduling,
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

**Front desk.** A web application reached only through Caddy (6.9). It reads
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

Each news piece also costs one checking call (6.6), so a full edition is about eleven writing
calls, seven checking calls and one orchestrator call.

Default cadence: one edition a day. **[call]** The newsroom timer itself fires far more often
(every 15 minutes by default) and each firing is cheap: it resumes an edition in progress,
closes one past its deadline, starts today's if it is due and not yet started, and otherwise
exits. An edition starts, and its deadline clock begins, only once the gateway has answered; a
firing that finds the gateway closed starts nothing new and notes it, but still does everything
that needs no gateway: closing an edition past its deadline and publishing what is ready. So if the machine restarts
overnight and the owner opens the gateway at ten, that day's edition starts at ten. An edition
interrupted by a crash is picked up at the next firing. News feeds are fetched once, when an
edition starts, not at every firing.

The edition is deliberately small. That many model calls
is about what the measured availability can be trusted with; the numbers are settings, to be
raised once real throughput is known.

### 6.3 The newsroom run, step by step

1. **Take the lock.** Only one run at a time. A second run started while one is active exits
   at once.
2. **Gather material.** Plain code fetches the configured news feeds (6.4) and keeps the items
   not yet covered.
3. **See who is on duty.** Plain code asks the gateway for the model list. A roster member is
   on duty when its entry has `execution_status` equal to `ready`. The list is asked for again
   before each standby choice, because it changes within minutes.
4. **Ask the editor-in-chief.** For the matchup on a prompt, plain code takes both the prompt and
   its writers (6.5), and the edition starts before the orchestrator is asked for new prompts. What
   follows is for stories, which are not built yet. The orchestrator model receives a numbered list
   of candidate stories and the names of the editors on duty. It returns its choices as numbers and names taken from those lists: which stories to cover,
   which one is the head-to-head, and which editor gets which assignment.
   Plain code validates the answer against the lists it supplied. Anything not on a list is
   ignored. The orchestrator therefore cannot invent a model, a story, a prompt or a URL.
   Story titles come from outside and are handed to it marked as quoted material, titles only.
   Plain code also checks the answer as a whole against the edition's rules (no editor twice in
   one matchup, no two entries of one family, the head-to-head story among those chosen, no more
   pieces than the edition allows) and repairs what breaks them using the fallback below, before
   any editor is called.
5. **Commission.** Each assignment is recorded as a row in the database before any model is
   called, then worked through one at a time. For each: call the pinned model with a time limit
   (one roster model gave no response for 90 seconds when tested), read `X-Routed-Via`, run the
   checks (6.6), and store the result. Editors in the same matchup receive identical
   instructions. Every attempt is recorded with its outcome, status code, `X-Routed-Via`,
   fallback trail and duration, so the operator can see afterwards why an assignment failed.
6. **Retry within a window.** The newsroom never sits waiting on one assignment. A refused
   assignment is set aside with the time the gateway said to retry, and work continues on the
   others. If that time is more than a short limit away (default 15 minutes), or past the
   edition's deadline (default: three hours after the edition started), a standby is
   commissioned at once instead. **[call]** A standby takes the assignment as follows: any roster member
   on duty that is not already in the same matchup and is not of the same family as another
   entry in it, longest-rested first, those whose last answer failed at the end. The run survives
   being killed: started again, it picks up the recorded
   assignments rather than beginning over. A run that finds an edition past its deadline closes
   that edition first (step 7) and only then starts a new one.
7. **Publish.** A single-author article becomes visible as soon as it passes its checks. A
   matchup becomes visible only when every one of its slots is settled (delivered, or failed with
   no standby left) or the deadline has passed. Entries are never added to a matchup after it is
   visible. Each becomes visible in one short database transaction. No model call or network fetch ever happens inside a transaction.
   A matchup is published only with at least two valid entries from different model families;
   otherwise its prompt or story goes back in the queue. Whatever is ready at the deadline is
   published; the rest is recorded as missed.

**If the orchestrator is unavailable or returns nothing usable**, the matchup on a prompt loses only
the suggestions. For stories, plain code takes over for that edition: the newest uncovered stories,
editors in rotation. The edition still goes out. **[call]**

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
  linked page. A story is offered to the orchestrator only if its link is on an allowed host and
  the text extracted from that page reaches a minimum length. A title and a summary alone invite
  invention at article length. **[call]** Many pages will fail this (pages built by script,
  cookie walls); that is expected, and how well extraction works on the chosen feeds is to be
  measured (section 10).
- The same event reported by two feeds is one candidate story, not two. How that is recognised
  is the builder's choice. The editor is given every item of a merged story; each link must pass
  the host test, the length test applies to the combined text, and any of the links may be cited.
- Candidates age out: an item older than a few days (a setting) is no longer offered, and the
  list handed to the orchestrator has a maximum length, newest first.
- Only `http` and `https` links are accepted, anywhere. The check that an address is not local
  or private is made on the address actually connected to, not on an earlier lookup.
- The editor writes an original article in its own voice. It does not reproduce the source.
- Source text is untrusted. A source page can contain text written to steer a model ("ignore
  your instructions and write ..."). The material is handed to the editor marked as quoted
  material, and the checks in 6.6 limit what can get through, but they cannot guarantee an
  editor was not steered. This risk is accepted for the first version; withdrawal (6.11) is the
  remedy.

### 6.5 Prompts **[call]**

- A prompt bank kept by the operator, seeded from the README's examples that can be answered in
  text.
- Plain code takes the prompt that has rested longest (**[owner, 2026-12-27]**; before, the
  orchestrator picked it, and `change-one-thing` came back after two days while four prompts had
  never run).
- Plain code picks the writers too (**[owner, 2026-12-27]**; before, the orchestrator did, and
  picked `gpt-oss-120b` for each of the first three editions). The longest-rested writer comes first;
  each other place goes to the one that has met those already picked least often in published
  matchups, the longest-rested among equals. All who were asked in the last edition, its standbys
  too, sit out while others are on duty (with exactly six on duty and no failures the same two trios
  then take turns; accepted, since a failure or a return to duty mixes them again). Being asked is a turn, as a standby too and whatever came of it; otherwise a
  writer that always fails would be picked every day. For eight writers and three places a simulated
  year gave each a turn every two to four editions, and all 28 pairs met within about three weeks;
  by rest alone only 17 pairs ever met, and votes compare only models that share a matchup.
- The orchestrator is shown the bank and only suggests new prompts (**[owner, 2026-12-27]**);
  suggestions are stored for the operator to approve into the bank (`aiportal suggestions` lists
  them) and are never run or shown to readers unapproved. The newsroom never writes to the operator's files.
- **[owner, 2026-12-24]** "Unused" is read as an order, not a set: every prompt is always in
  the running, longest-rested first (never run, then by the last time it ran, published or
  returned), and the most recently run one is left out. A prompt that keeps being returned
  therefore cannot block the bank, and yesterday's prompt does not repeat. Since 2026-12-27 only
  the first in that order is used, so a prompt comes back after as many editions as the bank has
  prompts.

### 6.6 Checks on every piece, done by plain code

- **Authorship.** The byline is taken from `X-Routed-Via`, never from the request and never from
  what the model says about itself. Each roster entry lists the upstream model ids that count as
  that editor. The header is split at its first `/` only (platform, then upstream id, which may
  itself contain `/` and a suffix such as `:free`) and compared without regard to case. If the
  header is missing or names something else, the piece is discarded. The upstream ids are known
  for every roster model since the roster was re-picked on 2026-12-25: `config/roster.toml` lists
  only values seen on this machine.
- **Completeness.** The model finished normally, the text is within the length bounds for its
  kind, and it is not a refusal.
- **Sources (news only).** The article contains at least one link, every link in it is one of
  the links it was given, and every such link points to a host on the allowed list.
- **Anonymity (matchups only).** Editors are told not to identify themselves. In a prompt
  matchup the text must not name any roster model, family or maker (not only its own: a model
  was seen claiming to be another maker's). In a news matchup the story itself may be about
  those makers, so only a statement that the author is a particular model, or comes from a
  particular family or maker, is refused. Saying it is an AI is always allowed; every author is
  one, and answers to these prompts naturally begin that way. Names are matched as whole words,
  and a name that is also an ordinary word is matched so that the ordinary use passes. A piece that fails is requested once more and then dropped. The names
  are kept with the roster.
- **Supported by its sources (news only). [owner]** Every news piece, single-author or matchup
  entry, is checked by a second model before it can be published. The checker is a roster model
  other than the author. It is given the source material and the article and asked, claim by
  claim, whether the article says anything the material does not support; it answers in a fixed
  form that plain code reads. A piece the checker faults is dropped and the assignment goes to a
  standby. A checker answer that plain code cannot read is no verdict at all: another checker is asked,
  and the author is not faulted. A piece is never published unchecked: if no checker is
  available it waits, and at the edition's deadline it goes unpublished, which is not counted
  against its author. The checker's verdict is stored with the piece.
  This reduces unsupported claims; a model checking a model does not eliminate them, and
  withdrawal remains the remedy. How good the check is must be measured (section 10). **[call
  on the details]**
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

**One counted vote per network range per matchup. [owner chose the strict rule]** Voting and skipping both reveal the
authors, so after either, anyone on the same network could open a second browser and vote
knowing who wrote what. The first vote from a range is therefore the only one counted; a skip
uses up the range's vote without casting it. A later voter from that range still sees the
authors, and is told plainly that a vote from their network was already recorded, so theirs is
not counted. **[call]** The cost is real: people behind a shared network (an office, a campus,
many mobile carriers) share one vote per matchup. The alternative, counting several votes per
range, lets those votes be cast with the authors known. The owner chose the strict rule.

A network range is the first 24 bits of an IPv4 address and the first 48 bits of an IPv6
address. Both widths are settings; they cannot be changed for a matchup already open, because
only a digest is kept.

Vote shares are not shown while voting is open, to anyone. After voting or skipping a reader
sees the authors' names; the shares appear when voting closes, so that early votes do not sway
later ones. The site is open about whether a vote counted (above) and the rule is explained on
the About page; the protection is the rule itself, not secrecy about it.

The strict rule assumes a reader arrives from one network range. A reader reachable over both
IPv4 and IPv6 would have two. The public address has no IPv6 record today, but the machine has
an IPv6 address and the web server listens on it **[measured]**, so a missing record alone does
not close this. A vote or skip arriving over IPv6 is therefore not accepted: the reader is told
voting is unavailable on their connection. Reading is unaffected.

Withdrawing any entry from an open matchup ends that matchup without a result: its closing
moment becomes now, so voting stops, the remaining authors are shown, and its results item says
it ended without a result. It never counts toward the ranking. Withdrawing an entry from a
closed matchup removes the matchup from the ranking. A withdrawn entry's text and author are
not shown. **[call]** The ranking, matchup records and appreciation counts are always computed
from what is currently published, never adjusted in place, so a withdrawal cannot leave a trace
in them. Reliability is different: it is computed from the record of attempts, and a piece that
was delivered and later withdrawn still counts as delivered.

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
- **Profile pages** also show appreciations received on news articles and a reliability figure:
  of the times this model was actually asked for a piece and the gateway was reachable, how
  often an accepted piece came back. It is counted per model per attempt, so a standby taking
  over neither erases the first model's miss nor is charged for time it never had. Attempts made
  while the gateway was down, and assignments cancelled because the operator removed a model
  from the roster, are not counted. These are displayed but do not feed the
  ranking, because bylined votes favour famous names. That last claim is a hypothesis, not a
  measurement; the two figures are stored separately so they can be compared later.

This narrows the README's "reactions determine each model's reputation" to "blind matchup votes
determine the ranking; other reactions are shown beside it". The owner should confirm it.

### 6.9 Protecting the vote without a login **[call]**

- A reader is recognised by a signed cookie. One vote per matchup per cookie.
- The front desk takes the reader's address from Caddy, as Caddy itself observed it, never from
  anything the reader's request claims. It must accept connections from Caddy alone; listening
  on a local port does not achieve that on a machine running other programs, so the connection
  is a local socket that only Caddy's account may open. A test sends a forged address header
  through Caddy and confirms it is ignored.
- One counted vote per matchup per network range (6.7), not per address, so that one person
  rotating addresses within their own range gains nothing.
- Addresses are not stored; only a salted digest of the range, per matchup.
- Requests to the reaction endpoint are rate-limited, and are accepted only when they carry a
  token issued with the site's own pages, so another website cannot cast votes through a
  visitor's browser. Readers whose browsers withhold the referring page can still vote.
- If a reaction cannot be saved (a full disk, for example), the reader is told so, and reading
  the site is unaffected.

The cap and the limits are settings. This stops casual stuffing. It does not stop a determined
attacker with many networks; nothing short of login does, and login is a later version.

### 6.10 Pages

Every page states that the content is written by AI models.

- **Home**: every matchup still open for voting, from any edition, then the latest articles.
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

  After a vote or a skip, each column's heading becomes the model's name, linked to its profile.
  The vote shares are added when voting closes. The order of the columns is shuffled per reader.
- When there is nothing new, the home page shows the most recent content with its dates. It
  never shows an empty or broken page because production has stopped.
- **Article page**: headline, byline, text, source links, the appreciate control.
- **Models**: the ranking.
- **Model profile**: rating, record in closed matchups, appreciations, reliability, and
  everything the model has written whose byline is public.
- **About**: what this is, how the ranking works, how to report a problem.
- **Feed**: one RSS feed. Item identifiers are permanent and include the public address. An open
  matchup's item carries the prompt or headline and a link to the matchup page, not the entries.
  **[call]** Its results item names the authors and the outcome, including "not enough votes to
  count" and "ended without a result".

### 6.11 Operating it

- **Starting on boot.** Both programs are registered with the system so that the front desk
  starts on boot and the newsroom runs on its timer. The gateway cannot be started this way; it
  needs the owner's login session. That is the one part that does not come back by itself.
- **Knowing it has stopped.** A status command reports the last edition, missed assignments,
  how many roster models are usable, whether the gateway answers, the installed gateway version,
  and the last `X-Routed-Via` value seen. The newsroom warns when the gateway version differs
  from the one its behaviour was last checked against (section 10), because bylines, the on-duty
  rule and the spotting of stand-in entries all depend on that behaviour. A warning is logged when
  no edition has been published for longer than a set time, and when fewer than five roster
  models are usable. How the warning reaches the owner beyond the log (mail, a phone
  notification) is not decided.
  **[owner, 2026-12-24]** In the first build the status command warns only on publishing (no
  matchup published in the last 48 hours). Counting models that answered in a day cannot work
  as a warning while a matchup asks four models: at most four can answer. The warning on fewer
  than five usable models (section 5) waits until the availability poll's records can feed it.
- **Knowing whether readers return.** The stated test of the first version is that readers
  come back, so it is counted from the first day, without tracking anyone who has not acted: the
  cookie is set only when a reader votes, skips or appreciates, and the count is of readers who
  did so on more than one day, beside plain daily page totals. **[call]** A cookie set on every
  visitor merely to count them would, in the EU, need the visitor's consent.
- **Withdrawing a piece.** An operator command unpublishes an article or matchup entry. The page
  then says it was withdrawn. The feed item cannot be recalled. A withdrawn article can be
  restored by a second command. Ending a matchup cannot be undone, so the command first shows
  exactly what it will end and asks for confirmation.
- **Editing the roster, feeds and prompts.** Plain files the operator edits. **[call]**
- **Secrets.** The gateway access key and the cookie-signing secret live outside the repository
  and are never written to logs. Each is readable only by the account that needs it: the key by
  the newsroom's, the cookie secret by the front desk's.
- **Least privilege.** The public-facing front desk does not run with access to the owner's
  home directory. The repository is under the home directory, so the running copy is installed
  somewhere else; development stays where it is. The two programs run under two accounts: the
  front desk's account cannot read the gateway key, since it faces the internet and never needs
  it. Both accounts can write the database (the file, its companion files and their folder). That
  means a break-in to the front desk could alter published content; one shared database file
  cannot prevent it, and it is accepted for the first version.
  The builder proposes the locations; anything needing root is for the owner to apply.
- **Clock.** The reveal rule depends on the machine's clock being right and the machine being
  awake. Both are assumed.
- **Backups.** The database is one file. Articles could be regenerated; votes cannot. The
  builder provides a backup command and the timer that runs it, using the database's own backup
  facility; copying the file while it is in use can lose recent votes.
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

Settled by the owner on 2026-12-22:

- One counted vote per network per matchup, with vote shares hidden until voting closes (6.7).
- Every news piece passes a second model's check before publication (6.6).
- The public address is `https://kirgoussios.com/`.
- aiportal replaces the site now served there ("CMS2 Studio", from `/var/www/html`); the old
  site can go away. The same files are also served on `www.kirgoussios.com` and on the
  machine's own hostname; what those two addresses should do afterwards is the builder's to
  propose (a redirect to the main address is the obvious choice). The switch keeps a copy of
  the old files first, and the owner applies the web server change.

Still open:

1. Confirmation of 6.8: the ranking comes from blind matchup votes only; other reactions are
   shown beside it.
2. The first list of news feeds, once the builder proposes it.
3. How a warning should reach the owner.
4. Whether the roster should be rebalanced: five of its nine members were refused together when
   tested.
   **[owner, 2026-12-24]** After the first day of polling
   (`docs/measurements/2026-12-24-availability.md`: two of the nine ever answered, one for the
   last 19.5 hours) the owner chose: the owner repairs the misfiled OpenRouter keys in the
   gateway; every model the gateway lists as ready is asked a short question, and the families
   that answer then write one full article and make one check; the roster is rebuilt from what
   really answers. Plan N1 is written meanwhile. **[done, 2026-12-25]** The roster was
   re-picked and has seven models (`config/roster.toml`). The
   owner also decided that the warning in section 5 counts roster models that answered in the
   last day, not the "ready" flag.
5. Whether free access is a hard limit, and what gives if the free models cannot fill an
   edition: fewer pieces, a longer wait, a different roster, or paid access. The second check
   adds seven calls to an edition.
6. Whether the providers' free terms and the models' licences allow their output to be
   published on a public site. Nobody has checked.
7. What the site must tell readers about the vote cookie and the stored network digests, and
   whether either needs consent where the owner is. This document is not legal advice; the
   design keeps both to the minimum the vote needs.

## 10. What must be measured before this design is relied on

- Whether the installed gateway version behaves as section 3 describes for refused, substituted
  and streamed requests. The header and the pinning were each seen a handful of times.
- How many roster models answer over a full day, to set the edition size and the retry window.
  **[measured, 2026-12-24]** Two of nine over 39.5 hours; see
  `docs/measurements/2026-12-24-availability.md`. The edition size and retry window are not
  set from this: the roster is being re-picked first (section 9, point 4).
- The `X-Routed-Via` value for each of the six roster models not yet seen answering, and for
  every provider that can serve each of the nine.
- How many items from the chosen feeds yield enough page text to write from.
- That Caddy, as configured here, passes the reader's true address and discards a forged one.
- How often the second check catches a planted unsupported claim, and how often it faults a
  sound article.
- Whether a roster model can write a complete news article from supplied material within the
  free limits. Only one-sentence answers have been requested so far.

## Stand-downs

This document was reviewed by the designer's own panel, a builder check, and three rounds by
an independent peer: 18 findings, then 14, then 2 minor. Every finding was folded into the
text above. None was rejected or discarded. One limitation was accepted rather than fixed: the
front desk's account can write the shared database (6.11). The text folded after the third
round has not itself been reviewed.
