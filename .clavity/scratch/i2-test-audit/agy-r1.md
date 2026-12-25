# Test Audit: Plan I2 (Interviews Shown on the Front Desk)

Repository: `/home/user/Development/Python/aiportal`
Branch: `i2-interview-pages`
Range audited: `8c51264..4a8891d` (`HEAD` is `0d96f90`, which adds the capstone ledger only)
Mode: Review-only (no tests run, no mutations run; all findings are `reasoned`)

## Seat-by-Seat Analysis

### Mechanism Gamer
Two gaps meet the severity floor, both on `/questions/<question_id>`:

1. **Missing metadata assertion (`I2-TA-04`, `src/aiportal/frontdesk/templates/question.html:11`)**: `question.html` renders `<p class="meta">{{ answer.line.group_title }} · <time datetime="{{ date }}">{{ date }}</time></p>` beneath each model link, but none of `test_a_question_page`, `test_an_answer_asked_with_another_wording_shows_it`, or `test_only_the_greek_wording_differs` asserts either `group_title` or `<time datetime=...` on `/questions/q01`. Deleting line 11 leaves the suite green.
2. **No multi-paragraph assertion (`I2-TA-03`, `src/aiportal/frontdesk/templates/question.html:17`)**: `question.html` splits paragraphs with `answer.text | paragraphs`, whereas `test_a_question_page` only inserts single-paragraph defaults (`"Answer 1 by beta-2."`, `"Answer 1 by alpha-1."`) and checks substring membership. Replacing line 17 with `<p>{{ answer.text }}</p>` leaves the suite green. By contrast, `interview.html:14` IS pinned by `test_an_interview_page` (lines 37 and 46).

Note on `test_only_the_greek_wording_differs` (`tests/test_frontdesk_interviews.py:96-99`): it asserts only `count("Asked as:") == 1`, not that `"Αλλιώς;"` appears, but deleting `question.html:14` IS caught by `test_an_answer_asked_with_another_wording_shows_it` (line 93). The real flaw in the rewording tests is the missing English-only case, logged under Literal Implementer (`I2-TA-01`).

### Boundary Smuggler
no new findings

- Request inputs on `/interviews/<id>` and `/questions/<id>` are parameterized in SQL and tested for `0`, `999`, `2**63`, `-1`, `abc`, `q99`, `%00`, SQL injection, `<script>`, length 300, and lone surrogate `%ED%A0%80` (`tests/test_frontdesk_interviews.py:101-110`).
- HTML escaping is exercised across `/interviews`, `/interviews/<id>`, `/questions/q01`, `/`, and `/models/old-1`, including `answer.text` (`&` and `"` explicitly) and `other.display_name` (`tests/test_frontdesk_interviews.py:112-120, 207-213, 263-269`).
- Feed XML cleaning (`\x00`, `\x0b`, `<b>`, `&`) and exclusion of answer text are tested (`tests/test_frontdesk_interviews.py:223, 244-248`).

### State Corruptor
no new findings

- `load_interview` runs `BEGIN`, executes all three `SELECT`s, and ends with `ROLLBACK`, leaving `db.in_transaction` false for both hit and miss paths (`tests/test_frontdesk_interview_store.py:60-70`).
- Withdrawing and restoring an interview is reflected on the next request (`tests/test_frontdesk_interviews.py:68-75`).
- Snapshot removal is already listed in the accepted-boundaries ledger as pinned by a mutant.

### Protocol Pedant
no new findings

- Feed `guid`, `isPermaLink="false"`, `title`, `link`, `pubDate` (RFC 2822), `description`, date order, tie order, `feed.INTERVIEWS` cap (20 of 22), and visibility exclusion are all pinned (`tests/test_frontdesk_interviews.py:215-248, 272-278`).
- `Set-Cookie` absence, `Cache-Control: no-store`, banner presence, absence of `<form>` and `<script>`, and `404`/`503` status codes with body messages are all asserted for the three new routes (`tests/test_frontdesk_interviews.py:58-66, 101-110, 122-135`).
- `Content-Type` on `/feed.xml` is shared with existing matchup feed code in `tests/test_frontdesk_pages.py`, which was not read in full (see Open Question 4).

