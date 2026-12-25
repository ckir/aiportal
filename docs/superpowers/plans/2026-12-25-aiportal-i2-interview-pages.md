# Interviews, plan I2: the pages — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A reader of the front desk can read published interviews, compare the models' answers to one question, and find interviews from the home page, a model's profile and the feed; a withdrawn interview is gone from all of them at the next request.

**Architecture:** One new module, `src/aiportal/frontdesk/interview_store.py`, holds every interview read and the one statement of what a reader may see. `app.py` gains three routes and uses the new reads in the home page, the profile and the feed. Nothing is written: the pages are GET only, the database stays at schema version 3, and the newsroom is not touched.

**Tech Stack:** Python 3.14, `uv`, Flask 3.1 with Jinja2, SQLite, pytest, ruff. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md`, sections 6.5 and 6.6 (and 6.7 for what is stored).

**Base:** branch `i2-interview-pages`. Every `path:line` below was read at commit `4bf7abe`.

## Global Constraints

- Implementers and reviewers make no call to the real gateway (127.0.0.1:31415), fetch nothing from the network, and never touch `~/.local/share/aiportal`, `~/.config/aiportal` or `~/.local/share/aiportal-runtime`. Only the controller runs Task 5.
- Ports 3000 and 3001 are never used.
- **Do not change `config/interview.toml`, any file under `src/aiportal/` outside `frontdesk/`, or `src/aiportal/db.py`.** The schema stays at version 3. (The live runtime checkout carries a local edit to `config/interview.toml`; a commit that touched that file would block the rollout.)
- A reader may see an interview only when `state = 'published' AND withdrawn_at IS NULL`. That condition is written once, in `interview_store.py`, and every read uses it.
- Model text, and every name or title read from the database, reaches a page only through Jinja's escaping (never `| safe`, never `Markup`). The feed is built with `xml.etree` through `feed._add` (`src/aiportal/frontdesk/feed.py:44`), which also drops what XML forbids.
- The Content-Security-Policy (`src/aiportal/frontdesk/app.py:43-48`) is not loosened: no inline style, no script. Styling goes in `static/site.css`.
- Every new HTML page is returned through `_page` (`app.py:175`), so it carries `Cache-Control: no-store`: a withdrawal must show at the next request.
- No new page sets a cookie, has a form, or reads the reader's address.
- The front desk reads questions and titles from the database only, never from `config/interview.toml` (spec 6.6).
- Greek text is copied, never changed by code: no `lower()`, `upper()`, `capitalize()` or `title()` on it, and no CSS `text-transform`.
- Dates on pages are written as the existing pages write them: `published_at.date().isoformat()` inside `<time datetime="...">` (`templates/home.html:11-14`).
- Test gate, as the repository uses it: `uv run pytest -q` (today: `1159 passed`) and no new `uv run ruff check --output-format concise <file>` finding in a file the task touches. The tree has old findings (recorded in `TODO.md`); take the count for each touched file before editing it. No stricter flags. One known exception: a test file that imports the fixtures `app`, `db` and `clock` from `test_frontdesk_matchup` gets `F401` on those imports and `F811` on every test that names them as parameters, as `tests/test_frontdesk_pages.py` does today (3 and 65 of its 70 findings). In `tests/test_frontdesk_interviews.py` those two codes, from those imports only, are expected; any other code is a new finding. Do not add `noqa` and do not move the fixtures.
- Commit after each task; do not push.

## Decisions made here

Ruled by the owner on 2026-12-25, after agy and the author gave the same recommendation (`.clavity/seams/i2-forks-first.md`):

1. **The Greek group title is shown as stored** (capitals), in small quiet type under the English title, marked `lang="el"`.
2. **Addresses:** `/interviews` (the list), `/interviews/<number>` (one interview, its database id), `/questions/<question id>` (for example `/questions/q01`).
3. **Feed title:** `Interview with <model>: <group title>`. This replaces the design's `Interview: <model> on <group title>`, which read "on On its existence"; Task 4 corrects the design's sentence.
4. **Feed order:** every item by its date, newest first. Items with the same date keep the order they were built in (matchup items first, as today, then interviews).

Calls made here, which the owner may overrule:

5. **Interview pages show the name and maker stored with the interview** (the name it was published under), whether or not the model is still on the roster. Links to a profile use the editor id.
6. **A profile's heading** is the roster's display name when the model is on the roster; otherwise the name stored with its newest visible interview; otherwise the editor id, as today.
7. **A profile answers 404** unless the model is on the roster, or has an entry in a published matchup (today's rule, `app.py:285-287`, unchanged), or has a visible interview.
8. **A question page answers 404** when no visible interview holds an answer to that question id, including an id that never existed.
9. **The feed item's identifier** is `<site_url>/interviews/<id>#interview` with `isPermaLink="false"`, the form matchup items use (`feed.py:50-52`). Its description is the fixed sentence `A signed interview: the model answers under its own name.` and never holds answer text.
10. **A multi-statement read runs in one read snapshot.** The front desk's connection is in autocommit (`src/aiportal/db.py:380`), so without one an interview withdrawn between two statements could be shown half-read.
11. **The navigation order** becomes Home, Arena, Interviews, Models, About, Feed.
12. **The About page says who wrote the questions**: the site's owner, in Greek; the English the models are asked with is a translation. The banner still says everything on the site is written by AI models, so the one exception is stated plainly.
13. **The newest interview is linked from the home page under its own heading**, and the home page no longer says "Nothing has been published yet." when an interview is visible and no matchup is.

## Review Focus

Inputs the spec implies and no happy-path test would exercise; each has its test in the task named.

