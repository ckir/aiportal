"""Both languages: the addresses, the catalogue and the frame of a page."""

import html
import re
import sqlite3
import xml.etree.ElementTree as ET
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from flask import abort
from frontdesk_app import (
    CONFIG,
    COOKIE,
    COUNT_COOKIE,
    OPERATOR,
    SECRET,
    SITE,
    browser,
    form,
    page,
    remove_database,
    text_of,
)
from frontdesk_data import (
    T0,
    add_interview,
    add_matchup,
    add_painting,
    add_portrait,
    add_translation,
    add_votes,
)

from aiportal.frontdesk import texts as catalogue
from aiportal.frontdesk.app import create_app
from aiportal.frontdesk.reading import duel_readings
from aiportal.frontdesk.texts import LANGUAGES, language_of, load_texts, translated_by

PAGES = ("/", "/arena", "/interviews", "/models", "/about", "/privacy")
SOURCE = Path(__file__).parents[1] / "src" / "aiportal" / "frontdesk"
TEXTS = load_texts()
QUESTIONS = (("q01", "Πρώτη ερώτηση;", "Πρώτη ερώτηση;"), ("q02", "Δεύτερη ερώτηση;", "Δεύτερη ερώτηση;"))
GREEK_PROMPT = "Τι θα αλλάζατε;"


def filled(db, *, prompt=GREEK_PROMPT):
    """One of everything, its texts in Greek: a closed duel, an open one, two interviews, a portrait."""
    closed = add_matchup(db, published_at=T0 - timedelta(days=2), prompt=prompt, texts=["Ένα.", "Δύο.", "Τρία."])
    add_votes(db, closed, {"alpha-1": 1})
    opened = add_matchup(db, prompt=prompt, texts=["Τέσσερα.", "Πέντε.", "Έξι."])
    interview = add_interview(db, group_title="Για την ύπαρξη", questions=QUESTIONS, texts=["Ναι.", "Όχι."])
    reworded = (("q01", "Άλλη διατύπωση;", "Άλλη διατύπωση;"), QUESTIONS[1])
    add_interview(db, editor_id="beta-2", display_name="Beta Two", group_title="Για την ύπαρξη",
                  published_at=T0 - timedelta(days=1), questions=reworded, texts=["Ίσως.", "Μπορεί."])
    add_portrait(db, words="Είμαι εξήντα.")
    return {"closed": closed, "open": opened, "interview": interview}


def pieces(made):
    return (f"/matchup/{made['open']}", f"/matchup/{made['closed']}", f"/interviews/{made['interview']}",
            "/questions/q01", "/models/alpha-1", "/models/gamma-3")


def says(response, name):
    """The answer's text, which holds the Greek of the catalogue's `name`."""
    text = text_of(response)
    assert TEXTS[name]["el"] in html.unescape(text), name
    return text


def vote(client, matchup, choice="1", **data):
    token, _ = form(client.get(f"/el/matchup/{matchup}"))
    return client.post(f"/el/matchup/{matchup}/react", data={"token": token, "choice": choice} | data)


def refused_requests(made, patch):
    """One answer for each error message a request can bring about under /el/."""
    open_one = f"/el/matchup/{made['open']}/react"
    seen = [says(browser().get("/el/nothing"), "not_found"),
            says(browser().post("/el/arena", data={"x": "1"}), "method_not_allowed"),
            says(browser().post("/el/arena"), "length_required"),
            says(browser("10.0.11.1").post(open_one, data={"x": "a" * 20_000}), "too_large"),
            says(browser("10.0.12.1").post(open_one, data={"choice": "1"}), "out_of_date"),
            says(browser("10.0.13.1").post(open_one, headers={"Origin": "https://elsewhere.test"}, data={"x": "1"}),
                 "foreign_request"),
            says(browser("").get(f"/el/matchup/{made['open']}"), "unavailable"),
            says(browser("").post(open_one, data={"choice": "1"}), "unavailable"),
            says(browser("10.0.14.1").post(f"/el/matchup/{made['closed']}/react", data={"choice": "1"}),
                 "voting_closed"),
            says(browser("10.0.15.1").post("/el/privacy/stop", data={"value": "x"}), "stop_out_of_date")]
    for _ in range(CONFIG.reactions_per_minute):
        browser("10.0.16.1").post("/el/privacy/stop", data={"value": "x"})
    seen.append(says(browser("10.0.16.1").post("/el/privacy/stop", data={"value": "x"}), "too_many"))

    counted = browser("10.0.17.1")
    assert vote(counted, made["open"], count="yes").status_code == 303
    value = re.search(r'name="value" value="([^"]*)"', page("/el/privacy", counted)).group(1)
    voting = browser("10.0.18.1")
    token, _ = form(voting.get(f"/el/matchup/{made['open']}"))

    def fail(error):
        def raising(*args, **kwargs):
            raise error("private text")
        return raising

    patch.setattr("aiportal.frontdesk.app.record_reaction", fail(sqlite3.OperationalError))
    patch.setattr("aiportal.counting.stop", fail(sqlite3.OperationalError))
    seen.append(says(voting.post(open_one, data={"token": token, "choice": "1"}), "cannot_save"))
    seen.append(says(counted.post("/el/privacy/stop", data={"value": value}), "cannot_do"))
    patch.setattr("aiportal.frontdesk.app.list_matchups", fail(sqlite3.OperationalError))
    seen.append(says(browser().get("/el/arena"), "cannot_read"))
    patch.setattr("aiportal.frontdesk.app.list_matchups", fail(RuntimeError))
    seen.append(says(browser().get("/el/arena"), "went_wrong"))
    return seen


