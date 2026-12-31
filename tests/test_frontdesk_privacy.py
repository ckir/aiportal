"""The privacy page, and "Stop counting me"."""

import html
import logging
import re
import sqlite3
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from frontdesk_app import (
    ADDRESS,
    CONFIG,
    COOKIE,
    COUNT_COOKIE,
    OPERATOR,
    OUT_OF_DATE,
    SECRET,
    SITE,
    browser,
    form,
    page,
    remove_database,
    text_lines,
    text_of,
)
from frontdesk_data import add_interview, add_matchup, entry_ids

from aiportal import counting
from aiportal.counting import Consent
from aiportal.frontdesk.app import create_app
from aiportal.frontdesk.identity import Signer

SIGNER = Signer(SECRET)
APPROVED, APPROVED_EL = ((Path(__file__).parent / "data" / name).read_text(encoding="utf-8")
                         for name in ("privacy.txt", "privacy_el.txt"))
NOT_COUNTED = ("This browser is not counted.\n", "Αυτός ο browser δεν μετριέται.\n")
COUNTED = ("This browser is counted.\nStop counting me\n", "Αυτός ο browser μετριέται.\nΜη με μετράτε πια\n")
UNKNOWN = ("The site cannot tell right now whether this browser is counted.\n",
           "Ο ιστότοπος δεν μπορεί να πει αυτή τη στιγμή αν αυτός ο browser μετριέται.\n")
CANNOT_DO = "The site could not do this right now. Please try again later."
STALE = "This page is out of date. Open the Privacy page again."


def main_of(response):
    return text_of(response).split("<main>")[1].split("</main>")[0]


def approved_but(path, state):
    """The approved text of the page at `path`, its line about being counted replaced by `state`."""
    language = 0 if path == "/privacy" else 1
    expected = (APPROVED, APPROVED_EL)[language]
    assert NOT_COUNTED[language] in expected
    return expected.replace(NOT_COUNTED[language], state[language])


def counted(db):
    return ([row["number"] for row in db.execute("SELECT number FROM counted_reader ORDER BY number")],
            [row["number"] for row in db.execute("SELECT number FROM counted_day ORDER BY number, day")])


def a_counted_reader(db, clock, address=ADDRESS):
    consent = counting.agree(db, clock.now)
    client = browser(address)
    client.set_cookie(COUNT_COOKIE, SIGNER.count_cookie(consent))
    return client, consent


def values(text):
    return re.findall(r'<input type="hidden" name="value" value="([^"]*)">', text)


def stop(client, value, **kwargs):
    return client.post("/privacy/stop", data={"other": "x"} if value is None else {"value": value}, **kwargs)


def test_the_page_says_this(app):
    # A legal notice: any change of it is a change of this file.
    assert text_lines(page("/privacy")) == APPROVED
    assert text_lines(page("/el/privacy")) == APPROVED_EL


def test_a_counted_reader_is_told_so_in_both_languages(app, db, clock):
    reader, _ = a_counted_reader(db, clock)
    for path in ("/privacy", "/el/privacy"):
        assert text_lines(page(path, reader)) == approved_but(path, COUNTED)


def test_the_page_is_built_of_headings_lists_and_links(app, db, clock):
    reader, _ = a_counted_reader(db, clock)
    english, greek = page("/privacy", reader), page("/el/privacy", reader)
    parts = ["Who runs this site", "Reading", "Voting or skipping", "Being counted as a returning reader",
             "Backups", "Who else handles this", "Your rights"]
    assert re.findall(r"<h1>([^<]*)</h1>", english) == ["Privacy"]
    assert re.findall(r"<h([23])>([^<]*)</h[23]>", english) == [("2", part) for part in parts]
    assert re.findall(r"<h1>([^<]*)</h1>", greek) == ["Απόρρητο"]
    assert [level for level, _ in re.findall(r"<h([23])>([^<]*)</h[23]>", greek)] == ["2"] * 7
    assert re.search(r'</h1>\s*<p class="to-greek"><a href="/el/privacy" lang="el">Ελληνικά</a></p>', english)
    for text, action in ((english, "/privacy/stop"), (greek, "/el/privacy/stop")):
        part = text.split("<main>")[1].split("</main>")[0]
        assert "<strong>" not in text
        assert part.count("<ul>") == 2 and part.count("<li>") == 6
        assert "<code>aiportal_vote</code>" in part and "<code>aiportal_count</code>" in part
        assert '<a href="mailto:maro@dokimi.test">maro@dokimi.test</a>' in part
        assert '<a href="https://www.dpa.gr">www.dpa.gr</a>' in part
        assert part.count(f'<form method="post" action="{action}">') == 1 and part.count("</form>") == 1


