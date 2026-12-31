# Portal, Second Release, Part B: the Look, the Glass, the Flight, the Release. Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Visitors see the finished portal: the red gallery with its paintings, in Greek and English, a glass that reads the brush strokes, and the words of a chosen answer flying into the face of its author.

**Architecture:** Part A's pages keep their addresses and contents; this part gives them a style sheet, two fonts, one script and the few elements these need. Everything works without the script; it only adds the glass and the flight, from the stroke data part A already sends. The finished site is tried on a private copy before it is released.

**Tech Stack:** Python 3.14, Flask 3.1.3, one ES module without packages, Node 24 and Chrome for the tests only, Caddy 2.11.9.

**Spec:** `docs/superpowers/specs/2026-12-29-portal-design.md`. **Part A:** `docs/superpowers/plans/2026-12-31-aiportal-portal-2a.md`, complete at `a04fca6`.
**The look to match:** demo B, git-ignored, in the main checkout: `.superpowers/sdd/portal-spike/portal-demo/show/B-real/` (`site.css`, `app.js`, `index.html`, `face-gpt-oss-120b.html`). A starting point, not a source to copy: see "Not carried over".

## Global Constraints

- Part A's constraints hold: nothing sent before the vote may differ by author; every painting `no-store`; no wording in templates or script, only in `texts.toml`, in both languages; no text of a model put into a page as markup (`textContent`, never `innerHTML`).
- The browser rules become exactly: `default-src 'none'; style-src 'self'; img-src 'self'; script-src 'self'; font-src 'self'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'`. No style or script in the markup, no `style=` attribute, nothing from elsewhere. Setting `element.style.x` from the script is allowed (measured on the demo).
- All pages are read and voted on without the script, and by keyboard. With reduced motion nothing moves.
- Front page, first view on a phone (360 x 740, three pixels to the point): at most 450 KB with fonts, in both languages; a phone never gets the large face above 640 pixels. An English page fetches no Greek font.
- No sideways scrolling at 360 pixels. No console message on any page.
- One width divides narrow from wide: `50rem`, in the style sheet and in every `sizes`.
- The page has one look, light paper on red; the dark version goes (`color-scheme: light`).
- The code of the script is written to be read: names, short functions, comments that say why. Not minified. Same standard as the Python.
- Tests' data never holds a real model's text or picture. No contact detail, password or its hash in the repository.
- Commit messages end with `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`, agy's with `Co-Authored-By: Antigravity (agy)`.
- Agents never run the `aiportal` program outside pytest and never touch `/var/lib/aiportal`, `/etc/aiportal`, `/opt/aiportal`, `~/.local/share/aiportal*`, `~/.config`.

## Review Focus

1. **The vote is stored and something after it fails** (strokes 404, picture slow, no canvas, an exception in the flight): the reader sees the names and the pictures, never a message that the vote failed.
2. **The connection breaks while the vote is sent**: the script hands the same form to the browser, which shows its own error or the result; a vote sent twice is one vote (`store.py`, outcome "already").
3. **A phone turned, or its address bar hidden, during the glass or the flight**: the glass keeps its place; the flight ends at once in the finished picture.
4. **A page opened before the release, or before going back**: it has its style sheet and script already; what it fetches later at an old address (the brush font) is a 404, and the page stays usable: the glass stays away, voting works.
5. **A face without a close view, a model without any picture, a duel without paintings, no duel at all**: each front page state has its own look and no gap.

## Decisions carried over from part A (its ledger is git-ignored)

- Ruling 7: a closed duel's card shows the face, else the plain portrait, else nothing.
- Ruling 8: a face painted another way sends no close view. After the release this lasts until `faces-repaint` is through: 161 s for fourteen faces, measured on a copy.
- Ruling 9: a stroke piece is `[label, href, language]`; the label is wholly in that language.
- Ruling 10, confirmed by the owner on 2026-12-31: on duel cards, interview heads and the models' table a Greek face names no translator; it links to the model's page, where the full credit stands. The spec says this of the front page's small faces; its acceptance table says "every Greek face names its translators".
- Deferred: no test for the singular line `delivered_one` (Task 3 adds it).

## Settled with agy (2026-12-31, `.clavity/seams/portal2b-forks-first.md`)

| Fork | Settled |
|---|---|
| Proof of the script | A Node script without packages drives headless Chrome over its debugging port, started by pytest; `node --test` for the script's pure functions. Not Playwright: `release.py` runs `uv sync` with the dev group, so it would be installed on the live site |
| Addresses that change | `static_url_path=f"/static/{hash}"` with one hash over all files, computed at start; an old hash is a 404 with `no-store` |
| Preview | Units in `/run/systemd/system` with `DynamicUser=yes`, a folder of their own, no way to the live data; Caddy asks for the password on every address |
| Duels to try in the preview | Copies of closed duels. A closed duel opened again would hide every face painted from it (`paintings.py`, `VISIBLE`) |
| Who builds | agy the script (it built the strokes); Claude the look, the fonts, the server's side, and the browser tests, written before the script by somebody else than its author. Confirmed by the owner on 2026-12-31; the spec had given the vote to Claude |

## Not carried over from the demo's `app.js`

