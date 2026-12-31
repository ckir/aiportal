"""The portraits on the front desk's pages, and the addresses of their pictures."""

import re
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from frontdesk_app import (
    CONFIG,
    NOT_FOUND,
    OPERATOR,
    SECRET,
    browser,
    page,
    text_of,
    view_and_react,
)
from frontdesk_data import (
    FULL_PICTURE,
    SMALL_PICTURE,
    T0,
    add_interview,
    add_matchup,
    add_portrait,
)

from aiportal.frontdesk.app import create_app
from aiportal.frontdesk.texts import text

ALT = 'alt="Alpha One as a human, painted by flux-2-klein-9b"'
BYLINE = "Described by Alpha One. Painted by flux-2-klein-9b, another AI."
AUTHORS = (("alpha-1", "Alpha One"), ("beta-2", "Beta Two"), ("gamma-3", "Gamma Three"))


def closed_matchup(db, **more):
    return add_matchup(db, published_at=T0 - timedelta(days=2), **more)


def withdraw(db, portrait_id):
    db.execute("UPDATE portrait SET state = 'withdrawn' WHERE id = ?", (portrait_id,))


def test_the_models_page_shows_portrait_words_and_makers(app, db):
    portrait_id = add_portrait(db, words="I am sixty.\n\nI hold a brass compass.")
    text = page("/models/alpha-1")
    assert f'<img src="/portraits/{portrait_id}" {ALT} width="1024" height="1024">' in text
    assert "<p>I am sixty.</p>" in text and "<p>I hold a brass compass.</p>" in text
    assert BYLINE in text


def test_a_page_without_a_portrait_is_as_before(app, db):
    closed_matchup(db)
    interview_id = add_interview(db)
    add_portrait(db, state="withdrawn")
    for path in ("/models/alpha-1", "/models", f"/interviews/{interview_id}"):
        text = page(path)
        assert "<img" not in text and "<figure" not in text and "Described by" not in text


@pytest.mark.parametrize("state", ["words", "replaced", "withdrawn"])
def test_only_a_public_portrait_is_on_a_page(app, db, state):
    closed_matchup(db)
    interview_id = add_interview(db)
    add_portrait(db, state=state, words="I am sixty. Nobody may read this yet.")
    add_portrait(db, state=state, editor_id="gone-9", display_name="Gone Nine")
    for path in ("/models/alpha-1", "/models", f"/interviews/{interview_id}", "/"):
        text = page(path)
        assert "Nobody may read" not in text and "<img" not in text and "Described by" not in text
        assert "Gone Nine" not in text
    assert browser().get("/models/gone-9").status_code == 404
    add_portrait(db, editor_id="gone-9", display_name="Gone Nine")
    assert "Gone Nine" in page("/models/gone-9")  # so that the absences above mean something


def test_the_small_picture_is_on_the_list_and_the_interview(app, db):
    closed_matchup(db)
    interview_id = add_interview(db)
    portrait_id = add_portrait(db)
    image = f'<img class="thumb" src="/portraits/{portrait_id}/small" {ALT} width="192" height="192">'
    for path in ("/models", f"/interviews/{interview_id}"):
        text = page(path)
        assert image in text and text.count("<img") == 1


def test_a_portrait_adds_no_model_to_the_list(app, db):
    closed_matchup(db, editors=("beta-2", "gamma-3"))
    add_portrait(db)
    text = page("/models")
    assert "Beta Two" in text and "Alpha One" not in text and "<img" not in text


def test_a_matchup_shows_portraits_only_with_its_authors_and_the_arena_and_the_feed_none(app, db):
    closed = closed_matchup(db)
    opened = add_matchup(db)
    for editor_id, name in AUTHORS:
        add_portrait(db, editor_id=editor_id, display_name=name)

    def none_in(path, client=None):
        text = page(path, client)
        assert "<img" not in text and "/portraits/" not in text

    assert "/portraits/" in page("/models/alpha-1")  # so that the absences below mean something
    def all_in(path, client=None):
        text = page(path, client)
        assert text.count("<img") == text.count('src="/portraits/') == 3

    for path in ("/arena", "/", "/feed.xml", f"/matchup/{opened}"):
        none_in(path)
    all_in(f"/matchup/{closed}")
    voter = browser()
    assert view_and_react(voter, opened).status_code == 303
    assert "Alpha One" in page(f"/matchup/{opened}", voter)  # voted: the authors are shown
    all_in(f"/matchup/{opened}", voter)
    for path in ("/arena", "/", "/feed.xml"):
        none_in(path, voter)


@pytest.mark.parametrize("end, picture", [("", FULL_PICTURE), ("/small", SMALL_PICTURE)])
def test_a_picture_is_served(app, db, end, picture):
    response = browser().get(f"/portraits/{add_portrait(db)}{end}")
    assert response.status_code == 200 and response.data == picture
    assert response.headers["Content-Type"] == "image/jpeg"
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "Set-Cookie" not in response.headers


def not_found(portrait_id):
    for end in ("", "/small"):
        response = browser().get(f"/portraits/{portrait_id}{end}")
        assert response.status_code == 404 and NOT_FOUND in text_of(response)


@pytest.mark.parametrize("which", ["withdrawn", "replaced", "words", 0, 2**63, "x"])
def test_only_a_public_portraits_pictures_are_served(app, db, which):
    if which in ("withdrawn", "replaced", "words"):
        which = add_portrait(db, state=which)
    else:
        add_portrait(db)
    not_found(which)
    shown = add_portrait(db, editor_id="beta-2", display_name="Beta Two")
    assert browser().get(f"/portraits/{shown}").status_code == 200
    withdraw(db, shown)
    not_found(shown)