### Literal Implementer
Two conditional branches are never distinguished/reached:

1. **English-only rewording comparison (`I2-TA-01`, `src/aiportal/frontdesk/app.py:340`)**: `answers=[(answer, (answer.question, answer.question_el) != wording) for answer in answers]`. `test_an_answer_asked_with_another_wording_shows_it` changes both English and Greek; `test_only_the_greek_wording_differs` changes only Greek. No test changes only English while keeping Greek equal, so mutating line 340 to `answer.question_el != wording[1]` leaves the suite green.
2. **Multi-model separator arm (`I2-TA-02`, `src/aiportal/frontdesk/templates/interview.html:19`)**: `{% if not loop.last %} · {% endif %}`. Every test rendering `/interviews/<id>` has either zero or one `other` interview (`test_an_interview_alone_on_its_group_has_no_foot` has 0; `test_an_interview_page` has 1), so `not loop.last` is never true. Dropping `{% if not loop.last %}` (leaving a trailing ` · `) or removing ` · ` inside it leaves the suite green.

## Set Aside Below the Floor

1. `src/aiportal/frontdesk/templates/model.html:21` (`<span class="meta"><time datetime="{{ date }}">{{ date }}</time></span>`): no test asserts the publication date next to each interview title on `/models/<editor_id>`.
2. `tests/test_frontdesk_interviews.py:174-180` (`test_a_profile_of_a_departed_model_with_an_interview`): both rows share `maker="Old maker"` and `family="Old"`, so using `lines[-1]` instead of `lines[0]` for `editor` on `src/aiportal/frontdesk/app.py:306` (while keeping `newest` for `name` on line 305) would stay green.

## Open Questions

1. **Thinnest coverage**: Your guess is wrong about empty-Greek conditional arms because none exist — `interview.html:8`, `interview.html:12`, and `question.html:6` render the Greek `<p>` unconditionally, and `question.html:14` is gated only by `{% if reworded %}`. The profile's `{% if not entries and not interviews %}` is already exercised for `(entries=False, interviews=True)` and `(entries=False, interviews=False)` at `tests/test_frontdesk_interviews.py:170-172`. The thinnest area is actually `/questions/<question_id>` (`app.py:340`, `question.html:11`, `question.html:17`), plus `interview.html:19`'s `not loop.last` arm.
2. **Is one-line mutation the right probe?**: It is good for SQL predicates, ordering, limits, and template conditionals, but weak for whole-surface omissions (e.g. a future route that queries `interview` directly instead of calling `interview_store.py`, or a template rewrite that drops an optional field/metadata line that tests never asserted). Combining mutants with a minimal route/template contract test catches those.
3. **Tests to delete or rewrite**: I would not delete any, but I would strengthen `test_only_the_greek_wording_differs` (`tests/test_frontdesk_interviews.py:96-99`) to assert `"Αλλιώς;"` appears on the page (not just `count("Asked as:") == 1`), and add the sibling English-only case.
4. **What I did not read**: I did not read the unchanged lines of `tests/test_frontdesk_pages.py` (only its diff in `8c51264..4a8891d`), nor the non-route code in `src/aiportal/frontdesk/store.py`, `config.py`, `server.py`, or `identity.py`, nor `src/aiportal/db.py`. I therefore cannot confirm whether `Content-Type` on `/feed.xml` or the `(entries=True, interviews=False)` arm of `model.html:26` is covered in `tests/test_frontdesk_pages.py`.

## Findings JSON

