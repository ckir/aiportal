import html
import re
import xml.etree.ElementTree as ET
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from flask import template_rendered
from frontdesk_app import (
    BANNER,
    CONFIG,
    COOKIE,
    NOT_FOUND,
    OPERATOR,
    SECRET,
    SITE,
    browser,
    feed,
    items,
    page,
    remove_database,
    text_lines,
    text_of,
    view_and_react,
)
from frontdesk_data import (
    T0,
    add_interview,
    add_matchup,
    add_painting,
    add_portrait,
    add_translation,
    add_votes,
    entry_ids,
)

from aiportal.brushwork import WAY
from aiportal.db import open_db, open_db_frontdesk, to_db, transaction
from aiportal.erasure import erase
from aiportal.frontdesk import face_store, pages
from aiportal.frontdesk import feed as rss
from aiportal.frontdesk.app import create_app
from aiportal.frontdesk.identity import Signer
from aiportal.frontdesk.interview_store import list_interviews
from aiportal.frontdesk.store import list_matchups
from aiportal.frontdesk.texts import text as words
from aiportal.roster import Editor, Roster

LATER = T0 + timedelta(hours=25)
LATE = datetime(2026, 12, 24, 23, 12, tzinfo=UTC)  # already the 25th in the site's zone
TWO_DAYS_AGO = T0 - timedelta(days=2)
NAMES = ("Alpha One", "Beta Two", "Gamma Three")
PAGES = ("/", "/arena", "/models", "/models/alpha-1", "/about", "/privacy")


def rows(text):
    """The cells of each row of the page's table, tags removed."""
    return [
        [re.sub(r"<[^>]+>", "", cell).strip() for cell in re.findall(r"<td[^>]*>(.*?)</td>", row, re.DOTALL)]
        for row in re.findall(r"<tr>(.*?)</tr>", text, re.DOTALL)
        if "<td" in row
    ]


def openings(text):
    """The heading and the whole block of each answer on the front page."""
    return [(re.search(r"<h3>(.*?)</h3>", block).group(1), block)
            for block in re.findall(r"<article>(.*?)</article>", text, re.DOTALL)]


def opened_with(block):
    """The words of one opening."""
    return html.unescape(re.search(r"<p[^>]*><a [^>]*>(.*?)</a></p>", block, re.DOTALL).group(1))


def client_of(path, clock, roster, shuffle=list.reverse):
    client = create_app(db_file=path, config=CONFIG, roster=roster, secret=SECRET, clock=clock,
                        timezone=ZoneInfo("Europe/Athens"), operator=OPERATOR, shuffle=shuffle).test_client()
    client.environ_base["REMOTE_ADDR"] = "203.0.113.7"
    return client


def add_face(db, editor_id, name, **more):
    add_portrait(db, editor_id=editor_id, display_name=name)
    add_painting(db, editor_id=editor_id, **more)


def add_faces(db):
    for editor_id, name in zip(("alpha-1", "beta-2", "gamma-3"), NAMES, strict=True):
        add_face(db, editor_id, name)


def large_face(text):
    """The large face's block; None without one."""
    found = re.search(r'<section class="face-of-day">.*?</section>', text, re.DOTALL)
    return found and found.group()


def test_home_with_nothing_published(app):
    text = page("/")
    assert "Nothing has been published yet." in text
    assert "Open for voting" not in text and "Recent results" not in text


def test_home_lists_open_matchups_then_recent_results(app, db, clock):
    # one matchup closed (published T0 - 2 days), one open: the open prompt is under "Open for voting",
    # the closed one under "Recent results" with its three display names; the open one shows no name;
    # each row shows its publication date
    closed = add_matchup(db, published_at=TWO_DAYS_AGO, prompt="An old question?")
    opened = add_matchup(db, prompt="A new question?")
    text = page("/")
    before, after = text.split("Recent results")
    assert "Open for voting" in before and "A new question?" in before and "An old question?" not in before
    assert f'href="/matchup/{opened}"' in before and "2026-12-25" in before and "Voting closes in 23h 0m" in before
    assert not any(name in before for name in NAMES)
    assert "An old question?" in after and f'href="/matchup/{closed}"' in after and "2026-12-23" in after
    assert "Alpha One, Beta Two, Gamma Three" in after and "A new question?" not in after


def test_home_when_nothing_is_open(app, db, clock):
    add_matchup(db, prompt="An old question?")
    clock.now = LATER
    text = page("/")
    assert text.index("No matchup is open for voting right now.") < text.index("An old question?")
    assert text.count("An old question?") == 1 and "Recent results" not in text


def test_home_shows_the_ten_most_recently_closed(app, db, clock):
    for number in range(11):
        add_matchup(db, published_at=T0 - timedelta(days=20 - number), prompt=f"Question number {number}.")
    add_matchup(db, published_at=T0 - timedelta(days=30), voting_hours=29 * 24, prompt="Closed last.")
    text = page("/")
    assert text.index("Closed last.") < text.index("Question number 10.") < text.index("Question number 2.")
    assert "Question number 1." not in text and "Question number 0." not in text


def test_the_newest_open_duel_is_shown_with_its_openings_and_the_others_are_listed(app, db, clock):
    long = " ".join(f"word{number}" for number in range(40))
    older = add_matchup(db, published_at=T0 - timedelta(hours=2), prompt="An older question?", texts=["x1", "x2", "x3"])
    newest = add_matchup(db, prompt="The newest?", texts=[long, "Two\nlines.", "Three."])
    text = page("/")
    found = openings(text)
    assert [heading for heading, _ in found] == ["Answer 1", "Answer 2", "Answer 3"]
    # The test's shuffle turns the order around.
    assert [opened_with(block) for _, block in found] == [
        "Three.", "Two lines.", " ".join(f"word{number}" for number in range(28)) + "…"]
    for _, block in found:
        assert re.findall(r'href="([^"]*)"', block) == [f"/matchup/{newest}"]
        assert not re.search(r'\bid=|lang=|<img|counted vote', block)
    assert text.count("<h1") == 1 and "/answers/" not in text and "<form" not in text
    assert "The authors stay hidden until you vote." in text
    assert f'<a class="go" href="/matchup/{newest}">Read the answers and vote</a>' in text
    shown, others = text.split("Also open for voting")
    assert "The newest?" in shown and "Voting closes in 23h 0m" in shown and "An older question?" not in shown
    assert "An older question?" in others and f'href="/matchup/{older}"' in others and "The newest?" not in others
    assert "Voting closes in 21h 0m" in others and "x1" not in text


