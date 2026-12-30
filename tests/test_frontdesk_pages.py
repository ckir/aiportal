import html
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path

import pytest
from frontdesk_app import (
    BANNER,
    CONFIG,
    COOKIE,
    NOT_FOUND,
    SECRET,
    SITE,
    browser,
    feed,
    items,
    page,
    remove_database,
    text_of,
    view_and_react,
)
from frontdesk_data import T0, add_interview, add_matchup, add_votes

from aiportal.db import to_db, transaction
from aiportal.frontdesk.identity import Signer

LATER = T0 + timedelta(hours=25)
LATE = datetime(2026, 12, 24, 23, 12, tzinfo=UTC)  # already the 25th in the site's zone
TWO_DAYS_AGO = T0 - timedelta(days=2)
NAMES = ("Alpha One", "Beta Two", "Gamma Three")
PAGES = ("/", "/arena", "/models", "/models/alpha-1", "/about")


def rows(text):
    """The cells of each row of the page's table, tags removed."""
    return [
        [re.sub(r"<[^>]+>", "", cell).strip() for cell in re.findall(r"<td[^>]*>(.*?)</td>", row, re.DOTALL)]
        for row in re.findall(r"<tr>(.*?)</tr>", text, re.DOTALL)
        if "<td" in row
    ]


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
    assert text.index("No matchup is open for voting right now.") < text.index("Recent results")
    assert "An old question?" in text


def test_home_shows_the_ten_most_recently_closed(app, db, clock):
    for number in range(11):
        add_matchup(db, published_at=T0 - timedelta(days=20 - number), prompt=f"Question number {number}.")
    add_matchup(db, published_at=T0 - timedelta(days=30), voting_hours=29 * 24, prompt="Closed last.")
    text = page("/")
    assert text.index("Closed last.") < text.index("Question number 10.") < text.index("Question number 2.")
    assert "Question number 1." not in text and "Question number 0." not in text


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
    before, after = page("/").split("Recent results")
    assert "Which one?" not in before and "Which one?" in after
    assert "Alpha One, Beta Two, Gamma Three" in after
    assert "· closed</span>" in page("/arena")
    assert list(items()) == [f"{SITE}/matchup/{m}#results", f"{SITE}/matchup/{m}#open"]
    assert "Which one?" in page("/models/alpha-1")


def test_models_before_any_matchup_closes(app, db):
    assert "No matchup has closed yet." in page("/models")
    add_matchup(db)
    assert "No matchup has closed yet." in page("/models")


def test_models_ranks_rated_models_and_names_the_unrated(app, db, clock):
    # three closed matchups alpha 5 - beta 0, one closed matchup gamma 5 - alpha 0:
    # rows in order Alpha One, Beta Two, Gamma Three; Gamma's rating cell is "Not enough votes yet"
    for _ in range(3):
        add_votes(db, add_matchup(db, editors=("alpha-1", "beta-2"), published_at=TWO_DAYS_AGO), {"alpha-1": 5})
    add_votes(db, add_matchup(db, editors=("gamma-3", "alpha-1"), published_at=TWO_DAYS_AGO), {"gamma-3": 5})
    text = page("/models")
    alpha, beta, gamma = rows(text)
    assert [alpha[0], alpha[1], *alpha[3:]] == ["1", "Alpha One", "4", "3", "15-5"]
    assert [beta[0], beta[1], *beta[3:]] == ["2", "Beta Two", "3", "0", "0-15"]
    assert gamma == ["", "Gamma Three", "Not enough votes yet", "1", "1", "5-0"]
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


def test_a_profile_of_a_roster_model_with_nothing_yet(app):
    text = page("/models/alpha-1")
    for expected in ("Alpha One", "A maker", "Alpha", "Not enough votes yet", "No requests counted yet.",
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


def test_about_states_the_rules(app):
    # contains "written by an AI model", no voting period in hours, "one counted vote per network", "cookie", "5" and "3"
    text = page("/about")
    assert "24 hours" not in text  # the voting period is a newsroom setting
    for expected in ("written by an AI model", "or until voting closes", "one counted vote per network", "cookie",
                     f"at least {CONFIG.min_votes_per_matchup} counted votes",
                     f"at least {CONFIG.min_matchups_for_rating} such matchups",
                     "To report a problem, write to the site&#39;s operator."):
        assert expected in text


def text_lines(page_text):
    """The text of the page's own part, tags removed: one paragraph or heading per line."""
    main = re.search(r"<main>(.*)</main>", page_text, re.DOTALL).group(1)
    ended = re.sub(r"</(h[1-6]|p)>", "\n", " ".join(main.split()))
    lines = (" ".join(html.unescape(re.sub(r"<[^>]+>", "", line)).split()) for line in ended.split("\n"))
    return "".join(f"{line}\n" for line in lines if line)


def test_about_is_the_approved_text(app):
    # The owner approved the whole page: any change of it is a change of this file.
    approved = (Path(__file__).parent / "data" / "about.txt").read_text(encoding="utf-8")
    assert text_lines(page("/about")) == approved


def test_about_says_what_is_kept_about_a_voter(app):
    text = page("/about")
    assert (
        "<p>When you vote, the site does not store your address. It stores a scrambled fingerprint of the network"
        " range your address belongs to, so that one range gets one counted vote per matchup. Someone holding the"
        " site&#39;s database could work out which range a fingerprint stands for; they could not see your exact"
        " address.</p>"
    ) in text
    assert (
        "<p>The site counts how many pages it serves each day. The count includes visits by robots and says"
        " nothing about who visited.</p>"
    ) in text
    assert "salted digest" not in text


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
    # the five HTML pages and a 404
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
