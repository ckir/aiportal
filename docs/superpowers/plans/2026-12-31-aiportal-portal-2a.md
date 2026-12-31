# Portal, second release, part A: both languages and the paintings on the server. Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every page exists in English and in Greek with its paintings, and every rule about who may see what holds, without a script and before the new look.

**Architecture:** One set of routes and templates serves both languages; the address alone says which (`/el/…`). A text catalogue holds the site's own words. `reading.py` gives every text as numbered sentences in the page's language, `face_store.py` every painting under the one rule `aiportal.paintings.VISIBLE`. The vote stays the one form of today and records the language of the answers shown.

**Tech Stack:** Python 3.14, Flask/Jinja2, SQLite schema 7 as it is live; no new dependency.

**Spec:** `docs/superpowers/specs/2026-12-29-portal-design.md`. Part B (its own plan, written when this part exists): style sheet, fonts, icon, script with glass and flight, the browser rules, the Caddy line, the phone preview, the release. **Nothing is released between A and B.**

**Owner's decisions of 2026-12-31:** two plans and one release; the phone preview at a private address (part B); a corrected translation says "Translated into Greek by A and proofread by B, other AIs."; agy corrects the close view and writes the Greek wording; the three PageSpeed improvements are in.

## Global Constraints

- The database's form does not change: `SCHEMA_VERSION` stays 7. No new entry in `dependencies`.
- "Anything sent before the vote that tells who wrote an answer" is a failure: page, header, address, size, order, error.
- "A page that cannot be read, or voted on, without scripts" is a failure. "No style is written into a page's markup."
- "No text of a model is ever put into a page as markup": Jinja's autoescape stays on, `|safe` and `Markup` are not used. Stored text may hold control characters: whatever leaves by another way than a template passes `_without_controls`.
- "English stays where it is; Greek is the same address under `/el/`. No cookie and no redirect chooses a language."
- "The present feed's items and identifiers do not change."
- Paintings, strokes and pages with model text are sent with `Cache-Control: no-store`.
- The front desk never writes a painting or a translation.
- A helper or test never opens the live database, the network or `~/.config`. **Before importing `aiportal` outside pytest set `AIPORTAL_DB_FILE`, `AIPORTAL_DATA_DIR` and `HOME` to scratch paths.** Never run the `aiportal` program outside pytest.
- Tests: `uv run pytest -q tests/test_X.py`; expected: all passed. The whole suite runs in parts; before it `free -m` must show 1500 MB available (no swap, and the live site is on this machine).
- Plain short English in comments and messages, in the style of the neighbouring code. Commits end with `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.

## Review Focus

1. A reader votes on the Greek page of a duel whose translation is made, remade or withdrawn between opening the page and voting: the vote counts for the answer chosen, and the stored language is that of the text read. (Task 6)
2. A model's text with verse, single line breaks, tabs or blank lines with spaces: the page shows the author's lines as today, and the sentence numbers still match those of the strokes. (Task 3)
3. A model without a portrait, without a face, with only an English face, or gone from the roster: every page that lists it answers 200 and shows no broken picture. (Tasks 4, 7, 8)
4. A wrong address under `/el/`, a refused vote, or an unreadable database on a Greek page: the message is Greek and its links lead to Greek pages. (Tasks 2, 6)
5. A form that was opened before the release and is sent after it: the vote counts. (Task 6)

## Files

| File | Holds |
|---|---|
| `src/aiportal/settings.py` | a scratch data folder takes the database with it |
| `src/aiportal/brushwork.py` | the close view (agy) |
| `src/aiportal/frontdesk/texts.toml`, `texts.py` | the site's own words, English beside Greek; the catalogue and the credits |
| `src/aiportal/frontdesk/reading.py` | a text as numbered sentences, original or Greek |
| `src/aiportal/frontdesk/face_store.py` | every painting read of the front desk |
| `src/aiportal/frontdesk/store.py`, `interview_store.py` | the stored Greek of prompts; the vote's language; an answer's position |
| `src/aiportal/frontdesk/identity.py` | the language in the form's token |
| `src/aiportal/frontdesk/app.py` | routes; page building moves out into `pages.py` |
| `src/aiportal/frontdesk/pages.py` | what each page shows, from the stores, without Flask's request; the stroke data as sent |
| `src/aiportal/frontdesk/templates/` | one set; `about_en.html`, `about_el.html`, `privacy_en.html`, `privacy_el.html` hold the two long texts |
| `src/aiportal/frontdesk/feed.py`, `src/aiportal/readers.py`, `cli.py` | the Greek feed; votes by language |
| `tests/frontdesk_data.py` | `add_translation`, `add_painting` |

---

### Task 1: A scratch data folder takes the database with it

**Files:** Modify `src/aiportal/settings.py` (`load_settings`), `README.md` (the settings table), `TODO.md`; Test `tests/test_settings.py`.

**Interfaces, produces:** no new name. When the environment sets `AIPORTAL_DATA_DIR` and not `AIPORTAL_DB_FILE`, a settings file's `AIPORTAL_DB_FILE` and `AIPORTAL_BACKUP_DIR` are not used: both lie in the named folder. The backup folder of the file is left out also when the environment names the database. Everything else keeps its order.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_data_folder_of_the_environment_takes_the_database_with_it(tmp_path):
    file = tmp_path / "s.toml"
    file.write_text('AIPORTAL_DB_FILE = "/live/a.db"\nAIPORTAL_BACKUP_DIR = "/live/backups"\n', encoding="utf-8")
    env = {"AIPORTAL_SETTINGS_FILE": str(file)}
    assert load_settings(env).db_file == Path("/live/a.db")
    scratch = load_settings(env | {"AIPORTAL_DATA_DIR": str(tmp_path / "d")})
    assert scratch.db_file == tmp_path / "d" / "aiportal.db"
    assert scratch.backup_dir == tmp_path / "d" / "backups"
    named = load_settings(env | {"AIPORTAL_DATA_DIR": str(tmp_path / "d"), "AIPORTAL_DB_FILE": "/other/b.db"})
    assert named.db_file == Path("/other/b.db")
    assert named.backup_dir == tmp_path / "d" / "backups"
```

  And one more: a settings file that names both the folder and the database keeps both (as `ops/public/settings-web.toml` does).