The stroke format `d.s`/`d.q`; `reveal.json` and names put on cards by position; finding sentences by text (`indexOf`): the ids are there; the message that the seal did not break; colours as stroke numbers read back from a smoothed canvas without a guard; `putImageData` of the whole picture at each landing; a sheet of fixed width that cuts long Greek phrases; a flight canvas of one pixel to the point; `resize` that clears the glass whenever a phone's address bar moves; `touch-action: none` on the whole glass; English sentences in the code; `100vw`; the one-letter style.

---

### Task 1: Files that may be kept, the browser rules, the fonts

**Files:** modify `src/aiportal/frontdesk/app.py`, `templates/base.html`, `NOTICE`, `tests/test_frontdesk_served.py`, `tests/test_frontdesk_matchup.py`, `tests/test_frontdesk_cookies.py`, `tests/test_frontdesk_address.py`, `tests/test_frontdesk_languages.py`, `tests/test_frontdesk_portraits.py`; create `static/text-latin.woff2`, `static/text-greek.woff2`, `static/stroke.woff2`, `static/icon.svg`, `static/OFL.txt`, `scripts/cut_fonts.py`, `tests/test_frontdesk_static.py`.

**Interfaces, produces:** `static_hash(folder: Path) -> str` in `app.py`: 12 hex digits of SHA-256 over the sorted relative paths and contents of all files, dotfiles left out. `url_for("static", filename=…)` gives `/static/<hash>/…`. Font families in CSS: `Portal Text` (weights 300 to 600) and `Stroke Serif` (700).

- A 200 or 304 of a static file carries `Cache-Control: public, max-age=31536000, immutable`; a 404 there `no-store`, as every message.
- `scripts/cut_fonts.py SOURCE_VF.ttf` (Adobe's release 4.005 of Source Serif, `SourceSerif4Variable-Roman.ttf`; the exact address and its SHA-256 go into the script's head) is run by hand with `uv run --no-project --with 'fonttools[woff]' python scripts/cut_fonts.py …`; the results are committed; fontTools is no dependency. It cuts Source Serif 4 at `opsz` 16, `wght` 300 to 600, without hinting, features `kern liga mark mkmk ccmp locl`, and renames the family to `Portal Text` in every name record, because "Source" is a reserved name (the script itself refuses a result whose records 1, 3, 4, 6 or 16 still hold it). Latin: `U+0020-007E,U+00A0-017F,U+0192,U+02C6,U+02DA,U+02DC,U+2010-2015,U+2018-201E,U+2020-2022,U+2026,U+2030,U+2039,U+203A,U+2044,U+20AC,U+2122,U+2190-2193,U+2212`. Greek: `U+0370-03FF,U+1F00-1FFF`. Measured before: 39.5 and 18 KB. `stroke.woff2` is `src/aiportal/fonts/stroke.ttf` as it is, repacked (75 KB, fetched only by the glass).
- `base.html`: the icon as a file; `<link rel="preload" as="font" crossorigin>` for the Latin font, and for the Greek one on Greek pages only; the script as `<script type="module" src="…/site.js">` only once Task 5 has made the file.
- The icon: a red seal with a white question stroke, as the demo's seal, at most 1 KB, coloured by attributes (`fill`, `stroke`), without `<style>` or `style=`.

- [ ] **Step 1: Write the failing tests** in `tests/test_frontdesk_static.py`

```python
def test_a_changed_file_changes_the_address_of_all(tmp_path): ...       # static_hash differs after one byte, not after a dotfile
def test_a_static_file_may_be_kept_for_a_year_under_its_own_address_only(app):
    # the address in the page: 200, "public, max-age=31536000, immutable"; "/static/site.css" and "/static/000000000000/site.css": 404, "no-store"
def test_the_browser_rules_are_exactly_these(app): ...                   # the header equals the constraint above, on a page, a message, a static file
def test_the_style_sheet_names_only_files_that_exist(app): ...           # every url(…) relative, found in static/, no scheme
def test_the_fonts_hold_the_letters_they_must_and_no_reserved_name(): ...# Pillow's getname() of the woff2 files: no "Source"; every letter of texts.toml, prompts.toml and interview.toml is in one of the two files' declared unicode-range
```

- [ ] **Step 2 to 4:** run, implement, run `uv run pytest -q tests/test_frontdesk_*.py`. Expected: all passed.
- [ ] **Step 5: Commit** `Style sheet, fonts and icon may be kept, each version at its own address`.

### Task 2: A browser for the tests

**Files:** create `tests/browser/cdp.mjs`, `tests/browser/run.mjs`, `tests/browser/site.test.mjs`, `tests/browser_site.py`, `tests/test_frontdesk_browser.py`; modify `.github/workflows/release.yml` (sets `AIPORTAL_SKIP_BROWSER=1` for its pytest step).