def greek_pages(db, clock, monkeypatch, roster):
    """Every kind of page under /el/: with nothing published; filled, with a duel open, voted on (counted, not
    counted, skipped) and closed, for a reader who is counted and one who is not; a model with nothing
    published; every error message that a request can bring about, the server's failures made to happen; and,
    a day later, with no duel open."""
    seen = [page("/el" + path) for path in PAGES]
    made = filled(db)
    # One more request for two models: the third keeps one, which has a text of its own.
    add_matchup(db, editors=("alpha-1", "beta-2"), published_at=T0 - timedelta(days=3), prompt=GREEK_PROMPT)
    voter = browser("198.51.100.1")
    assert vote(voter, made["open"], count="yes").status_code == 303
    second = browser("198.51.100.2")  # one network: its vote is not counted
    third = browser("198.51.100.3")
    vote(second, made["open"])
    vote(third, made["open"], "skip")
    bare = f"/models/{roster.editors[0].id}"
    seen += [page("/el" + path) for path in (*PAGES, *pieces(made), bare)]
    seen += [page(f"/el/matchup/{made['open']}", client) for client in (voter, second, third)]
    seen.append(page("/el/privacy", voter))
    other = add_matchup(db, prompt=GREEK_PROMPT, published_at=T0 - timedelta(minutes=1))
    seen.append(says(voter.get(f"/el/matchup/{other}"), "browser_is_counted"))
    delivered = TEXTS["delivered_many"]["el"].format(delivered=2, requested=2)
    seen.append(page("/el/models/alpha-1"))
    assert delivered in seen[-1]
    with monkeypatch.context() as patch:
        seen += refused_requests(made, patch)
    # The front page and the list of models with an English face, then with a Greek one and Greek openings.
    add_painting(db, editor_id="alpha-1")
    seen += [says(browser().get("/el/"), "face_words_english"), page("/el/models")]
    portrait = db.execute("SELECT id FROM portrait").fetchone()[0]
    add_painting(db, editor_id="alpha-1", language="el",
                 sources=[("translation", add_translation(db, "portrait", portrait, translator="Epsilon"))])
    for number in (made["open"], made["closed"]):
        add_translation(db, "duel", number)
    seen += [says(browser().get("/el/"), "authors_hidden"), page("/el/models")]
    assert seen[-2].count('class="original"') == 1 and "/paintings/alpha-1/el/middle.webp" in seen[-2]
    # The model's page with the Greek face and with the plain portrait, the interviews in Greek.
    seen.append(says(browser().get("/el/models/alpha-1"), "repainted"))
    add_translation(db, "interview", made["interview"])
    seen += [page(f"/el/interviews/{made['interview']}"), page("/el/questions/q01")]
    db.execute("DELETE FROM painting WHERE language = 'el'")
    seen.append(says(browser().get("/el/models/alpha-1"), "face_words_english"))
    clock.advance(days=2)
    seen.append(says(browser().get("/el/"), "none_open"))
    assert seen[-1].count('class="original"') == 1
    for name in ("no_requests", "nothing_under_byline"):
        says(browser().get("/el" + bare), name)  # the page is among those above
    return seen


def feed_of(path):
    response = browser().get(path)
    assert response.status_code == 200
    assert response.headers["Content-Type"] == "application/rss+xml; charset=utf-8"
    assert response.headers["Cache-Control"] == "no-store"
    return ET.fromstring(response.data).find("channel")


def told(item):
    return item.findtext("title"), item.findtext("description")