def test_one_open_duel_has_no_list_of_others(app, db):
    add_matchup(db)
    assert "Also open for voting" not in page("/")


def test_the_openings_change_places_and_nothing_else(db, tmp_path, clock, roster):
    add_faces(db)
    add_matchup(db, texts=["One.", "Two.", "Three."])
    seen = []
    for shuffle in (lambda order: None, list.reverse):
        client = client_of(tmp_path / "a.db", clock, roster, shuffle)
        for prefix in ("/", "/el/"):
            text = page(prefix, client)
            seen.append(([opened_with(block) for _, block in openings(text)],
                         re.sub(r"(One|Two|Three)\.", "", text)))
    assert [words for words, _ in seen] == [["One.", "Two.", "Three."]] * 2 + [["Three.", "Two.", "One."]] * 2
    assert seen[0][1] == seen[2][1] and seen[1][1] == seen[3][1]


def test_front_pages_that_differ_only_in_the_open_duels_authors_are_equal(tmp_path, clock, roster):
    seen = []
    for number, editors in enumerate((("alpha-1", "beta-2", "gamma-3"), ("gamma-3", "alpha-1", "beta-2"),
                                      ("beta-2", "gone-9", "delta-4"))):
        path = tmp_path / f"{number}.db"
        with closing(open_db(path)) as db:
            add_faces(db)  # the same in each, also of models that write in the open duel
            matchup = add_matchup(db, editors=editors, texts=["One. Two.", "Three.", "Four."])
            for editor_id in {"alpha-1", "beta-2"} & set(editors):
                entry = entry_ids(db, matchup)[editor_id]
                add_painting(db, editor_id=editor_id, entry_id=entry, sources=[("entry", entry)])
        client = client_of(path, clock, roster)
        answers = [client.get(address) for address in ("/", "/el/", "/arena", "/el/arena", "/models")]
        assert [answer.status_code for answer in answers] == [200] * 5
        assert 'class="face-of-day"' in text_of(answers[0]) and len(openings(text_of(answers[0]))) == 3
        seen.append([(text_of(answer), list(answer.headers)) for answer in answers])
    assert seen[0] == seen[1] == seen[2]


def test_nothing_of_an_open_duels_authors_reaches_the_front_page_s_values(app, db):
    for hours in (0, 1):
        add_matchup(db, published_at=T0 - timedelta(hours=hours), texts=["One.", "Two.", "Three."])
    given = []

    def keep(sender, template, context, **more):
        given.append(repr(context["front"]))

    with template_rendered.connected_to(keep, app):
        page("/")
        page("/el/")
    assert len(given) == 2 and "Answer 1" in given[0] and "Two." in given[0]
    for values in given:
        for hidden in ("alpha-1", "beta-2", "gamma-3", *NAMES, "Alpha", "EntryView", "MatchupView"):
            assert hidden not in values


def test_a_voter_sees_the_front_page_that_everyone_sees(app, db, monkeypatch):
    m = add_matchup(db)
    add_faces(db)
    reader = browser()
    assert view_and_react(reader, m).status_code == 303
    assert "Alpha One" in page(f"/matchup/{m}", reader)
    db.execute("UPDATE reaction SET entry_order = ?", (",".join(map(str, sorted(entry_ids(db, m).values()))),))
    monkeypatch.setattr(Signer, "read_votes", lambda *a: pytest.fail("the voting cookie was read"))
    for path in ("/", "/el/"):
        assert page(path, reader) == page(path)


def test_with_no_duel_open_the_newest_closed_one_is_shown_with_its_result(app, db, clock):
    add_matchup(db, published_at=T0 - timedelta(days=4), prompt="An old question?", texts=["x1", "x2", "x3"])
    m = add_matchup(db, published_at=TWO_DAYS_AGO, prompt="Which one?", texts=["One.", "Two.", "Three."])
    add_votes(db, m, {"alpha-1": 4, "gamma-3": 1})
    text = page("/")
    shown, recent = text.split("Recent results")
    assert shown.index("No matchup is open for voting right now.") < shown.index("Which one?")
    assert "2026-12-23" in shown
    found = openings(shown)
    assert [heading for heading, _ in found] == list(NAMES)  # as on the duel's own page once it is closed
    assert [opened_with(block) for _, block in found] == ["One.", "Two.", "Three."]
    for (_, block), votes in zip(found, (4, 0, 1), strict=True):
        assert f"{votes} of 5 counted votes" in block and f'href="/matchup/{m}"' in block
    assert "stay hidden" not in text and "Read the answers and vote" not in text and "Voting closes" not in text
    assert "An old question?" in recent and "Which one?" not in recent


def heading(text):
    [found] = re.findall(r"<h1[^>]*>(.*?)</h1>", text)
    return found


@pytest.mark.parametrize(("votes", "share"), [(0, "0 of 0 counted votes"), (1, "1 of 1 counted vote<"),
                                              (4, "4 of 4 counted votes"), (5, "5 of 5 counted votes")])
def test_a_closed_duel_says_on_the_front_page_too_that_its_votes_are_too_few(app, db, votes, share):
    m = add_matchup(db, published_at=TWO_DAYS_AGO)
    add_votes(db, m, {"alpha-1": votes})
    for prefix, language in (("", "en"), ("/el", "el")):
        front, own = page(f"{prefix}/"), page(f"{prefix}/matchup/{m}")
        said = words("too_few", language)
        assert front.count(said) == own.count(said) == (votes < CONFIG.min_votes_per_matchup)
        assert len(openings(front)) == 3
    assert share in openings(page("/"))[0][1]


def test_an_open_duel_does_not_say_that_its_votes_are_too_few(app, db):
    add_matchup(db)
    assert words("too_few", "en") not in page("/") and words("too_few", "el") not in page("/el/")