**Interfaces, produces:**
- `tests/browser_site.py`: `browser_site(folder) -> ContextManager[Site]`, with `Site.url` and `Site.db`: the real application by `werkzeug.serving.make_server("127.0.0.1", 0, …, threaded=True)`, `site_url` its own address, cookies without `secure`, `client_address_header = ""`, `reactions_per_minute = 1000` (the shipped 10 would refuse the eleventh vote of the module). `Site.open_duel(translated: bool = True) -> ContextManager[int]` makes a fresh open duel, gives its number and takes it off every page at the end (`matchup.state = 'returned'`): every scenario that votes or skips has its own, and the front page is the same for every test in any order; `Site.translate(matchup_id)` adds the Greek one later. Its database: three models with portraits, faces and answer paintings in both languages, one open duel of long answers (over 200 words each), one closed duel, one interview, a Greek translation of all; one model without a portrait. The pictures are drawn with Pillow (a gradient with an ellipse) and the strokes laid over them in about 300 curves whose words are those of the texts, in the stored form of `paintings._strokes`: no run of the painting engine.
- `cdp.mjs`: `launch()`, and pages in a browser context of their own: `open(url, {width, height, scale, touch, calm, script, slowdown})`, `evaluate`, `click`, `move`, `tap`, `key`, `back`, `forward`, a second page in the same context (same cookies), `before(script)` for what must run ahead of the page's own, `drag(from, to)` with touch events, `resize`, `block(pattern, {once, method})`, `answer(pattern, status, body, {once, method})` (for a 502 without `<main>`), `delay(pattern, ms)`, `requests()` with each one's bytes, `messages()` with console lines and refused requests, `screenshot(path)`.
- `run.mjs URL` is started once for the module, starts the one Chrome, reads one JSON object a line, `{"scenario": …, "path": …}`, and prints one JSON object a line; a scenario that needs the server changed in between has two steps, the page staying open: `{"scenario": "late-translation", "step": "open"}`, then `"vote"`; `tests/test_frontdesk_browser.py` asserts on it. Every scenario closes its browser context in `finally`; a context left open by a first step whose second never came is closed when the next scenario begins; at the end, or when its input closes, Chrome is ended too. The sweep over all pages uses one tab, resized and sent on, not sixty: this machine has about 2 GB free and no swap.
- `site.test.mjs` is run by `node --test` from pytest.
- Skipped **only** where `node` (22 or later) or `google-chrome` is not installed, or `AIPORTAL_SKIP_BROWSER` is set; a browser that is there and does not start is a failure. The plan's own gates run `pytest -rs` and accept no skip.

**The tests written here,** so that no author of a part writes the tests of that part. A test that fails today is marked `xfail(strict=True, reason="Task N")` until its task turns it on; one that passes already (some of the last lines do) carries no mark and has to stay green:

| Test | Turned on by |
|---|---|
| Every page in both languages at 360, 800 and 1440 wide: `scrollWidth <= innerWidth`, no console message, no request elsewhere | 3 |
| Front page at 360 x 740, scale 3: at most 450 KB transferred with fonts, no `large.webp`, no `stroke.woff2`, and no `text-greek` on the English page | 3 |
| 390 x 844: the prompt, the first opening's first line and the whole large face stand in the first view, in both languages | 3 |
| Reduced motion: no running animation (`document.getAnimations()` is empty), the whole face at once | 3 |
| By keyboard alone, script off: Tab reaches each answer's button in the order of the cards, Enter votes, names appear | 3 |
| Glass: its canvas is not blank and does not stand over the middle at the start; a mouse move to another stroke changes the sentence, which is in the page's text and holds the stroke's words; click goes to its element, which has the focus, on this page and, for an interview's stroke, on the interview's page; arrow keys and Enter do the same; on a Greek page the original stands under it, marked `lang="en"` | 5 |
| Glass on a phone 360 wide: at the start it stands wholly on the painting | 5 |
| Vote with the strokes delayed by 10 s: at once the focus is on the result line, the chosen card's picture place on the screen and its seal breaking; after 4 s the finished picture stands there, no overlay | 6 |
| Glass, touch: a tap places the glass and leaves the address as it is; a drag that starts on the glass, beside its handle, scrolls the page, and so does one beside the glass; a drag on the handle moves the glass and not the page; a change of height alone does not move or clear it | 5 |
| Vote for the last card on a phone, its button pressed by Enter: one POST; the overlay is there for at least 1.2 s and two looks at it 400 ms apart both hold drawn words and differ; after at most 3.5 s names, pictures and no overlay left; the chosen card's picture is on the screen while the words fly **and after it**, with the focus on the result line | 6 |
| Vote refused (out of date, closed): the message stands in the page, the address is still the duel's, a reload answers 200. An answer without `<main>` (502): the browser submits the form itself | 6 |
| Back and forward during the flight: no overlay left on the page that is shown again | 6 |
| Vote with the strokes blocked, with the picture blocked, with an exception thrown in the canvas: names and pictures, no error line | 6 |
| Vote with the POST blocked once: the browser submits the form itself; one vote stored | 6 |
| Voted for another answer in a second tab meanwhile; a translation arrives between reading and voting: the cards are those of the page that came back, nothing flies | 6 |
| Skip: seals break, all pictures, no overlay ever. Closed duel: all pictures, no seal, no overlay. Reduced motion: the same, and the chosen card's picture is on the screen at once | 6 |
| Frames come late: the test has `requestAnimationFrame` wait 90 ms before each call, which leaves the preparation as fast as ever. The overlay appears and is gone within 1.2 s, the finished picture stands there. (Slowing the processor is no test of this: fourfold gave 28 to 45 ms a frame, which `Pace` rightly lets pass) | 6 |

