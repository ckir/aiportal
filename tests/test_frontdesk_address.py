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

from aiportal.frontdesk.app import RateLimiter, create_app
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


@pytest.fixture
def remembered(db, tmp_path, clock, roster, monkeypatch):
    """An application and the keys its limiter holds in memory: what the privacy page speaks of."""
    limiters = []

    def build(*args, **kwargs):
        limiters.append(RateLimiter(*args, **kwargs))
        return limiters[-1]

    monkeypatch.setattr("aiportal.frontdesk.app.RateLimiter", build)
    application = create_app(db_file=tmp_path / "a.db", config=CONFIG, roster=roster, secret=SECRET, clock=clock,
                             timezone=ZoneInfo("Europe/Athens"), operator=OPERATOR)
    return application, lambda: list(limiters[0]._calls)


def send_stop(application, address):
    """A request the limiter counts; it needs no matchup."""
    return application.test_client().post("/privacy/stop", data={"value": "x"},
                                          environ_base={"REMOTE_ADDR": address}).status_code


@pytest.mark.parametrize("path, status", [("/about", 200), ("/static", 200), ("/feed.xml", 200),
                                          ("/nothing-here", 404), ("/privacy/stop", 405)])
def test_any_request_after_the_minute_drops_the_address(remembered, clock, path, status):
    application, keys = remembered
    if path == "/static":
        path = f"{application.static_url_path}/site.css"
    assert send_stop(application, "203.0.113.7") == 400
    clock.advance(seconds=61)
    assert keys() == ["203.0.113.0"]
    assert application.test_client().get(path).status_code == status
    assert keys() == []


def test_a_request_refused_for_its_length_drops_it_too(remembered, clock):
    application, keys = remembered
    send_stop(application, "203.0.113.7")
    clock.advance(seconds=61)
    assert application.test_client().post("/privacy/stop").status_code == 411
    assert keys() == []


def test_within_the_minute_the_address_is_kept_and_still_limits(remembered, clock):
    application, keys = remembered
    assert [send_stop(application, "203.0.113.7") for _ in range(10)] == [400] * 10
    clock.advance(seconds=59)
    assert application.test_client().get("/about").status_code == 200
    assert keys() == ["203.0.113.0"]
    assert send_stop(application, "203.0.113.7") == 429
    clock.advance(seconds=2)  # a refused request does not renew it
    application.test_client().get("/about")
    assert keys() == []


def test_one_request_drops_every_address_whose_minute_is_over(remembered, clock):
    application, keys = remembered
    for number in range(200):
        send_stop(application, f"10.0.{number}.1")
    clock.advance(seconds=30)
    send_stop(application, "203.0.113.7")
    send_stop(application, "10.0.0.1")  # its newest request is young again
    clock.advance(seconds=31)
    assert len(keys()) == 201
    application.test_client().get("/about")
    assert keys() == ["203.0.113.0", "10.0.0.0"]


def test_forgetting_needs_no_key(clock):
    limiter = RateLimiter(1, clock)
    limiter.forget()
    assert limiter.allow("a")
    clock.advance(seconds=60)  # exactly the window: still counted
    limiter.forget()
    assert not limiter.allow("a")
    clock.advance(microseconds=1)
    limiter.forget()
    assert list(limiter._calls) == []


def test_after_the_clock_steps_back_any_request_drops_every_address(remembered, clock):
    application, keys = remembered
    send_stop(application, "203.0.113.7")
    send_stop(application, "198.51.100.1")
    clock.advance(seconds=-600)
    assert application.test_client().get("/about").status_code == 200
    assert keys() == []


def test_after_a_step_back_the_limit_counts_from_the_new_time(clock):
    limiter = RateLimiter(10, clock)
    assert [limiter.allow("a") for _ in range(11)] == [True] * 10 + [False]
    clock.advance(seconds=-600)
    assert [limiter.allow("a") for _ in range(11)] == [True] * 10 + [False]
    clock.advance(seconds=61)
    assert limiter.allow("a")


def test_a_step_back_is_from_the_last_time_read_by_either_way(clock):
    limiter = RateLimiter(1, clock)
    assert limiter.allow("a")
    clock.advance(seconds=30)
    limiter.forget()
    clock.advance(seconds=-10)  # later than the call, earlier than that reading
    limiter.forget()
    assert list(limiter._calls) == []


def test_the_same_time_twice_is_no_step_back(clock):
    limiter = RateLimiter(1, clock)
    assert limiter.allow("a")
    limiter.forget()
    assert not limiter.allow("a")
    assert list(limiter._calls) == ["a"]