def test_pictures_are_not_counted(db, tmp_path, clock, roster):
    counted = []
    client = create_app(db_file=tmp_path / "a.db", config=CONFIG, roster=roster, secret=SECRET, clock=clock,
                        timezone=ZoneInfo("Europe/Athens"), operator=OPERATOR,
                        count_page=counted.append).test_client()
    portrait_id = add_portrait(db)
    for end in ("", "/small"):
        assert client.get(f"/portraits/{portrait_id}{end}").status_code == 200
    assert counted == []
    assert client.get("/about").status_code == 200 and counted == ["about"]  # the counting does run


def test_a_retired_model_keeps_page_name_and_portrait(app, db):
    mine = add_portrait(db, editor_id="old-1", display_name="Old One", maker="Old maker")
    text = page("/models/old-1")
    assert "<h1>Old One</h1>" in text and "Made by Old maker · family Old" in text
    assert f'src="/portraits/{mine}"' in text
    matchup_id = closed_matchup(db, editors=("old-1", "beta-2"))
    assert '<a href="/models/old-1">Old One</a>' in page(f"/matchup/{matchup_id}")
    alone = add_portrait(db, editor_id="old-2", display_name="Old Two")
    assert browser().get("/models/old-2").status_code == 200
    withdraw(db, alone)
    assert browser().get("/models/old-2").status_code == 404


def test_an_interviews_name_goes_before_a_portraits(app, db):
    add_portrait(db, editor_id="old-1", display_name="Portrait Name", maker="Portrait maker")
    add_interview(db, editor_id="old-1", display_name="Interview Name", maker="Interview maker")
    matchup_id = closed_matchup(db, editors=("old-1", "beta-2"))
    for path in ("/models/old-1", "/models", f"/matchup/{matchup_id}", "/", "/feed.xml"):
        text = page(path)
        assert "Interview Name" in text and "Portrait Name" not in text
    assert "Made by Interview maker" in page("/models/old-1")


def test_stored_text_is_escaped(app, db):
    bad = '<script>alert("x")</script>'
    # Off the roster and never interviewed: the portrait's stored name is the one shown.
    add_portrait(db, editor_id="old-1", display_name=bad, maker=bad, words=bad + " & more\x07", painter=bad)
    matchup_id = closed_matchup(db, editors=("old-1", "beta-2"))
    for path in ("/models/old-1", "/models", "/", "/feed.xml", f"/matchup/{matchup_id}"):
        text = page(path)
        assert "<script>" not in text and "&lt;script&gt;" in text and "\x07" not in text
    text = page("/models/old-1")
    assert "&lt;script&gt;alert(&#34;x&#34;)&lt;/script&gt; &amp; more" in text
    assert 'alt="&lt;script&gt;alert(&#34;x&#34;)&lt;/script&gt; as a human, painted by &lt;script&gt;' in text


def test_the_about_page_tells_how_portraits_are_made(app):
    text = page("/about")
    assert text.index("<h2>Interviews</h2>") < text.index("<h2>Portraits</h2>") < text.index("<h2>Voting</h2>")
    assert ("<p>Each model was asked who it would be as a human being. The words beside a portrait are its answer,"
            " unedited. The picture was painted from those words by another AI, an image model, which is named"
            " under it.</p>") in text
    assert ("<p>The people are imaginary. Portraits are made and shown without anyone looking at them first; one"
            " that turns out badly is taken down afterwards.</p>") in text


def test_a_withdrawn_portrait_takes_a_retired_models_name_and_maker_away(app, db):
    mine = add_portrait(db, editor_id="old-1", display_name="Quillon Vane", maker="Harrowgate Works")
    matchup_id = closed_matchup(db, editors=("old-1", "beta-2"))
    paths = (f"/matchup/{matchup_id}", "/", "/models", "/feed.xml")
    for path in paths:
        assert "Quillon Vane" in page(path), path
    assert "Harrowgate Works" in page("/models/old-1")  # so that its absence below means something
    withdraw(db, mine)
    for path in (*paths, "/models/old-1"):
        text = page(path)
        assert "Quillon Vane" not in text and "Harrowgate Works" not in text, path


def test_the_small_picture_stands_beside_the_interviews_heading(app, db):
    interview_id = add_interview(db)
    portrait_id = add_portrait(db)
    text = page(f"/interviews/{interview_id}")
    heading = re.search(r"<h1>.*?</h1>", text, re.DOTALL).group()
    assert "<img" not in heading and "Alpha One</a>" in heading
    image = rf'<img class="thumb" src="/portraits/{portrait_id}/small"[^>]*>'
    assert re.search(rf'<div class="heading">\s*{image}\s*<h1>', text)


def test_the_text_for_a_picture_is_written_once():
    said = text("portrait_alt", "en", model="Page Name", painter="some-painter")
    assert said == "Page Name as a human, painted by some-painter"
    templates = Path(__file__).parents[1] / "src" / "aiportal" / "frontdesk" / "templates"
    assert not [path.name for path in templates.glob("*.html") if "as a human, painted by" in path.read_text()]


def test_on_a_wide_screen_the_words_stand_beside_the_picture(app):
    css = browser().get("/static/site.css").get_data(as_text=True)
    narrow, wide = css.split("@media (min-width: 45rem)")
    assert ".portrait { margin: 1rem 0; }" in narrow  # the figure itself has no limit: the words run under
    assert ".portrait img { display: block; width: 100%; max-width: 24rem; height: auto; }" in narrow
    assert ".portrait { display: grid; grid-template-columns: minmax(0, 24rem) minmax(0, 1fr);" in wide