def test_the_greek_feed_speaks_greek_and_leads_to_the_greek_pages(app, db):
    clear = add_matchup(db, published_at=T0 - timedelta(days=4), prompt="A clear question?",
                        prompt_el="Μια καθαρή ερώτηση;")
    add_votes(db, clear, {"alpha-1": 4, "beta-2": 2, "gamma-3": 1})
    tie = add_matchup(db, published_at=T0 - timedelta(days=3), prompt="A tied question?")
    add_votes(db, tie, {"alpha-1": 3, "beta-2": 3})
    few = add_matchup(db, editors=("alpha-1", "beta-2"), published_at=T0 - timedelta(days=2))
    opened = add_matchup(db, prompt="A new question?", prompt_el="Μια νέα ερώτηση;")
    add_votes(db, opened, {"beta-2": 9})
    interview = add_interview(db, published_at=T0 - timedelta(days=1), group_title_el="Για την ύπαρξή του")

    channel, english = feed_of("/el/feed.xml"), feed_of("/feed.xml")
    assert channel.findtext("language") == "el" and english.find("language") is None
    assert channel.findtext("title") == "aiportal" and channel.findtext("link") == f"{SITE}/el/"
    assert channel.findtext("description") == TEXTS["banner"]["el"]
    found = {item.findtext("guid"): item for item in channel.findall("item")}
    theirs = [item.findtext("guid") for item in english.findall("item")]
    assert list(found) == [guid.replace(SITE, f"{SITE}/el") for guid in theirs] and not set(found) & set(theirs)
    assert all(guid == f"{item.findtext('link')}#{guid.split('#')[1]}" for guid, item in found.items())
    assert [item.findtext("pubDate") for item in found.values()] == [
        item.findtext("pubDate") for item in english.findall("item")]

    def at(kind, number, fragment):
        return told(found[f"{SITE}/el/{kind}/{number}#{fragment}"])

    invitation = ("Διαβάστε τις απαντήσεις και ψηφίστε. Τα ονόματα των μοντέλων φαίνονται αφού ψηφίσετε ή επιλέξετε"
                  " παράλειψη, ή όταν κλείσει η ψηφοφορία.")
    assert at("matchup", opened, "open") == ("Νέα αναμέτρηση: Μια νέα ερώτηση;", invitation)
    assert at("matchup", clear, "results") == (
        "Αποτελέσματα: Μια καθαρή ερώτηση;",
        ("Έγραψαν: Alpha One, Beta Two και Gamma Three. Προτιμήθηκε η απάντηση του μοντέλου Alpha One, με 4 από 7"
         " μετρημένες ψήφους."))
    assert at("matchup", tie, "results") == (   # no Greek wording is stored: the English one
        "Αποτελέσματα: A tied question?",
        "Έγραψαν: Alpha One, Beta Two και Gamma Three. Ισοψηφία ανάμεσα στα μοντέλα Alpha One και Beta Two.")
    assert at("matchup", few, "results") == (
        "Αποτελέσματα: What would you change?",
        "Έγραψαν: Alpha One και Beta Two. " + TEXTS["too_few"]["el"])
    assert at("interviews", interview, "interview") == (
        "Συνέντευξη με το Alpha One: Για την ύπαρξή του",
        "Υπογεγραμμένη συνέντευξη: το μοντέλο απαντά με το δικό του όνομα.")
    whole = ET.tostring(found[f"{SITE}/el/matchup/{opened}#open"], encoding="unicode")
    assert f"{SITE}/el/matchup/{opened}#results" not in found
    assert not any(secret in whole for secret in ("Alpha One", "Beta Two", "Gamma Three", "An answer by"))


@pytest.mark.parametrize(("path", "language"), [("/", "en"), ("/el", "el"), ("/el/", "el"), ("/el/arena", "el"),
                                               ("/elephant", "en"), ("/arena/el/", "en")])
def test_the_address_alone_says_the_language(path, language):
    assert language_of(path) == language


@pytest.mark.parametrize("path", PAGES)
def test_each_page_stands_in_both_languages_and_names_the_other(app, path):
    for address, language, other in ((path, "en", "/el" + path), ("/el" + path, "el", path)):
        text = page(address)
        assert f'<html lang="{language}">' in text
        assert f'hreflang="el" href="{SITE}/el{path}"' in text and f'hreflang="en" href="{SITE}{path}"' in text
        assert f'hreflang="x-default" href="{SITE}{path}"' in text
        assert f'<a class="switch" href="{other}"' in text
        feed = "/el/feed.xml" if language == "el" else "/feed.xml"
        assert f'<link rel="alternate" type="application/rss+xml" title="aiportal" href="{feed}">' in text


def test_the_switch_names_each_language_in_itself(app):
    assert '<a class="switch" href="/el/" lang="el"><span class="own-font">Ελληνικά</span></a>' in page("/")
    assert '<a class="switch" href="/" lang="en">English</a>' in page("/el/")


def test_the_banner_says_on_greek_pages_that_the_greek_is_a_translation(app):
    assert TEXTS["banner"]["en"] == "Everything on this site is written by AI models."
    # The questions of the interviews are their owner's own Greek: only the translations are said to be an AI's.
    assert "γραμμένα από μοντέλα τεχνητής νοημοσύνης. Οι μεταφράσεις στα ελληνικά γίνονται από τεχνητή νοημοσύνη." in page("/el/")


@pytest.mark.parametrize(("path", "name"), [("/", "home"), ("/arena", "arena"), ("/about", "about"),
                                            ("/models/alpha-1", "profile"), ("/privacy", "privacy")])
def test_the_page_carries_its_name_and_the_head_leads_home(app, path, name):
    for address, language in ((path, "en"), ("/el" + path, "el")):
        text = page(address)
        assert f'<body class="{name}">' in text
        home = "/" if language == "en" else "/el/"
        assert f'<a class="brand" href="{home}" title="{TEXTS["home"][language]}">aiportal</a>' in text
        assert text.count('aria-current="page"') == (name in ("arena", "about"))
        nav = re.search(r"<nav>(.*?)</nav>", text, re.DOTALL).group(1)
        assert re.findall(r'<a class="(\w+)"', nav) == ["brand", "switch"]
        assert nav.index('class="switch"') > nav.rindex("feed.xml")
    # An error is not the page its address names.
    assert '<body class="message">' in text_of(browser().get("/matchup/999"))
    assert '<body class="message">' in text_of(browser().get("/el/nothing"))


