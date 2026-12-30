"""The reader's address: one named header when a proxy stands in front, else the connection."""

from dataclasses import replace
from zoneinfo import ZoneInfo

import pytest
from frontdesk_app import (
    ADDRESS,
    CONFIG,
    OPERATOR,
    SECRET,
    UNAVAILABLE,
    browser,
    form,
    react,
    reactions,
    text_of,
)
from frontdesk_data import T0, add_matchup

from aiportal.frontdesk.app import create_app
from aiportal.frontdesk.identity import range_digest
from aiportal.frontdesk.store import load_matchup

HEADER = "X-Aiportal-Client-Address"


@pytest.fixture
def header_app(db, tmp_path, clock, roster):
    return create_app(db_file=tmp_path / "a.db", config=replace(CONFIG, client_address_header=HEADER),
                      roster=roster, secret=SECRET, clock=clock, shuffle=list.reverse,
                      timezone=ZoneInfo("Europe/Athens"), operator=OPERATOR)


def client_of(application):
    client = application.test_client()
    client.environ_base["REMOTE_ADDR"] = "198.51.100.9"   # must never be used when a header is named
    return client


def digest_of(db, matchup_id, address):
    view = load_matchup(db, matchup_id, None, T0)
    return range_digest(address, view.range_salt, view.range_v4_bits)


def test_the_header_is_the_address_and_the_connection_is_ignored(header_app, db):
    m = add_matchup(db)
    client, headers = client_of(header_app), {HEADER: "203.0.113.7"}
    token, _ = form(client.get(f"/matchup/{m}", headers=headers))
    assert react(client, m, token, "1", headers=headers).status_code == 303
    assert [row["range_digest"] for row in reactions(db)] == [digest_of(db, m, "203.0.113.7")]


@pytest.mark.parametrize("headers", [
    [], [(HEADER, "")], [(HEADER, "203.0.113.7, 198.51.100.1")], [(HEADER, " 203.0.113.7 x")],
    [(HEADER, "not-an-address")], [(HEADER, "203.0.113.7:443")],
    [(HEADER, "203.0.113.7"), (HEADER, "203.0.113.7")],
    [(HEADER, "::ffff:203.0.113.7%x"), (HEADER, "198.51.100.1")],
    [(HEADER, " 203.0.113.7 ")],
    [("X-Forwarded-For", "203.0.113.7")], [("X-Real-Ip", "203.0.113.7")],
])
def test_without_one_good_value_there_is_no_form_and_no_vote(header_app, db, headers):
    m = add_matchup(db)
    client = client_of(header_app)
    token, _ = form(client.get(f"/matchup/{m}", headers={HEADER: "203.0.113.7"}))   # a real token
    page = client.get(f"/matchup/{m}", headers=headers)
    assert page.status_code == 200 and UNAVAILABLE in text_of(page) and 'name="token"' not in text_of(page)
    refused = react(client, m, token, "1", headers=headers)
    assert refused.status_code == 403 and UNAVAILABLE in text_of(refused)
    assert reactions(db) == []


@pytest.mark.parametrize("headers", [{}, {HEADER: "not-an-address"}, {HEADER: "203.0.113.7, 198.51.100.1"}])
def test_a_post_without_an_address_is_refused_before_the_rate_limiter(header_app, db, headers):
    m = add_matchup(db)
    client = client_of(header_app)
    statuses = [react(client, m, "x", "1", headers=headers).status_code for _ in range(15)]
    assert statuses == [403] * 15   # 10 a minute are allowed


def test_the_header_that_is_named_is_the_one_read(db, tmp_path, clock, roster):
    other = "X-Other-Address"
    application = create_app(db_file=tmp_path / "a.db", config=replace(CONFIG, client_address_header=other),
                             roster=roster, secret=SECRET, clock=clock, shuffle=list.reverse,
                             timezone=ZoneInfo("Europe/Athens"), operator=OPERATOR)
    m = add_matchup(db)
    client = client_of(application)
    headers = {other: "203.0.113.7", HEADER: "192.0.2.1"}
    token, _ = form(client.get(f"/matchup/{m}", headers=headers))
    assert react(client, m, token, "1", headers=headers).status_code == 303
    assert [row["range_digest"] for row in reactions(db)] == [digest_of(db, m, "203.0.113.7")]


def test_with_no_header_named_the_connection_is_the_address(app, db):
    m = add_matchup(db)
    client, forged = browser(), {HEADER: "192.0.2.1"}
    token, _ = form(client.get(f"/matchup/{m}", headers=forged))
    assert react(client, m, token, "1", headers=forged).status_code == 303
    assert [row["range_digest"] for row in reactions(db)] == [digest_of(db, m, ADDRESS)]
