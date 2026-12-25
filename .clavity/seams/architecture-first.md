# Fork: the overall shape of the aiportal first version

## Context

Read README.md for the owner's briefing. The repository holds nothing else yet.

Owner decisions already made (closed; do not reopen without a substantive reason):

- Readers come out of love for AI; the models are the stars.
- First version: an open-ended prompt arena (several models answer the same prompt, side by
  side) plus one news category, "Developments in AI", written from real source material with
  links. English, text only. Model bylines, model profile pages, reader reactions, a public
  ranking of models, an RSS feed. No login, no comments, no translation, no multimedia yet.
- Head-to-head for prompts and a few top stories a day; one model per story otherwise.
- The orchestrator is a MODEL acting as editor-in-chief (it chooses stories and prompts); plain
  code does scheduling, calling models, standby substitution and attribution.
- Editors come from a hand-kept roster of nine model ids, one per model family. Plain code
  checks every finished article (complete, long enough, not a refusal) and substitutes a standby.
- Head-to-head entries are anonymous for 24 hours; reacting, or pressing "skip and reveal",
  shows the authors at once; at 24 hours voting locks and bylines become public everywhere.
  RSS carries a head-to-head without authors while voting is open and a results item after.
- It runs on the owner's own machine and is open to the public from the first day.

Measured facts about that machine (2026-12-22):

- Linux, 8 cores, 23 GB RAM, 43 GB free disk. Python 3.14.4 and uv are installed.
- Caddy already serves ports 80 and 443 from /etc/caddy/Caddyfile. PostgreSQL 18 listens on
  127.0.0.1:5432 and Redis on 6379; both belong to other work on the machine. Docker is present.
- The model gateway is the FreeLLMAPI desktop application, listening on 127.0.0.1:31415 with an
  OpenAI-compatible API and one access key. It is a desktop program in the owner's login
  session, not a system service.
- Free-tier model limits are tight and change without notice.

## Goal

Choose the shape of the system so that the public site stays up and correct while article
production is slow, failing, or stopped, and so that one person can operate it.

## Checkable criterion

(a) With the gateway switched off, every already-published page, the ranking and the feed still
load, and reactions are still accepted. (b) A crash in the middle of producing an article never
leaves a half-written article visible. (c) The byline shown is the model that the gateway
reports actually answered. (d) A burst of reactions from one source cannot move the ranking
arbitrarily. (e) Restarting the machine brings everything back without hand work, or the part
that cannot come back is named.

## Options named so far

### A - one program
One Python web application renders pages on request, stores everything in one database, and
runs the production schedule inside itself.

### B - newsroom and front desk
Two programs sharing one database. The "newsroom" runs on a timer, talks to the gateway, and
writes finished articles as single transactions. The "front desk" is a web application that
only reads articles and records reactions. Caddy sits in front.

### C - printed pages
The newsroom writes finished HTML pages and the feed as files that Caddy serves directly. A very
small service accepts reactions and serves counts and the ranking; pages fetch those with
script.

## Open questions for the reviewer

1. Claude leans to B and thinks its weakest point is the gateway being a desktop application
   that is not running after a reboot. Where do YOU think the weakest point of each option is?
   Say plainly if Claude is wrong.
2. Is there a shape that is not on this list?
3. Is "split by process" even the right axis to choose on, or is some other decision (the data
   model, the reveal rule, the reaction path) the one that really determines the shape?
4. Which of the criterion points (a) to (e) can NOT be met by any option as described, and why?
   If you cannot tell without a design that does not exist yet, say so plainly.

End of the aiportal system shape fork file.