def test_a_duel_erased_before_its_closing_time_is_shown_as_closed(app, db, clock):
    m = add_matchup(db, prompt="Which one?")
    clock.now = T0 + timedelta(hours=24, microseconds=-1)
    assert heading(page("/")) == "Open for voting"
    erase(db, T0 + timedelta(hours=24))
    assert db.execute("SELECT range_salt FROM matchup WHERE id = ?", (m,)).fetchone()[0] is None
    text = page("/")
    assert heading(text) == "Latest result" and "Voting closes in" not in text and "stay hidden" not in text
    assert [name for name, _ in openings(text)] == list(NAMES) and text.count("Which one?") == 1


@pytest.mark.parametrize("hours", [1, 25])
def test_of_two_duels_published_at_one_instant_the_later_one_is_shown(app, db, clock, hours):
    add_matchup(db, prompt="The lower?")
    m = add_matchup(db, prompt="The higher?")
    clock.now = T0 + timedelta(hours=hours)
    text = page("/")
    shown, listed = text.split("Also open for voting" if hours == 1 else "Recent results")
    assert text.count("The lower?") == text.count("The higher?") == 1
    assert "The higher?" in shown and "The lower?" in listed
    assert all(f'href="/matchup/{m}"' in block for _, block in openings(text))


def test_a_duel_of_two_answers(app, db, clock):
    m = add_matchup(db, editors=("alpha-1", "beta-2"), texts=["One.", "Two."])
    add_votes(db, m, {"beta-2": 5})
    found = openings(page("/"))
    assert [(name, opened_with(block)) for name, block in found] == [("Answer 1", "Two."), ("Answer 2", "One.")]
    assert [name for name, _ in openings(page("/el/"))] == ["Απάντηση 1", "Απάντηση 2"]
    clock.now = LATER
    found = openings(page("/"))
    assert [(name, opened_with(block)) for name, block in found] == [("Alpha One", "One."), ("Beta Two", "Two.")]
    assert "0 of 5 counted votes" in found[0][1] and "5 of 5 counted votes" in found[1][1]


def test_the_heading_says_what_the_front_page_shows(app, db, clock):
    add_faces(db)
    add_interview(db)
    for prefix, language in (("/", "en"), ("/el/", "el")):  # no duel at all
        text = page(prefix)
        assert heading(text) == "aiportal" and words("none_open", language) in text
        assert words("open_for_voting", language) not in text and words("latest_result", language) not in text
    add_matchup(db)
    for prefix, language in (("/", "en"), ("/el/", "el")):
        text = page(prefix)
        assert heading(text) == words("open_for_voting", language)
        assert words("none_open", language) not in text and words("latest_result", language) not in text
    clock.now = LATER
    for prefix, language in (("/", "en"), ("/el/", "el")):
        text = page(prefix)
        assert heading(text) == words("latest_result", language) and text.count(words("latest_result", language)) == 1
        assert re.search(rf'</h1>\s*<p class="notice">{re.escape(words("none_open", language))}</p>', text)
        assert words("open_for_voting", language) not in text


def test_the_closed_duel_shown_is_the_one_that_closed_last(app, db, clock):
    add_matchup(db, published_at=TWO_DAYS_AGO, voting_hours=1, prompt="Published last.")
    add_matchup(db, published_at=TWO_DAYS_AGO - timedelta(days=1), voting_hours=60, prompt="Closed last.")
    shown, recent = page("/").split("Recent results")
    assert "Closed last." in shown and "Published last." in recent


def test_the_large_face_and_the_small_ones(app, db):
    add_matchup(db)
    # By editor id "alpha-1" comes first, by shown name "Alpha One" last.
    for editor_id, name in (("old-3", "Aaron"), ("old-2", "zeta"), ("alpha-1", "Alpha One"), ("old-1", "Mu")):
        add_face(db, editor_id, name, near_place=7)
    ids = sorted(("old-3", "old-2", "alpha-1", "old-1"))
    of_day = ids[date(2026, 12, 25).toordinal() % 4]
    names = {"old-3": "Aaron", "old-2": "zeta", "alpha-1": "Alpha One", "old-1": "Mu"}
    text = page("/")
    block, name = large_face(text), names[of_day]
    base = f"/paintings/{of_day}/en/"
    assert re.findall(r"<img[^>]*>", block) == [
        (f'<img src="{base}middle.webp" alt="{name}, painted with its own words" width="640" height="640"'
         ' fetchpriority="high">'),
        f'<img class="near" src="{base}near.webp" alt="" width="720" height="720" fetchpriority="high">']
    # Only a wide screen may take the picture above 640 pixels, whatever its points hold.
    assert re.findall(r"<source[^>]*>", text) == [
        (f'<source media="(min-width: 50rem)" srcset="{base}middle.webp 640w, {base}large.webp 1120w"'
         ' sizes="min(46vw, 63vh)">')]
    assert text.count("large.webp") == 1 and text.count("srcset") == 1
    assert re.search(r'<div class="frame">\s*(?:<!--.*?-->\s*)?<div class="zoom near-7">\s*<picture>.*?</picture>\s*<img class="near"',
                     block, re.DOTALL)
    assert "<h2>Every brushstroke is a line it wrote.</h2>" in block and "One of our models, a new one each day" in block
    assert block.count(f'<a href="/models/{of_day}">') == 2 and block.count(f">{name}</a>") == 1
    [small] = re.findall(r'<ul class="faces">(.*?)</ul>', text, re.DOTALL)
    others = sorted((shown for editor_id, shown in names.items() if editor_id != of_day), key=str.casefold)
    assert re.findall(r"<span>(.*?)</span>", small) == others
    addresses = {shown: editor_id for editor_id, shown in names.items()}
    assert re.findall(r"<img[^>]*>", small) == [
        f'<img src="/paintings/{addresses[shown]}/en/small.webp" alt="" width="240" height="240" loading="lazy">'
        for shown in others]
    assert re.findall(r'href="([^"]*)"', small) == [f"/models/{addresses[shown]}" for shown in others]
    assert text.index("Read the answers and vote") < text.index("face-of-day") < text.index('class="faces"')