def links(text):
    """Every link and form of the page but the hreflang ones, which name both languages."""
    found = []
    for tag in re.findall(r"<(?:a|form|link|img)\b[^>]*>", text):
        if "hreflang=" not in tag:
            found += [(tag, address) for address in re.findall(r'(?:href|action|src)="([^"]*)"', tag)]
    return found


def test_a_greek_page_links_only_to_greek_pages(app, db, clock, monkeypatch, roster):
    checked = 0
    for text in greek_pages(db, clock, monkeypatch, roster):
        for tag, address in links(text):
            internal = address.removeprefix(SITE)
            if not internal.startswith("/") or 'class="switch"' in tag or 'class="original"' in tag:
                continue
            if internal.startswith(("/static/", "/portraits/", "/paintings/")):
                continue
            assert internal.startswith("/el/"), tag
            checked += 1
    assert checked > 50


def test_no_english_of_the_catalogue_stands_on_a_greek_page(app, db, clock, monkeypatch, roster):
    english = set()
    for entry in TEXTS.values():
        longest = max(re.split(r"\{\w+\}", entry["en"]), key=len).strip()
        if len(longest.split()) > 1:
            english.add(longest)
    assert len(english) > 40
    for text in greek_pages(db, clock, monkeypatch, roster):
        read = html.unescape(text)
        assert not [words for words in english if words in read]


def test_a_models_english_is_marked_as_such_on_greek_pages(app, db):
    made = filled(db)
    assert '<h1 lang="en">' in page(f"/el/matchup/{made['open']}")
    assert '<div class="text" lang="en">' in page(f"/el/interviews/{made['interview']}")
    for path in pieces(made):
        assert ' lang="en"' not in page(path).replace('<html lang="en">', "")


def marked(text):
    """What a Greek page marks as English, but the originals under a translation and the switch."""
    text = re.sub(r"<details>.*?</details>", "", text.split("<main>")[1], flags=re.DOTALL)
    return re.findall(r'<(\w+)[^>]* lang="en"', text)


def test_an_interview_is_greek_as_a_whole_or_not_at_all(app, db):
    interview = add_interview(db, texts=["One. Two.", "Three."])
    says_so = TEXTS["text_not_translated"]["el"]
    before = page(f"/el/interviews/{interview}")
    assert before.count(says_so) == 1 and marked(before) == ["div", "div"] and "<details" not in before
    assert '<span id="a1-1">Two.</span>' in before
    translation = add_translation(db, "interview", interview, translator="Delta")
    text = page(f"/el/interviews/{interview}")
    assert says_so not in text and marked(text) == []
    assert '<span id="a1-1">Ελληνικά: Two.</span>' in text and '<span id="a2-0">Ελληνικά: Three.</span>' in text
    assert text.count(translated_by(["Delta"], "el")) == text.count("<details>") == 2
    assert text.count('<div class="text" lang="en">') == 2  # the originals
    english = page(f"/interviews/{interview}")
    assert "Ελληνικά: " not in english and "Delta" not in english and TEXTS["text_not_translated"]["en"] not in english
    db.execute("DELETE FROM translation_part WHERE translation_id = ? AND text_id ="
               " (SELECT max(id) FROM interview_answer)", (translation,))
    assert page(f"/el/interviews/{interview}") == before


def test_a_models_page_marks_each_piece_by_itself(app, db):
    portrait = add_portrait(db, words="I am sixty.")
    plain = add_matchup(db, published_at=T0 - timedelta(days=2), texts=["One.", "b", "c"], prompt="First?")
    greek = add_matchup(db, published_at=T0 - timedelta(days=3), texts=["Two.", "b", "c"], prompt="Second?")
    db.execute("UPDATE matchup SET prompt_text_el = 'Δεύτερη;' WHERE id = ?", (greek,))
    add_translation(db, "duel", greek, translator="Epsilon")
    says_so, credit = TEXTS["text_not_translated"]["el"], translated_by(["Epsilon"], "el")
    text = page("/el/models/alpha-1")
    [first, second] = re.findall(r"<article.*?</article>", text, re.DOTALL)
    [figure] = re.findall(r"<figure.*?</figure>", text, re.DOTALL)
    for piece in (figure, first):
        assert piece.count(says_so) == 1 and '<div class="text" lang="en">' in piece and "<details" not in piece
    assert f'<a href="/el/matchup/{plain}" lang="en">First?</a>' in first
    assert f'<span id="d{plain}-0">One.</span>' in first and credit not in first
    assert f'<a href="/el/matchup/{greek}">Δεύτερη;</a>' in second and "Second?" not in second
    assert f'<span id="d{greek}-0">Ελληνικά: Two.</span>' in second
    assert says_so not in second and second.count(credit) == 1
    add_translation(db, "portrait", portrait, translator="Delta")
    [figure] = re.findall(r"<figure.*?</figure>", page("/el/models/alpha-1"), re.DOTALL)
    assert '<span id="w-0">Ελληνικά: I am sixty.</span>' in figure and says_so not in figure
    assert translated_by(["Delta"], "el") in figure
    english = page("/models/alpha-1")
    assert ' lang="' not in english.split("<main>")[1] and "Ελληνικά" not in english.split("<main>")[1]
    assert "Second?" in english and "Δεύτερη;" not in english and "Epsilon" not in english


