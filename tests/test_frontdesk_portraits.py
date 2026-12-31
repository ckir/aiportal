"""The portraits on the front desk's pages, and the addresses of their pictures."""

import html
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
    add_painting,
    add_portrait,
    add_translation,
)

from aiportal.frontdesk.app import create_app
from aiportal.frontdesk.texts import text, translated_by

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
    assert '<p><span id="w-0">I am sixty.</span></p>' in text
    assert '<p><span id="w-1">I hold a brass compass.</span></p>' in text
    assert BYLINE in text


def credits_of(page_text):
    """Each small line under the picture, with its tags."""
    [caption] = re.findall(r"<figcaption>(.*?)</figcaption>", page_text, re.DOTALL)
    return re.findall(r'<p class="meta">(.*?)</p>', caption)


REPAINTED = "Repainted by this site out of the model's own words."


@pytest.mark.parametrize(("path", "faces", "painted"), [
    ("/models/alpha-1", ("en", "el"), "en"), ("/el/models/alpha-1", ("en", "el"), "el"),
    ("/el/models/alpha-1", ("en",), "en"), ("/models/alpha-1", (), None), ("/el/models/alpha-1", (), None),
    ("/models/alpha-1", ("el",), None),  # an English page never takes the Greek face
])
def test_the_credit_goes_by_the_picture_shown(app, db, path, faces, painted):
    portrait = add_portrait(db)
    interview = add_interview(db)
    sources = [("translation", add_translation(db, "portrait", portrait, translator="Delta")),
               ("translation", add_translation(db, "interview", interview, translator="Epsilon"))]
    for face in faces:
        add_painting(db, editor_id="alpha-1", language=face, sources=sources if face == "el" else ())
    prefix, language = ("/el", "el") if path.startswith("/el/") else ("", "en")
    shown = page(path)

    said = text("portrait_credit", language, name="Alpha One", painter="flux-2-klein-9b")
    if language == "en":
        assert said == BYLINE and text("repainted", "en") == REPAINTED
    if painted is not None:
        said += " " + text("repainted", language)
        if painted == "el":
            said += " " + translated_by(["Delta", "Epsilon"], "el")
        elif language == "el":
            said += " " + text("face_words_english", "el")
        said += f' <a href="/portraits/{portrait}">{text("plain_portrait", language)}</a>'
    # The description's own translator, where it is read in Greek.
    own = [translated_by(["Delta"], "el")] if language == "el" else []
    assert [html.unescape(one) for one in credits_of(shown)] == [said, *own]

    [picture] = re.findall(r"<img[^>]*>", shown)
    if painted is None:
        assert f'src="/portraits/{portrait}"' in picture and "data-strokes" not in shown and "srcset" not in picture
    else:
        base = f"/paintings/alpha-1/{painted}"
        alt = text("face_alt", language, name="Alpha One")
        # `data-language` is that of the painting, which on a Greek page may be the English one.
        assert (f'<div class="canvas" data-strokes="{prefix}{base}/strokes.json" data-glass'
                f' data-language="{painted}"><img src="{base}/middle.webp"'
                f' srcset="{base}/middle.webp 640w, {base}/large.webp 1120w"'
                f' sizes="(min-width: 50rem) min(86vh, 58vw), 100vw" alt="{alt}" width="640" height="640"'
                ' fetchpriority="high"></div>') in shown


@pytest.mark.parametrize("prefix", ["", "/el"])
@pytest.mark.parametrize("editor_id", ["gone-9", "alpha-1"])
@pytest.mark.parametrize("has", ["nothing", "portrait", "english face"])
def test_a_model_with_or_without_portrait_face_and_roster_entry_has_whole_pages(app, db, prefix, editor_id, has):
    closed_matchup(db, editors=(editor_id, "beta-2"))
    interview = add_interview(db, editor_id=editor_id, display_name="Some Name")
    if has != "nothing":
        add_portrait(db, editor_id=editor_id, display_name="Some Name")
    if has == "english face":
        add_painting(db, editor_id=editor_id)
    for path in (f"/models/{editor_id}", f"/interviews/{interview}", "/interviews", "/questions/q01"):
        shown = page(prefix + path)
        addresses = re.findall(r'<img[^>]* src="([^"]*)"', shown) + re.findall(r'data-strokes="([^"]*)"', shown)
        addresses += re.findall(r'([^\s"]+) \d+w\b', shown)
        expected = {"nothing": 0, "portrait": 1, "english face": 4 if "/models/" in path else 1}[has]
        assert len(addresses) == (0 if path in ("/interviews", "/questions/q01") else expected), path
        assert all(browser().get(address).status_code == 200 for address in addresses)


def test_an_interview_shows_the_small_painting_of_its_model(app, db):
    interview = add_interview(db)
    add_portrait(db)
    add_painting(db, editor_id="alpha-1")
    for prefix, language in (("", "en"), ("/el", "el")):
        alt = text("face_alt", language, name="Alpha One")
        assert re.findall(r"<img[^>]*>", page(f"{prefix}/interviews/{interview}")) == [
            f'<img class="thumb" src="/paintings/alpha-1/en/small.webp" alt="{alt}" width="240" height="240">']