- [ ] **Step 2 to 4:** run (the first fails), implement, run `tests/test_settings.py tests/test_ops_public.py tests/test_cli.py`. Expected: all passed. Tick the item in `TODO.md` with the date.
- [ ] **Step 5: Commit** `A scratch data folder takes the database with it`.

### Task 2: Two languages: addresses, catalogue, frame of the page

**Files:** Create `src/aiportal/frontdesk/texts.py`, `src/aiportal/frontdesk/texts.toml`, `templates/about_en.html`, `about_el.html`, `privacy_en.html`, `privacy_el.html`; Modify `app.py`, `portrait_store.py`, all templates; Test create `tests/test_frontdesk_languages.py`, modify `tests/test_frontdesk_portraits.py`, `tests/test_frontdesk_pages.py`, `tests/test_frontdesk_privacy.py`.

**Interfaces, produces:**
- `LANGUAGES = ("en", "el")`; `language_of(path: str) -> str`: `"el"` for `/el` and what begins with `/el/`, else `"en"`.
- `texts.toml`: one table per text, `[open_for_voting]`, `en = "Open for voting"`, `el = "…"`. `load_texts() -> dict[str, dict[str, str]]`, read once at start; `ValueError` for a text without both languages, with other keys, or whose placeholders `{name}` differ between them.
- In templates: `t(name, **values) -> str` in the page's language (plain text, escaped as any other); `language`; `other_address`, the same page in the other language, on a refused or unknown request the other front page.
- `translated_by(credits: Sequence[str], language: str) -> str` in `texts.py`, from the stored names. One plain name: "Translated into Greek by A, another AI." One stored pair `"A + B"`: "Translated into Greek by A and proofread by B, other AIs." Several stored names: split at `" + "`, each name once, in order of first appearance: "Translated into Greek by A, B and C, other AIs." No name at all: `ValueError`; a page without a translation asks for no credit.
- Routes: a helper `page(rule)` in `create_app` adds `rule` and `/el` + `rule` for one endpoint with `defaults={"language": …}`; a `url_value_preprocessor` removes the value, a `url_defaults` puts the page's language into every `url_for` of such an endpoint unless one is given. The page's language is always `language_of(request.path)`, also in an error. (Tried on 2026-12-31: `/el` answers 308 to `/el/`, `/elephant` stays English.) In both languages: home, arena, models, profile, about, privacy, stop_counting, interviews, interview, question, matchup, react, rss. Once only: static files, portraits, painting pictures.