`site.test.mjs`, against the names and the exact rules in Tasks 5 and 6: `prepare`, `strokeAt` on and just beyond its edge, `sameCards` for each thing that may differ and for a skip, `Pace` at each limit and one step to either side.

- [ ] **Steps:** write; run `uv run pytest -q -rs tests/test_frontdesk_browser.py`. Expected: `xfailed` and `passed` only, none skipped; the report names which passed already and why that is right. Time of the module under 90 s. The vote with a lower and an upper limit of time prints its frame times; where other work on the machine made it stop early, it may be run once more, and says so in its output. Commit `Tests in a real browser, without packages`.

### Task 3: The look

**Files:** rewrite `static/site.css`; modify all of `templates/`, `pages.py` (only: `LargeFace.picture` gets `large`; `Picture` gets `language`, set from the face in `_portrait`), `texts.toml`, `tests/test_frontdesk_pages.py`, `tests/test_frontdesk_languages.py`, `tests/test_frontdesk_matchup.py`, `tests/test_frontdesk_portraits.py`, `tests/test_frontdesk_browser.py` (marks only), `tests/data/about.txt` (the one sentence below); create `tests/test_frontdesk_style.py`.

**Interfaces, produces (the hooks of Tasks 5 and 6; ids, `data-strokes` and links stay as part A made them):**
- `<body class="{{ page }}">` with the endpoint's name.
- Front page: `.frame > .zoom.near-N > picture + img.near`; without a close view `.zoom` has no `near-N` and no `.near`, and nothing is animated.
- Model page: the painting's box is `.canvas[data-strokes][data-glass][data-language="en|el"]`, the last one the language of the painting's words; directly after the painting's box, inside the same figure:

```html
<div class="heard" hidden data-label="{{ t('glass_label') }}" data-handle="{{ t('glass_handle') }}">
  <p class="hint"><span class="by-mouse">{{ t("glass_hint_mouse") }}</span><span class="by-touch">{{ t("glass_hint_touch") }}</span></p>
  <div aria-live="polite" aria-atomic="true">
    <blockquote></blockquote>
    <p class="beneath" lang="en" hidden></p>
    <p class="from"></p>
  </div>
  <a class="open" href="">{{ t("open_sentence") }}</a>
</div>
```

- Duel: the form has `data-vote`; each card is `<article class="card" id="card-N">`, sealed ones with `class="card sealed"` and the seal as inline SVG `.seal` (`aria-hidden`); on every card heading and seal stand in `.card-head`, the seal first; the heading has `id="card-head-N"`, the card `aria-labelledby` and its button `aria-describedby` that id, since all buttons say the same; `data-strokes` stays on the `.canvas` in the card. `<p class="notice reaction" tabindex="-1" role="status">` holds `shown.reaction_line`; the `.notice` of `message.html` has `tabindex="-1"` too. The pictures of the cards lose `loading="lazy"`: they are at most a few, and the flight needs one at once.
- Names of what the script adds, for the tests: `.glass` (the canvas, `tabindex="0"`, `role="application"` so that a screen reader lets the arrow keys through, named by `data-label`), `.glass-handle` (a `<button tabindex="-1">`, shown only with `(pointer: coarse)`), `.flight` (the overlay; it and the canvas over the picture are `aria-hidden`); on a card `.breaking`. Task 3 styles the unbroken seal, `.by-mouse`/`.by-touch` by `(pointer: coarse)`, and `.text span:target` (rose ground); Tasks 5 and 6 style only what is named here.

**The look, decided:**
- Colours of the demo: wall `#64190f` with a gradient from `#8a2a1b` to `#470f08`, rose `#f6cfc2`, sheet `#f7f7f5`, ink `#1f1513`, soft `#6d5a56`. Text on every ground at least 4.5 to 1: a test computes it for every colour of text the style sheet uses, half-transparent ones mixed first, against the lightest place of its ground (on the wall `#8a2a1b`). The demo's quotation, rose at 80%, has 4.43 there: it becomes full rose, 6.02.
- On the wall: headings, faces, captions, lists. On white sheets: openings, cards, descriptions, interviews, answers, About, privacy, table. Measure of long text 42rem, 1.09rem/1.58.
- Head: the name `aiportal` as the link home, the links in one line that wraps, the switch last; the sentence of the banner small above. On a phone at 0.8 to 0.9rem, links with at least 24 pixels of height; whatever height it needs in Greek, the rule of the first view (Task 2, 390 x 844) decides.
- Front, wide: duel at the left, large face at the right, `min(46vw, 63vh)`; the other faces below in one row that wraps by itself for any number from 1 to 12. Narrow: duel, its first opening cut after three lines, button, face at most `min(100%, 48vh)`; the other openings are hidden by the style sheet, not left out of the page.
- Under the large face the sentence `brushstroke`: "Every brushstroke is a line it wrote." / "Κάθε πινελιά είναι μια φράση που έγραψε το ίδιο."
- The opening: the frame starts filled by the close view and draws back in 4.2 s after 0.5 s. `near-0` to `near-8` place the close view and the origin of the movement from `NEAR_X`, `NEAR_Y`, `NEAR_SIDE` of `brushwork.py`: `left = X / 2048`, `top = Y / 2048`, `width = 640 / 2048`, start scale `2048 / 640`, origin `X / (2048 - 640)`, `Y / (2048 - 640)`. A test computes the nine from the Python constants and compares.
- The close view's `<img>` has `fetchpriority="high"` like the large face.
- The large face: `<picture>` with `<source media="(min-width: 50rem)" srcset="…middle 640w, …large 1120w" sizes="min(46vw, 63vh)">` and an `<img>` of `middle`.
- `Ελληνικά` in the switch in `system-ui`. `.own-font` stays on its span.
- The mark of the focus is white on the wall and dark (`#470f08`) on white sheets; both at least 3 to 1 against their ground (tested with the contrasts).
- Kept from part A's style sheet: `.stay` out of sight, `.consent` with its large box, `.greek`, `.thumb`, `.heading`, line breaks in `.text p`.
- Printing: black on white, no wall, no seals.

