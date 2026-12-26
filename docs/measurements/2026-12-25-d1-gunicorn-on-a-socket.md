# Plan D1, Task 10: gunicorn on a Unix socket

Date: 2026-12-25 (UTC). Run by the controller only. No gateway call, no network port, nothing written to the
live data.

## What was used

- A copy of the live database, made with SQLite's backup facility: schema version 3, one published matchup,
  one interview, one reaction.
- Branch `d1-serving-code`: the pages, the log and the two commands at `f727f9f`; the slow clients at `1ac27b5`,
  which differs in templates and tests only.
- gunicorn 27.0.1 started by hand with `ops/public/gunicorn.conf.py` (one worker, eight threads) on a socket in a
  temporary folder, and `ops/public/frontdesk.toml` as the front desk's settings.
- A script outside the repository. It sent the header `X-Aiportal-Client-Address: 203.0.113.77`, an address
  reserved for documentation, and a marker word in a path, a query string and a header.

## Pages and a vote

| Address | Status | Bytes |
|---|---|---|
| `/` | 200 | 1233 |
| `/arena` | 200 | 845 |
| `/matchup/1` | 200 | 6179 |
| `/interviews` | 200 | 829 |
| `/interviews/1` | 200 | 12733 |
| `/questions/q01` | 200 | 2654 |
| `/models` | 200 | 637 |
| `/models/gpt-oss-120b` | 200 | 1127 |
| `/about` | 200 | 3073 |
| `/feed.xml` | 200 | 950 |
| `/static/site.css` | 200 | 2498 |
| `/<marker>` | 404 | 601 |
| `/?q=<marker>` | 200 | 1233 |

A skip sent with the public site's `Origin` was answered 303 with a `Secure` cookie. The reactions went from
one to two, and the new one holds the digest of the header address's network.

## Slow clients: the bar is not met on the socket

The bar (design 5.1, G6): with twice as many idle or slow connections as the server has threads, an ordinary
page is answered within five seconds. Sixteen connections were opened, and two seconds later one `GET /` was
sent with a limit of 40 seconds. Two runs:

| The sixteen connections | `GET /`, run 1 | `GET /`, run 2 |
|---|---|---|
| none (five requests, before the runs) | 0.018 to 0.025 s | |
| send nothing | 8.029 s | 8.020 s |
| send a header, one byte a second | no answer in 40 s | no answer in 40 s |
| send a body, one byte a second | no answer in 40 s | no answer in 40 s |

**gunicorn alone does not meet the bar.** Sixteen slow clients stop the site for as long as they like. The bar is
plan D2's to prove through Caddy, which is to read each request before it connects to the socket; until that is
proved, the site must not be public. After the slow connections closed, the next page took 0.021 to 0.055 s
each time.

The machine ran nothing else of this project during the runs, and no tool call was made. Its other load was not
controlled: a desktop with a browser open, load average 2.3 to 3.6.

## The server's output

Eight lines in each of the two sessions, all of them gunicorn's start and stop and the line on the new cookie
secret. Neither the header address nor the marker is in them. The server ended with code 0 both times.

## Page totals and the two commands

- The totals file, mode 640, held 12 pages after the first session: the ten kinds, with `/` and the matchup
  twice. The 404, the style sheet and the vote were not counted. `aiportal readers` printed the same twelve,
  `2 readers acted`, and `0 readers acted on more than one day`.
- After the second session it held 18 pages, the number of requests sent. Four of those requests had been given
  up after 40 seconds: a page is counted when it is made, also when its reader has left.
- `aiportal db-backup` wrote one file of mode 600. A separate check gave `ok`, with 3 entries, 2 reactions and
  1 interview, as in the source.

## Not checked

Caddy, systemd and its socket, two accounts on one database, and real traffic. All are plan D2's.