def test_every_page_leads_to_it(app, db):
    m = add_matchup(db)
    interview = add_interview(db)
    paths = ["/", "/arena", f"/matchup/{m}", "/interviews", f"/interviews/{interview}", "/questions/q01",
             "/models", "/models/alpha-1", "/about", "/privacy", "/nothing-here"]
    for path in paths:
        text = text_of(browser().get(path))
        assert re.search(r'</main>\s*<footer><a href="/privacy">Privacy</a></footer>', text), path


def test_the_operator_s_details_are_escaped(db, tmp_path, clock, roster):
    marked = replace(OPERATOR, **{name: f'<b>"{name}"</b>' for name in vars(OPERATOR) if name != "email"},
                     email='a"<b>@dokimi.test')
    app = create_app(db_file=tmp_path / "a.db", config=CONFIG, roster=roster, secret=SECRET, clock=clock,
                     timezone=ZoneInfo("Europe/Athens"), operator=marked)
    english, greek = (text_of(app.test_client().get(path)) for path in ("/privacy", "/el/privacy"))
    assert "<b>" not in english and "<b>" not in greek
    for name, value in vars(marked).items():
        assert value in html.unescape(greek if name.endswith("_el") else english)
    assert marked.email in html.unescape(greek)


def test_reading_it_sets_no_cookie(app, db, clock):
    for client in (browser(), a_counted_reader(db, clock)[0]):
        response = client.get("/privacy")
        assert response.status_code == 200 and "Set-Cookie" not in response.headers
        assert response.headers["Cache-Control"] == "no-store"


def test_only_a_counted_reader_sees_the_button(app, db, clock):
    assert "<button" not in page("/privacy")
    reader, consent = a_counted_reader(db, clock)
    text = page("/privacy", reader)
    assert text.count("<button") == 1 and values(text) == [SIGNER.stop_value(consent.number)]
    counting.stop(db, consent.number)  # a valid cookie whose number is no longer stored
    assert "<button" not in page("/privacy", reader)


@pytest.mark.parametrize("case", ["forged", "cut", "too long", "a voting cookie", "expired"])
def test_a_cookie_that_counts_nothing_is_no_error(app, db, clock, case):
    consent = counting.agree(db, clock.now)
    good = SIGNER.count_cookie(consent)
    value = {"forged": Signer("other").count_cookie(consent), "cut": good[:-5], "too long": good + "a" * 3000,
             "a voting cookie": SIGNER.vote_cookie({1: consent.number}), "expired": good}[case]
    if case == "expired":
        clock.advance(days=counting.DAYS)
    client = browser()
    client.set_cookie(COUNT_COOKIE, value)
    assert "This browser is not counted." in page("/privacy", client)
    response = stop(client, SIGNER.stop_value(consent.number))
    assert response.status_code == 400 and STALE in text_of(response)
    assert counted(db)[0] == [consent.number]


@pytest.mark.parametrize("case", ["gone", "not a database", "cannot read"])
def test_a_consent_that_cannot_be_read_is_said_to_be_unknown(app, db, clock, monkeypatch, caplog, case):
    reader, _ = a_counted_reader(db, clock)
    if case == "gone":
        remove_database(db)
    elif case == "not a database":
        def fail(*args, **kwargs):
            raise sqlite3.DatabaseError("private text")

        monkeypatch.setattr(counting, "is_counted", fail)
    else:
        def fail(*args, **kwargs):
            raise PermissionError("private text")

        monkeypatch.setattr(counting, "is_counted", fail)
    error = {"gone": "DatabaseError", "not a database": "DatabaseError", "cannot read": "PermissionError"}[case]
    for path in ("/privacy", "/el/privacy"):
        caplog.clear()
        text = page(path, reader)  # 200: the notice is read all the same
        assert text_lines(text) == approved_but(path, UNKNOWN) and "<button" not in text
        [record] = [record for record in caplog.records if record.levelno >= logging.WARNING]
        assert record.getMessage() == f"could not read a consent: {error}"
    # Without a counting cookie nothing is read, so nothing is unknown.
    assert text_lines(page("/privacy")) == APPROVED