- **No English word of the site's own stands in a template or in Python code that a page shows**: headings, labels, buttons, `_time_left`, `_reaction_line`, column headings, and the text of each picture for who cannot see it. `PortraitView.alt` goes; the catalogue takes its place, here for the plain portrait ("<model> as a human, painted by <painter>"), in Task 6 for a face painted by this site and an answer's painting. Every later task adds its own texts to `texts.toml`, when it uses them.
- All links in templates and all redirects go through `url_for`: no written `/arena`, `/privacy`, `/matchup/…` is left.
- `base.html`: `<html lang>`; `<link rel="alternate" hreflang>` for `en`, `el` and `x-default` (English) with `config.site_url` in front, only on pages answered 200 (`_message` passes `error=True`: no `hreflang`, no description, and `other_address` is the other front page, so that no refused address appears in the answer); `<link rel="alternate" type="application/rss+xml">` to the feed of the page's language; `<meta name="description">` from each page's own text; the switch, "Ελληνικά" with `lang="el"` and the class `own-font`, or "English" with `lang="en"`; on Greek pages the banner says that the Greek is a translation by AI.
- Descriptions: a fixed text for each kind of page; a duel's holds its prompt; none holds a name of an open duel's author. At most 160 characters, cut at a word.
- Every message of `app.py` (`_NOT_FOUND` and the others) becomes a name in the catalogue. English wording stays word for word.
- The Greek section leaves the English privacy page and becomes `/el/privacy`; the English page keeps its link "Ελληνικά", now to `/el/privacy`. The operator's Greek fields go to the Greek page. The privacy text says in both languages that the language of the answers is stored with a vote.
- agy writes the Greek of `texts.toml` and `about_el.html` from the finished English; the helper puts in a first wording so that the tests run. The owner reads it before the release.

- [ ] **Step 1: Write the failing tests**

```python
PAGES = ("/", "/arena", "/interviews", "/models", "/about", "/privacy")

@pytest.mark.parametrize("path", PAGES)
def test_each_page_stands_in_both_languages_and_names_the_other(app, path):
    for address, language, other in ((path, "en", "/el" + path), ("/el" + path, "el", path)):
        text = page(address)
        assert f'<html lang="{language}">' in text
        assert f'hreflang="el" href="{SITE}/el{path}"' in text and f'hreflang="en" href="{SITE}{path}"' in text
        assert f'<a class="switch" href="{other}"' in text

def test_a_greek_page_links_only_to_greek_pages(app): ...
```

  The second one collects every `href` and `action` of the six Greek pages, a Greek duel, interview, question and model page and a Greek 404, and asserts that each internal one begins with `/el/`, but for the switch, `/static/`, `/portraits/`, `/paintings/` and the links of the class `original` (the English duel beside translated openings, Task 7). Further tests: `/el/nothing` answers 404 in Greek and `/elephant` in English, neither with `hreflang`; the same for `/matchup/999`, `/el/models/nobody`, a refused method and a refused vote; a text missing one language, or with other placeholders, is refused at the start; every text asked for by name in a template or in `frontdesk/*.py` exists in the catalogue and every text of the catalogue is asked for somewhere there; on each Greek page, filled with Greek texts, no text of the catalogue's English column longer than one word is found; the switch and `hreflang` of a duel, a model, an interview and a question name the same piece in the other language; the five forms of `translated_by` (one, pair, two plain, pair and plain, a name twice); `about_el.html` and `privacy_el.html` have as many headings, list items and placeholders as the English; a description on each page, none empty or longer than 160; page totals count `/el/arena` under `arena`; the vote and stop cookies keep `path=/`.
- [ ] **Step 2 to 4:** run, implement, run all `tests/test_frontdesk_*.py`. Expected: all passed; in the older files only tests of the privacy page's Greek section (with `tests/data/privacy.txt`, whose Greek half becomes `privacy_el.txt`) of written addresses, and of `PortraitView.alt` may be changed, each named in the report.
- [ ] **Step 5: Commit** `Every page has a Greek address`.

### Task 3: A text as numbered sentences, original or Greek

**Files:** Create `src/aiportal/frontdesk/reading.py`; Modify `tests/frontdesk_data.py`; Test create `tests/test_frontdesk_reading.py`.

**Interfaces:**
- Consumes: `aiportal.translations.public_translation(db, piece, language)`, `piece_of`, `Piece`; `aiportal.sentences.split`.
- Produces:

