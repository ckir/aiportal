# Portal, second release: the site's texts travel compressed

Date: 2026-12-31. The change is one line, `encode zstd gzip`, in the block `https://kirgoussios.com`. Measured
before the live Caddy was touched. No gateway call, nothing written to the live data.

## What was used

- Caddy 2.11.9, the machine's binary, as private processes on 127.0.0.1. Their configurations were made from
  `ops/public/Caddyfile`: the global `log default` block and the site's block without `tls`, with another socket
  path, plus `admin off`, `auto_https off`, `default_bind 127.0.0.1` and scratch storage. Three of them: with the
  line, without it, and with the line but without `response_buffers`. All over plain http, so HTTP/2 and HTTP/3 are not covered.
- gunicorn 27.0.1 from the work tree with `ops/public/gunicorn.conf.py` on a unix socket in a scratch folder, and
  `ops/public/frontdesk.toml`.
- A copy of a private database (SQLite's backup), schema 7, with painted faces and one open duel with painted
  answers.
- A script outside the repository. The visitor connected from 127.0.0.2.

`site.js` does not exist yet (its address answers 404). The style sheet was measured alone; the script is measured
again at the release.

## Sizes

Bytes of the body as sent. "Browser" is `Accept-Encoding: gzip, deflate, br, zstd`; the server's order gives it
zstd. Without the line every request gets the plain size.

| Address | Plain | gzip | zstd | Browser |
|---|---|---|---|---|
| `/el/` | 9746 | 2989 | 3104 | 3097 |
| `/` | 7197 | 2191 | 2281 | 2283 |
| the style sheet | 21810 | 6935 | 7184 | 7184 |
| the largest strokes of a face | 187981 | 71108 | 67007 | 67007 |
| strokes of one answer, Greek | 129779 | 44274 | 43972 | 43972 |
| the page of the open duel | 25765 | 9188 | 9442 | 9482 |
| `/el/about` | 9863 | 3101 | 3272 | 3272 |
| `/el/feed.xml` | 9278 | 1499 | 1550 | 1550 |

All 18 stroke files of the copy together: 2317413 plain, 867001 with gzip, 841913 with zstd. The sizes of pages
with shuffled answers differ by some tens of bytes between requests. gzip is a few per cent smaller than zstd on
the pages and the style sheet, zstd on the strokes.

Not compressed, and the same bytes (sha256) with the line as without: a painting (webp, 35758) and the three fonts
(woff2: 51072, 18432, 74688). They keep their `Content-Length`. `icon.svg` (325) is not compressed either: Caddy
leaves answers of 512 bytes or less (`modules/caddyhttp/encode/encode.go:700`, tag v2.11.9).

## Headers

| | With the line |
|---|---|
| `Vary: Accept-Encoding` | on answers of a compressible type above 512 bytes, also when sent plain, and on a 304; not on webp, woff2 or the icon |
| `Content-Length` | a compressed answer has none (chunked); a plain one keeps it |
| `Accept-Ranges` | gone from a compressed answer |
| `Cache-Control` | as the front desk sent it: `no-store` for pages and strokes, `public, max-age=31536000, immutable` for the files |
| `ETag` of the style sheet | gets `-gzip` or `-zstd` inside the quotes (`encode.go:560-565`) |
| HEAD | 200, no body, `Content-Encoding` and `Vary`, no `Content-Length` |
| `identity`, `identity;q=1, *;q=0`, `br` alone, no header | plain, with `Content-Length` |

Conditional requests for the style sheet (`encode.go:184-193` takes the suffix off `If-None-Match` before the
front desk sees it):

| `If-None-Match` holds | Asks plain | Asks gzip | Asks zstd |
|---|---|---|---|
| the plain tag | 304 | 304 | 304 |
| the `-gzip` tag | 200 | 304 | 200 |
| the `-zstd` tag | 200 | 200 | 304 |

Every 304 carried the tag without a suffix.

## Sixteen readers who read nothing

Sixteen connections ask for the largest strokes with a receive buffer of 4096 bytes and read nothing; two seconds
later `/el/` is asked three times. The bar was 5 seconds. Two runs.

**Timings UNVERIFIED:** taken by an agent on a busy machine (load average 3.6 over one minute and 5.0 over five, on eight
cores, at the start of the runs; other work of this project was running).

| Through | Run 1 | Run 2 |
|---|---|---|
| Caddy with the line | 0.018 to 0.024 s | 0.048 to 0.333 s |
| Caddy without the line | 0.016 to 0.021 s | 0.020 to 0.027 s |
| Caddy with the line, without `response_buffers` | 0.033 to 0.251 s | 0.019 to 0.024 s |
| none: straight at gunicorn's socket | first answer after 30.352 s | first answer after 30.202 s |

The last row is the control: without Caddy the first request waits, so the test can fail. That the readers hold all
eight threads is the likely reason, not verified, and what ended the wait after about 30 seconds was not looked up. The Caddy without `response_buffers` did not stall here, so this
run does not show what that line adds; probably because the compressed body (67 kB) is small
enough to wait in buffers (not verified). The plain
body, 188 kB, is within `response_buffers 4MiB`. In run 1 through that Caddy only 11 of the 16 readers had a 200
head when `/el/` was asked; in every other row and run all 16 had one.

## No visitor's address in a log

Sent with a marker in the path, the query, `User-Agent`, `Referer` and a cookie: pages, the strokes, the style
sheet, two addresses that are not there, five readers who reset the connection after the first bytes, a POST cut
off in its body, a request that is not HTTP, and a page while gunicorn was stopped (502). In the logs of the three
Caddies and of gunicorn: 0 lines with `127.0.0.2`, 0 with the marker, 0 with the forwarded addresses used
(`203.0.113.`), 0 of `http.log.error.aiportal`.

In that run the only line about a request, `aborting with incomplete response`, came from the Caddy without the line:
with the line the compressed body had probably been written whole before the reset (not verified). So the abort was
provoked again, with and without the line: 200 requests for the largest strokes on one connection, with
`Accept-Encoding: zstd, gzip` and the same markers, from 127.0.0.2, none of the answers read; after two seconds, with
the server's send queue full, the reader reset the connection. Three times each. Every time Caddy wrote that one
warning, three with the line and three without, and its `request` holds only `proto`, `method` and `host`. In the logs
of those two Caddies and of gunicorn: 0 lines with `127.0.0.2`, 0 with the marker, 0 with the strokes' path. `host`
is the reader's own `Host` header, which the filter keeps. The `encode` module itself has no logging call (searched in
`modules/caddyhttp/encode`, tag v2.11.9).