def test_a_face_of_another_way_of_painting_has_no_close_view(app, db, clock):
    """Its stored place of the close detail names another place in the present way."""
    add_matchup(db)
    add_face(db, "alpha-1", "Alpha One", near_place=0)
    for way, there in ((WAY, True), (WAY - 1, False)):
        db.execute("UPDATE painting SET way = ?", (way,))
        assert face_store.faces(db, "en", clock.now)["alpha-1"].near_place == (0 if there else None)
        for path in ("/", "/el/"):
            block = large_face(page(path))
            assert "/paintings/alpha-1/en/middle.webp" in block and "Alpha One" in block, path
            assert ('<div class="zoom near-0">' if there else '<div class="zoom">') in block
            for mark in ('<img class="near"', "/paintings/alpha-1/en/near.webp"):
                assert (mark in block) is there, (path, way, mark)
            assert ("near" in block) is there and block.count("<img") == (2 if there else 1), (path, way)


def test_the_duels_credit_says_whose_it_is(app, db):
    """On a phone it comes after the face, which has a credit of its own."""
    add_faces(db)
    matchup = add_matchup(db, prompt="A new question?", prompt_el="Μια νέα ερώτηση;")
    add_translation(db, "duel", matchup)
    text = page("/el/")
    [beside] = re.findall(r'<div class="beside">(.*?)</div>', text, re.DOTALL)
    assert text.index('class="face-of-day"') < text.index('class="beside"')
    assert re.match(r'\s*<h2 class="whose">Μια νέα ερώτηση;</h2>\s*<p class="meta">Μετάφραση ', beside)
    assert 'class="whose"' not in page("/")


def test_the_small_faces_have_a_heading_for_who_cannot_see_them(app, db):
    add_faces(db)
    for prefix, language in (("/", "en"), ("/el/", "el")):
        assert re.search(rf'<h2 class="unseen">{words("models", language)}</h2>\s*<ul class="faces">', page(prefix))


@pytest.mark.parametrize("prefix", ["/", "/el/"])
def test_each_state_of_the_front_page_has_its_own_look(app, db, clock, prefix):
    language = "en" if prefix == "/" else "el"

    def seen():
        text = page(prefix)
        return text, re.findall(r'<div class="(front[^"]*)">', text), re.findall(r'<section class="(duel[^"]*)">', text)

    # Nothing at all: one sentence, which the style sheet sets large.
    text, front, duel = seen()
    assert (front, duel) == ([], []) and re.search(r'<main>\s*<p class="notice">[^<]+</p>\s*</main>', text)
    # No duel, no face: the interview takes the duel's place, once.
    add_interview(db)
    text, front, duel = seen()
    assert (front, duel) == (["front no-face"], ["duel none"])
    assert text.count(words("latest_interview", language)) == 1 and 'class="lists"' not in text
    # Faces, no duel.
    add_faces(db)
    text, front, duel = seen()
    assert (front, duel) == (["front"], ["duel none"]) and large_face(text) and "<article" not in text
    # A duel beside a face.
    add_matchup(db)
    text, front, duel = seen()
    assert (front, duel) == (["front"], ["duel"]) and large_face(text) and 'class="lists"' in text
    # A duel alone takes the width.
    db.execute("DELETE FROM painting")
    text, front, duel = seen()
    assert (front, duel) == (["front no-face"], ["duel"]) and "<img" not in text and "face-of-day" not in text
    # Closed: its result, and nothing to press.
    clock.now = LATER
    text, front, duel = seen()
    assert (front, duel) == (["front no-face"], ["duel result"]) and 'class="go"' not in text


@pytest.mark.parametrize(("length", "wordy"), [(80, False), (81, True)])
def test_a_long_question_is_set_smaller_on_both_pages(app, db, length, wordy):
    m = add_matchup(db)
    db.execute("UPDATE matchup SET prompt_text = ? WHERE id = ?", ("q" * length, m))
    assert ('<section class="duel wordy">' in page("/")) is wordy
    assert ('<header class="wordy">' in page(f"/matchup/{m}")) is wordy


@pytest.mark.parametrize("prefix", ["/", "/el/"])
def test_the_front_page_alone_says_first_what_the_site_does(app, db, clock, prefix):
    language = "en" if prefix == "/" else "el"
    matchup, interview = add_matchup(db), add_interview(db)
    said = words("premise", language)
    assert said.startswith({"en": "Every day, AI models", "el": "Κάθε μέρα μοντέλα"}[language])
    first = rf'<main>\s*<p class="premise">{re.escape(said)}</p>\s*<div class="front'
    assert re.search(first, page(prefix))
    clock.now = LATER
    assert re.search(first, page(prefix))
    for other in ("arena", "models", "about", "privacy", "interviews", f"interviews/{interview}", f"matchup/{matchup}"):
        text = page(prefix + other)
        assert said not in text and 'class="premise"' not in text


def test_the_large_face_changes_at_the_site_s_midnight(app, db, clock):
    add_faces(db)

    def of_day(at):
        clock.now = at
        return re.search(r"/paintings/([^/]*)/en/middle", large_face(page("/"))).group(1)

    midnight = datetime(2026, 12, 25, 22, 0, tzinfo=UTC)  # in Athens
    before, after = of_day(midnight - timedelta(seconds=1)), of_day(midnight)
    assert before == of_day(midnight - timedelta(hours=23)) and after == of_day(midnight + timedelta(hours=23))
    assert before != after
    assert len({of_day(midnight + timedelta(days=days)) for days in range(3)}) == 3


def test_one_face_is_large_and_there_are_no_others(app, db):
    add_matchup(db)
    add_face(db, "beta-2", "Beta Two")
    text = page("/")
    assert text.count("<img") == 2 and "/paintings/beta-2/en/middle.webp" in large_face(text)
    assert 'class="faces"' not in text


def test_without_faces_the_front_page_has_no_picture(app, db):
    add_matchup(db)
    add_portrait(db)  # a plain portrait is no face
    text = page("/")
    assert "<img" not in text and "face-of-day" not in text and 'class="faces"' not in text
    assert "a new one each day" not in text


def test_faces_alone_make_a_front_page(app, db):
    add_faces(db)
    text = page("/")
    assert "Nothing has been published yet." not in text and "No matchup is open" in text
    assert text.count("<img") == 4 and not openings(text)