```python
@dataclass(frozen=True)
class Part:
    place: int      # from 0 in its text: the `place` of a painting's sentence
    text: str       # as it stands in the original, its line breaks kept; or the Greek line
    space: str      # what stands after it, as in the original; one blank after a Greek line

@dataclass(frozen=True)
class Reading:
    language: str                              # of `paragraphs`
    paragraphs: tuple[tuple[Part, ...], ...]
    credit: str | None                         # the stored translator, None for an original
    original: "Reading | None"                 # the English of a translated text

def original(text: str) -> Reading                  # line ends "\r\n" count as "\n", as today
def duel_readings(db, matchup_id: int, language: str) -> dict[int, Reading]        # by entry id
def interview_readings(db, interview_id: int, language: str) -> dict[int, Reading] # by position
def portrait_reading(db, portrait_id: int, language: str) -> Reading | None
def opening(reading: Reading, words: int = 28) -> str                              # one line, "…" when cut
```

  A duel and an interview are whole: all texts Greek by one translation, or all English.
- `original` finds each sentence of `split(text)` again in the raw text by counting words (`\S+`): sentence n covers the next `len(sentence.split())` words. So nothing is searched, and a text with the same sentence twice is no special case.
- `tests/frontdesk_data.py`: `add_translation(db, kind, number, *, translator="Delta", state="public", line=lambda text: "Ελληνικά: " + text) -> int`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("text", [
    "One. Two!\n\nThree?", "A line\nand its next.\nAnd more.", "  lead\n \t \nnext.  Two  blanks.", "No end mark",
    "Yes. Yes. Yes.", 'He said "No." Then left.', "Tab\there. A\u2028B.", "One\r\nline. Two.\r\n\r\nThree.",
])
def test_the_parts_are_the_sentences_and_the_text_is_untouched(text):
    reading = original(text)
    parts = [part for paragraph in reading.paragraphs for part in paragraph]
    assert [" ".join(part.text.split()) for part in parts] == [one.text for one in split(text)]
    assert [part.place for part in parts] == list(range(len(parts)))
    shown = ["".join(part.text + part.space for part in one).strip() for one in reading.paragraphs]
    assert shown == [paragraph.strip() for paragraph in _paragraphs(text)]     # of app.py, as pages show it today
```

  Further: line breaks inside a sentence and between two sentences of a paragraph are kept in `text` and `space`; the public translation gives Greek parts with the same places and paragraphs and the original under them; a withdrawn, replaced or unfinished one gives the English for **all** answers; a text changed since the translation gives the English; `opening` never cuts inside a word and joins line breaks.
- [ ] **Step 2 to 4:** run, implement, run `tests/test_frontdesk_reading.py tests/test_sentences.py tests/test_translations.py`. Expected: all passed.
- [ ] **Step 5: Commit** `A text is read sentence by sentence, in either language`.

### Task 4: The paintings, read under the one rule

**Files:** Create `src/aiportal/frontdesk/face_store.py`, `src/aiportal/frontdesk/pages.py`; Modify `app.py`, `texts.toml`, `tests/frontdesk_data.py`; Test create `tests/test_frontdesk_paintings.py`.

**Interfaces:**
- Consumes: `aiportal.paintings.VISIBLE` (a condition on a row of `painting`, with the parameter `:now`).
- Produces:

```python
@dataclass(frozen=True)
class FaceView:
    editor_id: str
    language: str              # of the painting, which may be English on a Greek page
    near_place: int
    credits: tuple[str, ...]   # stored translators of its sources, each once, by translation id

def faces(db, language: str, now) -> dict[str, FaceView]
    # by editor id; for "el" the English face where there is no Greek one