def test_only_the_stop_form_s_refusal_leads_to_the_page(app, db, clock):
    m = add_matchup(db)
    link = '<a href="/privacy">Privacy</a>'
    response = stop(browser(), "x")
    assert response.status_code == 400 and link in main_of(response)
    for data in ({"token": "x"}, {}):
        refused = browser().post(f"/matchup/{m}/react", data=data | {"choice": "1"})
        assert refused.status_code == 400 and OUT_OF_DATE in text_of(refused) and link not in main_of(refused)


def test_stopping_erases_the_number_its_days_and_the_cookie(app, db, clock):
    m = add_matchup(db)
    other = counting.agree(db, clock.now)
    reader = browser()
    token, _ = form(reader.get(f"/matchup/{m}"))
    voted = reader.post(f"/matchup/{m}/react", data={"token": token, "choice": "1", "count": "yes"})
    assert voted.status_code == 303 and len(counted(db)[0]) == 2
    [first] = values(page("/privacy", reader))

    response = stop(reader, first, headers={"Origin": SITE})

    assert response.status_code == 303 and response.headers["Location"] == "/privacy"
    [cookie] = response.headers.getlist("Set-Cookie")
    assert cookie.startswith(f"{COUNT_COOKIE}=;") and "Max-Age=0" in cookie
    assert counted(db) == ([other.number], [other.number])
    assert reader.get_cookie(COUNT_COOKIE) is None and reader.get_cookie(COOKIE) is not None
    assert "This browser is not counted." in page("/privacy", reader)
    # The names of today's duel stay visible, and the vote stands.
    duel = page(f"/matchup/{m}", reader)
    assert "Your choice" in duel and "Alpha One" in duel
    assert db.execute("SELECT count(*) FROM reaction WHERE entry_id IN (?, ?, ?)",
                      tuple(entry_ids(db, m).values())).fetchone()[0] == 1


def test_a_second_tab_stops_nothing_more(app, db, clock):
    reader, _ = a_counted_reader(db, clock)
    value = values(page("/privacy", reader))[0]
    assert stop(reader, value).status_code == 303
    response = stop(reader, value)
    assert response.status_code == 400 and STALE in text_of(response)


@pytest.mark.parametrize("address", ["2001:db8::1", "fe80::1%eth0"])
def test_an_ipv6_reader_can_stop(app, db, clock, address):
    reader, consent = a_counted_reader(db, clock, address)
    assert stop(reader, SIGNER.stop_value(consent.number)).status_code == 303
    assert counted(db) == ([], [])


@pytest.mark.parametrize("address", ["", "not an address"])
def test_a_reader_without_a_usable_address_can_stop(db, tmp_path, clock, roster, address):
    header = "X-Aiportal-Client-Address"
    app = create_app(db_file=tmp_path / "a.db", config=replace(CONFIG, client_address_header=header),
                     roster=roster, secret=SECRET, clock=clock, timezone=ZoneInfo("Europe/Athens"),
                     operator=OPERATOR)
    consent = counting.agree(db, clock.now)
    client = app.test_client()
    client.set_cookie(COUNT_COOKIE, SIGNER.count_cookie(consent))
    value = SIGNER.stop_value(consent.number)
    assert stop(client, value, headers={header: address} if address else {}).status_code == 303
    assert counted(db) == ([], [])


def test_those_without_a_usable_address_share_one_limit(db, tmp_path, clock, roster):
    header = "X-Aiportal-Client-Address"
    app = create_app(db_file=tmp_path / "a.db", config=replace(CONFIG, client_address_header=header),
                     roster=roster, secret=SECRET, clock=clock, timezone=ZoneInfo("Europe/Athens"),
                     operator=OPERATOR)
    client = app.test_client()
    sent = [{}, {header: "not an address"}] * 6
    assert [stop(client, "x", headers=headers).status_code for headers in sent] == [400] * 10 + [429] * 2


@pytest.mark.parametrize("origin", ["https://elsewhere.test", "null", ""])
def test_a_foreign_origin_cannot_stop(app, db, clock, origin):
    reader, consent = a_counted_reader(db, clock)
    response = stop(reader, SIGNER.stop_value(consent.number), headers={"Origin": origin})
    assert response.status_code == 403 and "This request did not come from this site." in text_of(response)
    assert "Set-Cookie" not in response.headers and counted(db)[0] == [consent.number]


