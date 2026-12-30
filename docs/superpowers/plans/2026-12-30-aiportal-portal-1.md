# Portal, first release: paintings and Greek, unseen. Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The newsroom paints every model's face out of its own words and translates every published text into Greek, stores both, and shows neither to a visitor.

**Architecture:** Pure parts first (sentences, translation checks, the painting engine), then two stores with their timer parts (`translations.py`, `paintings.py`), then the commands, and last the one place where `run_once` calls them. One SQL rule in `paintings.py` says who may see a painting; the second release asks the same rule. The engine runs in a child process, so that a hang or a crash of it ends with it.

**Tech Stack:** Python 3.14, SQLite, httpx, Pillow 13; no new dependency.

**Spec:** `docs/superpowers/specs/2026-12-29-portal-design.md` (sections "The paintings", "Translations", "Order of work" 1). Its pages, vote, feed and Caddy line are the second release.

## Global Constraints

- "Pillow and the standard library; no numpy." No new entry in `dependencies`.
- "No page changes": every test of the front desk passes unchanged. One exception, told to the owner: the Greek group title, which the interview page already shows in capitals, gets its accents.
- "Never an open duel's" words in a face. "Never two calls at once" to a translator.
- "A fault in painting or translating" never "harms an edition, an interview, a vote or a page".
- No text of a model is ever edited. A database of version 6 is moved only by `db-upgrade`.
- A time is stored with `to_db`, a change of several rows in one `transaction`, a refusal of a command is a `ValueError` with the message to print; model text is printed through `printable` or `one_line`.
- The programs under test never reach the network, the live database or `~/.config`. Never run `aiportal` outside pytest.
- Tests: `rtk uv run pytest -q tests/test_X.py`; expected: all passed. The whole suite runs in parts at the same time.
- Comments and messages in plain short English, in the style of the neighbouring code. Commits end with `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.

## Review Focus

1. The owner withdraws a portrait, an interview or a translation while it is being painted or remade: what comes out must not be visible. (Tasks 5, 7)
2. A firing killed in the middle of a duel's translation: the next one goes on with what is finished, and nothing half Greek is ever public. (Task 5)
3. A translator that answers with the right numbers but wrong content: English left standing, two sentences on one line and an empty next one, a preface, a heading, a model's name. (Task 4)
4. A portrait painted again from the same words (`portrait-repaint`): its Greek must not be lost, nor asked for again. (Task 5)
5. The clock passes the end of voting while an answer painting is being made: it must not stay behind. (Task 7)

## Files

| File | Holds |
|---|---|
| `src/aiportal/db.py` | version 7 |
| `src/aiportal/sentences.py` | the one way a text is cut into sentences |
| `src/aiportal/portal_config.py`, `config/portal.toml` | translators and limits |
| `src/aiportal/wording.py` | the repository's Greek wording, stored on older rows |
| `src/aiportal/brushwork.py`, `src/aiportal/fonts/` | the painting engine (agy) |
| `src/aiportal/translation_text.py` | the request to a translator and the checks of its answer; pure |
| `src/aiportal/translations.py`, `translation_admin.py` | storing and making translations; what the owner reads and does |
| `src/aiportal/paintings.py`, `painting_admin.py` | storing, choosing and making paintings, the access rule; what the owner reads and does |
| `src/aiportal/newsroom.py`, `cli.py`, `settings.py` | the firing, the commands, `AIPORTAL_PORTAL_FILE` |

---

### Task 1: Database version 7

**Files:** Modify `src/aiportal/db.py`; Test `tests/test_db.py`.

**Interfaces, produces:** `SCHEMA_VERSION = 7`; `_UPGRADE_FROM_6`; the tables below, word for word, in `_SCHEMA` (there with `IF NOT EXISTS`) and in the upgrade.

New columns, each the last column of its table, before the table's own `CHECK`s: `matchup.prompt_text_el TEXT` (null: none written); `reaction.language TEXT NOT NULL DEFAULT 'en' CHECK (language IN ('en', 'el'))` (the language in which the answers stood on the page).

```sql
CREATE TABLE translation (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('duel', 'interview', 'portrait')),
    piece_id INTEGER NOT NULL,            -- matchup, interview, or the first portrait with these words
    translator TEXT NOT NULL,             -- the display name
    state TEXT NOT NULL CHECK (state IN ('making', 'public', 'replaced', 'withdrawn')),
    made_by TEXT NOT NULL CHECK (made_by IN ('timer', 'command')),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    changed_at TEXT NOT NULL,             -- when the state last changed
    CHECK ((state = 'making') = (finished_at IS NULL))
);
CREATE UNIQUE INDEX translation_one_public ON translation (kind, piece_id) WHERE state = 'public';
CREATE UNIQUE INDEX translation_one_making ON translation (kind, piece_id) WHERE state = 'making';
CREATE TABLE translation_part (
    id INTEGER PRIMARY KEY,
    translation_id INTEGER NOT NULL REFERENCES translation ON DELETE CASCADE,
    text_id INTEGER NOT NULL,             -- entry, interview_answer, or the piece's portrait
    part INTEGER NOT NULL,                -- from 1
    parts INTEGER NOT NULL,
    pairs TEXT NOT NULL,                  -- JSON: [[paragraph, original sentence, Greek line], ...]
    routed_via TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (part BETWEEN 1 AND parts)
);
CREATE UNIQUE INDEX translation_part_once ON translation_part (translation_id, text_id, part);
CREATE TABLE translation_failure (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('duel', 'interview', 'portrait')),
    piece_id INTEGER NOT NULL,
    translator TEXT NOT NULL,
    at TEXT NOT NULL,
    reason TEXT NOT NULL,                 -- this program's own words
    refusal INTEGER NOT NULL CHECK (refusal IN (0, 1)),   -- too many calls: not counted as a failure
    made_by TEXT NOT NULL CHECK (made_by IN ('timer', 'command'))
);
CREATE TABLE translator_rest (
    translator TEXT PRIMARY KEY,
    until TEXT NOT NULL                   -- the time it named itself: not asked before
) WITHOUT ROWID;
CREATE TABLE painting (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('face', 'answer')),
    language TEXT NOT NULL CHECK (language IN ('en', 'el')),
    editor_id TEXT NOT NULL,
    portrait_id INTEGER NOT NULL REFERENCES portrait,
    entry_id INTEGER REFERENCES entry,
    way INTEGER NOT NULL,                 -- the engine's version
    made_from TEXT NOT NULL,              -- digest of all it was made from
    small BLOB,                           -- 240 pixels
    middle BLOB,                          -- 640
    large BLOB NOT NULL,                  -- 1120, an answer painting 720
    near BLOB,
    near_place INTEGER CHECK (near_place BETWEEN 0 AND 8),
    strokes TEXT NOT NULL,                -- JSON
    painted_at TEXT NOT NULL,
    CHECK ((kind = 'answer') = (entry_id IS NOT NULL)),
    CHECK ((kind = 'face') = (small IS NOT NULL)),
    CHECK ((small IS NULL) = (middle IS NULL)),
    CHECK ((small IS NULL) = (near IS NULL)),
    CHECK ((small IS NULL) = (near_place IS NULL))
);
CREATE UNIQUE INDEX painting_one_face ON painting (editor_id, language) WHERE kind = 'face';
CREATE UNIQUE INDEX painting_one_answer ON painting (entry_id, language) WHERE kind = 'answer';
CREATE TABLE painting_source (
    painting_id INTEGER NOT NULL REFERENCES painting ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('entry', 'interview', 'translation')),
    source_id INTEGER NOT NULL,
    PRIMARY KEY (painting_id, kind, source_id)
) WITHOUT ROWID;
CREATE TABLE painting_failure (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('face', 'answer')),
    language TEXT NOT NULL CHECK (language IN ('en', 'el')),
    editor_id TEXT NOT NULL,
    entry_id INTEGER,
    day TEXT NOT NULL,                    -- local
    at TEXT NOT NULL,
    reason TEXT NOT NULL
);
```

- [ ] **Step 1: Write the failing tests**, after the pattern of `version_5_file` and the tests of the upgrade from 5: `version_6_file(path)`; `test_a_version_6_file_is_upgraded_and_keeps_its_rows` (a vote and a skip keep every value and have `language == 'en'`; `prompt_text_el` is null); `test_an_upgrade_from_6_that_cannot_finish_leaves_version_6`; version 6 added to the parametrised lists of `test_an_older_file_is_refused_and_left_as_it_was` and `test_readonly_open_takes_an_older_file_when_asked`; `test_a_piece_has_one_public_and_one_unfinished_translation`; `test_a_face_is_whole_and_an_answer_painting_has_its_entry` (each `CHECK` of `painting` refused once); `test_deleting_a_painting_or_a_translation_takes_its_parts`. `test_an_upgraded_file_and_a_new_file_have_the_same_schema` stays as it is and must pass.
- [ ] **Step 2: Run** `rtk uv run pytest -q tests/test_db.py`. Expected: the new ones fail on `SCHEMA_VERSION`.
- [ ] **Step 3: Implement.** `_UPGRADE_FROM_6` uses `ALTER TABLE ... ADD COLUMN`; if the schema test shows another text for `reaction` than a new file has, rebuild the table as `_UPGRADE_FROM_5` does.
- [ ] **Step 4: Run** the same and `tests/test_erasure.py tests/test_release.py tests/test_undo.py tests/test_backup.py tests/test_frontdesk_store.py`. Expected: all passed. A test that names version 6 as the present one is changed to `SCHEMA_VERSION`; report each.
- [ ] **Step 5: Commit** `Database version 7: translations, paintings, the language of a vote`.

### Task 2: Sentences, settings, and the Greek wording

**Files:** Create `src/aiportal/sentences.py`, `src/aiportal/portal_config.py`, `src/aiportal/wording.py`, `config/portal.toml`, `tests/data/portal.toml`, `tests/data/portal-off.toml`, `tests/test_sentences.py`, `tests/test_portal_config.py`, `tests/test_wording.py`; Modify `src/aiportal/newsroom_config.py` (`Prompt`, `load_prompts`), `src/aiportal/newsroom.py` (`_insert_edition`), `src/aiportal/settings.py`, `src/aiportal/cli.py`, `config/prompts.toml`, `config/interview.toml`, `README.md`, `tests/conftest.py`, `tests/test_settings.py`, `tests/test_cli.py`, `tests/test_newsroom_config.py`.

**Interfaces, produces:**
- `sentences.Sentence(paragraph: int, text: str)` (frozen dataclass, paragraphs from 0); `sentences.split(text: str) -> tuple[Sentence, ...]`. Paragraphs are parted by blank lines, white space inside one is joined; the pattern inside a paragraph is `\S.*?[.!?]+["”’)]*(?=\s|$)|\S.*$`.
- `Prompt.text_el: str | None = None`; `matchup.prompt_text_el` is stored when the edition starts.
- `portal_config.PortalConfig`, fields and shipped values: `translations_enabled = true`, `paintings_enabled = true`, `translation_timeout_s = 170`, `translation_max_tokens = 20000`, `translation_sentences = 20`, `translation_older_calls = 2`, `translation_wait_s = 180`, `translation_tries = 3`, `translation_minutes = 25`, `painting_timeout_s = 120`, `painting_minutes = 15`, `painting_faces = 2`, `painting_words = 6000`, `translators: tuple[Translator, ...]`, `greek_names: tuple[tuple[str, bool], ...]` (in the file two lists, `greek_names` and `greek_ordinary_names`; the bool is "an ordinary word", as in `Roster.names()`); `Translator(name: str, id: str, upstream_ids: tuple[str, ...])`; `load_portal_config(path: Path, roster: Roster) -> PortalConfig`; `PortalConfig.translator(name: str) -> Translator | None`.
- Shipped translators: `DeepSeek V4.1 Flash`, `deepseek-v4.1-flash-1017`, `["DeepSeek-V4.1-Flash-1017"]`; `Gemini 3.6 Flash`, `gemini-3.6-flash`, `["gemini-3.6-flash"]`.
- `Settings.portal_file`, `AIPORTAL_PORTAL_FILE`, default `config/portal.toml`.
- `wording.update(db, prompts, interview) -> list[str]`: one transaction; sets `matchup.prompt_text_el` where `prompt_id` **and** `prompt_text` equal the bank's and `text_el` is written, and `interview.group_title_el` by `group_id`; returns one line per kind with the number of rows changed. Command `wording-update`; no lock.

- [ ] **Step 1: Write the failing tests.** `test_the_sentences_of_a_paragraph_joined_give_it_back` (over every text of `tests/data` that holds an answer, and `"He said “No.” Then he left"`, `"Wait... what?! Yes"`, `"no end mark"`, `"1.5 is a number."`); `test_a_line_break_inside_a_paragraph_does_not_cut`; `test_blank_text_has_no_sentences`. Config: the shipped file loads against the shipped roster; each `int` below 1, a value that is not a bool, an unknown key, no translators, a duplicate name, an id `auto`, empty `upstream_ids`, and a translator whose id or upstream id belongs to a roster editor (`is on the roster: a translator may not write for the site`) are refused; `translation_timeout_s` above 180 and `painting_timeout_s` above 300 are refused. Prompts: `text_el` optional, not blank, at most 500 characters, printable; `test_every_shipped_prompt_and_group_has_its_greek` (no title is all capitals; each question ends in `;` or `.`). Wording: a row whose English differs from the bank's keeps its null; a second run changes 0 rows.
- [ ] **Step 2: Run them.** Expected: import errors.
- [ ] **Step 3: Implement.** `tests/conftest.py` freezes `AIPORTAL_PORTAL_FILE` to `tests/data/portal-off.toml` (both switches false) for all tests that do not say otherwise. The Greek of the 13 prompts and 6 titles is given by the orchestrator in the task's dispatch, letter by letter; the implementer writes none.
- [ ] **Step 4: Run** the new files and `tests/test_newsroom_config.py tests/test_newsroom.py tests/test_interview_config.py tests/test_settings.py tests/test_cli.py`. Expected: all passed.
- [ ] **Step 5: Commit** `Sentences, the portal's settings, and Greek wording for prompts and titles`.

### Task 3: The painting engine (built by agy, reviewed by Claude)

Built in its own worktree and branch `portal-engine` from this plan's commit; it depends on no other task and may run beside them.

**Files:** Create `src/aiportal/brushwork.py`, `src/aiportal/fonts/stroke.ttf`, `src/aiportal/fonts/OFL.txt`, `tests/test_brushwork.py`; nothing else.

**Starting point:** `bench_stdlib.py` (agy's own) and the look of demo B's pictures, both only in the main checkout, `/home/user/Development/Python/aiportal/.superpowers/sdd/portal-spike/` (`agy-painter/bench_stdlib.py`, `portal-demo/real/`), git-ignored and absent from every worktree. The Greek and Latin font is `translator-trial/gr/stroke.ttf` there: Source Serif 4, SIL Open Font License, whose text goes into `OFL.txt`.

**Interfaces, produces:**

```python
WAY = 1        # raised whenever the same input would give another painting
SIZE = 2048    # the side of the square in which strokes are measured

@dataclass(frozen=True)
class Stroke:
    band: float               # its width
    size: float               # of its letters
    gap: float                # added after each letter
    dark: bool                # dark letters on light paint
    sentence: int             # index into the sentences given
    text: str                 # the words it carries, a piece of that sentence as it stands there
    points: tuple[int, ...]   # x, y, x, y, ...

@dataclass(frozen=True)
class Painted:
    pictures: dict[int, bytes]  # WebP by side: 240, 640, 1120; for an answer only 720
    near: bytes | None          # WebP, 720 pixels: the close detail; None for an answer
    near_place: int | None      # row * 3 + column
    strokes: tuple[Stroke, ...]

def paint(picture: bytes, sentences: Sequence[str], *, seed: int, answer: bool) -> Painted | None: ...
```

- `picture` is one that `pictures.prepare` made. `None`: fewer than 40 words in all, counted after the letters the font lacks are taken out.
- `answer` changes only what is saved (720 instead of the three sizes, no detail); the painting itself follows the same rules.
- The nine places are squares of 640 units: left edges 604, 704, 804; top edges 200, 250, 300 (moved up on 2026-12-31: on the trial the finest place was a chest or hands in three of six faces; the sitter's face is always in the upper middle). A stroke belongs to a place by the length of it that lies inside; the place with the smallest mean band, weighted by that length, is chosen, the first in reading order where two are equal; a place without strokes is never chosen, and where all nine are empty it is the middle one, 4. The choice is a function of its own, `near_place(strokes) -> int`. It is drawn at 1.5 (960 pixels) and reduced to 720.
- WebP quality: 240 at 62, 640 and 1120 at 50, near at 42, an answer's 720 at 58; `method=6`.
- A letter the font lacks (`ImageFont` gives the `.notdef` box) is left out of the strokes; a stroke's text is then a run between two such letters.
- No cutting into sentences here; clauses and runs of words are the engine's own, with `;` and `·` as ends in Greek.
- No clock, no file but the font, no global state: the same input gives the same bytes.

- [ ] **Step 1: Write the failing tests**, with pictures drawn by Pillow in the test: `test_the_same_input_gives_the_same_painting` (equal `Painted`, twice in one process and once in a child process); `test_each_strokes_words_stand_in_its_sentence`; `test_points_lie_in_the_square_and_come_in_pairs`; `test_a_face_has_its_sizes_and_an_answer_only_one` (each opened with Pillow and measured); `test_the_close_detail_is_the_finest_place` (a picture with detail in one place only); `test_the_place_is_chosen_by_the_length_inside` (`near_place` on strokes made by hand: one crossing two places counts in each by its part, two equal places give the first, an empty one is passed over, none at all gives 4); `test_too_few_words_give_no_painting` (39 and 40 words); `test_letters_the_font_lacks_are_left_out` (`"日本 and more words"`: no stroke holds them); `test_greek_is_drawn` (accented capitals and `;`); `test_another_seed_gives_another_painting`.
- [ ] **Step 2: Implement** until they pass. Bounds, measured with a real portrait and 6,000 words on this machine: at most 40 seconds and 200 MB peak (`resource.getrusage`), the three pictures and the detail together at most 400 KB.
- [ ] **Step 3: Look.** Paint the six live portraits from the pack in `portal-demo/real/pack` of the same folder, English, and one in Greek; Claude and the owner compare them with demo B.
- [ ] **Step 4: Commit** `Brushwork: a face painted out of sentences`; Claude reviews the diff, merges the branch.

### Task 4: The request to a translator and the checks of its answer

**Files:** Create `src/aiportal/translation_text.py`, `tests/test_translation_text.py`, `tests/data/translations.json` (the sample's replies, public texts, chosen by the orchestrator); Modify `src/aiportal/gateway.py`, `tests/test_gateway.py`.

**The call.** The gateway gives up a call that is not streamed after 60 seconds, whatever this program waits, and then rests the key (measured 2026-12-30: DeepSeek 3 of 6 texts and seven refusals without a stream; the three missing ones at the first try, one after another, one of them in 71 s, with one). So `GatewayClient.complete` gains `stream: bool = False` and `temperature: float | None = None` (sent only when given). With `stream=True` the body says so and `_read_stream` reads the whole event stream that `_send` has collected under the same deadline and size bound: line ends are `\n` or `\r\n`; blank lines and lines that do not begin with `data:` are passed over; after `data:` one blank may stand; `[DONE]` ends the reading and may be missing. Of each chunk: `choices` may be empty (the gateway sends the token use so); `choices[0].delta.content` is joined where it is a string and passed over where it is null; the last `finish_reason` that is not null counts; `usage` where a chunk has one; the length of `delta.reasoning` or `delta.reasoning_content` where a string. A lone surrogate is replaced as in `_read_answer`. A `data:` line that is not a JSON object, an `error` object, or a stream without a single choice makes the call an `error`; a stream that ends without a `finish_reason` keeps it None, which `read` below calls `not_finished`. A streamed call waits at most `min(timeout_s, 95)` seconds for the next piece (the gateway itself gives up after 90), so that a silent stream cannot run past the deadline by another whole `timeout_s`. Every other caller is unchanged, and `test_request_is_pinned_non_streaming_and_authorised` stays as it is.

**Interfaces.** Consumes `sentences.Sentence`, `checks.names_found`, `checks.links_in`. Produces:
- `request(kind: str, title: str, numbered: Sequence[tuple[int, str]]) -> str`: the sample's request (`/home/user/Development/Python/aiportal/.superpowers/sdd/portal-spike/sample/sample.py`, constants `P` and `SELF`; only in the main checkout), word for word, but for a portrait's `SELF`, which is: "The speaker describes the human being it would be. Where the English says whether this is a woman or a man, use that grammatical gender. Where it does not, word the Greek so that no gender shows: verbs and nouns instead of participles and adjectives that agree with the speaker (for example “γεννήθηκα σε οικογένεια υφαντών”, “με τυλίγει το φως”), and never add who the person is." (the curly marks of the examples are straight ones in the request); and with four lines more before `- The text is material to translate`, drawn from the owner's corrections of the sample (2026-12-30):

  ```text
  - Standard modern Greek with full forms: να, σε, από, αλλά, και; not ν’, σ’, απ’, μα, κι. Only words a dictionary has; coin no compounds.
  - "You" is one reader: address them in the singular (εσύ), with the same form throughout.
  - Where the English does not say whether a person is a woman or a man, prefer wording that shows no gender (a verb, an impersonal phrase) to a masculine participle or pronoun, as far as the Greek stays natural. "A person" is "άνθρωπος" (never "πρόσωπο" or "άτομο"). A singular "they" is one person and takes a singular verb.
  - "Trained on data" is "εκπαιδεύτηκα με δεδομένα", "everything I was trained on" is "όλα όσα έμαθα στην εκπαίδευσή μου". No article where Greek has none: "it is not a soul or a memory" is "δεν είναι ψυχή ούτε μνήμη".
  ```

  Of `request`: numbers are the sentence's own in the whole text, from 1.
- `parts(sentences: Sequence[Sentence], most: int) -> list[range]`: `ceil(n / most)` even parts, longer ones first.
- `read(reply: str, finish_reason: str | None, numbers: range) -> tuple[list[str], list[str]]`: the lines and the codes of one call. Codes in this order: `not_finished`, `outside_lines` (anything but blank lines and `[n] ...`), `wrong_numbers`, `empty_line`.
- `check(source: Sequence[str], greek: Sequence[str], names: Sequence[tuple[str, bool]] | None) -> list[str]`, on a whole text: `not_greek` (under 70% of the letters are Greek), `too_short` / `too_long` (words under 0.55 or over 1.55 of the original's), `english_line` (a line of three words or more with less than half of its letters Greek, or one equal to its original with three or more words), `refusal`, `link`, `formatting` (a line that begins with one or more `#`, or one `-`, `*` or `>`, and then a blank, or holds `**`, where its original does not), `names_a_model`. `names` is None but for a duel; it holds the roster's names and the settings' `greek_names` as `(name, ordinary)` pairs like `Roster.names()`: any case for a name that is no Greek word (`Κλοντ`), case-sensitive for one that is (`Μιστράλ`). `Μετά` is not on the list: it begins too many Greek sentences.
- `refusal` is one of `Δεν μπορώ να`, `Λυπάμαι`, `Ως γλωσσικό μοντέλο` followed in the first line by `μεταφράσω`, `μετάφραση` or `βοηθήσω`, only where the first original sentence has no `I can't`, `I cannot`, `sorry` or `language model`.

- [ ] **Step 1: Write the failing tests**: for the stream: a whole answer in three chunks with a letter cut between two network reads; an error object after half an answer; no `[DONE]` with `finish_reason` "stop" is `answered` and "stop", without either is `answered` and None; a first chunk with `content: null`, a last one with `choices: []` and `usage`, `finish_reason: null` after "stop"; no choice in the whole stream is `error`; blank lines, `\r\n` and comment lines (`: ping`); the read timeout given to httpx is 95 at `timeout_s=170` and 30 at 30, and 170 without a stream; a lone surrogate; the deadline passing in the middle gives `timeout`; a 429 as before. For the text: every sampled reply passes `read` and `check` (a real one that does not is shown to the orchestrator, not fitted); one bent reply per code, each giving exactly that code; the bounds at 0.55, 1.55 and 70% from both sides; two sentences on one line with the next empty gives `empty_line`; a Greek sentence with one English title in quotes passes; `μετά` is no name, `ΚΛΟΝΤ` and `κλοντ` are; 20, 21, 41 sentences give 1, 2, 3 parts of sizes 20; 11, 10; 14, 14, 13; `read` never raises on 2,000 random strings.
- [ ] **Step 2 to 4:** run, implement, run `tests/test_translation_text.py tests/test_gateway.py`. Expected: all passed.
- [ ] **Step 5: Commit** `Translations: the request and the checks of the answer`.

### Task 5: Translations, stored and made

**Files:** Create `src/aiportal/translations.py`, `tests/test_translations.py`; Modify `src/aiportal/newsroom.py` (`Newsroom` gains `portal: PortalConfig | None = None` and `pause: Callable[[float], None] = time.sleep`), `tests/newsroom_data.py`.

**Interfaces, produces:**
- `Piece(kind: Literal["duel", "interview", "portrait"], id: int)`; `piece_of(db, kind, number) -> Piece` (a portrait's number becomes the lowest id of the same `editor_id` and `words`; `ValueError` where there is no such published duel, published interview or painted portrait).
- `texts_of(db, piece) -> list[Text]`, `Text(id: int, title: str, text: str)` in stored order; an interview answer without text is left out.
- `public_translation(db, piece) -> Translated | None`: `Translated(id, translator, lines: dict[int, tuple[tuple[int, str, str], ...]])` by text id; **whole or None**.
- `work_translations(newsroom, *, quiet: bool) -> str | None`: `"made"`, `"failed"`, `"waiting"`, `"unreached"` or None.
- `remake_translation(newsroom, piece, translator: Translator | None) -> TranslationMade | TranslationFailed | TranslationUnreached`.

**Rules**, each with its test:
1. *Open duels*, newest first, in any firing: from the first translator that has under `translation_tries` failures here (the one of a row `making` goes on with it). All answers by one translator. A failure is noted, its `making` row deleted, and the next translator starts afresh in the same firing.
2. *A refusal* (429): `retry_at` goes into `translator_rest`; a wait of at most `translation_wait_s` is waited out by `pause`, once in a firing, only for an open duel, and only where the call after it still fits rule 4; otherwise an open duel goes to the next translator. Noted with `refusal = 1`; it counts as no failure. A refusal that names no time is not waited out and leaves no row in `translator_rest`: an open duel goes to the next translator, an older piece asks the same one at the next firing.
3. *Older pieces* (closed duels, visible interviews, public portraits), newest first, only with `quiet`, at most `translation_older_calls` calls. A piece keeps its translator and its finished parts; a refusal ends the firing's work with that translator; one that has refused this piece at least 24 hours ago and again now, with no part finished in between, gives way to the next. After `translation_tries` failures the next translator starts afresh; after the last one's the timer leaves the piece alone.
4. *No call* is begun that could end after `translation_minutes` from the start of the work; none for a translator before its `until`; none for a piece with a withdrawn translation and no public one; none with `translations_enabled = false`.
5. *An answer* must come from the translator asked (`X-Routed-Via`, as `authorship_ok`): else the failure `wrong_translator`. An unreachable gateway stops the work and notes nothing.
6. *Finishing:* when the last part of a text is in, `check` runs on the whole text; a code deletes the `making` row and is one failure. When all texts are in, one transaction makes the old one `replaced` and this one `public`; but if any translation of the piece changed its state since this one was begun, or the piece is no longer visible, this one becomes `replaced`: the owner's later word stands.
7. *Every call* is streamed, with `temperature=0.3` as in the sample, and has its `attempt` row: purpose `translation`, `editor_id` the translator's id, no edition.
8. A command's remake does all its calls at once, waits out refusals of up to `translation_wait_s`, and never touches the public one before it succeeds. It keeps its parts in memory and writes the translation with all its parts in one transaction at the end; a `making` row of the timer's is deleted in that same transaction and not before, so a remake that fails or is killed costs the timer nothing.

- [ ] **Step 1: Write the failing tests**, one per sentence above, with the stand-in gateway `g` and a `pause` that moves the test's `Clock`; and: `test_a_killed_firing_goes_on_where_it_stopped`; `test_a_repainted_portrait_keeps_its_greek_without_a_call`; `test_no_duel_is_ever_half_greek_or_of_two_translators` (after every single step of a failing run, `public_translation` is whole or None and has one translator); `test_a_translation_withdrawn_during_a_remake_stays_withdrawn`; `test_the_editions_calls_and_the_writers_turns_do_not_count_a_translation` (`calls_used`, `_last_turns`, `pick_writers` as before).
- [ ] **Step 2 to 4:** run, implement, run `tests/test_translations.py tests/test_newsroom.py`. Expected: all passed.
- [ ] **Step 5: Commit** `Translations are made after publication, whole or not at all`.

### Task 5b: Room for other languages (after Task 5, before Task 6)

The owner, 2026-12-30: a translation may be asked for in any language, so what this release stores shall have room for it. English and Greek stay the only languages made and shown; nothing else for a third one is built.

**Files:** Modify `src/aiportal/db.py`, `tests/test_db.py` (and the test file of the upgrade to version 7, if it is another), `src/aiportal/translations.py`, `tests/test_translations.py`, `tests/newsroom_data.py`.

- *The code of a language*, in every CHECK of version 7, in the schema and in `_UPGRADE_FROM_6` alike: `(language GLOB '[a-z][a-z]' OR language GLOB '[a-z][a-z]-[a-z][a-z]' OR language GLOB '[a-z][a-z]-[a-z][a-z][a-z][a-z]')`. It takes the place of `language IN ('en', 'el')` in `reaction` (which keeps `DEFAULT 'en'`), `painting` and `painting_failure`. The version stays 7: no file has it yet.
- `translation` and `translation_failure` gain `language TEXT NOT NULL`, without a default, with the same CHECK and `language != 'en'`, after `piece_id`. The unique indexes `translation_one_public` and `translation_one_making` are on `(kind, piece_id, language)`. `translator_rest` and `attempt` have none: a rest is the translator's, whatever the language.
- `translations.py`: `TRANSLATED_LANGUAGES = ("el",)`. `public_translation(db, piece, language="el")` and `remake_translation(newsroom, piece, translator, language="el")`; the timer's work goes on for `"el"` alone. `remake_translation` raises `ValueError` for a language that is not in the tuple, because the request and the checks are for Greek. Every query on `translation` or `translation_failure` names the language, those of tries, of the 24 hours, of withdrawals and of the owner's later word included; helpers take it as an argument without a default.
- `piece_of` answers a number that SQLite cannot hold with the same `ValueError` as an unknown one.
- `portal.toml`, `translation_text.py`, the `_el` columns of the owner's own wording and the commands stay as they are.

- [ ] **Step 1: Write the failing tests**: codes `el`, `pt-br`, `zh-hans` are taken and `EL`, `e`, `greek`, `` and, for the two tables, `en` are refused; the new file and the upgraded file have the same schema; a French translation stored by hand in each state (`making`, `public`, `withdrawn`), with French failures up to the tries and a French refusal of two days ago, changes nothing in what the timer, a remake and `public_translation` do for Greek, and is itself unchanged afterwards; `public_translation(db, piece, "fr")` gives it; a remake in `fr` is refused before any call; `piece_of(db, "duel", 2**70)`.
- [ ] **Step 2 to 4:** run, implement, run the two test files. Expected: all passed.
- [ ] **Step 5: Commit** `Room for other languages than Greek`.

### Task 6: What the owner reads and does about translations

**Files:** Create `src/aiportal/translation_admin.py`, `tests/test_translation_admin.py`; Modify `src/aiportal/cli.py`, `README.md`, `tests/test_cli.py`.

**Interfaces, produces:** `list_translations(db, config: PortalConfig | None, timezone) -> list[str]` (one line a piece, newest first: kind, number, state `public`, `withdrawn`, `unfinished 2 of 3`, `failed`, `waiting`, translator, day); `show_translation(db, piece) -> list[str]` (each original sentence, its Greek beneath, a blank line; the title and translator first); `withdraw(db, piece, now) -> str`; `restore(db, piece, now) -> str` (the newest withdrawn; refused while one is public); `status_lines(db, timezone, now, config: PortalConfig | None) -> list[str]` (made and failed today and yesterday; every piece that is marked failed, always; one line with how many pieces are public, unfinished and waiting; each translator that rests, and until when; an open duel without its Greek).
Commands: `translations [KIND NUMBER]`, `translation-remake KIND NUMBER [--translator NAME]`, `translation-withdraw KIND NUMBER`, `translation-restore KIND NUMBER`; KIND is `duel`, `interview` or `portrait`. Remake takes the newsroom's lock as `_paint_command` does; the others take none. `newsroom-status` gains the lines and `portal settings: <error>`; its query for the last `routed_via` leaves out purpose `translation` too.

**A translation from a file** (the owner's decision of 2026-12-30: agy, which speaks Greek but is reachable only in the owner's sessions, may translate too). `translation_sheet(db, piece) -> str` and command `translation-sheet KIND NUMBER`: for every text of the piece a line `== KIND NUMBER text ID ==`, then `translation_text.request(...)` for the whole text, all sentences in one part. `import_translation(newsroom, piece, translator: str, content: str) -> str` and command `translation-import KIND NUMBER FILE --translator NAME`: the file holds the same `==` lines, each followed by the numbered Greek lines alone; blank lines are passed over. No call is made and no gateway is needed.
- The `==` lines must be exactly those of the piece, each once and in any order; then each text goes through `translation_text.read(..., "stop", range(1, n + 1))` and `check` as a translator's answer does (names for a duel, open or closed). One code refuses the whole file; the message names the text, and every code in the order of `check`. Nothing is written and no failure is noted.
- NAME is the name of the model that translated, as the page will show it: 1 to 60 printable characters without blanks around them; refused where a writer of the roster has it as display name or id, without regard to case. The settings' own translators are allowed.
- FILE is read as UTF-8, at most 1 MB; a missing, too large or undecodable file is a refusal with a message.
- It takes the newsroom's lock as the remake does, and stores as rule 8 of Task 5 says: one transaction, `made_by = 'command'`, a text in one part with `routed_via = 'file'`, the timer's `making` row deleted in it, the old public one `replaced`. A piece that is no longer visible is refused; a withdrawn translation of the piece does not stand in the way, because the owner's own hand acts. `translations_enabled = false` does not stop it.

- [ ] **Step 1: Write the failing tests**: each command's output and exit code, for a piece that is there, is not there, has no translation; a withdrawal during a held lock works; an escape sequence in a stored line is not printed; an unknown translator names the known ones; `--translator` with an unusable settings file says so and returns 1. For the file: the sheet of a duel of three texts, filled in, comes back as a public translation with the name given; a missing, doubled, foreign or misspelt `==` line; a missing line; a code of `check`; a name on the roster in other letters; a bad file; nothing in the database changes after any refusal; a `making` row of the timer is gone after a success and untouched after a refusal; the timer leaves the piece alone afterwards; `g` was never called.
- [ ] **Step 2 to 4:** run, implement, run `tests/test_translation_admin.py tests/test_cli.py`. Expected: all passed.
- [ ] **Step 5: Commit** `Commands for the translations`.

### Task 7: Paintings, stored, chosen and made

**Files:** Create `src/aiportal/paintings.py`, `tests/test_paintings.py`.

**Interfaces.** Consumes `brushwork.paint`, `WAY`; `public_translation`, `piece_of`; `sentences.split`. Produces:
- `VISIBLE: str`, the one rule, as SQL about a row `painting` with one parameter `:now`: its portrait is `public`; no `painting_source` of it is an interview that is not published or is withdrawn, a translation that is not `public`, or (for a face) an entry whose duel is not published, has no closing time, or is still open; and for an answer painting voting **is** open.
- `visible_face(db, editor_id, language, now) -> sqlite3.Row | None`; `visible_answer(db, entry_id, language, now) -> sqlite3.Row | None` (without the check that this reader has voted, which is the front desk's in the second release).
- `material(db, editor_id, language, config, now) -> Material | None`: the public portrait, then its own words, visible interviews and entries of closed duels, newest first; whole pieces while the sum stays within `painting_words`, stopping at the first that does not fit; for another language than `en` only pieces with a public translation into it, in those lines. `Material(portrait_id, picture, sentences: tuple[Line, ...], pieces, sources, digest)`; `Line(piece: int, answer: int | None, place: int, text: str, original: str | None)`, `place` counted from 0 in its own text.
- `answer_material(db, entry_id, language, config, now) -> Material | None`: one entry of an open duel, on its author's public portrait.
- `work_paintings(newsroom, engine=run_engine) -> str | None`; `paint_faces(newsroom, editor_id: str | None, engine=run_engine) -> list[str]`.
- `run_engine(picture, sentences, *, seed, answer, timeout_s) -> Painted | None`: one child process (`ProcessPoolExecutor(1, mp_context=spawn)`, `os.nice(15)` first), ended with `kill_workers()` when the time is up (a child that ignores the polite signal must end too): `EngineFailed("too slow")`; a dead or raising child: `EngineFailed("stopped")` or the exception's class name.
- The stored JSON, which the second release's script reads: `{"way": 1, "strokes": [[band, size, gap, dark 0|1, sentence, text, [x, y, ...]], ...], "sentences": [[piece, answer|null, place, text, original|null], ...], "pieces": [["portrait", portrait id] | ["duel", matchup id, entry id] | ["interview", interview id], ...]}`; `answer` is `interview_answer.position`, null for the others. An address on the site is made of these alone.

**Rules**, each with its test:
1. First, in every firing and also with `paintings_enabled = false`: answer paintings of duels whose voting has closed are deleted.
2. Then the entries of open duels, English and, with a public translation, Greek; then at most `painting_faces` faces: missing ones first, then the longest unchanged. One is due when its digest, over `WAY`, the portrait, the language and every source with its translation, differs from the stored one.
3. None is begun that could end after `painting_minutes`. A failure is noted; the same painting is not tried again that local day by the timer; `paint_faces`, the owner's command, tries it always. `too_few_words` where the engine gives None.
4. The painting is stored whole, with its sources, in one transaction that deletes the one it replaces. An entry whose voting has closed meanwhile is not stored.
5. The seed is `zlib.crc32` of the editor's id.

- [ ] **Step 1: Write the failing tests**, with a quick stand-in engine but for two that use the real child process (one that sleeps and ignores SIGTERM, whose process is gone afterwards; one that exits): each rule; `test_an_entry_of_a_returned_duel_or_one_without_a_closing_time_hides_the_face`; `test_a_withdrawn_portrait_interview_or_translation_hides_its_paintings_at_once` (each of the three, with no firing between; restored: visible again); `test_no_word_of_an_open_duel_is_in_a_face`; `test_a_source_withdrawn_while_painting_leaves_it_hidden`; `test_an_answer_painting_is_gone_after_the_close`; `test_a_remade_translation_hides_the_old_greek_face_and_a_new_one_comes`; `test_a_new_closed_duel_or_interview_leads_to_a_new_face`; `test_every_stroke_leads_to_its_sentence_piece_and_answer`; `test_no_table_or_note_of_a_failure_names_an_open_duels_author_to_the_front_desk` (no module under `frontdesk/` reads `painting`, `painting_failure` or `translation`; and after a failed answer painting and a failed translation of an open duel no note, no log line and no line of `newsroom-status` holds an author's id or name).
- [ ] **Step 2 to 4:** run, implement, run `tests/test_paintings.py`. Expected: all passed, in under 20 seconds.
- [ ] **Step 5: Commit** `Faces and answers painted, stored with what they were made from`.

### Task 8: What the owner reads and does about paintings

**Files:** Create `src/aiportal/painting_admin.py`, `tests/test_painting_admin.py`; Modify `src/aiportal/cli.py`, `README.md`, `tests/test_cli.py`.

**Interfaces, produces:** `export(db, folder: Path, now) -> list[str]`: every visible face as `<editor id>-<language>.webp` (1120) and `<editor id>-<language>-near.webp`; the folder is made, or must be empty; answer paintings are never written out and the last line says so when there are any. `status_lines(db, timezone, now) -> list[str]`: faces present of those possible in each language, made and failed today and yesterday; for an answer painting only the duel's number, never the author.
Commands: `faces-repaint [MODEL]` under the newsroom's lock, exit 1 when any failed; `faces-export FOLDER`, read-only.

- [ ] **Step 1: Write the failing tests**: files open with Pillow at their size; a folder that holds a file is refused and untouched; a model without a portrait; a file name is built from an editor id with `/` or a leading `.` only after `ValueError`; status never holds an open duel's author.
- [ ] **Step 2 to 4:** run, implement, run `tests/test_painting_admin.py tests/test_cli.py`. Expected: all passed.
- [ ] **Step 5: Commit** `Commands for the faces`.

### Task 9: The firing, its time limits, the documents

**Files:** Modify `src/aiportal/newsroom.py` (`run_once`), `src/aiportal/cli.py` (`_newsroom_run`), `ops/dev/aiportal-newsroom.service`, `ops/public/release.py`, `ops/public/README.md`, `README.md`, `NOTICE` (the font); Test `tests/test_newsroom.py`, `tests/test_cli.py`, `tests/test_ops_public.py`, `tests/test_release.py`, `tests/test_undo.py`.

- After `work_portrait`: `quiet` is "no attempt row in this firing"; `translation = work_translations(newsroom, quiet=quiet)`; then `painting = work_paintings(newsroom)`. The result gains `"translation"` and `"painting"`. With `portal=None` both are None.
- Each of the two stands in its own guard: an exception of it is written as the note `translation_error` or `painting_error` (the exception's class name only) and logged with its traceback; the firing goes on and ends with `last_run`. A `sqlite3.DatabaseError` is not caught.
- A settings file that cannot be used stops only these two, as with the portraits.
- `TimeoutStartSec=115min` with the comment `# 70 minutes for the edition, the interview and the lists; 25 for translations, 15 for paintings`; `_REST_SECONDS = 120 * 60` and its two texts.

- [ ] **Step 1: Write the failing tests**: the order edition, interview, portrait, translations, paintings; a publishing firing translates its duel in the same firing; an older piece is not translated in a firing that made a call; an exception in either leaves edition, interview and portrait as they are and the note there; the unit's exact lines; the script's new wait.
- [ ] **Step 2 to 4:** run, implement, then the whole suite in parts. Expected: all passed; no file under `tests/test_frontdesk_*` changed.
- [ ] **Step 5: Commit** `The newsroom translates and paints at the end of each firing`.

### Task 10: On a copy of the live database (the orchestrator, not a helper)

- [ ] Copy a daily backup into the scratchpad; settings file there; `db-upgrade`; compare votes, entries and dates before and after; time the upgrade.
- [ ] `wording-update`; six firings with the real gateway and real translators at night's pace, with settings of the copy's own that switch the day's edition, interview and portrait off (`not_before` 23:59, both other switches false; checked by "no attempt but `translation`" after the first), so that the copy spends no writer's or painter's allowance; `translations`, `newsroom-status`, `faces-export`; look at every picture; read the Greek.
- [ ] On the copy too: `translation-import` of the eight files, before the first firing; the firings then translate the closed duels.
- [ ] Serve the front desk on the copy and compare every page's bytes with those of `cb22024` on the same data: equal but for the Greek group titles. Both sides run with the same fixed seed of the random orders, so that nothing has to be left out of the comparison; where a page cannot be seeded, its answers are compared as a sorted list and the page is named in the report.
- [ ] Measure peak memory and time of the slowest firing; size of the database and of one backup.
- [ ] Capstone until green, test audit, then the owner's yes to merge, push and release. The release is begun while `aiportal-newsroom.service` is inactive (`ops/public/README.md` says so: a firing can now last nearly two hours, and a password asked for once by `sudo` may have run out after the wait). `wording-update` and then `translation-import` of agy's eight files (two interviews, six portraits, `--translator "Gemini Neon"`, as corrected by the owner) are run by hand right after `release.py` has finished, before the next firing, so that the timer does not translate them first; the script itself upgrades the database and reloads the units.
- [ ] After the live release (owner's request): PageSpeed Insights on kirgoussios.com, phone and desktop, for the front page, a duel, an interview and a portrait; figures to the owner, and kept as the baseline for the second release.

## Stand-downs

None below the floor. Three rounds with agy on 2026-12-30: 8, 6 and 2 findings, all folded.

## Acceptance lines of the design that belong here

| Line | Task |
|---|---|
| Withdrawing hides every painting at the next request | 7 |
| A translator or painting that fails or hangs leaves the rest | 5, 7, 9 |
| Answer paintings gone after the close; a remade translation takes the old away | 7 |
| A new closed duel or interview leads to a new face | 7 |
| No duel or interview half Greek or of two translators | 5 |
| The name check and the other checks in Greek | 4 |
| The real faces look like oil paintings; the Greek reads well | 3, 10, the owner |
| All other lines | second release |