1. An interview that is open or failed but has accepted answers, and one that is withdrawn: on none of the seven surfaces (list, interview page, question page, "other models" foot, profile, home, feed). Tasks 1, 2 and 3.
2. A model that has left the roster: its interview page, its line on the question page and its profile still answer, with the stored name and maker; with its only interview withdrawn and no matchup entry its profile is 404. Task 3.
3. One question id asked with two wordings: the page is headed by the newest, the older answer shows its own wording. Task 2.
4. Markup in stored text: an answer, a display name, a maker and a group title holding `<script>` are escaped on every page and in the feed. Tasks 2 and 3.
5. Addresses nobody links to: `/interviews/0`, an id above SQLite's largest integer, `/questions/` with a percent-encoded NUL, a quote, or 300 characters: 404, no 500, nothing echoed unescaped. Task 2.

---

### Task 1: Reading interviews

**Files:**
- Create: `src/aiportal/frontdesk/interview_store.py`
- Modify: `src/aiportal/frontdesk/store.py` (line 1, the docstring only)
- Modify: `tests/frontdesk_data.py` (add `add_interview`)
- Test: `tests/test_frontdesk_interview_store.py` (new)

**Interfaces:**
- Consumes: `aiportal.db.from_db` (already used by `store.py:10`); the tables `interview` and `interview_answer` (`src/aiportal/db.py:128-168`).
- Produces, in `aiportal.frontdesk.interview_store`:

```python
@dataclass(frozen=True)
class InterviewLine:
    id: int
    editor_id: str
    display_name: str
    maker: str
    family: str
    group_id: str
    group_title: str
    group_title_el: str
    published_at: datetime

@dataclass(frozen=True)
class AnswerView:
    position: int
    question_id: str
    question: str
    question_el: str
    text: str

@dataclass(frozen=True)
class InterviewView:
    line: InterviewLine
    answers: tuple[AnswerView, ...]      # by position
    others: tuple[InterviewLine, ...]    # visible interviews of the same group_id, this one left out, newest first

@dataclass(frozen=True)
class QuestionAnswer:
    line: InterviewLine
    question: str
    question_el: str
    text: str

def list_interviews(db: sqlite3.Connection, limit: int | None = None) -> list[InterviewLine]
def load_interview(db: sqlite3.Connection, interview_id: int) -> InterviewView | None
def answers_to(db: sqlite3.Connection, question_id: str) -> list[QuestionAnswer]
def interviews_of(db: sqlite3.Connection, editor_id: str) -> list[InterviewLine]
```

  "Newest first" is `ORDER BY interview.published_at DESC, interview.id DESC` everywhere. `list_interviews`, `answers_to` and `interviews_of` are one statement each. `load_interview` runs its statements inside one read snapshot: `db.execute("BEGIN")` first, outside the `try`, then the reads in a `try` whose `finally` runs `ROLLBACK` when `db.in_transaction` is still true (SQLite ends the transaction itself after some errors). (A `BEGIN` that fails must raise its own error; a `ROLLBACK` after it would raise "no transaction is active" and hide it.) It returns None for an id no visible interview has.
- Produces, in `tests/frontdesk_data.py`:

```python
QUESTIONS = (("q01", "First question?", "Πρώτη ερώτηση;"), ("q02", "Second question?", "Δεύτερη ερώτηση;"))

def add_interview(db, *, editor_id: str = "alpha-1", display_name: str = "Alpha One", maker: str = "A maker",
                  group_id: str = "existence", group_title: str = "On its existence",
                  group_title_el: str = "ΓΙΑ ΤΗΝ ΥΠΑΡΞΗ ΤΟΥ", published_at: datetime = T0,
                  state: str = "published", withdrawn: bool = False,
                  questions: Sequence[tuple[str, str, str]] = QUESTIONS,
                  texts: Sequence[str] | None = None) -> int:
    """One interview with an accepted answer to each question; returns its id.
    `week` is T0's date plus seven days per interview already stored. Family is the display name's
    first word. `texts` defaults to "Answer <position> by <editor_id>." Every answer is accepted
    whatever the state, so that an open or failed interview has text a page could wrongly show.
    state "open": no published_at; "failed": no published_at and failed_reason "checks"; `withdrawn` sets withdrawn_at
    to `published_at` and needs state "published"."""
```

- [ ] **Step 1: Add `add_interview` and `QUESTIONS` to `tests/frontdesk_data.py`** as specified. The rows must satisfy the table's CHECK constraints (`db.py:146-148`, `166`): `started_at` and `deadline_at` set to `published_at`, `accepted_at` set with every text, `asks_for_questions` 0, `routed_via` `'host/up'`.

- [ ] **Step 2: Write the failing tests** in `tests/test_frontdesk_interview_store.py`. Use a `db` fixture like `tests/test_frontdesk_matchup.py:56-59` (`open_db(tmp_path / "a.db")`).