def test_only_a_greek_page_asks_for_the_translation_of_each_closed_duel_once(app, db, monkeypatch):
    closed = [add_matchup(db, published_at=T0 - timedelta(days=days)) for days in (2, 3)]
    add_matchup(db)
    asked = []

    def watched(db, matchup_id, language):
        asked.append(matchup_id)
        return duel_readings(db, matchup_id, language)

    monkeypatch.setattr("aiportal.frontdesk.pages.duel_readings", watched)
    assert "An answer by alpha-1." in page("/models/alpha-1") and asked == []
    assert "An answer by alpha-1." in page("/el/models/alpha-1") and asked == closed


def test_the_greek_wording_stands_alone_on_a_greek_page(app, db):
    interview = add_interview(db, group_title="On memory", group_title_el="Για τη μνήμη")
    other = add_interview(db, editor_id="beta-2", display_name="Beta Two", published_at=T0 - timedelta(days=1),
                          questions=(("q01", "Old one?", "Παλιά;"),))
    text = page(f"/el/interviews/{interview}")
    assert '<a href="/el/questions/q01">1. Πρώτη ερώτηση;</a>' in text and "Για τη μνήμη" in text
    assert "First question?" not in text and "On memory" not in text and 'class="greek"' not in text
    assert f'<a href="/el/interviews/{interview}">Alpha One: Για τη μνήμη</a>' in page("/el/interviews")
    assert f'<a href="/el/interviews/{interview}">Για τη μνήμη</a>' in page("/el/models/alpha-1")
    text = page("/el/questions/q01")
    assert "<title>Πρώτη ερώτηση; - aiportal</title>" in text and "<h1>Πρώτη ερώτηση;</h1>" in text
    assert f"{TEXTS['asked_as']['el']} Παλιά;" in text and f'<a href="/el/interviews/{other}">Beta Two</a>' in text
    for english in ("First question?", "Old one?", "On memory", 'class="greek"'):
        assert english not in text


def test_a_wording_without_greek_is_english_and_marked(app, db):
    add_interview(db, group_title="On memory", group_title_el="", questions=(("q01", "First?", ""),))
    assert '<a href="/el/questions/q01" lang="en">1. First?</a>' in page("/el/interviews/1")
    assert '<h1 lang="en">First?</h1>' in page("/el/questions/q01")
    for path in ("/el/interviews", "/el/models/alpha-1"):
        assert re.search(r'<a href="/el/interviews/1" lang="en">(Alpha One: )?On memory</a>', page(path)), path
    for path in ("/el/interviews/1", "/el/questions/q01"):
        assert '<span lang="en">On memory</span>' in page(path), path
    for path in ("/interviews/1", "/questions/q01"):
        assert 'class="greek"' not in page(path)


def test_a_greek_question_page_says_of_each_answer_whose_words_it_holds(app, db):
    add_interview(db, texts=["One.", "Two."])
    greek = add_interview(db, editor_id="beta-2", display_name="Beta Two", texts=["Three.", "Four."])
    add_translation(db, "interview", greek, translator="Delta")
    says_so, credit = TEXTS["text_not_translated"]["el"], translated_by(["Delta"], "el")
    for question, own, others in (("q01", "Three.", "One."), ("q02", "Four.", "Two.")):
        text = page(f"/el/questions/{question}")
        [first, second] = re.findall(r"<article.*?</article>", text, re.DOTALL)
        assert f"<span>Ελληνικά: {own}</span>" in first and first.count(credit) == 1 and says_so not in first
        assert '<div class="text" lang="en">' in second and f"<span>{others}</span>" in second
        assert second.count(says_so) == 1 and credit not in second
        assert " id=" not in text and " id=" not in page(f"/questions/{question}")


def test_a_rewording_in_english_alone_is_not_told_on_a_greek_page(app, db):
    add_interview(db)
    add_interview(db, editor_id="beta-2", display_name="Beta Two", published_at=T0 - timedelta(days=1),
                  questions=(("q01", "Old one?", "Πρώτη ερώτηση;"),))
    assert page("/questions/q01").count(TEXTS["asked_as"]["en"]) == 1
    assert TEXTS["asked_as"]["el"] not in page("/el/questions/q01")


def test_no_id_stands_twice_on_a_page(app, db):
    portrait = add_portrait(db, words="I am sixty. I wait.")
    duels = [add_matchup(db, published_at=T0 - timedelta(days=days), texts=["One. Two.", "b", "c"]) for days in (2, 3)]
    interview = add_interview(db, texts=["One. Two.", "Three. Four."])
    for kind, number in (("portrait", portrait), ("duel", duels[0]), ("interview", interview)):
        add_translation(db, kind, number)
    model = [f"w-{n}" for n in (0, 1)] + [f"d{duel}-{n}" for duel in duels for n in (0, 1)]
    for prefix in ("", "/el"):
        for path, expected in (("/models/alpha-1", model), (f"/interviews/{interview}",
                                                             ["a1-0", "a1-1", "a2-0", "a2-1"])):
            assert re.findall(r' id="([^"]*)"', page(prefix + path)) == expected