**Wordings,** new, in both languages; the Greek is agy's, read by the owner with the rest: `brushstroke`, `glass_label` "Reading glass. Move it with the arrow keys; Enter opens the sentence in its text." / "Φακός ανάγνωσης. Μετακινήστε τον με τα βελάκια· με το Enter ανοίγει η πρόταση στο κείμενό της.", `glass_handle` "Move the glass" / "Μετακίνηση του φακού", `glass_hint_mouse` "Move the glass over the face. Click to open a sentence." / "Περάστε τον φακό πάνω από το πρόσωπο. Κάντε κλικ για να ανοίξετε μια πρόταση.", `glass_hint_touch` "Tap the face, or pull the glass by its handle." / "Αγγίξτε το πρόσωπο ή τραβήξτε τον φακό από τη λαβή του.", `open_sentence` "Read it where it was written" / "Διαβάστε το εκεί όπου γράφτηκε". Corrected: `no_rating_yet` "Not enough counted matchups yet" / "Δεν υπάρχουν ακόμη αρκετές αναμετρήσεις που να μετρούν"; the Greek banner's second sentence "Οι μεταφράσεις στα ελληνικά γίνονται από τεχνητή νοημοσύνη.", because the interview questions are the owner's own Greek; the first sentence of About "aiportal publishes two kinds of pieces." / "Το aiportal δημοσιεύει δύο είδη κειμένων."

- [ ] **Step 1: Write the failing tests** in `tests/test_frontdesk_style.py`: the nine places; the contrasts; no `style=` in any served page. In the page tests: the hooks above on their pages, in both languages; the five states of Review Focus 5; the singular `delivered_one` line ("Delivered 1 of 1 requested piece").
- [ ] **Step 2 to 4:** run, implement, take the marks off this task's browser tests, run `uv run pytest -q -rs tests/test_frontdesk_*.py`. Expected: all passed, the marks of 5 and 6 xfailed, no skip. Screenshots of every page at 360, 800 and 1440 into the workspace; the controller looks at each beside the demo.
- [ ] **Step 5: Commit** `The gallery: one look for every page`.

### Task 4: Travel compressed

**Files:** modify `ops/public/Caddyfile`, `ops/public/README.md`; create `docs/measurements/2027-01-portal-compression.md`.

- `encode zstd gzip` in the block `https://kirgoussios.com`, nothing else. The README gets "Before the release with the gallery", as the section on portraits: difference, copy kept, validated, installed, reloaded; expected difference: that one line; and the way back.
- Measured at a private Caddy on 127.0.0.1 with this block, before the live one is touched: sizes of `/el/`, the style sheet, the script and the largest strokes with and without; a picture and a font are not packed again; sixteen slow readers of the strokes, an ordinary page answers within 5 s; no address of a visitor in the log. No page repeats what a visitor sent beside a token (looked up in the templates, said in the report).
- [ ] **Steps:** measure, write down, commit `The site's texts travel compressed`.

### Task 5: The reading glass (agy)