```python
def test_list_is_newest_first_and_holds_only_what_a_reader_may_see(db):
    old = add_interview(db, published_at=T0 - timedelta(days=7))
    new = add_interview(db, editor_id="beta-2", display_name="Beta Two")
    add_interview(db, editor_id="gamma-3", state="open")
    add_interview(db, editor_id="gamma-3", state="failed")
    add_interview(db, editor_id="gamma-3", withdrawn=True)
    assert [line.id for line in list_interviews(db)] == [new, old]
    assert [line.id for line in list_interviews(db, limit=1)] == [new]
    line = list_interviews(db)[0]
    assert (line.editor_id, line.display_name, line.maker, line.family) == ("beta-2", "Beta Two", "A maker", "Beta")
    assert (line.group_id, line.group_title, line.group_title_el) == ("existence", "On its existence", "ΓΙΑ ΤΗΝ ΥΠΑΡΞΗ ΤΟΥ")
    assert line.published_at == T0

def test_two_published_at_the_same_instant_are_ordered_by_id(db):
    first = add_interview(db)
    second = add_interview(db, editor_id="beta-2")
    assert [line.id for line in list_interviews(db)] == [second, first]

def test_load_gives_the_answers_in_order_and_the_others_on_the_group(db):
    mine = add_interview(db, texts=["One.", "Two."])
    other = add_interview(db, editor_id="beta-2", display_name="Beta Two")
    add_interview(db, editor_id="gamma-3", group_id="memory", group_title="On memory and continuity")
    add_interview(db, editor_id="delta-4", withdrawn=True)
    view = load_interview(db, mine)
    assert view.line.id == mine
    assert [(a.position, a.question_id, a.question, a.question_el, a.text) for a in view.answers] == [
        (1, "q01", "First question?", "Πρώτη ερώτηση;", "One."),
        (2, "q02", "Second question?", "Δεύτερη ερώτηση;", "Two."),
    ]
    assert [line.id for line in view.others] == [other]

@pytest.mark.parametrize("how", [{"state": "open"}, {"state": "failed"}, {"withdrawn": True}])
def test_load_gives_nothing_a_reader_may_not_see(db, how):
    assert load_interview(db, add_interview(db, **how)) is None
    assert load_interview(db, 999) is None

def test_load_reads_in_one_snapshot_and_leaves_none_open(db):
    interview_id = add_interview(db)
    statements = []
    db.set_trace_callback(statements.append)
    load_interview(db, interview_id)
    db.set_trace_callback(None)
    assert statements[0] == "BEGIN" and statements[-1] == "ROLLBACK"
    assert sum(s.lstrip().upper().startswith("SELECT") for s in statements) >= 2
    assert not db.in_transaction
    load_interview(db, 999)
    assert not db.in_transaction

def test_answers_to_a_question_newest_first_each_with_its_own_wording(db):
    old = add_interview(db, published_at=T0 - timedelta(days=7),
                        questions=(("q01", "First question, old wording?", "Παλιά ερώτηση;"),))
    new = add_interview(db, editor_id="beta-2", display_name="Beta Two")
    add_interview(db, editor_id="gamma-3", withdrawn=True)
    add_interview(db, editor_id="gamma-3", state="failed")
    found = answers_to(db, "q01")
    assert [(a.line.id, a.question, a.question_el, a.text) for a in found] == [
        (new, "First question?", "Πρώτη ερώτηση;", "Answer 1 by beta-2."),
        (old, "First question, old wording?", "Παλιά ερώτηση;", "Answer 1 by alpha-1."),
    ]
    assert answers_to(db, "q02")[0].line.id == new and len(answers_to(db, "q02")) == 1
    assert answers_to(db, "q99") == [] and answers_to(db, "") == []

def test_interviews_of_a_model(db):
    first = add_interview(db, published_at=T0 - timedelta(days=7))
    second = add_interview(db, group_id="memory", group_title="On memory and continuity")
    add_interview(db, editor_id="beta-2")
    add_interview(db, group_id="truth", withdrawn=True)
    add_interview(db, group_id="creation", state="failed")
    add_interview(db, group_id="people", state="open")
    assert [line.id for line in interviews_of(db, "alpha-1")] == [second, first]
    assert interviews_of(db, "nobody") == []
```

- [ ] **Step 3: Run them to see them fail.** `uv run pytest -q tests/test_frontdesk_interview_store.py`. Expected: an import error for `aiportal.frontdesk.interview_store`.

- [ ] **Step 4: Write `interview_store.py`.** One module-level string holds the visibility condition and one holds the `InterviewLine` column list; every statement is built from them. The module's docstring says it holds every interview read of the front desk and that it writes nothing. Change `store.py`'s first line to `"""The front desk's SQL for matchups: saving a reaction and reading them. Interviews are read in interview_store.py."""`.

- [ ] **Step 5: Run the gate.** `uv run pytest -q`. Expected: `1168 passed` (1159 and 9 new: seven test functions, one of them run three times). `uv run ruff check --output-format concise src/aiportal/frontdesk/interview_store.py tests/test_frontdesk_interview_store.py`: no finding. `tests/frontdesk_data.py`: no new finding.

- [ ] **Step 6: Commit.** `git add src/aiportal/frontdesk/interview_store.py src/aiportal/frontdesk/store.py tests/frontdesk_data.py tests/test_frontdesk_interview_store.py && git commit -m "Front desk: reading interviews, with one rule for what a reader may see"`

---

### Task 2: The interviews list, one interview, one question

**Files:**
- Modify: `src/aiportal/frontdesk/app.py` (imports; three routes after `about`, `app.py:300-303`)
- Create: `src/aiportal/frontdesk/templates/interviews.html`, `interview.html`, `question.html`
- Modify: `src/aiportal/frontdesk/templates/base.html` (the navigation, lines 11-17)
- Modify: `src/aiportal/frontdesk/static/site.css`
- Test: `tests/test_frontdesk_interviews.py` (new)

**Interfaces:**
- Consumes: Task 1's four functions and dataclasses; `_page`, `_LARGEST_ID`, `abort`, the `paragraphs` filter (`app.py:113`, `188`).
- Produces: Flask endpoints named `interviews` (`GET /interviews`), `interview` (`GET /interviews/<int:interview_id>`) and `question` (`GET /questions/<question_id>`). Task 3's templates link to them with `url_for`.

What each page holds (spec 6.6):