def face_picture(db, editor_id: str, language: str, size: Literal["small", "middle", "large", "near"], now) -> bytes | None
def face_strokes(db, editor_id: str, language: str, now) -> dict | None        # as stored; no fallback to English
def answer_views(db, matchup_id: int, language: str, now) -> set[int]          # entry ids with a visible painting
def answer_picture(db, entry_id: int, language: str, now) -> bytes | None
def answer_strokes(db, entry_id: int, language: str, now) -> dict | None       # as stored
def face_of_day(faces: Mapping[str, FaceView], day: date) -> FaceView | None   # sorted editor ids, day.toordinal() modulo their number
```

  No blob or stroke text is read by `faces` and `answer_views`.
- `pages.py` (created here) produces `stroke_data(db, stored: dict, *, editor_id: str, words: Callable[..., str], address: Callable[..., str], language: str, position: int | None = None) -> str | None`: the JSON sent. `editor_id` is the painted model, whose page the links of its words and answers name; for an answer painting it is the author, whom this reader may already know. `words` is the catalogue's `t`, `address` is `url_for`, `language` that of the page that asks, `position` the answer's in this reader's order, for an answer painting only. None, answered as 404, when a piece is no longer to be seen. The route reads the painting and calls this inside one snapshot, by a helper `snapshot(db)` (a context manager in `pages.py`: `BEGIN`, and `ROLLBACK` at the end, as in `load_interview`); neither the store functions nor `stroke_data` begin one.
- Addresses, each `no-store`, pictures `image/webp`, strokes `application/json`:
  - `/paintings/<editor_id>/<any(en, el):shown>/<any(small, middle, large, near):size>.webp` and, in both languages, `/paintings/<editor_id>/<shown>/strokes.json`: faces only. By the model and not by the painting's number: a repaint deletes the row and makes a new one, SQLite may give a freed number to another model's painting, and a page that is open then must not break or show the wrong face.
  - `/matchup/<int:matchup_id>/answers/<int:position>/<any(en, el):shown>.webp` and, in both languages, `…/<shown>.json`: only for a reader with a stored vote or skip in this duel while voting is open; `position` counts from 1 in that reader's own stored order. Everyone else, a wrong position, a language without a painting, a closed duel and a duel that does not exist get the same 404: same status, body and headers.
  - The reader is found as `matchup` finds them: `cookie_votes().get(matchup_id) or old_number()`.
- The stroke data as sent (part B's script reads exactly this), built from the stored JSON of `paintings._strokes`, control characters removed, in the language of the address for `label` and `href`:

```
{"strokes": [[band, size, gap, dark, sentence, text, [x, y, …]], …],
 "sentences": [[text, original or null, piece, "a1-4"], …],
 "pieces": [[label, href, language], …]}
```

  A sentence's last field is the id of its element on the page of `href`: in a face the portrait's words `w-<place>` and a closed duel's answer `d<duel>-<place>`, both on the model's own page, and an interview's `a<answer position>-<place>` on the interview's page; in an answer painting `a<position>-<place>` on the duel's page, in this reader's order. No entry id is sent. Labels come from the catalogue: "Its description of itself", "Duel: <prompt>", "Interview: <title>".
- `tests/frontdesk_data.py`: `add_painting(db, *, editor_id, language="en", entry_id=None, sources=(), near_place=4) -> int` with different bytes for each size, and strokes in the stored form.

- [ ] **Step 1: Write the failing tests**, among them

```python
def test_a_painting_of_an_open_duel_is_only_for_who_has_voted(app, db):
    # before the vote, for each position 0 to 4 and both languages and kinds:
    #   the answer equals that for duel 999: status, body, headers
    # after the vote through the form: position n gives the painting of the n-th answer of this reader's order
    # another browser still gets 404; so does this one from the instant the voting closes

def test_withdrawing_a_source_hides_the_painting_at_the_next_request(app, db):
    # portrait, interview, translation in turn: pictures, strokes and `faces` lose it at once