@pytest.mark.parametrize("case", ["missing", "empty", "false", "not ASCII", "another reader's", "no cookie"])
def test_stopping_needs_the_value_of_this_cookie(app, db, clock, case):
    other = counting.agree(db, clock.now)
    reader, consent = a_counted_reader(db, clock)
    if case == "no cookie":
        reader = browser()
    value = {"missing": None, "empty": "", "false": "0" * 64, "not ASCII": "é" * 64,
             "another reader's": SIGNER.stop_value(other.number),
             "no cookie": SIGNER.stop_value(consent.number)}[case]
    response = stop(reader, value)
    assert response.status_code == 400 and STALE in text_of(response)
    assert "Set-Cookie" not in response.headers
    assert counted(db)[0] == sorted([consent.number, other.number])


def test_the_eleventh_request_in_a_minute_is_refused(app, db, clock):
    m = add_matchup(db)
    reader, consent = a_counted_reader(db, clock)
    # The vote's own limit: five votes and five stops make ten.
    for _ in range(5):
        assert reader.post(f"/matchup/{m}/react", data={"token": "x"}).status_code == 400
        assert stop(reader, "x").status_code == 400
    response = stop(reader, SIGNER.stop_value(consent.number))
    assert response.status_code == 429 and "Too many requests." in text_of(response)
    assert counted(db)[0] == [consent.number]
    clock.advance(seconds=61)
    assert stop(reader, SIGNER.stop_value(consent.number)).status_code == 303


@pytest.mark.parametrize("path", ["/privacy/stop", "/matchup/{m}/react"])
def test_requests_from_another_origin_do_not_use_up_the_limit(app, db, clock, path):
    # Another site can send them through a reader's browser: neither the vote nor the stop may be lost to them.
    m = add_matchup(db)
    reader, consent = a_counted_reader(db, clock)
    for _ in range(CONFIG.reactions_per_minute + 1):
        foreign = reader.post(path.format(m=m), data={"value": "x"}, headers={"Origin": "https://elsewhere.test"})
        assert foreign.status_code == 403
    assert reader.post(f"/matchup/{m}/react", data={"token": "x"}).status_code == 400
    assert stop(reader, SIGNER.stop_value(consent.number)).status_code == 303
    assert counted(db)[0] == []


def test_stopping_an_unknown_number_removes_the_cookie(app, db, clock):
    reader = browser()
    consent = Consent("0" * 32, clock.now.date() + timedelta(days=1))
    reader.set_cookie(COUNT_COOKIE, SIGNER.count_cookie(consent))
    assert stop(reader, SIGNER.stop_value(consent.number)).status_code == 303
    assert reader.get_cookie(COUNT_COOKIE) is None


@pytest.mark.parametrize("case", ["gone", "cannot write"])
def test_stopping_when_the_database_fails_keeps_the_cookie(app, db, clock, monkeypatch, case):
    reader, consent = a_counted_reader(db, clock)
    if case == "gone":
        remove_database(db)
    else:
        def fail(*args, **kwargs):
            raise PermissionError("private text")

        monkeypatch.setattr(counting, "stop", fail)
    response = stop(reader, SIGNER.stop_value(consent.number))
    assert response.status_code == 503 and CANNOT_DO in text_of(response)
    assert "vote" not in text_of(response).split("<main>")[1].split("</main>")[0]
    assert "Set-Cookie" not in response.headers and reader.get_cookie(COUNT_COOKIE) is not None


def test_ipv6_readers_of_one_network_share_a_limit(app, db):
    same = ["2001:db8:1:2::1", "2001:db8:1:2:ffff:ffff:ffff:ffff"] * 5
    assert [stop(browser(address), "x").status_code for address in same] == [400] * 10
    assert stop(browser("2001:db8:1:2:3:4:5:6"), "x").status_code == 429
    assert stop(browser("2001:db8:1:3::1"), "x").status_code == 400  # the next /64


def test_a_mapped_address_shares_the_limit_of_its_ipv4_address(app, db):
    mixed = ["203.0.113.7", "::ffff:203.0.113.99"] * 5
    assert [stop(browser(address), "x").status_code for address in mixed] == [400] * 10
    assert stop(browser("::ffff:cb00:7101"), "x").status_code == 429  # 203.0.113.1 written in hex
    # Every mapped address lies in one /64; they are not taken for IPv6 addresses.
    assert stop(browser("::ffff:198.51.100.1"), "x").status_code == 400