def test_every_picture_of_these_pages_is_there(app, db, clock):
    add_matchup(db, editors=("alpha-1", "beta-2", "gone-9", "bare-8"), published_at=TWO_DAYS_AGO)
    add_face(db, "alpha-1", "Alpha One")
    add_portrait(db, editor_id="beta-2", display_name="Beta Two")
    add_face(db, "gone-9", "Gone Nine")
    for path, count in (("/", 3), ("/el/", 3), ("/models", 3), ("/el/models", 3), ("/arena", 0), ("/el/arena", 0)):
        text = page(path)
        addresses = re.findall(r'<img[^>]* src="([^"]*)"', text)
        assert len(addresses) == text.count("<img") == count, path
        assert [browser().get(address).status_code for address in addresses] == [200] * count
        for picture in re.findall(r"<img[^>]*>", text):
            assert re.search(r' width="\d+" height="\d+"', picture) and " alt=" in picture
        for link in re.findall(r'href="((?:/el)?/models/[^"]*)"', text):
            assert browser().get(link).status_code == 200


def test_the_list_of_models_shows_the_small_painting_else_the_small_portrait(app, db):
    add_matchup(db, published_at=TWO_DAYS_AGO)
    add_face(db, "alpha-1", "Alpha One")
    portrait = add_portrait(db, editor_id="beta-2", display_name="Beta Two")
    pictures = re.findall(r"<img[^>]*>", page("/models"))
    assert pictures == [
        ('<img class="thumb" src="/paintings/alpha-1/en/small.webp" alt="Alpha One, painted with its own words"'
         ' width="240" height="240">'),
        (f'<img class="thumb" src="/portraits/{portrait}/small" alt="Beta Two as a human, painted by flux-2-klein-9b"'
         ' width="192" height="192">')]
    greek = page("/el/models")
    assert "/paintings/alpha-1/en/small.webp" in greek and "/portraits/" in greek


@pytest.mark.parametrize("path", [
    "/", "/arena", "/models", "/models/alpha-1", "/interviews", "/interviews/1", "/questions/q01",
    "/el/models/alpha-1", "/el/interviews", "/el/interviews/1", "/el/questions/q01",
    "/paintings/alpha-1/en/strokes.json", "/matchup/2/answers/1/en.json",
])
def test_each_page_is_read_in_one_snapshot_and_nothing_is_written(app, db, monkeypatch, path):
    add_matchup(db, published_at=TWO_DAYS_AGO)
    add_matchup(db)
    add_faces(db)
    add_interview(db)
    client = browser()
    if path.startswith("/matchup/"):  # the second duel, open: its paintings are only for who has voted
        for editor_id, entry in entry_ids(db, 2).items():
            add_painting(db, editor_id=editor_id, entry_id=entry, sources=[("entry", entry)])
        view_and_react(client, 2)
    statements, opened = [], []

    def traced(file):
        connection = open_db_frontdesk(file)
        opened.append(connection)
        connection.set_trace_callback(statements.append)
        return connection

    monkeypatch.setattr("aiportal.frontdesk.app.open_db_frontdesk", traced)
    page(path, client)
    assert len(opened) == 1 and statements[0] == "BEGIN" and statements[-1] == "ROLLBACK"
    assert statements.count("BEGIN") == statements.count("ROLLBACK") == 1
    assert len(statements) > 2 and all(one.startswith("SELECT") for one in statements[1:-1])


def test_a_front_page_is_of_one_moment(app, db, monkeypatch):
    """Portraits withdrawn while the page is made change nothing of it."""
    add_matchup(db)
    add_faces(db)
    expected = page("/")
    read = pages.names

    def withdrawn_after(*asked):
        found = read(*asked)
        db.execute("UPDATE portrait SET state = 'withdrawn'")
        return found

    monkeypatch.setattr(pages, "names", withdrawn_after)
    assert page("/") == expected
    assert "<img" not in page("/")


def test_arena_lists_every_published_matchup_newest_first(app, db, clock):
    add_matchup(db, published_at=TWO_DAYS_AGO, prompt="An old question?")
    add_matchup(db, prompt="A new question?")
    add_matchup(db, state="returned", prompt="A returned question?")
    text = page("/arena")
    assert text.index("A new question?") < text.index("An old question?")
    newer, older = text.split("A new question?")[1].split("An old question?")
    assert "open" in newer and "closed" not in newer and "closed" in older
    assert "2026-12-25" in text and "2026-12-23" in text and "A returned question?" not in text
    assert not any(name in text for name in NAMES)


def test_the_pages_turn_at_the_closing_instant(app, db, clock):
    m = add_matchup(db, prompt="Which one?")
    closes = T0 + timedelta(hours=24)

    clock.now = closes - timedelta(microseconds=1)
    before, _, after = page("/").partition("Recent results")
    assert "Open for voting" in before and "Which one?" in before and after == ""
    assert "· open</span>" in page("/arena")
    assert "No matchup has closed yet." in page("/models")
    assert list(items()) == [f"{SITE}/matchup/{m}#open"]
    assert "Which one?" not in page("/models/alpha-1")

    clock.now = closes
    text = page("/")
    assert "Voting closes in" not in text and "Which one?" in text.split("Latest result")[1]
    assert [heading for heading, _ in openings(text)] == list(NAMES)
    assert "· closed</span>" in page("/arena")
    assert list(items()) == [f"{SITE}/matchup/{m}#results", f"{SITE}/matchup/{m}#open"]
    assert "Which one?" in page("/models/alpha-1")


def test_models_before_any_matchup_closes(app, db):
    assert "No matchup has closed yet." in page("/models")
    add_matchup(db)
    assert "No matchup has closed yet." in page("/models")


def test_models_ranks_rated_models_and_names_the_unrated(app, db, clock):
    # three closed matchups alpha 5 - beta 0, one closed matchup gamma 5 - alpha 0:
    # rows in order Alpha One, Beta Two, Gamma Three; Gamma's rating cell is "Not enough counted matchups yet"
    for _ in range(3):
        add_votes(db, add_matchup(db, editors=("alpha-1", "beta-2"), published_at=TWO_DAYS_AGO), {"alpha-1": 5})
    add_votes(db, add_matchup(db, editors=("gamma-3", "alpha-1"), published_at=TWO_DAYS_AGO), {"gamma-3": 5})
    text = page("/models")
    alpha, beta, gamma = rows(text)
    assert [alpha[0], alpha[1], *alpha[3:]] == ["1", "Alpha One", "4", "3", "15-5"]
    assert [beta[0], beta[1], *beta[3:]] == ["2", "Beta Two", "3", "0", "0-15"]
    assert gamma == ["", "Gamma Three", "Not enough counted matchups yet", "1", "1", "5-0"]
    assert int(alpha[2]) > int(beta[2])
    assert '<a href="/models/alpha-1">Alpha One</a>' in text