```

  Further: a duel's number larger than SQLite's and an unknown model give 404; a face painted again while a page is open is found under the same address; a voter known only by the old cookie sees the answers' paintings; control characters in a stored sentence, prompt and title never reach the JSON; the four sizes give their own bytes; a Greek face lists its credits once; `faces("el")` falls back to the English face and says so in `language`; `face_of_day` is the same for every reader of a day, goes through all models, and does not change with who writes in an open duel; the strokes of a face lead to elements that exist on the page they name (the ids are looked up in the served pages, in both languages, after Tasks 6 to 8: the test is written here and marked with the task that turns it on); no response of an open duel holds an entry id or an editor's name.
- [ ] **Step 2 to 4:** run, implement, run `tests/test_frontdesk_paintings.py tests/test_paintings.py tests/test_frontdesk_portraits.py`. Expected: all passed.
- [ ] **Step 5: Commit** `The paintings have addresses, under the one rule`.

### Task 5: The close view shows the face (agy)

**Files:** Modify `src/aiportal/brushwork.py`; Test `tests/test_brushwork.py`. Built by agy in the worktree; Claude reviews.

**Interfaces, produces:** `near_place` stays a number from 0 to 8 (row * 3 + column); `NEAR_X: tuple[int, int, int]`, `NEAR_Y: tuple[int, int, int]`, `NEAR_SIDE = 640` are public names (part B's style sheet repeats them, and a test there compares); `WAY = 2`.

- The place is chosen by where the picture itself has its detail, not by the strokes' width, which already leans to the middle of every picture. Places reach higher than y = 200.
- Judged on the seven live portraits, handed over as files: in every close view both eyes are wholly inside, and the eyes lie nearer to its middle than to its edge.

- [ ] **Step 1: Failing tests**: a drawn picture with its detail high up, one low, one left and one right each choose a place that holds the detail; the same input gives the same place; a picture without detail gives the middle place, 4.
- [ ] **Step 2 to 4:** run, implement, run `tests/test_brushwork.py tests/test_paintings.py`. Expected: all passed. Contact sheet of the seven close views before and after, for the owner.
- [ ] **Step 5: Commit** `The close view finds the face`.

### Task 6: The duel's page and the vote, in both languages

**Files:** Modify `texts.toml`, `pages.py`, `app.py`, `store.py`, `identity.py`, `templates/matchup.html`, `message.html`; Create `templates/_text.html`; Test `tests/test_frontdesk_matchup.py`, `test_frontdesk_identity.py`, `test_frontdesk_store.py`, `test_frontdesk_languages.py`.

**Interfaces, produces:**
- `MatchupView.prompt_text_el: str | None`; `record_reaction(…, language: str)` stores `reaction.language`.
- `FormToken.language: str`, key `"l"` in the signed text. A token without `"l"` is one from before the release and is read as `"en"`; a token with any other unknown key, or a language that is not in `LANGUAGES`, is refused.
- The token's language is that of the answers **as shown**: English on a Greek page whose duel is not translated.
- `said(en: str, el: str | None, language: str) -> tuple[str, str]`: the text for the page and its language mark.
- `templates/_text.html`, macro `reading(reading, prefix=None)`: paragraphs of `<span id="{prefix}{place}">` (no ids without a prefix), with no line break of the template's own inside a `<p>`, since `site.css` shows them (`pre-line`), imported `with context`, without which it does not see `t` and `language`, `lang` where it differs from the page's, then for a Greek text the credit line and `<details>` with the original, whose sentences have no ids.

- Cards: "Editor 1" and so on until this reader voted or skipped; the ids are `a<position>-<place>`. After a vote or skip each card shows, in this order of choice, its answer painting in the card's language, the author's face as `faces(db, <language of the page>, now)` gives it, the plain portrait, no picture; the picture has a text for who cannot see it and links to the model's page; an answer painting stands in `<div class="canvas" data-strokes="…">` with the address of its strokes, for part B's flight. On a closed duel: the author's face beside the answer, with the counted votes as now.
- A Greek page of an untranslated duel shows the originals, marked English, and says so in Greek.
- After the vote the reader comes back to the page in the language of the address; so does every refusal's link.

- [ ] **Step 1: Write the failing tests**

```python
def test_the_vote_stores_the_language_of_the_answers_and_counts_when_it_changes_meanwhile(app, db):
    matchup = add_matchup(db)
    client = browser()
    token, _ = form(client.get(f"/el/matchup/{matchup}"))      # not translated yet: English answers
    add_translation(db, "duel", matchup)                        # arrives while the reader reads
    response = client.post(f"/el/matchup/{matchup}/react", data={"token": token, "choice": "2"})
    assert response.status_code == 303 and response.headers["Location"] == f"/el/matchup/{matchup}"
    (row,) = reactions(db)
    assert (row["language"], row["counted"]) == ("en", 1)
    assert row["entry_id"] == int(row["entry_order"].split(",")[1])
