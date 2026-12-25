"""The front desk's interview pages: the list, one interview, one question."""

from datetime import timedelta

import pytest
from frontdesk_data import T0, add_interview
from test_frontdesk_matchup import (
    BANNER,
    NOT_FOUND,
    app,
    browser,
    clock,
    db,
    remove_database,
    text_of,
)
from test_frontdesk_pages import page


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