- **`/interviews`**: `<h1>Interviews</h1>`; with none visible, `<p class="notice">No interview has been published yet.</p>`; otherwise `<ul class="matchups">`, one `<li>` per line, newest first: a link to the interview whose text is `<display_name>: <group_title>`, and `<span class="meta">` with the date in `<time>`.
- **`/interviews/<id>`**: `<title>` `Interview with <display_name> - aiportal`. `<p class="label">Interview</p>`, `<h1>` linking the name to `/models/<editor_id>`, `<p class="meta">Made by <maker> · <group_title> · <time>`, `<p class="greek" lang="el"><group_title_el></p>`. Then, for each answer in order, `<article class="piece">` with `<h2><a href="/questions/<question_id>"><position>. <question></a></h2>`, `<p class="greek" lang="el"><question_el></p>`, and the answer as `<div class="text">` of escaped paragraphs exactly as `templates/model.html:21-23` does. At the foot, only when there are others: `<p class="meta">Other models on these questions: ` and one link per other interview, text its `display_name`, separated by ` · `. An id above `_LARGEST_ID`, or one `load_interview` returns None for, is `abort(404)`.
- **`/questions/<question_id>`**: `answers_to`; an empty list is `abort(404)`. `<title>` `<newest question> - aiportal`. `<p class="label">Question</p>`, `<h1>` the newest answer's `question`, `<p class="greek" lang="el">` its `question_el`. Then for each answer, newest first, `<article class="piece">` with `<h2><a href="/interviews/<id>"><display_name></a></h2>`, `<p class="meta"><group_title> · <time></p>`; and only when this answer's `question` or `question_el` differs from the heading's, `<p class="meta">Asked as: <question></p>` and `<p class="greek" lang="el"><question_el></p>`; then the answer text as above.
- **Navigation** (`base.html`): `<a href="/interviews">Interviews</a>` between Arena and Models.
- **`site.css`**, appended: `.greek { margin: 0.25rem 0 0; color: var(--muted); font-size: 0.85rem; }`. Nothing else is needed: `.label`, `.meta`, `.piece`, `.text`, `.matchups` and `.notice` exist (`site.css:59-121`).

- [ ] **Step 1: Write the failing tests** in `tests/test_frontdesk_interviews.py`. Import `app`, `db`, `clock`, `browser`, `text_of`, `remove_database`, `NOT_FOUND`, `BANNER` from `test_frontdesk_matchup` and `page` from `test_frontdesk_pages`, the way `tests/test_frontdesk_pages.py:7-21` imports its fixtures; `T0` and `add_interview` from `frontdesk_data`; `timedelta` from `datetime`; and `pytest`.