def test_an_open_matchup_moves_nothing(app, db, clock):
    # add an open matchup with 9 votes: /models and /models/alpha-1 are byte-for-byte what they were before it
    for _ in range(3):
        add_votes(db, add_matchup(db, published_at=TWO_DAYS_AGO), {"alpha-1": 3, "beta-2": 2})
    before = [browser().get(path).data for path in ("/models", "/models/alpha-1")]
    add_votes(db, add_matchup(db), {"alpha-1": 1, "gamma-3": 8})
    assert [browser().get(path).data for path in ("/models", "/models/alpha-1")] == before


def test_a_profile_shows_closed_entries_only_even_to_a_reader_who_voted(app, db, clock):
    # the reader votes in an open matchup, then opens /models/alpha-1: the open entry's text is absent;
    # at LATER it is present, with the prompt and a link
    m = add_matchup(db, texts=["alpha's secret", "beta's secret", "gamma's secret"], prompt="Which one?")
    reader = browser()
    assert view_and_react(reader, m).status_code == 303
    assert "Alpha One" in page(f"/matchup/{m}", reader)
    text = page("/models/alpha-1", reader)
    assert "secret" not in text and "Which one?" not in text and f"/matchup/{m}" not in text
    clock.now = LATER
    text = page("/models/alpha-1", reader)
    assert "alpha&#39;s secret" in text and "Which one?" in text and f'href="/matchup/{m}"' in text
    assert "beta" not in text and "Nothing published under this byline yet." not in text


def test_a_profile_shows_reliability(app, db, clock):
    m = add_matchup(db, published_at=TWO_DAYS_AGO)
    with transaction(db):
        db.execute(
            "INSERT INTO attempt (assignment_id, edition_id, editor_id, purpose, started_at, outcome, accepted)"
            " SELECT id, NULL, editor_id, 'answer', ?, 'answered', 0 FROM assignment"
            " WHERE matchup_id = ? AND editor_id = 'alpha-1'",
            (to_db(TWO_DAYS_AGO), m),
        )
    assert "Delivered 1 of 2 requested pieces" in page("/models/alpha-1")


def test_a_profile_with_one_request_says_so_in_the_singular(app, db):
    add_matchup(db, published_at=TWO_DAYS_AGO)
    assert "Delivered 1 of 1 requested piece<" in page("/models/alpha-1")
    assert words("delivered_one", "el", delivered=1, requested=1) + "<" in page("/el/models/alpha-1")


def test_a_profile_of_a_roster_model_with_nothing_yet(app):
    text = page("/models/alpha-1")
    for expected in ("Alpha One", "A maker", "Alpha", "Not enough counted matchups yet", "No requests counted yet.",
                     "Nothing published under this byline yet."):
        assert expected in text


def test_a_profile_of_a_model_no_longer_on_the_roster(app, db, clock):
    add_matchup(db, editors=("old-1", "beta-2"), published_at=TWO_DAYS_AGO)
    assert "An answer by old-1." in page("/models/old-1")


def test_an_unknown_model_is_not_found(app, db):
    add_matchup(db, editors=("old-1", "beta-2"), state="returned")
    for editor_id in ("nobody", "old-1", "%3Cscript%3E", "x%27%20OR%201=1--", "%00", "%ED%A0%80"):
        response = browser().get(f"/models/{editor_id}")
        assert response.status_code == 404 and NOT_FOUND in text_of(response)
        assert "<script>" not in text_of(response)


def feed_database(db):
    """An open duel, a closed one with a clear winner, a tie, one with too few votes, and an interview."""
    ids = {}
    for name, age, votes, prompt, prompt_el in (
        ("clear", 4, {"alpha-1": 4, "beta-2": 2, "gamma-3": 1}, "A clear question?", "Μια καθαρή ερώτηση;"),
        ("tie", 3, {"alpha-1": 3, "beta-2": 3}, "A tied question?", None),
        ("few", 2, {"gamma-3": 2}, "A quiet question?", "Μια ήσυχη ερώτηση;"),
        ("open", 0, {"beta-2": 6}, "A new question?", "Μια νέα ερώτηση;"),
    ):
        ids[name] = add_matchup(db, published_at=T0 - timedelta(days=age), prompt=prompt, prompt_el=prompt_el)
        add_votes(db, ids[name], votes)
    ids["interview"] = add_interview(db, published_at=T0 - timedelta(days=1))
    return ids


def built_feed(db, roster, **options):
    """The document from the store's reads, by a roster that knows the three models."""
    added = tuple(Editor(editor_id, name, name.split()[0], "A maker", ())
                  for editor_id, name in zip(("alpha-1", "beta-2", "gamma-3"), NAMES))
    return rss.build(list_matchups(db), config=CONFIG, roster=Roster(roster.editors + added),
                     now=T0 + timedelta(hours=1), stored=pages.names(db), interviews=list_interviews(db), **options)


def test_the_english_feed_is_as_it_was_before_the_greek_one(db, roster):
    # The file was written by the code of before: its items and identifiers do not change.
    feed_database(db)
    assert built_feed(db, roster) == (Path(__file__).parent / "data" / "feed_en.xml").read_bytes()


def test_about_states_the_rules(app):
    # contains "written by an AI model", no voting period in hours, "one counted vote per network", "cookie", "5" and "3"
    text = page("/about")
    assert "24 hours" not in text  # the voting period is a newsroom setting
    for expected in ("written by an AI model", "or until voting closes", "one counted vote per network", "cookie",
                     f"at least {CONFIG.min_votes_per_matchup} counted votes",
                     f"at least {CONFIG.min_matchups_for_rating} such matchups",
                     "To report a problem, write to the site&#39;s operator."):
        assert expected in text