def blocks(text):
    """The answers on the front page."""
    return re.findall(r"<article>(.*?)</article>", text, re.DOTALL)


def test_a_greek_front_with_a_translated_duel_names_the_translator_once(app, db):
    made = add_matchup(db, texts=["One.", "Two.", "Three."])
    add_translation(db, "duel", made, translator="Delta + Epsilon")
    text = page("/el/")
    found = blocks(text)
    assert len(found) == 3 and all("Ελληνικά: " in block and "lang=" not in block for block in found)
    credit = translated_by(["Delta + Epsilon"], "el")
    link = f'<a class="original" href="/matchup/{made}">{TEXTS["original"]["el"]}</a>'
    assert text.count(credit) == text.count(link) == text.count('class="original"') == 1
    assert not any(credit in block or link in block for block in found)
    assert found[-1] in text.split(credit)[0]
    english = page("/")
    assert 'class="original"' not in english and "Delta" not in english and "Ελληνικά: " not in english


@pytest.mark.parametrize("how", ["making", "withdrawn", "a text is missing", "none"])
def test_a_greek_front_with_a_duel_not_wholly_translated_shows_marked_english(app, db, how):
    made = add_matchup(db, texts=["One.", "Two.", "Three."])
    if how != "none":
        translation = add_translation(db, "duel", made, state="public" if how == "a text is missing" else how)
        if how == "a text is missing":
            db.execute("DELETE FROM translation_part WHERE translation_id = ? AND text_id ="
                       " (SELECT max(id) FROM entry)", (translation,))
    text = page("/el/")
    found = blocks(text)
    assert [re.search(r'<p lang="en"><a [^>]*>(.*?)</a></p>', block).group(1) for block in found] == [
        "Three.", "Two.", "One."]
    assert "Ελληνικά: " not in text and 'class="original"' not in text and "Delta" not in text
    assert 'lang="en"' not in "".join(blocks(page("/")))


@pytest.mark.parametrize("hours", [1, 25])
def test_prompts_and_titles_are_greek_where_they_are_stored_and_else_marked_english(app, db, clock, hours):
    """The duel shown, the lists of the front page and the arena; open and closed."""
    for days, greek in ((0, None), (0.01, "Πρώτο;"), (3, None), (4, "Δεύτερο;")):
        made = add_matchup(db, published_at=T0 - timedelta(days=days), prompt=f"Prompt {days}?")
        db.execute("UPDATE matchup SET prompt_text_el = ? WHERE id = ?", (greek, made))
    add_interview(db, group_title="On memory", group_title_el="Για τη μνήμη")
    clock.now = T0 + timedelta(hours=hours)
    for path in ("/el/", "/el/arena"):
        text = page(path)
        for prompt in ("Prompt 0?", "Prompt 3?"):
            assert re.search(rf'<a href="/el/matchup/\d+" lang="en">{re.escape(prompt)}</a>', text), prompt
        for prompt in ("Πρώτο;", "Δεύτερο;"):
            assert re.search(rf'<a href="/el/matchup/\d+">{prompt}</a>', text), prompt
        assert "Prompt 0.01?" not in text and "Prompt 4?" not in text
    for path in ("/", "/arena"):
        text = page(path)
        assert "Πρώτο;" not in text and "Prompt 0.01?" in text and "Prompt 4?" in text
        assert ' lang="en"' not in text.replace('<html lang="en">', "")
    assert re.search(r'<a href="/el/interviews/\d+">Alpha One: Για τη μνήμη</a>', page("/el/"))
    assert re.search(r'<a href="/interviews/\d+">Alpha One: On memory</a>', page("/"))


def test_an_interview_without_a_greek_title_is_marked_english(app, db):
    add_interview(db, group_title="On memory", group_title_el="")
    assert re.search(r'<a href="/el/interviews/\d+" lang="en">Alpha One: On memory</a>', page("/el/"))


def test_the_large_face_says_on_the_greek_front_whose_words_it_holds(app, db):
    portrait = add_portrait(db)
    add_painting(db, editor_id="alpha-1")
    english_words = TEXTS["face_words_english"]["el"]
    text = page("/el/")
    assert text.count(english_words) == 1 and "/paintings/alpha-1/en/middle.webp" in text
    first = add_translation(db, "portrait", portrait, translator="Delta")
    second = add_translation(db, "interview", add_interview(db), translator="Epsilon")
    add_painting(db, editor_id="alpha-1", language="el", sources=[("translation", first), ("translation", second)])
    text = page("/el/")
    assert text.count(translated_by(["Delta", "Epsilon"], "el")) == 1 and english_words not in text
    assert "/paintings/alpha-1/el/middle.webp" in text and "/paintings/alpha-1/el/near.webp" in text
    assert TEXTS["face_alt"]["el"].format(name="Alpha One") in text
    english = page("/")
    assert "/paintings/alpha-1/en/middle.webp" in english
    assert "Delta" not in english and TEXTS["face_words_english"]["en"] not in english