```python
def test_the_list_with_nothing_published(app, db):
    add_interview(db, state="open")
    text = page("/interviews")
    assert "No interview has been published yet." in text and "Alpha One" not in text

def test_the_list_is_newest_first_and_is_in_the_navigation(app, db):
    old = add_interview(db, published_at=T0 - timedelta(days=7))
    new = add_interview(db, editor_id="beta-2", display_name="Beta Two", group_id="memory",
                        group_title="On memory and continuity")
    text = page("/interviews")
    assert text.index(f'href="/interviews/{new}"') < text.index(f'href="/interviews/{old}"')
    assert "Beta Two: On memory and continuity" in text and "Alpha One: On its existence" in text
    assert '<time datetime="2026-12-18">2026-12-18</time>' in text
    assert 'href="/interviews">Interviews</a>' in page("/about")

def test_an_interview_page(app, db):
    mine = add_interview(db, texts=["First paragraph.\n\nSecond paragraph.", "The other answer."])
    other = add_interview(db, editor_id="beta-2", display_name="Beta Two")
    text = page(f"/interviews/{mine}")
    assert "<title>Interview with Alpha One - aiportal</title>" in text
    assert 'href="/models/alpha-1"' in text and "Made by A maker" in text
    assert "On its existence" in text and '<time datetime="2026-12-25">2026-12-25</time>' in text
    assert '<p class="greek" lang="el">ΓΙΑ ΤΗΝ ΥΠΑΡΞΗ ΤΟΥ</p>' in text
    assert '<a href="/questions/q01">1. First question?</a>' in text
    assert '<p class="greek" lang="el">Πρώτη ερώτηση;</p>' in text
    assert "<p>First paragraph.</p>" in text and "<p>Second paragraph.</p>" in text
    assert text.index("1. First question?") < text.index("First paragraph.") < text.index("2. Second question?")
    assert "Other models on these questions:" in text and f'<a href="/interviews/{other}">Beta Two</a>' in text

def test_an_interview_alone_on_its_group_has_no_foot(app, db):
    assert "Other models on these questions" not in page(f"/interviews/{add_interview(db)}")

def test_a_model_that_left_the_roster_keeps_its_interview_page(app, db):
    gone = add_interview(db, editor_id="old-1", display_name="Old One", maker="Old maker")
    text = page(f"/interviews/{gone}")
    assert "Old One" in text and "Made by Old maker" in text and 'href="/models/old-1"' in text

@pytest.mark.parametrize("how", [{"state": "open"}, {"state": "failed"}, {"withdrawn": True}])
def test_what_a_reader_may_not_see_is_not_found_and_not_listed(app, db, how):
    shown = add_interview(db, editor_id="beta-2", display_name="Beta Two")
    hidden = add_interview(db, texts=["A hidden answer.", "Another."], **how)
    response = browser().get(f"/interviews/{hidden}")
    assert response.status_code == 404 and NOT_FOUND in text_of(response)
    for path in ("/interviews", f"/interviews/{shown}", "/questions/q01"):
        text = page(path)
        assert "Alpha One" not in text and "A hidden answer." not in text and f"/interviews/{hidden}" not in text

def test_withdrawing_and_restoring_shows_at_the_next_request(app, db):
    interview_id = add_interview(db)
    assert browser().get(f"/interviews/{interview_id}").status_code == 200
    db.execute("UPDATE interview SET withdrawn_at = published_at WHERE id = ?", (interview_id,))
    assert browser().get(f"/interviews/{interview_id}").status_code == 404
    assert browser().get("/questions/q01").status_code == 404
    db.execute("UPDATE interview SET withdrawn_at = NULL WHERE id = ?", (interview_id,))
    assert browser().get(f"/interviews/{interview_id}").status_code == 200

def test_a_question_page(app, db):
    old = add_interview(db, published_at=T0 - timedelta(days=7))
    new = add_interview(db, editor_id="beta-2", display_name="Beta Two")
    text = page("/questions/q01")
    assert "<title>First question? - aiportal</title>" in text
    assert text.count("First question?") == 2  # the title and the heading: same wording is not repeated
    assert '<p class="greek" lang="el">Πρώτη ερώτηση;</p>' in text and "Asked as:" not in text
    assert text.index(f'<a href="/interviews/{new}">Beta Two</a>') < text.index(f'<a href="/interviews/{old}">Alpha One</a>')
    assert "Answer 1 by beta-2." in text and "Answer 1 by alpha-1." in text and "Answer 2 by" not in text

def test_an_answer_asked_with_another_wording_shows_it(app, db):
    add_interview(db, published_at=T0 - timedelta(days=7),
                  questions=(("q01", "The old wording?", "Η παλιά διατύπωση;"),))
    add_interview(db, editor_id="beta-2", display_name="Beta Two")
    text = page("/questions/q01")
    assert "<h1>First question?</h1>" in text
    assert "Asked as: The old wording?" in text and '<p class="greek" lang="el">Η παλιά διατύπωση;</p>' in text
    assert text.count("Asked as:") == 1

def test_only_the_greek_wording_differs(app, db):
    add_interview(db, published_at=T0 - timedelta(days=7), questions=(("q01", "First question?", "Αλλιώς;"),))
    add_interview(db, editor_id="beta-2", display_name="Beta Two")
    assert page("/questions/q01").count("Asked as:") == 1

@pytest.mark.parametrize("path", [
    "/interviews/0", "/interviews/999", "/interviews/9223372036854775808", "/interviews/-1", "/interviews/abc",
    "/questions/q99", "/questions/%00", "/questions/x%27%20OR%201=1--", "/questions/%3Cscript%3E",
    "/questions/" + "q" * 300, "/questions/%ED%A0%80",
])
def test_addresses_nobody_links_to_are_not_found(app, db, path):
    add_interview(db)
    response = browser().get(path)
    assert response.status_code == 404 and NOT_FOUND in text_of(response)
    assert "<script>" not in text_of(response)

def test_stored_text_is_escaped(app, db):
    bad = '<script>alert("x")</script>'
    interview_id = add_interview(db, display_name=bad, maker=bad, group_title=bad, group_title_el=bad,
                                 questions=(("q01", bad, bad),), texts=[bad + " & more"])
    add_interview(db, editor_id="beta-2", display_name="Beta Two", questions=(("q01", "First question?", "Π;"),))
    for path in ("/interviews", f"/interviews/{interview_id}", "/questions/q01"):
        text = page(path)
        assert "<script>" not in text and "&lt;script&gt;" in text
    assert "&lt;script&gt;alert(&#34;x&#34;)&lt;/script&gt; &amp; more" in page(f"/interviews/{interview_id}")

def test_the_new_pages_set_no_cookie_are_not_cached_and_carry_the_banner(app, db):
    interview_id = add_interview(db)
    for path in ("/interviews", f"/interviews/{interview_id}", "/questions/q01"):
        response = browser().get(path)
        assert "Set-Cookie" not in response.headers and response.headers["Cache-Control"] == "no-store"
        assert BANNER in text_of(response)
        assert "<form" not in text_of(response) and "<script" not in text_of(response)

@pytest.mark.parametrize("path", ["/interviews", "/interviews/1", "/questions/q01"])
def test_a_missing_database_says_the_records_cannot_be_read(app, db, path):
    remove_database(db)
    response = browser().get(path)
    assert response.status_code == 503 and "The site cannot read its records right now." in text_of(response)
```

  (`/interviews/-1` and `/interviews/abc` do not match Flask's `int` converter and are 404 by routing; they are in the list so that a change of converter cannot open them.)

- [ ] **Step 2: Run them to see them fail.** `uv run pytest -q tests/test_frontdesk_interviews.py`. Expected: failures with 404 for `/interviews`.

- [ ] **Step 3: Add the three routes, the three templates, the navigation link and the CSS rule**, as specified above. Each template extends `base.html` and sets `{% block title %}`. In `question.html` the comparison of wordings is done in the route (pass, per answer, a flag `reworded`), not in the template.

- [ ] **Step 4: Run the gate.** `uv run pytest -q`: every test passes (state the count). Ruff on `src/aiportal/frontdesk/app.py` and `tests/test_frontdesk_interviews.py`: no new finding.

- [ ] **Step 5: Commit.** `git add src/aiportal/frontdesk tests/test_frontdesk_interviews.py && git commit -m "Front desk: the interviews list, one interview, one question"`

---

### Task 3: Profile, home page, feed

**Files:**
- Modify: `src/aiportal/frontdesk/app.py` (`home`, `app.py:253-268`; `profile`, `app.py:281-298`; `rss`, `app.py:305-310`)
- Modify: `src/aiportal/frontdesk/feed.py` (`build`, `feed.py:59-73`)
- Modify: `src/aiportal/frontdesk/templates/home.html`, `templates/model.html`
- Modify: `tests/test_frontdesk_pages.py` (two assertions on feed order, lines 125 and 228-230)
- Test: `tests/test_frontdesk_interviews.py` (add)

**Interfaces:**
- Consumes: `list_interviews(db, limit)`, `interviews_of(db, editor_id)`, `InterviewLine` (Task 1); the endpoint `interview` (Task 2).
- Produces: `feed.build(matchups, *, config, roster, now, interviews: Sequence[InterviewLine] = ())`. `interviews` is newest first; `build` uses at most its first 20 (`_INTERVIEWS = 20`).

What changes:

- **Feed.** `build` collects every item as (date, the arguments of `_item`) in today's order (per matchup: open, then results), then the interview items, sorts the whole list by date, newest first, with a stable sort, and writes them. An interview's item: link `<site_url>/interviews/<id>`, identifier `<link>#interview`, title `Interview with <display_name>: <group_title>`, date `published_at`, description `A signed interview: the model answers under its own name.` The route passes `list_interviews(database(), 20)`.
- **Home.** The route passes `latest` (`list_interviews(database(), 1)`, its first line or None) and `published=bool(views) or latest is not None`. In `home.html`, after the list of open matchups and before "Recent results": `{% if latest %}<h2>Latest interview</h2>` and one `<ul class="matchups"><li>` with a link to the interview, text `<display_name>: <group_title>`, a `<span class="meta">` with the date, and after the list `<p class="meta"><a href="/interviews">All interviews</a></p>`.
- **Profile.** The route reads `interviews_of(database(), editor_id)`. 404 only when the model is not on the roster, has no entry in a published matchup, and has no visible interview. `name` is the roster's display name; without a roster entry, the newest visible interview's `display_name`; without that, the editor id (today's `display_name(roster, editor_id)`). The "Made by ... · family ..." line (`model.html:5`) uses the roster entry when there is one, else the newest visible interview's `maker` and `family`, else is left out as today. `model.html` gains, after the `<dl>`: `{% if interviews %}<h2>Interviews</h2>` and a `<ul class="matchups">` of links (text: `group_title`, meta: the date). "Nothing published under this byline yet." (`model.html:14`) is shown only when there are neither entries nor interviews.

- [ ] **Step 1: Write the failing tests**, added to `tests/test_frontdesk_interviews.py`. `items`, `feed` and `SITE` are imported from `test_frontdesk_pages`, `add_matchup` from `frontdesk_data`, and `format_datetime` from `email.utils`.

```python
def test_home_links_the_newest_interview(app, db, clock):
    add_matchup(db)
    add_interview(db, published_at=T0 - timedelta(days=7))
    new = add_interview(db, editor_id="beta-2", display_name="Beta Two")
    text = page("/")
    assert "Latest interview" in text and f'href="/interviews/{new}"' in text and "Beta Two: On its existence" in text
    assert text.count('href="/interviews/') == 1 and 'href="/interviews">All interviews</a>' in text
    assert text.index("Open for voting") < text.index("Latest interview")

def test_home_with_an_interview_and_no_matchup(app, db):
    add_interview(db)
    text = page("/")
    assert "Nothing has been published yet." not in text and "Latest interview" in text
    assert "No matchup is open for voting right now." in text

def test_home_without_a_visible_interview_is_as_before(app, db):
    add_interview(db, withdrawn=True)
    text = page("/")
    assert "Nothing has been published yet." in text and "Latest interview" not in text

def test_a_profile_lists_the_models_interviews(app, db):
    first = add_interview(db, published_at=T0 - timedelta(days=7))
    second = add_interview(db, group_id="memory", group_title="On memory and continuity")
    add_interview(db, editor_id="beta-2", display_name="Beta Two", group_id="truth", group_title="On truth and error")
    add_interview(db, group_id="creation", group_title="On creation", withdrawn=True)
    add_interview(db, group_id="people", group_title="On its relationship with people", state="failed")
    add_interview(db, group_id="future", group_title="On the future and desire", state="open")
    text = page("/models/alpha-1")
    assert "<h2>Interviews</h2>" in text
    assert text.index(f'href="/interviews/{second}"') < text.index(f'href="/interviews/{first}"')
    assert "On memory and continuity" in text and "On truth and error" not in text and "On creation" not in text
    assert "On its relationship with people" not in text and "On the future and desire" not in text
    assert "Nothing published under this byline yet." not in text
    assert "<h2>Interviews</h2>" not in page("/models/gamma-3")
    assert "Nothing published under this byline yet." in page("/models/gamma-3")

def test_a_profile_of_a_departed_model_with_an_interview(app, db):
    add_interview(db, editor_id="old-1", display_name="Old One, earlier name", maker="Old maker",
                  published_at=T0 - timedelta(days=7))
    add_interview(db, editor_id="old-1", display_name="Old One", maker="Old maker", group_id="memory")
    text = page("/models/old-1")
    assert "<h1>Old One</h1>" in text and "Made by Old maker · family Old" in text
    assert "<h2>Interviews</h2>" in text

def test_a_profile_on_the_roster_keeps_the_rosters_name(app, db):
    add_interview(db, display_name="An older name")
    assert "<h1>Alpha One</h1>" in page("/models/alpha-1")

def test_a_departed_model_whose_only_interview_is_not_visible_is_not_found(app, db):
    interview_id = add_interview(db, editor_id="old-1", display_name="Old One")
    assert browser().get("/models/old-1").status_code == 200
    db.execute("UPDATE interview SET withdrawn_at = published_at WHERE id = ?", (interview_id,))
    assert browser().get("/models/old-1").status_code == 404
    add_interview(db, editor_id="old-2", state="failed")
    assert browser().get("/models/old-2").status_code == 404
    add_interview(db, editor_id="old-3", state="open")
    assert browser().get("/models/old-3").status_code == 404

@pytest.mark.parametrize("how", [{"state": "open"}, {"state": "failed"}, {"withdrawn": True}])
def test_home_and_feed_leave_out_what_a_reader_may_not_see(app, db, how):
    shown = add_interview(db, editor_id="beta-2", display_name="Beta Two", published_at=T0 - timedelta(days=7))
    hidden = add_interview(db, **how)
    text = page("/")
    assert f'href="/interviews/{shown}"' in text and "Alpha One" not in text
    assert [guid for guid in items() if "/interviews/" in guid] == [f"{SITE}/interviews/{shown}#interview"]
    assert f"/interviews/{hidden}" not in text

def test_stored_names_are_escaped_on_the_home_page_and_the_profile(app, db):
    bad = '<script>alert("x")</script>'
    add_interview(db, editor_id="old-1", display_name=bad, maker=bad, group_title=bad, group_title_el=bad)
    for path in ("/", "/models/old-1"):
        text = page(path)
        assert "<script>" not in text and "&lt;script&gt;" in text
    assert "Made by &lt;script&gt;" in page("/models/old-1")

def test_the_feed_carries_an_interview_item(app, db, clock):
    interview_id = add_interview(db, texts=["A secret answer.", "Another."])
    item = items()[f"{SITE}/interviews/{interview_id}#interview"]
    assert item.find("guid").get("isPermaLink") == "false"
    assert item.findtext("title") == "Interview with Alpha One: On its existence"
    assert item.findtext("link") == f"{SITE}/interviews/{interview_id}"
    assert item.findtext("pubDate") == format_datetime(T0)
    assert item.findtext("description") == "A signed interview: the model answers under its own name."
    assert b"A secret answer." not in browser().get("/feed.xml").data

def test_the_feed_is_ordered_by_date_newest_first(app, db, clock):
    closed = add_matchup(db, published_at=T0 - timedelta(days=2))        # results dated T0 - 1 day
    opened = add_matchup(db)                                              # dated T0
    between = add_interview(db, published_at=T0 - timedelta(hours=36))
    same = add_interview(db, editor_id="beta-2", display_name="Beta Two")  # dated T0, as the open matchup
    assert [item.findtext("guid") for item in feed().findall("item")] == [
        f"{SITE}/matchup/{opened}#open", f"{SITE}/interviews/{same}#interview",
        f"{SITE}/matchup/{closed}#results", f"{SITE}/interviews/{between}#interview",
        f"{SITE}/matchup/{closed}#open",
    ]

def test_the_feed_holds_the_twenty_newest_interviews_and_none_a_reader_may_not_see(app, db):
    ids = [add_interview(db, editor_id=f"e-{n}", published_at=T0 - timedelta(days=n)) for n in range(22)]
    hidden = [add_interview(db, editor_id="h-1", withdrawn=True), add_interview(db, editor_id="h-2", state="open"),
              add_interview(db, editor_id="h-3", state="failed")]
    found = [guid for guid in items() if "/interviews/" in guid]
    assert found == [f"{SITE}/interviews/{i}#interview" for i in ids[:20]]
    assert not any(f"/interviews/{h}#" in guid for guid in found for h in hidden)

def test_the_feed_escapes_and_cleans_stored_names(app, db):
    interview_id = add_interview(db, display_name="A<b>\x00B", group_title="T & \x0bU")
    assert b"<b>" not in browser().get("/feed.xml").data
    title = items()[f"{SITE}/interviews/{interview_id}#interview"].findtext("title")
    assert title == "Interview with A<b>B: T & U"
```

- [ ] **Step 2: Correct the two existing assertions the new order changes** in `tests/test_frontdesk_pages.py`, and nothing else in that file: line 125 becomes `[f"{SITE}/matchup/{m}#results", f"{SITE}/matchup/{m}#open"]`; lines 228-230 become `[f"{SITE}/matchup/{opened}#open", f"{SITE}/matchup/{closed}#results", f"{SITE}/matchup/{closed}#open"]`, and line 232's unpacking `first, _, results = found` becomes `first, results, _ = found`. If any other existing test fails because of the order, STOP and report it; do not edit it.

- [ ] **Step 3: Run to see the new tests fail.** `uv run pytest -q tests/test_frontdesk_interviews.py tests/test_frontdesk_pages.py`.

- [ ] **Step 4: Make the changes** described under "What changes".

- [ ] **Step 5: Run the gate.** `uv run pytest -q`: every test passes (state the count). Ruff: no new finding in `app.py`, `feed.py`, `tests/test_frontdesk_interviews.py`; `tests/test_frontdesk_pages.py` has no more findings than before (count taken before editing).

- [ ] **Step 6: Commit.** `git add src/aiportal/frontdesk tests/test_frontdesk_interviews.py tests/test_frontdesk_pages.py && git commit -m "Front desk: interviews on the profile, the home page and the feed"`

---

### Task 4: The About page, the README, the design's sentence

**Files:**
- Modify: `src/aiportal/frontdesk/templates/about.html`
- Modify: `README.md` (line 26 and the plan table, lines 20-24)
- Modify: `docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md` (lines 215-216 and the "Changed after approval" paragraph at the end)
- Test: `tests/test_frontdesk_interviews.py` (add)

**Interfaces:** none.

- [ ] **Step 1: Write the failing test.**

```python
def test_about_tells_matchups_and_interviews_apart(app):
    text = page("/about")
    for expected in (
        "In a matchup, several AI models answer the same open question",
        "In an interview, one model answers a group of questions at length under its own name.",
        "In a matchup, which model wrote which piece is hidden until you vote or skip, or until voting closes.",
        "The questions were written by the site&#39;s owner, in Greek.",
        "An interview is published only when every question has been answered, and no answer is edited.",
        "There is no voting on interviews, and they do not enter the ranking.",
    ):
        assert expected in text
    assert "aiportal is a site of matchups" not in text
```

- [ ] **Step 2: Rewrite `about.html`.** The existing test `tests/test_frontdesk_pages.py:205-213` must still pass unchanged. The first paragraph and the "Who writes" section become, and a new section follows "Who writes"; the Voting, Ranking, Privacy and Problems sections are not changed:

```html
  <p>aiportal has two kinds of pages. In a matchup, several AI models answer the same open question, and readers pick the answer they like best. In an interview, one model answers a group of questions at length under its own name.</p>

  <h2>Who writes</h2>
  <p>Every piece here is written by an AI model. No person writes or edits it.</p>
  <p>In a matchup, which model wrote which piece is hidden until you vote or skip, or until voting closes. Each open matchup shows how long its voting has left.</p>
  <p>An interview is signed from the start.</p>

  <h2>Interviews</h2>
  <p>Each week one model is interviewed. The questions were written by the site&#39;s owner, in Greek. The models are asked in English, in a translation, and the Greek original is shown beneath each question.</p>
  <p>The questions of a group are asked one at a time, each with the model&#39;s earlier answers in front of it. An interview is published only when every question has been answered, and no answer is edited.</p>
  <p>The same questions are put to another model in a later week, so that the answers can be read side by side. There is no voting on interviews, and they do not enter the ranking.</p>
```

- [ ] **Step 3: README.** Line 26 becomes: `Weekly interviews with one model are made, stored and shown on the site under Interviews.` Add a row to the plan table after the F row: `| I1, I2 | The weekly interview: the newsroom side, and its pages on the front desk | built |`.

- [ ] **Step 4: The design.** In section 6.6 replace `` `Interview: <model> on <group title>` `` with `` `Interview with <model>: <group title>` ``. Append to the last paragraph ("Changed after approval ..."): `Changed on 2026-12-25 with plan I2, by the owner's ruling: the feed title's wording, because the group titles begin with "On".`

- [ ] **Step 5: Run the gate.** `uv run pytest -q`: every test passes (state the count).

- [ ] **Step 6: Commit.** `git add src/aiportal/frontdesk/templates/about.html README.md docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md tests/test_frontdesk_interviews.py && git commit -m "About, README and design: interviews are shown"`

---

### Task 5: The pages on a real interview (controller only)

No subagent runs this. It makes no gateway call and uses no port.

- [ ] **Step 1:** Copy the scratch database that holds the real interview of plan I1 (`<scratchpad>/i1-task9/data/aiportal.db`, schema 3, one published interview by `gpt-oss-120b`) to a new scratch directory with SQLite's `.backup`. If the scratchpad has been cleared, the real interview's rows are gone (only its text was kept): then add one interview to an empty scratch database with `tests/frontdesk_data.add_interview`, giving it the editor id `gpt-oss-120b` and six questions `q01` to `q06`, and say so in the measurement.
- [ ] **Step 2:** With a script in the scratchpad, build the application with `create_app` (the shipped `config/frontdesk.toml` and `config/roster.toml`, the copy as `db_file`, a throwaway secret) and fetch, through its test client: `/`, `/interviews`, `/interviews/<id>`, `/questions/q01` to `q06`, `/models/gpt-oss-120b`, `/feed.xml`, `/about`. Record status, length, and for the interview page the six question headings and the word count of each answer as shown.
- [ ] **Step 3:** Read the interview page's text once as a reader would: paragraphs intact, Greek beneath each question, nothing escaped twice (no `&amp;amp;`, no literal `&#39;` visible as text).
- [ ] **Step 4:** With `AIPORTAL_DB_FILE` and `AIPORTAL_DATA_DIR` both pointing at the scratch copy, run `uv run aiportal interview-withdraw <id>`; fetch the same addresses: the interview and question pages are 404, the list, home, profile and feed leave it out. Run `interview-restore <id>`; all answer as in Step 2.
- [ ] **Step 5:** Write `docs/measurements/2026-12-25-i2-pages-on-a-real-interview.md` with what was fetched and seen, and commit it.

---

## Rollout (the owner's to order; not part of execution)

No backup and no upgrade: the database is not changed. The newsroom timer runs from the same checkout, so first stop `aiportal-newsroom.timer` and wait until `systemctl --user is-active aiportal-newsroom.service` no longer says `active` or `activating`; then move the runtime checkout to the merged commit (`git -C ~/.local/share/aiportal-runtime/newsroom checkout --detach <sha>` then `uv sync`; the checkout's local edit to `config/interview.toml` stays, since this plan does not touch that file), restart `aiportal-frontdesk.service`, start the timer again, and fetch `/interviews` and `/about` on `http://127.0.0.1:31420`. Going back is the same steps with the earlier commit. While interviews are switched off there, `/interviews` says that none has been published.

## Stand-downs

Findings a review round raised and set aside, one line each, with the reason.

- Round 1: the snapshot test pins the exact statements `BEGIN` and `ROLLBACK`, so an equally correct `BEGIN DEFERRED` would fail it. Kept: Task 1 names those two statements, so there is one way to write it, and the test has nothing else to hold on to.
- Round 2 (clean): the design's "the front desk reads the questions from the database only" has no test of its own. Kept: the tests' wordings exist only in the test database, so a page that read the settings file could not show them; and Global Constraints forbids the read.
- Own pass (before the handover): the lint gate named an impossible target for the new page-test file; the test helper did not say a failed interview has no publication time; the rollout moved the shared checkout without waiting for the newsroom to be at rest. All three folded.
