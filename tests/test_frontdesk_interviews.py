"""The front desk's interview pages: the list, one interview, one question."""

import re
from datetime import timedelta
from email.utils import format_datetime

import pytest
from frontdesk_app import (
    BANNER,
    NOT_FOUND,
    SITE,
    browser,
    feed,
    items,
    page,
    remove_database,
    text_of,
)
from frontdesk_data import QUESTIONS, T0, add_interview, add_matchup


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
    assert '<p><span id="a1-0">First paragraph.</span></p>' in text
    assert '<p><span id="a1-1">Second paragraph.</span></p>' in text
    assert '<p><span id="a2-0">The other answer.</span></p>' in text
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


def unanswer(db, interview_id, position):
    """No interview is published so: the schema only allows it."""
    db.execute("UPDATE interview_answer SET text = NULL, accepted_at = NULL WHERE interview_id = ? AND position = ?",
               (interview_id, position))


@pytest.mark.parametrize("prefix", ["", "/el"])
def test_an_answer_without_a_text_is_left_out(app, db, prefix):
    mine = add_interview(db)
    other = add_interview(db, editor_id="beta-2", display_name="Beta Two", published_at=T0 - timedelta(days=1))
    unanswer(db, mine, 1)
    text = page(f"{prefix}/interviews/{mine}")
    assert '<span id="a2-0">Answer 2 by alpha-1.</span>' in text and 'id="a1-0"' not in text
    assert "/questions/q01" not in text and "2. " in text
    text = page(f"{prefix}/questions/q01")
    assert "Answer 1 by beta-2." in text and f"/interviews/{mine}" not in text
    unanswer(db, other, 1)
    assert browser().get(f"{prefix}/questions/q01").status_code == 404
    assert "Answer 2 by beta-2." in page(f"{prefix}/questions/q02")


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
        assert response.status_code == 200
        assert "Set-Cookie" not in response.headers and response.headers["Cache-Control"] == "no-store"
        body = text_of(response)
        assert BANNER in body
        assert "<form" not in body and not re.search(r"<script\b(?![^>]*\bsrc=)", body)

@pytest.mark.parametrize("path", ["/interviews", "/interviews/1", "/questions/q01"])
def test_a_missing_database_says_the_records_cannot_be_read(app, db, path):
    remove_database(db)
    response = browser().get(path)
    assert response.status_code == 503 and "The site cannot read its records right now." in text_of(response)

def test_home_links_the_newest_interview(app, db, clock):
    add_matchup(db)
    add_matchup(db, published_at=T0 - timedelta(days=2))
    add_interview(db, published_at=T0 - timedelta(days=7))
    new = add_interview(db, editor_id="beta-2", display_name="Beta Two")
    text = page("/")
    assert "Latest interview" in text and f'href="/interviews/{new}"' in text and "Beta Two: On its existence" in text
    assert text.count('href="/interviews/') == 1 and 'href="/interviews">All interviews</a>' in text
    assert text.index("Open for voting") < text.index("Latest interview") < text.index("Recent results")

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
    add_interview(db, display_name="An older name", maker="Another maker")
    text = page("/models/alpha-1")
    assert "<h1>Alpha One</h1>" in text
    assert "Made by A maker · family Alpha" in text and "Another maker" not in text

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

def test_the_names_of_the_other_models_are_escaped(app, db):
    bad = '<script>alert("x")</script>'
    mine = add_interview(db)
    add_interview(db, editor_id="beta-2", display_name=bad)
    text = page(f"/interviews/{mine}")
    assert "Other models on these questions:" in text
    assert "<script>" not in text and "&lt;script&gt;alert(&#34;x&#34;)&lt;/script&gt;</a>" in text


def test_feed_items_of_one_date_keep_the_order_they_were_built_in(app, db, clock):
    ids = [add_matchup(db) for _ in range(11)]  # one date; ids 9, 10 and 11 sort differently as text
    interview_id = add_interview(db)
    assert [item.findtext("guid") for item in feed().findall("item")] == [
        *[f"{SITE}/matchup/{m}#open" for m in reversed(ids)],
        f"{SITE}/interviews/{interview_id}#interview",
    ]


def test_only_the_english_wording_differs(app, db):
    add_interview(db, published_at=T0 - timedelta(days=7),
                  questions=(("q01", "The old wording?", "Πρώτη ερώτηση;"),))
    add_interview(db, editor_id="beta-2", display_name="Beta Two")
    text = page("/questions/q01")
    assert "Asked as: The old wording?" in text and text.count("Asked as:") == 1


def test_the_other_models_are_separated_and_the_last_has_nothing_after_it(app, db):
    mine = add_interview(db)
    second = add_interview(db, editor_id="beta-2", display_name="Beta Two")
    third = add_interview(db, editor_id="gamma-3", display_name="Gamma Three")
    text = page(f"/interviews/{mine}")
    assert (f'<a href="/interviews/{third}">Gamma Three</a> · <a href="/interviews/{second}">Beta Two</a></p>'
            in text)


def test_a_question_page_splits_an_answer_into_paragraphs(app, db):
    add_interview(db, questions=QUESTIONS[:1], texts=["First paragraph.\n\nSecond paragraph."])
    text = page("/questions/q01")
    assert re.findall(r"<p>(<span>.*?)</p>", text) == ["<span>First paragraph.</span>", "<span>Second paragraph.</span>"]


def test_a_question_page_shows_the_group_and_the_date_of_each_answer(app, db):
    add_interview(db, published_at=T0 - timedelta(days=7))
    add_interview(db, editor_id="beta-2", display_name="Beta Two", group_title="On memory")
    text = page("/questions/q01")
    old, new = (T0 - timedelta(days=7)).date().isoformat(), T0.date().isoformat()
    assert f'<p class="meta">On memory · <time datetime="{new}">{new}</time></p>' in text
    assert f'<p class="meta">On its existence · <time datetime="{old}">{old}</time></p>' in text


@pytest.mark.parametrize("path", ["/", "/arena", "/matchup/1", "/models/alpha-1", "/interviews", "/interviews/1", "/questions/q01"])
def test_control_characters_are_not_sent(app, db, clock, path):
    bad = "A<\x00\x07\x1b\x7f\x85>B\tC"
    add_matchup(db, texts=[bad] * 3, prompt=bad)
    add_interview(db, display_name=bad, group_title=bad, texts=[bad, bad])
    clock.now = T0 + timedelta(hours=24)
    text = browser().get(path).get_data().decode()
    assert "A&lt;&gt;B\tC" in text and not re.search("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", text)


@pytest.mark.parametrize("path", ["/matchup/١", "/matchup/１", "/interviews/١"])
def test_only_the_digits_0_to_9_make_a_number(app, db, path):
    add_matchup(db)
    add_interview(db)
    assert browser().get(path).status_code == 404
    assert browser().post("/matchup/١/react", data={"choice": "1"}).status_code == 404   # with a body: without one 411 comes first