**Files:** create `static/site.js`; modify `templates/base.html` (the script's line), `static/site.css` (rules of the glass only), `tests/test_frontdesk_browser.py` (marks only). In a work tree of its own, `portal-2-script`, from Task 3's commit.

**Interfaces, produces,** exported from the module, usable in Node without a document:

```js
export function prepare(strokes)          // [[band, size, gap, dark, sentence, text, [x, y, …]], …] -> [{band, size, gap, dark, sentence, text, points, at, box}]
                                          // at: distance along the line at each point, at[0] = 0; box: {x0, y0, x1, y1}, wider by band / 2 on each side;
                                          // dark: a boolean; a stroke of fewer than two points is left out
export function strokeAt(prepared, x, y)  // of the strokes at most band / 2 away from the point, the nearest; none: null. Units of the painting (0 to 2048)
```

- Starts on `.canvas[data-glass]`: fetches `data-strokes` and `stroke.woff2` when the painting is on the screen for the first time, once, not before. Until both are there and the painting's `<img>` is decoded, or if one fails (`document.fonts.load` answers an empty list for a missing file, without an error), the page stays as it is and `.heard` stays hidden.
- The glass: a circle of 23% of the painting, between 72 and 150 pixels in radius; the painting's box cuts off what stands over its edge (`overflow: hidden`); under it the painting's `<img>` enlarged (1.55 times, 1.25 on a painting narrower than 600 pixels) as ground and as source of the colours, and the strokes drawn sharp on it, the one at its middle white with letters in `#470f08`. Where the middle covers no stroke, the last one stays. An arrow key moves it by 22 units. It starts beside the face, on the stroke of the longest sentence whose middle is more than 480 units from the painting's and where the whole glass finds room on the painting, never over the face; without such a one, on the farthest stroke where the glass finds room, else in the corner at the top left; without any stroke there is no glass and `.heard` stays hidden.
- Beside it the whole sentence, the stroke's words set off with `<mark>`, written anew only when the stroke changes, since a screen reader reads it out; its original where there is one; the label of its piece in the label's language; the link to `href#id`. The sentence is marked with `data-language` where that is not the page's language.
- Click, or Enter on the glass: if the piece stands on this page, the script sets `location.hash` (not `pushState`, which leaves `:target` as it was) and gives the element `tabindex="-1"` and the focus; otherwise the page of the piece is opened at `#id`, and there, as on every page, the script gives a sentence named by the address the focus, also when the address changes by back or forward (`hashchange`).
- Touch: a tap places the glass, nothing opens. The painting has `touch-action: pan-y`; only the handle, at least 44 pixels, inside the glass at its lower edge, has `touch-action: none`.
- Its canvas has `min(2, devicePixelRatio)` pixels to the point.
- It is redrawn when the painting's width changes, not its height, and a drag under way ends there; in at most one animation frame per change. No drawing while nothing moves.
- [ ] **Steps:** the tests are already written: implement until the four glass tests and `prepare`/`strokeAt` pass and nothing else changes. Commit `A glass that reads the brush strokes`.

### Task 6: The vote and the flight (agy)

**Files:** modify `static/site.js`, `static/site.css` (rules of seals, arrival and flight only), `tests/test_frontdesk_browser.py` (marks only). Same work tree.

**Interfaces, produces:**

```js
export function sameCards(before, after, choice)  // cards as [{language, text, chosen}] in the order of the page; choice: 0 for the first, null for a skip.
                                                  // true when there are as many, at least one, each with the same language and text, and `after`
                                                  // marks exactly `choice` as chosen, for null none
export class Pace {                               // is the flight still smooth?
  constructor(setupMs)                            // over 600: late at once
  frame(now, hidden)                              // -> "go" | "stop"
}
```

- `Pace`, in this order: once "stop", always "stop"; "stop" when `setupMs > 600` or `hidden`; the first two calls only take the time and answer "go"; from the third on the time since the call before is kept, the last six of them; "stop" when four of them are over 67 ms, or `now` is 3000 ms or more after the first call.
- A card's text for `sameCards` is that of its first `.text`, never the one in `<details>`; its language that element's `lang`, else the page's.
- Submitting `form[data-vote]` by an answer's button or by skip: the script sends the same form (`fetch`, POST, the button's name and value with it), buttons disabled meanwhile. "stay" is left to the browser.
- **An answer came with a `<main>`:** read by `DOMParser`, it replaces the present one (`replaceWith`), whatever it holds: the duel after the vote, a refusal, an error; title and language switch come from the same answer. Only after a redirect does the final address go into the address bar (`replaceState`): `/react` answers no reload. No name is ever put on a card by the script.
- **No answer, or one without `<main>`:** the browser submits the form itself, once: the buttons are enabled again and `requestSubmit` is called with the button that was pressed, past the script's own listener.
- **Then one of four:**
  1. The page holds no revealed card (a refusal, an error): it stays as it came, the focus goes to its `.notice`.
  2. `sameCards` is false, or motion is unwanted: the page stays as it came, pictures there, no seal, nothing moves; if a card is chosen, the page jumps so that its picture is on the screen.
  3. A skip, or a vote whose chosen card has no `.canvas[data-strokes]`: each old card's seal is put into the `.card-head` in the same place and breaks, all pictures fade in.
  4. A vote with strokes: at once, before anything more is fetched, the page moves so that the place of the chosen card's picture is on the screen, the seals break as in 3 and the other pictures fade in. Strokes and picture are waited for at most 3 s; if they are not there by then, or fail, the picture appears without a flight. When they are there, the words rise from where they stand (each sentence's element by its id) and land as strokes of the painting, in at most 3 s.