## What of a request reaches a page that holds a token

Compression lets the size of an answer tell something when a secret and text chosen by somebody else are in the
same answer. Two answers hold a token: the page of an open duel (the form token) and the privacy page of a counted
reader (the stop value). Looked up in `src/aiportal/frontdesk`:

| What is taken from the request and written | Where | Beside a token |
|---|---|---|
| the address's own parts, for the links to both languages: numbers written anew from the parsed integer, or a name that matched a stored one | `app.py:226-227`, `templates/base.html:9-11, 32-34` | yes: on a duel's page, the duel's number. A visitor can choose only which page is asked for |
| the duel's number from the address, in the link back on a refused POST | `app.py:480`, `templates/message.html:4` | no. Any digits can be sent, also of a duel that is not there |
| no text of it: the language is chosen from the path (`en` or `el`), the body's class is the route's own name, the posted form's fields are only compared | `app.py:586-590, 732-785` | - |

Some things of a request do shape a page that holds a token, none of them text that another party can choose:

- the address header, which Caddy sets itself: its network's digest goes into the form token (`app.py:708, 713`);
  without a usable one the page says voting is unavailable;
- the voting cookie's number goes into the form token (`app.py:697, 713`), only under the site's own signature;
- the counting cookie, also only when signed, decides the consent block (`templates/matchup.html:48`), and the
  stop value on the privacy page is derived from it (`app.py:579`).

The query string is written into no page.

Tried at gunicorn's socket with a marker in the query, the path, the form fields, the cookies, `Host` and other
headers, in both languages, 151 answers, 4 of them with a form token (the stop value was not part of the probe: it
needs a counted reader). The form token changes on every load (it carries the time it was issued,
`identity.py:189-193`), while a counted reader's stop value stays the same, so the privacy page stays safe because it
writes no text of the request. One answer held the marker: werkzeug's redirect that merges a double slash inside a path
(`/el//arena?q=...`, 308) repeats path and query in `Location` and body. It holds no token, and Caddy leaves it plain
at this size.