```

  And: the same the other way round, with the translation withdrawn after reading (`"el"`); one network, one counted vote over both languages; a token made as before the release (without `"l"`) counts as English; one with another unknown key, or with `"l"` as `"de"`, `""` or a number, is refused as out of date; the sentences of each answer painting's strokes lead to elements that exist on the page this reader sees after the vote; the open page of either language, without cookies, holds no name, no picture and no address under `/answers/` or `/paintings/`; two duels that differ only in their authors give pages equal byte for byte but for the token (seeded order); each step of the choice of picture after vote, skip and close; `<details>` holds the English of every Greek answer; `id`s are unique on every page.
- [ ] **Step 2 to 4:** run, implement, run all `tests/test_frontdesk_*.py`. Expected: all passed.
- [ ] **Step 5: Commit** `The duel in both languages`.

### Task 7: The front page, the arena and the list of models

**Files:** Modify `texts.toml`, `pages.py`, `app.py`, `templates/home.html`, `arena.html`, `models.html`; Test `tests/test_frontdesk_pages.py`, `tests/test_frontdesk_languages.py`.

- Front: the newest open duel with its prompt and the opening of each answer (`opening`, 28 words), "Editor n", in a new random order at each visit, all linking to the duel and none to an answer; beside them the sentence that the authors stay hidden until you vote; time left; other open duels as a list. None open: the newest closed duel with its result.
- The large face: `face_of_day` with the site's day; picture `middle` with the close detail over it in a frame with the class `near-<0 to 8>`, the detail with an empty `alt`, so that the face is announced once; its caption "One of our models, a new one each day" with the name; a link to the model's page; on the Greek page the credit. Then the other faces, `small`, `loading="lazy"`, linking to their models. No faces: neither block. Then latest interview and recent results as now, on the Greek page with the Greek title and prompt where one is stored, the others marked English.
- On the Greek front translated openings name their translator and link, with the class `original`, to the duel's English page; untranslated ones have neither.
- The large face's credit on the Greek page is Task 8's: a Greek face names its translators, an English one says that its words are the English ones.
- Pictures carry `width` and `height`. A phone never gets more than 640 pixels for the large face: no `srcset` on the front page.
- Arena: as now, prompts in Greek where there is one. Models: the table as now with the small painting, else the small portrait.

- [ ] **Step 1: Write the failing tests**: with the order seeded two ways the openings change places and nothing else; the front page with an open duel written by model A and one written by model B is equal but for the openings' texts; no author, no `/answers/`; none open, none published, no portraits, one face only; voted readers see the same openings; a duel half translated shows English openings on the Greek page, marked.
- [ ] **Step 2 to 4:** run, implement, run `tests/test_frontdesk_pages.py tests/test_frontdesk_languages.py`. Expected: all passed.
- [ ] **Step 5: Commit** `The front page with openings and faces`.

### Task 8: A model, the interviews, a question

**Files:** Modify `texts.toml`, `pages.py`, `app.py`, `store.py` (`closed_entries_of`), `templates/model.html`, `interview.html`, `interviews.html`, `question.html`, `interview_store.py` (`answers_to`); Test `tests/test_frontdesk_portraits.py`, `test_frontdesk_interviews.py`, `test_frontdesk_languages.py`, `test_frontdesk_paintings.py`.

**Interfaces, produces:** `ClosedEntry(matchup_id, prompt_text, prompt_text_el, published_at, entry_id, text)` in place of today's tuple of `closed_entries_of`. `QuestionAnswer` gains `position: int`. The painting stands in `<div class="canvas" data-strokes="…">` with an `<img>` of `middle` and `srcset` `middle` 640w, `large` 1120w: the one hook that part B's script needs.

- Credit under the picture, by what is shown: a face: "Described by <model>. Painted by <painter>, another AI. Repainted by this site out of the model's own words." with, for a Greek face, `translated_by`; an English face on a Greek page: that its words are the English ones; a plain portrait: without the last sentence. "The plain portrait" links to `/portraits/<id>`.
- The description has the ids `w-<place>`; each closed answer the ids `d<duel>-<place>`; an interview's answers `a<position>-<place>`; a question's page no ids. An English page takes the answers' text from `ClosedEntry` and asks `duel_readings` for nothing.
- Greek pages: Greek questions, titles and prompts as headings, without the English beneath; answers by `reading`; each piece names its own translator. English pages keep the Greek question beneath, as now.

- [ ] **Step 1: Write the failing tests**: the credit in its five forms; an interview Greek as a whole or not at all; a model page that mixes translated and untranslated pieces marks each; a model without portrait, without roster entry, with only an English face; a withdrawn interview's face gone from the page; the test of Task 4 that every stroke's sentence leads to an element that exists is turned on, in both languages.
- [ ] **Step 2 to 4:** run, implement, run all `tests/test_frontdesk_*.py`. Expected: all passed.
- [ ] **Step 5: Commit** `Models, interviews and questions in both languages`.

### Task 9: The Greek feed, the owner's counts, About

**Files:** Modify `texts.toml`, `feed.py`, `app.py`, `readers.py`, `cli.py` (`_readers`), `templates/about_en.html`, `about_el.html`, `README.md`, `tests/data/about.txt`; Test `tests/test_frontdesk_pages.py`, `tests/test_readers.py`, `tests/test_frontdesk_languages.py`.

**Interfaces, produces:** `feed.build(…, language: str = "en")`; `readers.by_language(db, now) -> list[tuple[int, dict[str, dict[str, int]]]]`: of each **closed** duel with counted votes in more than one language, newest first, the votes by language and editor id; `readers.votes_by_language(db) -> dict[str, int]`: all votes so far, open duels included, since the number alone names nobody. In both, only `kind = 'vote'` with `counted = 1`; skips are left out. The line names each language's most chosen model by its stored name; at equal votes all of them, by name.

- `/el/feed.xml`: `<language>el</language>`, Greek titles and sentences, links to Greek pages and so identifiers of its own; the English prompt where no Greek one is stored. The English document stays as it is, byte for byte.
- `aiportal readers` ends with the counted votes by language, then one line for each such duel: `duel 6: en 9 (GPT-OSS 120B 5), el 3 (Qwen3.6 27B 2)`. An open duel is never named.
- About explains in both languages: the paintings and what they are made of, the translations and who corrects them, the blind vote, and that the language of the answers is stored with a vote.

- [ ] **Step 1: Write the failing tests**: the English feed for a fixed database equals a stored copy made before this task; the Greek one parses, has other identifiers and holds no author of an open duel; `readers` with votes in one language, in both, in an open duel only.
- [ ] **Step 2 to 4:** run, implement, run the whole suite in parts. Expected: all passed.
- [ ] **Step 5: Commit** `A Greek feed, votes by language, and what About says`.

### Task 10: On a copy of the live database (the orchestrator)

- [ ] agy writes and proofreads the Greek of `texts.toml`, `about_el.html` and the new sentences of `privacy_el.html`; Claude reads it against the English; the owner gets it as a page to read.
- [ ] Front desk on a copy of a daily backup, on 127.0.0.1: every page of both languages answers 200; every internal link and picture answers 200; the server's time, two runs each, for `/el/`, the Greek page of the model with most closed duels, and the strokes of the largest face; none above 100 ms, else the slowest read is mended before part B; the weight of the Greek front page without styles.
- [ ] A vote on each language's page through the form; a withdrawn portrait, interview and translation on the copy: the paintings answer 404 at the next request.
- [ ] Part A reviewed as a whole; then part B's plan is written against this code. The capstone and the test audit cover both parts together, before the release.

## The way back

If the release has to be undone, no vote and no text is lost: the database's form is the same, and the former release passes over the stored language. What a visitor may meet: Greek addresses answer 404; a form opened before the undoing is refused once as out of date. The faces are repainted in the former way within the next firings, by themselves. Part B's release step repeats this for the owner.

## Stand-downs

Four rounds with agy on 2026-12-31: 9, 6, 4 and 4 findings; one stood down, the others folded. The folds of the fourth round, four small ones, were not read again.

- The list of faces reads past the pictures to `near_place`: 1.6 to 2.0 ms, no reason for a second query.

## Acceptance lines of the design

| Line | Task |
|---|---|
| Without a vote every address of an open duel's paintings answers 404, and no response differs by author | 4, 6, 7 |
| Withdrawing makes every painting answer 404, and no page shows a broken picture | 4, 8, 10 |
| Read and voted on without scripts | 6 to 8, 10 (by keyboard and with reduced motion: part B) |
| The feed keeps its identifiers; the Greek feed holds no author of an open duel | 9 |
| A vote before the paintings exist; after voting in another tab; a translation that arrives meanwhile | 6 (with the script: part B) |
| The large face does not depend on who writes; pages name their counterpart and mark untranslated text; `no-store` | 2, 4, 7 |
| No duel and no interview half Greek; one vote for both languages; the stored language is that of the text read | 3, 6 |
| Every translated text and Greek face names its translators and leads to the original | 6, 8 |
| The openings change order between visits | 7 |
| The Greek reads well | 10, the owner |
| Browser rules, slow visitor, 360 pixels, 450 KB, fonts, flight, glass, phone, Safari | part B |