def test_about_is_the_approved_text(app):
    # The owner approved the whole page: any change of it is a change of this file.
    approved = (Path(__file__).parent / "data" / "about.txt").read_text(encoding="utf-8")
    assert text_lines(page("/about")) == approved


def test_about_tells_of_the_paintings_the_translations_and_the_stored_language(app):
    english, greek = html.unescape(page("/about")), html.unescape(page("/el/about"))
    for expected in ("brushstroke is a piece of one of its sentences", "only after you have voted or skipped",
                     "AI models translate them into Greek", "corrected by a second AI",
                     "shows the English", "stores the language in which the answers were shown"):
        assert expected in english
    for expected in ("κάθε πινελιά είναι ένα κομμάτι από μια πρότασή του",
                     "μόνο αφού ψηφίσετε ή επιλέξετε παράλειψη", "τα μεταφράζουν στα ελληνικά",
                     "διορθώνει ένα δεύτερο", "εμφανίζει το αγγλικό",
                     "τη γλώσσα στην οποία εμφανίστηκαν οι απαντήσεις"):
        assert expected in greek


def test_the_greek_about_says_what_a_greek_page_shows(app):
    greek = html.unescape(page("/el/about"))
    for expected in ("Εδώ κάθε ερώτηση εμφανίζεται όπως γράφτηκε, στα ελληνικά.",
                     "Τα αγγλικά λόγια ενός πορτρέτου είναι η απάντησή του, χωρίς διορθώσεις.",
                     "Όπου υπάρχει μετάφραση, εδώ τα διαβάζετε μεταφρασμένα, και το πρωτότυπο απέχει ένα κλικ.",
                     "εμφανίζεται στη θέση της το πρόσωπο του μοντέλου που την έγραψε",
                     "Ως τότε, κάθε ανοιχτή αναμέτρηση δείχνει πόσος χρόνος απομένει"):
        assert expected in greek
    assert "φαίνεται κάτω από κάθε ερώτηση" not in greek


def test_about_leads_to_the_privacy_page(app):
    text = page("/about")
    assert 'The <a href="/privacy">Privacy page</a> says what is kept' in text
    assert "The address is on the Privacy page." in text


def test_feed_items_for_open_and_closed_matchups(app, db, clock):
    # parsed with xml.etree: open matchup -> one item, guid ".../matchup/2#open", no entry text, no display name;
    # closed -> two items, results description "Written by Alpha One, Beta Two and Gamma Three. Alpha One's
    # answer was the favourite with 4 of 7 counted votes."
    closed = add_matchup(db, published_at=TWO_DAYS_AGO, prompt="An old question?")
    add_votes(db, closed, {"alpha-1": 4, "beta-2": 2, "gamma-3": 1})
    opened = add_matchup(db, prompt="A new question?")
    add_votes(db, opened, {"beta-2": 9})
    channel = feed()
    assert channel.findtext("title") == "aiportal" and channel.findtext("link") == SITE
    assert channel.findtext("description") == BANNER
    found = channel.findall("item")
    assert [item.findtext("guid") for item in found] == [
        f"{SITE}/matchup/{opened}#open", f"{SITE}/matchup/{closed}#results", f"{SITE}/matchup/{closed}#open",
    ]
    assert all(item.find("guid").get("isPermaLink") == "false" for item in found)
    first, results, _ = found
    assert first.findtext("title") == "New matchup: A new question?"
    assert first.findtext("link") == f"{SITE}/matchup/{opened}"
    assert first.findtext("pubDate") == format_datetime(T0)
    assert first.findtext("description") == (
        "Read the answers and vote. Authors are shown after you vote or skip, or when voting closes."
    )
    whole = ET.tostring(first, encoding="unicode")
    assert "An answer by" not in whole and not any(name in whole for name in NAMES)
    assert results.findtext("title") == "Results: An old question?"
    assert results.findtext("link") == f"{SITE}/matchup/{closed}"
    assert results.findtext("pubDate") == format_datetime(TWO_DAYS_AGO + timedelta(hours=24))
    assert results.findtext("description") == (
        "Written by Alpha One, Beta Two and Gamma Three. "
        "Alpha One's answer was the favourite with 4 of 7 counted votes."
    )


def test_feed_says_a_tie_and_too_few_votes(app, db, clock):
    tie = add_matchup(db, published_at=TWO_DAYS_AGO)
    add_votes(db, tie, {"alpha-1": 3, "beta-2": 3})
    few = add_matchup(db, editors=("alpha-1", "beta-2"), published_at=TWO_DAYS_AGO)
    add_votes(db, few, {"alpha-1": 4})
    none = add_matchup(db, published_at=TWO_DAYS_AGO)
    found = items()
    described = {m: found[f"{SITE}/matchup/{m}#results"].findtext("description") for m in (tie, few, none)}
    assert described[tie].endswith(". The vote was tied between Alpha One and Beta Two.")
    assert described[few] == "Written by Alpha One and Beta Two. Not enough votes to count."
    assert described[none].endswith(". Not enough votes to count.")


def test_feed_holds_the_fifty_newest_matchups(app, db, clock):
    ids = [add_matchup(db, published_at=T0 - timedelta(minutes=51 - number)) for number in range(51)]
    guids = list(items())
    assert len(guids) == 50 and f"{SITE}/matchup/{ids[0]}#open" not in guids
    assert guids[0] == f"{SITE}/matchup/{ids[-1]}#open"


def test_feed_escapes_text(app, db, clock):
    # prompt 'A & B <c>' parses back to exactly that text
    m = add_matchup(db, prompt="A & B <c>", published_at=TWO_DAYS_AGO)
    found = items()
    assert found[f"{SITE}/matchup/{m}#open"].findtext("title") == "New matchup: A & B <c>"
    assert found[f"{SITE}/matchup/{m}#results"].findtext("title") == "Results: A & B <c>"


def test_feed_leaves_out_what_xml_forbids(app, db, clock):
    m = add_matchup(db, prompt="A\x0bB\x00C\ufffeD\uffffE\tF", published_at=TWO_DAYS_AGO)
    found = items()
    assert found[f"{SITE}/matchup/{m}#open"].findtext("title") == "New matchup: ABCDE\tF"
    assert found[f"{SITE}/matchup/{m}#results"].findtext("title") == "Results: ABCDE\tF"