def test_each_piece_names_itself_in_the_other_language(app, db):
    for path in pieces(filled(db)):
        for address, other in ((path, "/el" + path), ("/el" + path, path)):
            text = page(address)
            assert f'<a class="switch" href="{other}"' in text
            assert f'hreflang="en" href="{SITE}{path}"' in text and f'hreflang="el" href="{SITE}/el{path}"' in text


def refusals(db, made):
    """(status, response) for wrong addresses and refused requests, all under /el/."""
    client = browser()
    return [
        (404, client.get("/el/nothing")),
        (404, client.get("/el/matchup/999")),
        (404, client.get("/el/models/nobody")),
        (405, client.post("/el/arena", data={"x": "1"})),
        (400, client.post(f"/el/matchup/{made}/react", data={"token": "x", "choice": "1"})),
    ]


def check_refusal(response, status, language):
    text = text_of(response)
    assert response.status_code == status and f'<html lang="{language}">' in text
    assert "hreflang" not in text and 'name="description"' not in text
    other = "/" if language == "el" else "/el/"
    assert f'<a class="switch" href="{other}"' in text
    return text


def test_a_refusal_under_el_is_greek_and_leads_to_greek_pages(app, db):
    made = add_matchup(db)
    for status, response in refusals(db, made):
        text = check_refusal(response, status, "el")
        assert not [address for tag, address in links(text) if address.startswith("/") and 'class="switch"' not in tag
                    and not address.startswith(("/el/", "/static/"))]
    assert TEXTS["not_found"]["el"] in text_of(browser().get("/el/nothing"))
    refused = text_of(refusals(db, made)[-1][1])
    assert html.escape(TEXTS["out_of_date"]["el"]) in refused
    assert f'<a href="/el/matchup/{made}">{TEXTS["back_to_matchup"]["el"]}</a>' in refused
    assert "GET" in browser().post("/el/arena", data={"x": "1"}).headers["Allow"]


def test_an_address_that_only_begins_like_greek_is_english(app):
    check_refusal(browser().get("/elephant"), 404, "en")


@pytest.mark.parametrize("pair", [("/el/nothing", "/el/something-else"), ("/el/matchup/998", "/el/matchup/999"),
                                  ("/el/models/nobody", "/el/models/somebody"), ("/nothing", "/matchup/999")])
def test_nothing_of_a_refused_address_is_in_the_answer(app, pair):
    first, second = (browser().get(path) for path in pair)
    assert first.status_code == second.status_code == 404 and first.data == second.data


def test_an_unreadable_database_on_a_greek_page(app, db):
    remove_database(db)
    response = browser().get("/el/arena")
    text = check_refusal(response, 503, "el")
    assert TEXTS["cannot_read"]["el"] in text and '<a href="/el/privacy">' in text


@pytest.mark.parametrize(("status", "name", "greek"), [(418, "I&#39;m a teapot", "refused"),
                                                      (501, "Not Implemented", "cannot_do")])
def test_a_status_the_catalogue_lacks(app, db, monkeypatch, status, name, greek):
    monkeypatch.setattr("aiportal.frontdesk.app.list_matchups", lambda db: abort(status))
    english, el = browser().get("/arena"), browser().get("/el/arena")
    assert english.status_code == el.status_code == status
    assert name in text_of(english) and TEXTS[greek]["el"] in text_of(el)


@pytest.mark.parametrize("method", ["get", "head"])
def test_el_leads_to_the_greek_front_page_by_one_relative_step(db, tmp_path, clock, roster, method):
    counted = []
    client = create_app(db_file=tmp_path / "a.db", config=CONFIG, roster=roster, secret=SECRET, clock=clock,
                        timezone=ZoneInfo("Europe/Athens"), operator=OPERATOR, count_page=counted.append).test_client()
    response = getattr(client, method)("/el", follow_redirects=False)
    assert response.status_code == 308 and response.headers["Location"] == "/el/"
    assert counted == []
    assert client.get("/el", follow_redirects=True).status_code == 200
    assert counted == ["home"]


def test_the_stop_form_and_its_cookies_under_el(app, db):
    made = add_matchup(db)
    reader = browser()
    token, _ = form(reader.get(f"/el/matchup/{made}"))
    voted = reader.post(f"/el/matchup/{made}/react", data={"token": token, "choice": "1", "count": "yes"})
    assert voted.status_code == 303 and voted.headers["Location"] == f"/el/matchup/{made}"
    cookies = voted.headers.getlist("Set-Cookie")
    assert [cookie.split("=")[0] for cookie in cookies] == [COOKIE, COUNT_COOKIE]
    assert all("Path=/;" in cookie for cookie in cookies)
    text = page("/el/privacy", reader)
    assert '<form method="post" action="/el/privacy/stop">' in text
    value = re.search(r'name="value" value="([^"]*)"', text).group(1)
    stopped = reader.post("/el/privacy/stop", data={"value": value})
    assert stopped.status_code == 303 and stopped.headers["Location"] == "/el/privacy"
    [removed] = stopped.headers.getlist("Set-Cookie")
    assert removed.startswith(f"{COUNT_COOKIE}=;") and "Path=/" in removed.split("; ")
    refused = reader.post("/el/privacy/stop", data={"value": value})
    assert '<a href="/el/privacy">' in check_refusal(refused, 400, "el")