```json
[
  {
    "seat": "Literal Implementer",
    "id": "I2-TA-01",
    "file": "src/aiportal/frontdesk/app.py",
    "line": 340,
    "quoted_line": "            answers=[(answer, (answer.question, answer.question_el) != wording) for answer in answers],",
    "claim-type": "defect",
    "evidence": "reasoned",
    "missing_test": "test_only_the_english_wording_differs: add an older interview whose q01 has a different English wording and the same Greek wording as a newer interview, and assert /questions/q01 contains 'Asked as: <older English>' with count('Asked as:') == 1.",
    "severity": "medium",
    "detail": "Mutating line 340 to check only answer.question_el != wording[1] stays green because the existing tests change either both languages or only Greek."
  },
  {
    "seat": "Literal Implementer",
    "id": "I2-TA-02",
    "file": "src/aiportal/frontdesk/templates/interview.html",
    "line": 19,
    "quoted_line": "    <p class=\"meta\">Other models on these questions: {% for other in view.others %}<a href=\"{{ url_for('interview', interview_id=other.id) }}\">{{ other.display_name }}</a>{% if not loop.last %} · {% endif %}{% endfor %}</p>",
    "claim-type": "defect",
    "evidence": "reasoned",
    "missing_test": "test_other_models_are_separated_without_a_trailing_dot: add three visible interviews on the same group and assert /interviews/<mine> renders the two other links separated by ' · ' with no trailing ' · ' before </p>.",
    "severity": "low",
    "detail": "Dropping {% if not loop.last %} (leaving a trailing ' · ') or removing ' · ' stays green because no test renders /interviews/<id> with two or more other models."
  },
  {
    "seat": "Mechanism Gamer",
    "id": "I2-TA-03",
    "file": "src/aiportal/frontdesk/templates/question.html",
    "line": 17,
    "quoted_line": "        {% for paragraph in answer.text | paragraphs %}<p>{{ paragraph }}</p>{% endfor %}",
    "claim-type": "defect",
    "evidence": "reasoned",
    "missing_test": "test_a_question_page_splits_answer_paragraphs: add an interview whose q01 answer contains a blank line ('First paragraph.\\n\\nSecond paragraph.') and assert /questions/q01 contains '<p>First paragraph.</p>' and '<p>Second paragraph.</p>'.",
    "severity": "low",
    "detail": "Replacing the paragraphs filter loop with '<p>{{ answer.text }}</p>' stays green because all /questions/q01 tests use single-paragraph answers and substring checks."
  },
  {
    "seat": "Mechanism Gamer",
    "id": "I2-TA-04",
    "file": "src/aiportal/frontdesk/templates/question.html",
    "line": 11,
    "quoted_line": "      <p class=\"meta\">{{ answer.line.group_title }} · <time datetime=\"{{ date }}\">{{ date }}</time></p>",
    "claim-type": "defect",
    "evidence": "reasoned",
    "missing_test": "test_a_question_page_shows_each_answers_group_and_date: assert /questions/q01 includes each answer's group_title and '<time datetime=\"2026-12-18\">2026-12-18</time>' (and 2026-12-25).",
    "severity": "low",
    "detail": "Deleting line 11 from question.html stays green because no /questions/q01 test asserts the group title or publication date metadata."
  }
]
```

[VERIFIED: .clavity/seams/i2-test-audit.md, tests/test_frontdesk_interview_store.py, tests/test_frontdesk_interviews.py, tests/frontdesk_data.py, tests/test_frontdesk_pages.py (diff 8c51264..4a8891d), src/aiportal/frontdesk/interview_store.py, src/aiportal/frontdesk/feed.py, src/aiportal/frontdesk/app.py, src/aiportal/frontdesk/templates/interviews.html, src/aiportal/frontdesk/templates/interview.html, src/aiportal/frontdesk/templates/question.html, src/aiportal/frontdesk/templates/home.html, src/aiportal/frontdesk/templates/model.html, src/aiportal/frontdesk/templates/about.html, src/aiportal/frontdesk/templates/base.html]