@pytest.mark.parametrize("language", ["en", "el"])
def test_the_feed_leaves_out_delete_and_the_controls_above_it(app, db, clock, language):
    # XML lets U+007F to U+009F stand, but no reader of a feed should be sent them.
    odd = "A\x7fB\x80C\x85D\x9fE\xa0F"
    m = add_matchup(db, prompt=odd, prompt_el=odd, published_at=TWO_DAYS_AGO)
    i = add_interview(db, group_title=odd, group_title_el=odd)
    prefix = "" if language == "en" else "/el"
    response = browser().get(f"{prefix}/feed.xml")
    found = {item.findtext("link"): item.findtext("title")
             for item in ET.fromstring(response.data).find("channel").findall("item")}
    for title in (found[f"{SITE}{prefix}/matchup/{m}"], found[f"{SITE}{prefix}/interviews/{i}"]):
        assert title.endswith(": ABCDE\xa0F")


def test_model_text_is_escaped(app, db, clock):
    m = add_matchup(db, texts=['<script>alert("x")</script> & more', "b", "c"], prompt="<script>p</script>",
                    published_at=TWO_DAYS_AGO)
    for path in ("/", "/arena", "/models/alpha-1", f"/matchup/{m}"):
        text = page(path)
        assert "<script>" not in text and "&lt;script&gt;" in text
    assert "&lt;script&gt;alert(&#34;x&#34;)&lt;/script&gt; &amp; more" in page("/models/alpha-1")


def test_no_get_sets_a_cookie(app, db, clock):
    # every GET route above, with and without a voting cookie: "Set-Cookie" not in headers
    m = add_matchup(db)
    returning = browser()
    returning.set_cookie(COOKIE, Signer(SECRET).vote_cookie({m: "a" * 32}))
    for client in (browser(), returning):
        for path in (*PAGES, "/feed.xml", f"/matchup/{m}", "/nothing-here"):
            assert "Set-Cookie" not in client.get(path).headers


def test_the_new_pages_are_not_cached(app, db):
    add_matchup(db)
    for path in (*PAGES, "/feed.xml"):
        assert browser().get(path).headers["Cache-Control"] == "no-store"


def test_every_page_says_it_is_written_by_ai(app, db, clock):
    # the six HTML pages and a 404
    add_matchup(db, published_at=TWO_DAYS_AGO)
    for path in (*PAGES, "/nothing-here"):
        assert BANNER in text_of(browser().get(path))


@pytest.mark.parametrize("path", ["/", "/arena", "/models", "/models/alpha-1", "/feed.xml"])
def test_a_missing_database_says_the_records_cannot_be_read(app, db, path):
    remove_database(db)
    response = browser().get(path)
    assert response.status_code == 503
    assert "The site cannot read its records right now." in text_of(response)



def test_a_departed_model_has_a_profile_once_a_matchup_has_closed(app, db, clock):
    add_matchup(db, editors=("old-1", "alpha-1", "beta-2"))
    assert browser().get("/models/old-1").status_code == 404
    clock.now = T0 + timedelta(hours=24)
    assert browser().get("/models/old-1").status_code == 200


@pytest.mark.parametrize("path", ["/", "/models", "/models/old-1", "/matchup/1", "/feed.xml"])
def test_a_departed_model_goes_by_its_stored_name(app, db, clock, path):
    m = add_matchup(db, editors=("old-1", "alpha-1", "beta-2"), texts=["One.", "Two.", "Three."])
    add_votes(db, m, {"old-1": 5})
    add_interview(db, editor_id="old-1", display_name="Older Name")
    add_interview(db, editor_id="old-1", display_name="Old One", group_id="g2", published_at=T0 + timedelta(days=1))
    add_interview(db, editor_id="old-1", display_name="Hidden", group_id="g3", published_at=T0 + timedelta(days=2),
                  withdrawn=True)   # one published interview per model and group: a unique index
    clock.now = T0 + timedelta(days=3)
    text = text_of(browser().get(path))
    assert "Old One" in text and "Hidden" not in text
    assert "old-1" not in text.replace("/models/old-1", "")   # today: "old-1, Alpha One" at home, "Written by old-1" in the feed


def test_a_departed_model_without_an_interview_goes_by_its_id(app, db, clock):
    m = add_matchup(db, editors=("old-1", "alpha-1", "beta-2"))
    clock.now = T0 + timedelta(hours=24)
    assert ">old-1</a>" in text_of(browser().get(f"/matchup/{m}"))


def test_a_departed_model_is_not_linked_before_it_has_a_profile(app, db, clock):
    m = add_matchup(db, editors=("old-1", "alpha-1", "beta-2"))
    reader = browser()
    assert view_and_react(reader, m).status_code == 303
    text = page(f"/matchup/{m}", reader)
    assert "old-1</h2>" in text and "/models/old-1" not in text
    assert '<a href="/models/alpha-1">Alpha One</a>' in text
    clock.now = LATER
    assert '<a href="/models/old-1">old-1</a>' in page(f"/matchup/{m}", reader)


def assert_dated_in_the_site_s_zone(path):
    text = page(path)
    assert '<time datetime="2026-12-25">2026-12-25</time>' in text, path
    assert "2026-12-24" not in text, path


def test_a_duel_published_late_in_the_evening_in_utc_is_dated_in_the_site_s_zone(app, db, clock):
    m = add_matchup(db, published_at=LATE)
    for path in ("/", "/arena", f"/matchup/{m}"):  # open
        assert_dated_in_the_site_s_zone(path)
    clock.now = LATE + timedelta(hours=25)
    for path in ("/", "/models/alpha-1"):  # closed
        assert_dated_in_the_site_s_zone(path)


def test_an_interview_published_late_in_the_evening_in_utc_is_dated_in_the_site_s_zone(app, db, clock):
    i = add_interview(db, published_at=LATE)
    for path in ("/", "/interviews", f"/interviews/{i}", "/questions/q01", "/models/alpha-1"):
        assert_dated_in_the_site_s_zone(path)


def test_the_feed_keeps_its_times(app, db, clock):
    add_matchup(db, published_at=LATE)
    assert [item.findtext("pubDate") for item in items().values()] == ["Thu, 24 Dec 2026 23:12:00 +0000"]