- How a stroke lands: a canvas over the picture, at most 560 pixels wide, on which each landing stroke uncovers the finished painting along its line, 1.32 times its band wide (drawn with a pattern made of the picture, or through a mask: the builder's choice), the wide strokes first. No pixels are read back or written singly. Beside the demo's way, one owner for each pixel, no difference is seen: measured on a face of 1098 strokes, 23 and 24% of the picture uncovered after a quarter of them, 45 and 46% after half, 79% at the end by both. The gaps between the strokes come with the finished picture, which fades in over the last ones in 300 ms, within the 3 s.
- The flight lasts 2.4 s from the first word that rises to the finished picture (the demo: 2.6). With nothing slow the finished picture stands within 3.5 s of sending the vote, preparation included; the overlay is seen for at least 1.2 s.
- The canvas of the flying words has `min(2, devicePixelRatio)` pixels to the point and is no larger than the part of the screen the words cross.
- Everything after the replacement stands in one `try`; whatever goes wrong in it removes the flight and leaves the page as the server made it. Nothing is logged as an error.
- The finished picture is the server's `<img>`; the flight is a canvas over it that is removed at the end. A change of the window's width, and `pagehide`, end the flight at once, and the waiting for it just the same: listened for from the replacement on.
- In 2 to 4 the focus goes to `.reaction` with `preventScroll` right after the replacement, not after the flight: it stands above all cards, and the reader is to stay with the face.
- [ ] **Steps:** the tests are already written: implement until all browser tests and `site.test.mjs` pass with no mark left. Then measure and report, on this machine with the processor slowed fourfold: frames a second, longest frame, time to the last word. Commit `The words of the answer paint its author`.

Tasks 5 and 6 are merged into `portal-2` after a review by Claude: every line of the script is read, and the tests are run at the merge.

### Task 7: The private preview

**Files:** create `ops/preview/prepare_db.py`, `ops/preview/aiportal-preview.service`, `ops/preview/aiportal-preview.socket`, `ops/preview/Caddyfile.part`, `ops/preview/settings.toml`, `ops/preview/frontdesk.toml`, `ops/preview/README.md`, `tests/test_preview.py`.

**Interfaces, produces:** `prepare_db.py SOURCE.db TARGET.db [--duels 4]`, run from the candidate's environment, never by an agent on the live database.

- It copies by SQLite's backup interface, opening the source read-only, and then in the copy only: deletes every duel whose voting is open or whose edition is unfinished with all that hangs on it, by foreign key (`suggestion`, `attempt`, `assignment` with its `replaces`, `entry`, `painting`) and without one (`translation` with its parts, `translation_failure`, `painting_failure`), all of `note`, all votes and skips and counted readers; copies the newest `--duels` closed duels that have a Greek translation and public portraits of all authors into new editions with new numbers, open for 7 days, with a new salt (days that no edition has, assignments of their own, the parts of the translations pointing to the new entries); repaints every face of another `WAY`; paints the answers of the copies in both languages. It asks no gateway. At the end the file is vacuumed and has no `-wal`. It refuses a target that exists and a source it could write to by mistake (same file).
- The service: `DynamicUser=yes`, `StateDirectory=aiportal-preview`, `ProtectSystem=strict`, `ProtectHome=yes`, `InaccessiblePaths=/var/lib/aiportal /var/lib/aiportal-web /etc/aiportal`, `NoNewPrivileges=yes`, `PrivateTmp=yes`, `MemoryMax=512M`, `Environment=AIPORTAL_SETTINGS_FILE=/run/aiportal-preview-conf/settings.toml` (without it the program looks into `/etc/aiportal`, may not, and does not start), the candidate in `/opt/aiportal-preview`, the shipped `gunicorn.conf.py`; the socket for `caddy` alone. Both are installed into `/run/systemd/system`, so a restart of the machine removes them. The database is put into `/var/lib/aiportal-preview` before the first start: systemd 259 moves such a folder under `/var/lib/private` and gives it to the service's account (`src/core/exec-invoke.c:3066-3080`). `settings.toml`, `frontdesk.toml` and `operator.toml` lie in `/run/aiportal-preview-conf`, owned by root, outside every checkout. When it goes up, a `systemd-run --unit=aiportal-preview-end --on-active=14d` stops socket and service, so that a forgotten preview ends by itself (`RuntimeMaxSec` would not do: the socket starts the service again); when the preview is renewed, the old timer is stopped by that name and set anew. The folder is made with mode 755, its files with 644: the service's account has no name to give them to, and they hold no secret.
- The Caddy block for `preview.kirgoussios.com`, https and http, there also with the final dot, as the live names have it: `basic_auth` on every address with a placeholder for the hash, `encode zstd gzip`, `X-Robots-Tag "noindex, nofollow, noarchive"`, `log aiportal { output discard }` under that very name, which the general log leaves out; the rest as the live block. Its name becomes publicly known through its certificate; the password is what keeps it private.
- `operator.toml` of the preview is a copy of the real one, made by the owner's command on the server; it never enters the repository.
- The README: putting it up, taking it down, each command written out. Taking down: socket and service stopped, `systemctl clean --what=state aiportal-preview.service` (removes `/var/lib/aiportal-preview`, by then a link, and the folder it leads to under `/var/lib/private`), units, `/run/aiportal-preview-conf`, `/opt/aiportal-preview`, Caddy block, `aiportal-preview-end.timer`; then a look that none of the five places is left. Renewing it: timer, socket and service stopped, the state cleaned as above (a database is never copied over a used one, and former votes go with it), the candidate brought up to date, a fresh database, started, the timer set anew.

- [ ] **Step 1: Write the failing tests**

```python
def test_nothing_of_an_open_duel_is_in_the_copy(tmp_path): ...    # its prompt, answers, editors' ids, paintings and translations: no row in any table, no byte in the file; suggestion, note and failure rows are seeded
def test_no_reader_is_in_the_copy(tmp_path): ...
def test_the_copied_duels_can_be_voted_on_and_the_faces_stay(tmp_path): ...  # through the front desk: vote, names, answer paintings 200; every face as before
def test_the_source_is_left_as_it_was(tmp_path): ...              # bytes of the file equal
def test_the_units_and_settings_name_only_their_own_folders(): ...
def test_the_application_starts_from_the_preview_settings(tmp_path): ... # their paths moved under tmp_path; the settings file is named, no other is looked for
```

  The painting engine is a stand-in in the tests, as in `tests/test_paintings.py`.
- [ ] **Step 2 to 5:** run, implement, run `uv run pytest -q tests/test_preview.py`, commit `A private copy of the site to try things on`.

### Task 8: Looked at, tried, reviewed (the controller)

- [ ] The whole suite, in parts, and `ruff check src tests ops scripts`: all passed, no skip.
- [ ] On `way2.db`, the copy of the live database with new faces: every address of both languages; each acceptance line of the spec marked "Claude, in Chrome" gone through by hand and written into the ledger with what was seen; server times, two runs on an idle machine, none above 100 ms.
- [ ] agy reads the new Greek wordings; the owner reads all the Greek (the page given on 2026-12-31 and the additions).
- [ ] Accessibility pass on five pages: headings in order, names of controls, focus visible on red and on white.
- [ ] Capstone over part A and part B together (`afdcc32..HEAD`) until green, the owner confirms; ledger, marker. Then the test audit.
- [ ] **With the owner's yes to the server work:** the preview goes up. The owner tries, on the phone: four votes, one skip, the glass, both languages; the daughter too, if they like. An iPhone if one is at hand, else Safari stays untested and is said so. What they say is mended and the preview renewed. Withdrawal is proved there: a portrait withdrawn, its paintings 404 at the next request, restored.

### Task 9: The release (each step only with the owner's yes to merge, push and release)

- [ ] The preview is taken down as its README says, first of all: the step for Caddy below compares the live file with the shipped one and may find one line of difference only.
- [ ] Merge, push, the README's Caddy step, `release.py`, in the order of the README; the newsroom at rest before.
- [ ] At once afterwards, because `release.py` has started the timers and `faces-repaint` gives way to a firing: stop `aiportal-newsroom.timer`, wait until its service is at rest, `aiportal faces-repaint` in the newsroom's checkout (about three minutes; until then faces stand without the close view), start the timer again. Afterwards the database is asked: no face is left of another `WAY`; one that failed shows nowhere else, it would only lack its close view on its day. The open duel's answers are repainted by its next firing; until then the former ones are shown.
- [ ] Live checks: every address of the sitemap of links; browser rules, `no-store`, a year for static files, compression (sizes of `site.css` and `site.js` with and without it into the measurement note); an open duel's paintings and strokes 404 without a vote, equal to those of a duel that does not exist; (withdrawal was proved on the preview, in Task 8).
- [ ] PageSpeed on `/`, `/el/`, `/interviews/1`, `/models/gpt-oss-120b`, phone and desktop, beside release 1's figures (front 100/100/100/90, 0.9 s; model 97/100/100/91, 2.6 s). A figure that got worse is looked into and told.

## Going back

`release.py` prints the way back; the database is the same. The Caddy line may stay. Visitors get the former look; Greek addresses answer 404; faces are repainted the former way by the next firings. A page left open from the new release cannot vote on the former one as it stands. At an English address it gets "This page is out of date. Reload it and try again" (the form token now carries a language, which the former code refuses), and after a reload the vote counts. At a Greek address it gets 404, as every Greek address does; the reader votes at the address without `/el`. No vote is lost or counted twice.

## Order

1, 2, 3, then 5 and 6 (agy, in its work tree) beside 4 and 7 (Claude's helpers), then 8, 9.

## Acceptance (the spec's table; part A's lines stand in its plan)

| Line | Task |
|---|---|
| Read and voted on without scripts, by keyboard, nothing flies with reduced motion | 2, 3, 6 |
| 360 pixels, no console errors, 450 KB, both languages; no Greek font on the English front | 1, 2, 3 |
| A vote before the paintings exist, after another tab, a translation in between | 2, 6 |
| Flight on the screen after a long answer; a tap stays; the page scrolls over the painting | 2, 5, 6 |
| A slow phone: the painting appears at once | 2, 6 |
| Browser rules, `no-store`, slow visitors | 1, 4, 9 |
| The owner's phone; Safari | 8 |
| The large face, the withdrawals, the feed, one vote | part A; once live in 9 |

## Stand-downs

Panel round 1 (agy, 2026-12-31, 11 blockers, 9 material, 3 minor), all folded except:
- "`DynamicUser` with an existing state folder refuses to start": false for systemd 259, which moves the folder; see Task 7.
- "Greek head over 110 pixels": the figure is gone; the rule of the first view decides.

Panel round 2 (agy, 2026-12-31, 4 blockers, 7 material, 4 minor), all folded except:
- "Check the origin of the answer to the vote": the browser rules refuse a request that leads elsewhere (`connect-src 'self'`, checked after redirects too), and the form's address is the page's own.
Its answer of round 1, `RuntimeMaxSec`, was folded wrongly and is replaced.

Panel round 3 (agy, 2026-12-31, 1 blocker, 2 material, 2 minor), all folded; its way for the landing strokes taken after a measurement.

Panel round 4 (agy, 2026-12-31, no blocker, 4 material, 1 minor), all folded.

Panel round 5 (agy, 2026-12-31, 1 blocker, 2 material, 1 minor, all for readers without eyes or mouse, and the wait before the flight), all folded.

Panel round 6 (agy, 2026-12-31, 1 blocker, about the order of preview and release), folded. The last round by the cap; none was wholly without a finding.