def test_both_addresses_are_one_kind_in_the_page_totals(db, tmp_path, clock, roster):
    counted = []
    client = create_app(db_file=tmp_path / "a.db", config=CONFIG, roster=roster, secret=SECRET, clock=clock,
                        timezone=ZoneInfo("Europe/Athens"), operator=OPERATOR, count_page=counted.append).test_client()
    for path in ("/el/", "/el/arena", "/el/models", "/el/about", "/el/feed.xml", "/el/privacy"):
        assert client.get(path).status_code == 200
    assert counted == ["home", "arena", "models", "about", "feed"]


def test_the_static_files_have_one_address(app):
    assert browser().get(f"/el{app.static_url_path}/site.css").status_code == 404
    assert browser().get("/el/portraits/1").status_code == 404


def test_the_address_of_the_site_stands_before_the_alternates(db, tmp_path, clock, roster):
    client = create_app(db_file=tmp_path / "a.db", config=replace(CONFIG, site_url="https://site.test"),
                        roster=roster, secret=SECRET, clock=clock, timezone=ZoneInfo("Europe/Athens"),
                        operator=OPERATOR).test_client()
    assert 'hreflang="el" href="https://site.test/el/about"' in text_of(client.get("/about"))


def description(text):
    [found] = re.findall(r'<meta name="description" content="([^"]*)">', text)
    return html.unescape(found)


def test_each_page_has_a_description(app, db):
    made = filled(db)
    for path in (*PAGES, *pieces(made)):
        for address in (path, "/el" + path):
            assert 0 < len(description(page(address))) <= 160, address


def test_a_duels_description_holds_its_prompt_cut_at_a_word_and_no_author(app, db):
    prompt = 'Why "this" & <that>?'
    short = add_matchup(db, prompt=prompt)
    assert description(page(f"/matchup/{short}")) == f"Several AI models answer the same question: {prompt}"
    long = add_matchup(db, prompt="abcdefghi " * 30)
    for path in (f"/matchup/{long}", f"/el/matchup/{long}"):
        said = description(page(path))
        assert 150 < len(said) <= 160 and said.endswith(" abcdefghi")
        assert not any(name in said for name in ("Alpha One", "Beta Two", "Gamma Three"))


@pytest.mark.parametrize("entry", [
    '[a]\nen = "one"\n', '[a]\nel = "ένα"\n', '[a]\nen = "one"\nel = "ένα"\nfr = "un"\n', '[a]\nen = "one"\nel = ""\n',
    '[a]\nen = "one"\nel = 1\n', 'a = "one"\n', '[a]\nen = "{x}"\nel = "{y}"\n', '[a]\nen = "{x}"\nel = "ένα"\n',
])
def test_a_text_that_is_not_whole_is_refused_at_the_start(tmp_path, entry):
    path = tmp_path / "texts.toml"
    path.write_text(entry, encoding="utf-8")
    with pytest.raises(ValueError, match=": a "):
        load_texts(path)


def test_every_text_asked_for_is_in_the_catalogue_and_every_text_is_asked_for():
    asked = set()
    for path in (*SOURCE.glob("*.py"), *SOURCE.glob("templates/*.html")):
        asked.update(re.findall(r"""\b(?:t|_t|named|text)\(\s*["'](\w+)["']""", path.read_text(encoding="utf-8")))
    assert asked == set(catalogue.load_texts())
    assert all(set(entry) == set(LANGUAGES) for entry in TEXTS.values())


@pytest.mark.parametrize(("names", "said"), [
    (["A"], "Translated into Greek by A, another AI."),
    (["A + B"], "Translated into Greek by A and proofread by B, other AIs."),
    (["A", "B", "C"], "Translated into Greek by A, B and C, other AIs."),
    (["A", "B"], "Translated into Greek by A and B, other AIs."),
    (["A + B", "C"], "Translated into Greek by A, B and C, other AIs."),
    (["A", "A"], "Translated into Greek by A, another AI."),
    (["A + B", "A + B"], "Translated into Greek by A and proofread by B, other AIs."),
    (["A + B", "B + A"], "Translated into Greek by A and B, other AIs."),
])
def test_the_credit_of_a_translation(names, said):
    assert translated_by(names, "en") == said
    greek = translated_by(names, "el")
    assert greek != said and all(name in greek for credit in names for name in credit.split(" + "))


def test_a_translation_without_a_name_has_no_credit():
    with pytest.raises(ValueError):
        translated_by([], "en")


@pytest.mark.parametrize("name", ["about", "privacy"])
def test_the_long_texts_have_the_same_parts_in_both_languages(name):
    english, greek = ((SOURCE / "templates" / f"{name}_{language}.html").read_text(encoding="utf-8")
                      for language in LANGUAGES)
    for part in ("<h1>", "<h2>", "<p", "<ul>", "<li>", "{{", "{%", "<a ", "<form", "<code>"):
        # The English privacy page alone has the link to the Greek one in its text.
        extra = 1 if name == "privacy" and part in ("<p", "{{", "<a ") else 0
        assert english.count(part) == greek.count(part) + extra, part