def test_withdrawing_an_interview_takes_the_face_from_the_pages(app, db):
    portrait = add_portrait(db)
    closed_matchup(db)
    interview = add_interview(db)
    add_painting(db, editor_id="alpha-1", sources=[("interview", interview)])
    other = add_interview(db, group_id="memory")
    paths = [prefix + path for prefix in ("", "/el") for path in ("/models/alpha-1", f"/interviews/{other}")]
    assert all("/paintings/" in page(path) for path in paths)
    db.execute("UPDATE interview SET withdrawn_at = published_at WHERE id = ?", (interview,))
    for path in paths:
        shown = page(path)
        assert "/paintings/" not in shown and f'src="/portraits/{portrait}' in shown
        assert REPAINTED not in html.unescape(shown) and text("repainted", "el") not in shown


@pytest.mark.parametrize("prefix", ["", "/el"])
def test_an_open_duel_is_not_on_its_authors_page(app, db, clock, prefix):
    opened = add_matchup(db, prompt="Still open?", texts=["Secret one.", "b", "c"])
    add_translation(db, "duel", opened)
    closed_matchup(db, prompt="Long closed?", texts=["Known one.", "b", "c"])
    shown = page(f"{prefix}/models/alpha-1")
    assert "Known one." in shown and "Long closed?" in shown
    assert "Secret one." not in shown and "Still open?" not in shown and f'id="d{opened}-' not in shown
    clock.now = T0 + timedelta(hours=24)
    shown = page(f"{prefix}/models/alpha-1")
    assert "Secret one." in shown and f'id="d{opened}-0"' in shown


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
    css = browser().get(f"{app.static_url_path}/site.css").get_data(as_text=True)
    narrow, wide = css.split("@media (min-width: 50rem) {")
    assert "grid-area" not in narrow  # there the words run under the picture, in the order of the page
    # There it is as wide as the screen, which its `sizes` says too, and never wider.
    assert "img { display: block; max-width: 100%; height: auto; }" in narrow
    assert ".sitter .portrait img { width: 100%; }" in narrow
    assert ".sitter .canvas, .sitter .plain { margin: 0 calc(-1 * var(--edge)); }" in narrow
    assert "main { flex: 1; width: 100%; max-width: 100rem; margin: 0 auto; padding: 0.6rem var(--edge) 3.5rem; }" in narrow
    wide = wide.split("\n}\n")[0]
    # The width of the picture is the one its `sizes` tells the browser.
    assert "grid-template-columns: minmax(0, min(86vh, 58vw)) minmax(17rem, 1fr);" in wide
    assert ".sitter .canvas, .sitter .plain { grid-area: 1 / 1 / span 3; }" in wide
    for beside in (".sitter:not(.no-portrait) > header { grid-area: 1 / 2;", ".heard { grid-area: 2 / 2;",
                   "figcaption > .meta { grid-area: 3 / 2; }"):
        assert beside in wide


@pytest.mark.parametrize(("prefix", "language"), [("", "en"), ("/el", "el")])
def test_the_place_for_what_the_glass_reads(app, db, prefix, language):
    """Hidden, with its wordings: the script shows and fills it."""
    add_portrait(db)
    assert 'class="heard"' not in page(f"{prefix}/models/alpha-1")  # a plain portrait has no strokes to read
    assert '<div class="plain"><img src="/portraits/' in page(f"{prefix}/models/alpha-1")
    add_painting(db, editor_id="alpha-1")
    shown = page(f"{prefix}/models/alpha-1")

    def said(name):
        return html.escape(text(name, language))

    [figure] = re.findall(r'<figure class="portrait">(.*?)</figure>', shown, re.DOTALL)
    [heard] = re.findall(r'<div class="canvas"[^>]*><img [^>]*></div>\s*(<div class="heard".*?</a>\s*</div>)', figure,
                         re.DOTALL)
    assert re.sub(r">\s+<", "><", heard) == (
        f'<div class="heard" hidden data-label="{said("glass_label")}" data-handle="{said("glass_handle")}">'
        f'<p class="hint"><span class="by-mouse">{said("glass_hint_mouse")}</span>'
        f'<span class="by-touch">{said("glass_hint_touch")}</span></p>'
        '<div aria-live="polite" aria-atomic="true"><blockquote></blockquote>'
        '<p class="beneath" lang="en" hidden></p><p class="from"></p></div>'
        f'<a class="open" href="">{said("open_sentence")}</a></div>')


@pytest.mark.parametrize("prefix", ["", "/el"])
def test_a_model_without_any_picture_leaves_no_place_for_one(app, prefix):
    shown = page(f"{prefix}/models/alpha-1")
    assert '<section class="sitter no-portrait">' in shown
    for mark in ("<figure", "<img", "canvas", "heard", "data-glass"):
        assert mark not in shown.split("<main>")[1], mark
