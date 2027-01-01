import base64
import html
import io
import json
import logging
import re
import sqlite3
import threading
import zlib
from collections import OrderedDict
from contextlib import closing
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from flask import render_template
from frontdesk_app import (
    ADDRESS,
    BANNER,
    CONFIG,
    COOKIE,
    NOT_FOUND,
    NOT_SAVED,
    OPERATOR,
    OUT_OF_DATE,
    SECRET,
    UNAVAILABLE,
    Clock,
    browser,
    form,
    page,
    react,
    reactions,
    remove_database,
    text_of,
    view_and_react,
)
from frontdesk_data import (
    T0,
    add_matchup,
    add_painting,
    add_portrait,
    add_translation,
    add_votes,
    entry_ids,
    paragraphs,
)
from itsdangerous import URLSafeSerializer
from test_db import stored_text_not_utf_8

from aiportal.db import open_db
from aiportal.erasure import erase
from aiportal.frontdesk import pages
from aiportal.frontdesk.app import RateLimiter, create_app
from aiportal.frontdesk.identity import FormToken, Signer, range_digest
from aiportal.frontdesk.store import record_reaction
from aiportal.frontdesk.texts import text as words


def flip(text):
    middle = len(text) // 2
    return text[:middle] + ("A" if text[middle] != "A" else "B") + text[middle + 1:]


def cards(text):
    return re.findall(r"<article.*?</article>", text, re.DOTALL)


def paragraphs_of(card):
    """The visible text of the answer on a card, line breaks included; not that of the original under it."""
    shown = re.search(r'<div class="text".*?</div>', card, re.DOTALL).group()
    return [html.unescape(re.sub(r"<[^>]+>", "", one)) for one in re.findall(r"<p>(.*?)</p>", shown, re.DOTALL)]


def assert_refused(response, status, message, matchup):
    text = text_of(response)
    assert response.status_code == status and message in text
    assert f'href="/matchup/{matchup}"' in text and BANNER in text
    assert "Set-Cookie" not in response.headers
    assert response.headers["Cache-Control"] == "no-store"


def test_an_open_matchup_hides_authors_and_shows_no_shares(app, db):
    m = add_matchup(db, texts=["first text", "second text", "third text"])
    page = browser().get(f"/matchup/{m}")
    text = page.get_data(as_text=True)
    assert page.status_code == 200 and "Set-Cookie" not in page.headers
    assert page.headers["Cache-Control"] == "no-store"
    shown = text.replace(form(page)[0], "")
    for hidden in ("Alpha One", "alpha-1", "Alpha", "Beta Two", "beta-2", "Beta",
                   "Gamma Three", "gamma-3", "Gamma", "counted vote"):
        assert hidden not in shown
    assert text.index("third text") < text.index("second text") < text.index("first text")   # list.reverse
    assert "Answer 1" in text and "This one" in text and "Skip and show me who wrote these" in text
    assert "Voting closes in 23h 0m" in text and "What would you change?" in text and "2026-12-25" in text
    assert "Everything on this site is written by AI models." in text


def test_the_open_page_holds_no_entry_id_in_its_token(app, db):
    add_matchup(db)  # so that the second matchup's ids are not also its positions
    m = add_matchup(db)
    token, _ = form(browser().get(f"/matchup/{m}"))
    part = token.rsplit(".", 1)[0]
    packed = part.startswith(".")
    part = part.removeprefix(".")
    data = base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))
    order = json.loads(zlib.decompress(data) if packed else data)["o"]
    ids = [str(entry_id) for entry_id in entry_ids(db, m).values()]
    assert len(order) == 3
    for value in order:
        assert re.fullmatch(r"[0-9a-f]{16}", value) and value not in ids


def test_a_vote_reveals_authors_to_that_reader_only(app, db):
    m = add_matchup(db)
    ids = entry_ids(db, m)
    reader = browser()
    token, positions = form(reader.get(f"/matchup/{m}"))
    assert positions == ["1", "2", "3"]
    response = react(reader, m, token, "1")
    assert response.status_code == 303 and response.headers["Location"] == f"/matchup/{m}"
    cookie = response.headers["Set-Cookie"]
    assert cookie.startswith(f"{COOKIE}=") and "HttpOnly" in cookie and "SameSite=Lax" in cookie
    assert "Path=/" in cookie and "Max-Age=82800" in cookie and "Secure" not in cookie

    text = text_of(reader.get(f"/matchup/{m}"))
    assert "Your vote was counted." in text and text.count("Your choice") == 1
    for editor_id, name in (("alpha-1", "Alpha One"), ("beta-2", "Beta Two"), ("gamma-3", "Gamma Three")):
        assert f'<a href="/models/{editor_id}">{name}</a>' in text
    assert text.index("Gamma Three") < text.index("Your choice") < text.index("Beta Two") < text.index("Alpha One")
    assert "counted vote" not in text and 'name="token"' not in text

    other = text_of(browser("198.51.100.9").get(f"/matchup/{m}"))
    for name in ("Alpha One", "Beta Two", "Gamma Three"):
        assert name not in other

    [row] = reactions(db)
    assert (row["kind"], row["counted"], row["entry_id"]) == ("vote", 1, ids["gamma-3"])
    assert row["entry_order"] == ",".join(str(ids[name]) for name in ("gamma-3", "beta-2", "alpha-1"))
    assert row["range_digest"] == range_digest(ADDRESS, "s" * 32, 24)


def test_a_skip_reveals_authors_and_uses_the_range(app, db):
    m = add_matchup(db)
    a = browser()
    assert view_and_react(a, m, "skip").status_code == 303
    text = text_of(a.get(f"/matchup/{m}"))
    assert "You skipped this matchup." in text and "Alpha One" in text and "Your choice" not in text

    b = browser("203.0.113.200")
    assert view_and_react(b, m).status_code == 303
    assert (
        "A vote or a skip from your network was already recorded for this matchup, so yours was not counted."
        in text_of(b.get(f"/matchup/{m}"))
    )

    c = browser("198.51.100.9")
    assert view_and_react(c, m).status_code == 303
    assert "Your vote was counted." in text_of(c.get(f"/matchup/{m}"))
    assert [(row["kind"], row["counted"]) for row in reactions(db)] == [("skip", 1), ("vote", 0), ("vote", 1)]


def test_a_skip_that_was_not_counted_is_still_told_as_a_skip(app, db):
    m = add_matchup(db)
    assert view_and_react(browser(), m).status_code == 303
    skipper = browser("203.0.113.200")
    assert view_and_react(skipper, m, "skip").status_code == 303
    text = text_of(skipper.get(f"/matchup/{m}"))
    assert '<p class="notice reaction" tabindex="-1" role="status">You skipped this matchup.</p>' in text
    assert "already recorded" not in text and "was counted" not in text
    assert [(row["kind"], row["counted"]) for row in reactions(db)] == [("vote", 1), ("skip", 0)]


def test_a_second_reaction_by_one_reader_changes_nothing(app, db):
    m = add_matchup(db)
    reader = browser()
    token, _ = form(reader.get(f"/matchup/{m}"))
    react(reader, m, token, "1")
    first = [dict(row) for row in reactions(db)]
    again = react(reader, m, token, "2")
    assert again.status_code == 303 and COOKIE in again.headers["Set-Cookie"]
    assert [dict(row) for row in reactions(db)] == first and len(first) == 1


def cookie_of(response):
    """The cookie's name and value: `Expires` is in seconds, so whole headers differ across a second."""
    return response.headers["Set-Cookie"].split(";")[0]


def test_a_double_click_without_a_cookie_is_one_reader(app, db):
    m = add_matchup(db)
    reader = browser()
    token, _ = form(reader.get(f"/matchup/{m}"))
    first = react(reader, m, token, "1")
    reader.delete_cookie(COOKIE)
    assert reader.get_cookie(COOKIE) is None
    second = react(reader, m, token, "1")
    assert first.status_code == second.status_code == 303
    assert cookie_of(first) == cookie_of(second)
    [row] = reactions(db)
    assert row["counted"] == 1
    assert "Your vote was counted." in text_of(reader.get(f"/matchup/{m}"))


def test_votes_arriving_together_through_the_route_give_one_counted_vote(app, db):
    m = add_matchup(db)
    # Six readers of one /24 and one more whose form is sent twice with no cookie: eight requests,
    # inside the limit of ten a minute for the range.
    forms = []
    for last in range(1, 8):
        reader = browser(f"203.0.113.{last}")
        forms.append((reader, form(reader.get(f"/matchup/{m}"))[0]))
    twin = browser("203.0.113.7")
    forms.append((twin, forms[-1][1]))
    barrier = threading.Barrier(len(forms), timeout=10)
    responses, raised = [None] * len(forms), []

    def send(index, reader, token):
        try:
            barrier.wait()
            responses[index] = react(reader, m, token, "1")
        except BaseException as error:  # noqa: BLE001 - a thread's failure is asserted below
            raised.append(error)

    threads = [threading.Thread(target=send, args=(i, *pair)) for i, pair in enumerate(forms)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not any(thread.is_alive() for thread in threads) and raised == []
    assert [response.status_code for response in responses] == [303] * len(forms)
    assert all(COOKIE in response.headers["Set-Cookie"] for response in responses)
    assert cookie_of(responses[-1]) == cookie_of(responses[-2])
    rows = reactions(db)
    assert len(rows) == 7 and len({row["reader_id"] for row in rows}) == 7
    assert [row["counted"] for row in rows].count(1) == 1
    assert len({row["range_digest"] for row in rows}) == 1


def test_after_closing_everyone_sees_authors_and_shares(app, db, clock):
    m = add_matchup(db, texts=["first text", "second text", "third text"])
    add_votes(db, m, {"alpha-1": 4, "beta-2": 2, "gamma-3": 1})
    clock.now = T0 + timedelta(hours=24)
    text = text_of(browser().get(f"/matchup/{m}"))
    assert "4 of 7 counted votes" in text and "2 of 7 counted votes" in text and "1 of 7 counted votes" in text
    assert "Alpha One" in text and "Beta Two" in text and "Gamma Three" in text
    assert "<form" not in text and "Not enough votes to count." not in text
    assert text.index("first text") < text.index("second text") < text.index("third text")


def test_too_few_votes_is_said_plainly(app, db, clock):
    m = add_matchup(db)
    add_votes(db, m, {"alpha-1": 2})
    clock.now = T0 + timedelta(hours=24)
    text = text_of(browser().get(f"/matchup/{m}"))
    assert "Not enough votes to count." in text and "2 of 2 counted votes" in text


def test_a_vote_after_closing_is_refused(app, db, clock):
    m = add_matchup(db)
    reader = browser()
    clock.now = T0 + timedelta(hours=23)
    token, _ = form(reader.get(f"/matchup/{m}"))
    clock.now = T0 + timedelta(hours=24)
    assert_refused(react(reader, m, token, "1"), 409, "Voting has closed.", m)
    assert reactions(db) == []


def test_after_closing_a_voter_is_not_shown_the_choice(app, db, clock):
    m = add_matchup(db)
    voter, skipper = browser(), browser("198.51.100.9")
    assert view_and_react(voter, m).status_code == view_and_react(skipper, m, "skip").status_code == 303
    assert "Your choice" in text_of(voter.get(f"/matchup/{m}"))
    clock.now = T0 + timedelta(hours=24)
    for reader in (voter, skipper):
        text = text_of(reader.get(f"/matchup/{m}"))
        assert "1 of 1 counted vote<" in text and "Alpha One" in text
        for told in ("Your choice", 'chosen"', "Your vote was counted.", "You skipped this matchup."):
            assert told not in text
    assert [row["reader_id"] is None for row in reactions(db)] == [False, False]  # nothing is erased yet


def test_a_vote_after_closing_and_erasing_is_refused_as_closed(app, db, clock):
    m = add_matchup(db)
    voter, late = browser(), browser("198.51.100.9")
    clock.now = T0 + timedelta(hours=23)
    tokens = [form(reader.get(f"/matchup/{m}"))[0] for reader in (voter, late)]
    assert react(voter, m, tokens[0], "1").status_code == 303
    clock.now = T0 + timedelta(hours=24)
    erase(db, clock.now)
    for reader, token in zip((voter, late), tokens, strict=True):
        assert_refused(react(reader, m, token, "1"), 409, "Voting has closed.", m)
    assert len(reactions(db)) == 1
    assert "1 of 1 counted vote<" in text_of(voter.get(f"/matchup/{m}"))


def test_an_erasure_between_the_clock_and_the_store_refuses_the_vote(app, db, clock, monkeypatch):
    m = add_matchup(db)
    reader = browser()
    clock.now = T0 + timedelta(hours=24, microseconds=-1)
    token, _ = form(reader.get(f"/matchup/{m}"))

    def erase_first(connection, **values):
        erase(db, T0 + timedelta(hours=24))
        return record_reaction(connection, **values)

    monkeypatch.setattr("aiportal.frontdesk.app.record_reaction", erase_first)
    assert_refused(react(reader, m, token, "1"), 409, "Voting has closed.", m)
    assert reactions(db) == []


# "tampered" changes a middle character of the token, as `flip` does in tests/test_frontdesk_identity.py
@pytest.mark.parametrize("damage", ["tampered", "expired", "other_matchup", "other_range", "missing", "choice_9", "choice_word"])
def test_a_bad_form_is_refused(app, db, clock, damage):
    m = add_matchup(db)
    other = add_matchup(db)
    reader = browser()
    token, _ = form(reader.get(f"/matchup/{m}"))
    data = {"token": token, "choice": "1"}
    if damage == "tampered":
        data["token"] = flip(token)
    elif damage == "expired":
        clock.advance(hours=12, seconds=1)
    elif damage == "other_matchup":
        data["token"], _ = form(reader.get(f"/matchup/{other}"))
    elif damage == "other_range":
        data["token"], _ = form(browser("198.51.100.9").get(f"/matchup/{m}"))
    elif damage == "missing":
        del data["token"]
    elif damage == "choice_9":
        data["choice"] = "9"
    else:
        data["choice"] = "first"
    assert_refused(reader.post(f"/matchup/{m}/react", data=data), 400, OUT_OF_DATE, m)
    assert reactions(db) == []


@pytest.mark.parametrize(
    "choice", ["0", "4", "-1", "+1", " 1", "01", "1.0", "1_0", "\u0661", "", str(2**63), "9" * 5000, None]
)
def test_a_choice_that_is_no_position_never_reaches_the_store(app, db, monkeypatch, choice):
    m = add_matchup(db)
    reader = browser()
    token, _ = form(reader.get(f"/matchup/{m}"))
    monkeypatch.setattr("aiportal.frontdesk.app.record_reaction", lambda *a, **k: pytest.fail("reached the store"))
    data = {"token": token} if choice is None else {"token": token, "choice": choice}
    assert_refused(reader.post(f"/matchup/{m}/react", data=data), 400, OUT_OF_DATE, m)


@pytest.mark.parametrize("order", ["short", "repeated", "foreign"])
def test_a_token_whose_order_is_not_the_matchup_s_entries_is_refused(app, db, clock, order):
    m = add_matchup(db)
    ids = sorted(entry_ids(db, m).values())
    other = sorted(entry_ids(db, add_matchup(db)).values())
    wrong = {"short": ids[:2], "repeated": [*ids, ids[0]], "foreign": [*ids[:2], other[0]]}[order]
    digest = range_digest(ADDRESS, "s" * 32, 24)
    token = Signer(SECRET).form_token(FormToken(m, tuple(wrong), digest, "a" * 32, "en"), clock())
    assert_refused(react(browser(), m, token, "1"), 400, OUT_OF_DATE, m)
    assert reactions(db) == []


def test_a_token_that_names_another_matchup_is_refused(app, db, clock):
    # Its tags are right for these entries, so only the matchup id gives it away.
    m = add_matchup(db)
    other = add_matchup(db)
    ids = tuple(sorted(entry_ids(db, m).values()))
    token = Signer(SECRET).form_token(FormToken(other, ids, range_digest(ADDRESS, "s" * 32, 24), "a" * 32, "en"),
                                      clock())
    assert_refused(react(browser(), m, token, "1"), 400, OUT_OF_DATE, m)
    assert reactions(db) == []


@pytest.mark.parametrize("matchup", [2**63, 10**30])
def test_an_id_too_large_for_the_database_is_not_found(app, db, monkeypatch, matchup):
    for name in ("load_matchup", "record_reaction"):
        monkeypatch.setattr(f"aiportal.frontdesk.app.{name}", lambda *a, **k: pytest.fail("reached the store"))
    page = browser().get(f"/matchup/{matchup}")
    assert page.status_code == 404 and NOT_FOUND in text_of(page)
    assert_refused(react(browser(), matchup, "x", "1"), 404, NOT_FOUND, matchup)


def test_the_largest_id_the_database_holds_is_looked_up(app, db):
    page = browser().get(f"/matchup/{2**63 - 1}")
    assert page.status_code == 404 and NOT_FOUND in text_of(page)


def test_a_tampered_cookie_is_treated_as_no_cookie(app, db):
    m = add_matchup(db)
    reader = browser()
    forged = flip(Signer(SECRET).vote_cookie({m: "a" * 32}))
    reader.set_cookie(COOKIE, forged)
    response = view_and_react(reader, m)
    assert response.status_code == 303
    cookie = response.headers["Set-Cookie"]
    assert cookie.startswith(f"{COOKIE}=") and forged not in cookie
    [row] = reactions(db)
    assert row["reader_id"] != "a" * 32 and row["counted"] == 1


def test_a_cookie_with_junk_appended_is_the_same_reader(app, db):
    m = add_matchup(db)
    reader = browser()
    token, _ = form(reader.get(f"/matchup/{m}"))
    cookie = Signer(SECRET).vote_cookie({m: "a" * 32})
    for sent in (cookie, cookie + "=="):
        assert Signer(SECRET).read_votes(sent) == {m: "a" * 32}
        reader.set_cookie(COOKIE, sent)
        assert react(reader, m, token, "1").status_code == 303
    [row] = reactions(db)
    assert row["reader_id"] == "a" * 32


def test_the_cookie_is_secure_when_the_settings_say_so(db, tmp_path, clock, roster):
    m = add_matchup(db)
    app = create_app(db_file=tmp_path / "a.db", config=replace(CONFIG, cookie_secure=True), roster=roster,
                     secret=SECRET, clock=clock, timezone=ZoneInfo("Europe/Athens"), operator=OPERATOR)
    client = app.test_client()
    client.environ_base["REMOTE_ADDR"] = ADDRESS
    response = view_and_react(client, m)
    assert response.status_code == 303 and "Secure" in response.headers["Set-Cookie"]


def test_another_site_s_origin_is_refused_and_no_origin_is_accepted(app, db):
    m = add_matchup(db)
    reader = browser()
    token, _ = form(reader.get(f"/matchup/{m}"))
    refused = react(reader, m, token, "1", headers={"Origin": "https://evil.example"})
    assert_refused(refused, 403, "This request did not come from this site.", m)
    assert reactions(db) == []
    assert react(reader, m, token, "1", headers={"Origin": "http://127.0.0.1:31420"}).status_code == 303
    assert react(reader, m, token, "1").status_code == 303


def test_ipv6_readers_can_read_but_not_vote(app, db):
    m = add_matchup(db, texts=["first text", "second text", "third text"])
    page = browser("2001:db8::1").get(f"/matchup/{m}")
    text = text_of(page)
    assert page.status_code == 200 and UNAVAILABLE in text and "<form" not in text
    assert "first text" in text and "second text" in text and "third text" in text
    token, _ = form(browser().get(f"/matchup/{m}"))
    assert_refused(react(browser("2001:db8::1"), m, token, "1"), 403, UNAVAILABLE, m)
    assert reactions(db) == []


def test_an_ipv6_reader_at_a_closed_duel_is_told_that_voting_has_closed(app, db, clock):
    m = add_matchup(db)
    token, _ = form(browser().get(f"/matchup/{m}"))
    clock.advance(hours=24)
    assert_refused(react(browser("2001:db8::1"), m, token, "1"), 409, "Voting has closed.", m)


def test_the_eleventh_reaction_in_a_minute_is_refused(app, db, clock):
    m = add_matchup(db)
    reader = browser()
    token, _ = form(reader.get(f"/matchup/{m}"))
    for _ in range(10):
        assert react(reader, m, token, "1").status_code == 303
    assert_refused(react(reader, m, token, "1"), 429, "Too many requests. Please wait a minute and try again.", m)
    clock.advance(seconds=61)
    assert react(reader, m, token, "1").status_code == 303


def test_a_vote_that_cannot_be_saved_tells_the_reader(app, db, monkeypatch):
    m = add_matchup(db)
    reader = browser()
    token, _ = form(reader.get(f"/matchup/{m}"))

    def fail(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr("aiportal.frontdesk.app.record_reaction", fail)
    assert_refused(react(reader, m, token, "1"), 503, NOT_SAVED, m)
    assert reader.get(f"/matchup/{m}").status_code == 200


def test_a_vote_when_the_database_is_gone_tells_the_reader(app, db, caplog):
    m = add_matchup(db)
    reader = browser()
    token, _ = form(reader.get(f"/matchup/{m}"))
    remove_database(db)
    assert_refused(react(reader, m, token, "1"), 503, NOT_SAVED, m)
    [record] = [record for record in caplog.records if record.levelno == logging.ERROR]
    message = record.getMessage()
    assert "POST react: DatabaseError: " in message and "does not exist" in message
    assert ADDRESS not in message


def test_model_text_is_escaped(app, db):
    m = add_matchup(db, texts=['<script>alert(1)</script> & "quoted"', "b", "c"],
                    prompt="<b>bold prompt</b>")
    text = text_of(browser().get(f"/matchup/{m}"))
    assert "<script>" not in text and "&lt;script&gt;" in text and "&amp; &#34;quoted&#34;" in text
    assert "<b>bold" not in text and "&lt;b&gt;bold prompt" in text


def test_paragraphs_follow_blank_lines(app, db):
    m = add_matchup(db, texts=["one\n\ntwo", "three\r\n \r\nfour", "five\nsix"])
    shown = [paragraphs_of(card) for card in cards(page(f"/matchup/{m}"))]
    assert shown == [["five\nsix"], ["three", "four"], ["one", "two"]]


def test_an_unknown_and_an_unpublished_matchup_are_not_found(app, db):
    unpublished = add_matchup(db, state="open")
    for path in (f"/matchup/{unpublished}", "/matchup/99", "/nothing-here"):
        page = browser().get(path)
        assert page.status_code == 404 and NOT_FOUND in text_of(page) and BANNER in text_of(page)
    token = Signer(SECRET).form_token(FormToken(unpublished, (1, 2, 3), "d", "a" * 32, "en"), T0)
    assert_refused(react(browser(), unpublished, token, "1"), 404, NOT_FOUND, unpublished)
    assert reactions(db) == []


@pytest.mark.parametrize("outcome, status, message", [("closed", 409, "Voting has closed."), ("unknown", 404, NOT_FOUND)])
def test_what_the_store_refuses_sets_no_cookie(app, db, monkeypatch, outcome, status, message):
    m = add_matchup(db)
    reader = browser()
    token, _ = form(reader.get(f"/matchup/{m}"))
    monkeypatch.setattr("aiportal.frontdesk.app.record_reaction", lambda *a, **k: outcome)
    assert_refused(react(reader, m, token, "1"), status, message, m)


def test_every_response_carries_the_security_headers(app, db):
    m = add_matchup(db)
    reader = browser()
    token, _ = form(reader.get(f"/matchup/{m}"))
    responses = [
        reader.get(f"/matchup/{m}"),
        react(reader, m, token, "1"),
        react(reader, m, "nonsense", "1"),
        reader.get("/matchup/99"),
        reader.get(f"{app.static_url_path}/site.css"),
    ]
    assert [response.status_code for response in responses] == [200, 303, 400, 404, 200]
    for response in responses:
        assert response.headers["Content-Security-Policy"] == (
            "default-src 'none'; style-src 'self'; img-src 'self'; script-src 'self'; font-src 'self';"
            " connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
        )
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["Referrer-Policy"] == "same-origin"
        response.close()


def test_an_entry_by_a_model_no_longer_on_the_roster_shows_its_id(app, db, clock):
    m = add_matchup(db, editors=("alpha-1", "beta-2", "retired-9"))
    clock.now = T0 + timedelta(hours=24)
    assert '<a href="/models/retired-9">retired-9</a>' in text_of(browser().get(f"/matchup/{m}"))


def test_a_profile_link_escapes_the_model_s_id(app, db, clock):
    m = add_matchup(db, editors=("alpha-1", "beta-2", "old 9"))
    clock.now = T0 + timedelta(hours=24)
    assert '<a href="/models/old%209">old 9</a>' in text_of(browser().get(f"/matchup/{m}"))


def test_rate_limiter_counts_per_key_over_sixty_seconds():
    clock = Clock()
    limiter = RateLimiter(2, clock)
    assert limiter.allow("a")
    clock.advance(seconds=30)
    assert limiter.allow("a")
    assert not limiter.allow("a")
    assert limiter.allow("b")
    clock.advance(seconds=30)  # the first call is exactly 60 seconds old: still counted
    assert not limiter.allow("a")
    clock.advance(microseconds=1)
    assert limiter.allow("a")
    assert not limiter.allow("a")


def test_an_allowed_call_puts_its_key_last():
    limiter = RateLimiter(10, Clock())
    for key in ("a", "b", "a"):
        assert limiter.allow(key)
    assert list(limiter._calls) == ["b", "a"]
    assert isinstance(limiter._calls, OrderedDict)


def test_rate_limiter_forgets_idle_keys():
    clock = Clock()
    limiter = RateLimiter(10, clock)
    for number in range(1000):
        limiter.allow(str(number))
    clock.advance(seconds=61)
    limiter.allow("new")
    assert list(limiter._calls) == ["new"]


def test_rate_limiter_keeps_no_more_keys_than_its_ceiling():
    limiter = RateLimiter(1, Clock(), max_keys=100)
    for number in range(1000):
        limiter.allow(str(number))
    assert list(limiter._calls) == [str(number) for number in range(900, 1000)]
    assert not limiter.allow("999")
    assert limiter.allow("0")


def test_rate_limiter_does_not_look_at_every_key():
    limiter = RateLimiter(10, Clock())
    for number in range(1000):
        limiter.allow(str(number))
    given = []

    class Watched(dict):
        def __iter__(self):
            for key in super().__iter__():
                given.append(key)
                yield key

        def items(self):
            raise AssertionError("every key was asked for")

        values = keys = copy = items

    # `dict.items` of the parent: copying through `__iter__` would count here.
    limiter._calls = Watched(dict.items(limiter._calls))
    given.clear()
    assert limiter.allow("new")
    assert len(given) <= 2


def test_a_refused_call_does_not_keep_a_key_alive():
    clock = Clock()
    limiter = RateLimiter(1, clock)
    assert limiter.allow("a")
    clock.advance(seconds=30)
    assert limiter.allow("b")
    clock.advance(seconds=29)
    assert not limiter.allow("a")
    clock.advance(seconds=2)
    assert limiter.allow("c")
    assert list(limiter._calls) == ["b", "c"]


def test_the_limit_is_shared_by_a_range(app, db, clock):
    m = add_matchup(db)
    token, _ = form(browser().get(f"/matchup/{m}"))
    for number in range(1, 11):
        assert react(browser(f"203.0.113.{number}"), m, token, "1").status_code == 303
    assert react(browser("203.0.113.11"), m, token, "1").status_code == 429
    assert react(browser("::ffff:203.0.113.12"), m, token, "1").status_code == 429
    assert react(browser("203.0.114.1"), m, token, "1").status_code == 400  # another range: let through


def test_a_page_says_so_when_the_database_cannot_be_read(app, db):
    m = add_matchup(db)
    remove_database(db)
    page = browser().get(f"/matchup/{m}")
    text = text_of(page)
    assert page.status_code == 503 and BANNER in text
    assert "The site cannot read its records right now. Please try again later." in text
    assert page.headers["Cache-Control"] == "no-store"


def test_a_page_that_cannot_be_read_is_logged_without_the_address(app, db, caplog):
    m = add_matchup(db)
    remove_database(db)
    assert browser().get(f"/matchup/{m}").status_code == 503
    [record] = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert "GET matchup: DatabaseError: " in record.getMessage() and ADDRESS not in record.getMessage()


def test_a_page_stopped_by_a_stored_text_does_not_log_it(app, db, monkeypatch, caplog):
    m = add_matchup(db)
    monkeypatch.setattr("aiportal.frontdesk.app.load_matchup", stored_text_not_utf_8)
    assert browser().get(f"/matchup/{m}").status_code == 503
    [line] = [record.getMessage() for record in caplog.records if record.levelno == logging.ERROR]
    assert line == "GET matchup: OperationalError: a stored text is not UTF-8"


def assert_error_page(response, status, message):
    text = text_of(response)
    assert response.status_code == status and message in text and BANNER in text
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "Content-Security-Policy" in response.headers and "Set-Cookie" not in response.headers


def test_the_wrong_method_is_refused_on_the_site_s_own_page(app, db):
    m = add_matchup(db)
    response = browser().get(f"/matchup/{m}/react")
    assert_error_page(response, 405, "This address does not take that kind of request.")
    assert "POST" in response.headers["Allow"]


def test_a_request_that_is_too_large_is_refused_and_writes_nothing(app, db):
    m = add_matchup(db)
    response = react(browser(), m, "x" * 20_000, "1")
    assert_error_page(response, 413, "That request was too large.")
    assert f'href="/matchup/{m}"' in text_of(response)
    assert reactions(db) == []


@pytest.mark.parametrize("headers", [{}, {"Transfer-Encoding": "chunked"}], ids=["unstated", "chunked"])
@pytest.mark.parametrize("padding", [0, 200_000])
def test_a_vote_that_does_not_state_its_length_is_refused(app, db, headers, padding):
    m = add_matchup(db)
    token, _ = form(browser().get(f"/matchup/{m}"))
    body = f"token={token}&choice=1&padding={'x' * padding}".encode()
    # As a real server hands over a chunked body: the stream ends by itself.
    response = browser().post(
        f"/matchup/{m}/react",
        input_stream=io.BytesIO(body),
        content_type="application/x-www-form-urlencoded",
        headers=headers,
        environ_overrides={"wsgi.input_terminated": True, "CONTENT_LENGTH": None},  # else the client states one
    )
    assert_error_page(response, 411, "This request did not say how long it is.")
    assert f'href="/matchup/{m}"' in text_of(response)
    assert reactions(db) == []


def test_another_http_error_is_named_on_the_site_s_own_page(app, db):
    response = browser().get(f"{app.static_url_path}/site.css", headers={"Range": "bytes=999999-"})
    assert_error_page(response, 416, "Requested Range Not Satisfiable")


def test_an_unexpected_error_is_a_plain_page_and_is_logged(app, db, monkeypatch, caplog):
    m = add_matchup(db)

    def fail(*args, **kwargs):
        raise RuntimeError("something odd")

    monkeypatch.setattr("aiportal.frontdesk.app.load_matchup", fail)
    response = browser().get(f"/matchup/{m}")
    assert_error_page(response, 500, "Something went wrong on our side. Please try again later.")
    assert "something odd" not in text_of(response)
    [record] = [record for record in caplog.records if record.levelno == logging.ERROR]
    message = record.getMessage()
    assert "GET matchup: RuntimeError (at " in message and ADDRESS not in message
    assert "something odd" not in message


@pytest.mark.parametrize("name", ["open_db_frontdesk", "load_matchup"])
def test_a_file_system_error_at_the_database_is_a_503(app, db, monkeypatch, caplog, name):
    m = add_matchup(db)
    reader = browser()
    token, _ = form(reader.get(f"/matchup/{m}"))

    def fail(*args, **kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(f"aiportal.frontdesk.app.{name}", fail)
    assert_error_page(reader.get(f"/matchup/{m}"), 503,
                      "The site cannot read its records right now. Please try again later.")
    assert_refused(react(reader, m, token, "1"), 503, NOT_SAVED, m)
    errors = [record.getMessage() for record in caplog.records if record.levelno == logging.ERROR]
    assert len(errors) == 2
    assert all("PermissionError: [Errno 13] Permission denied" in line and ADDRESS not in line for line in errors)
    assert reactions(db) == []


def test_a_file_error_away_from_the_database_is_not_blamed_on_it(app, db, monkeypatch):
    def fail(*args, **kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(app, "send_static_file", fail)
    assert_error_page(browser().get(f"{app.static_url_path}/site.css"), 500,
                      "Something went wrong on our side. Please try again later.")


def test_a_path_cannot_forge_a_log_line(app, db, caplog):
    remove_database(db)
    assert browser().get("/models/x%0aforged%1b").status_code == 503
    [record] = [record for record in caplog.records if record.levelno == logging.ERROR]
    message = record.getMessage()
    assert len(message.splitlines()) == 1 and "\x1b" not in message
    assert message.startswith("GET profile: DatabaseError: ") and "forged" not in message


def test_an_unexpected_error_s_text_cannot_forge_a_log_line(app, db, monkeypatch, caplog):
    def fail(*args, **kwargs):
        raise RuntimeError("odd\nforged\x1b")

    monkeypatch.setattr("aiportal.frontdesk.app.load_matchup", fail)
    assert browser().get("/matchup/1").status_code == 500
    [record] = [record for record in caplog.records if record.levelno == logging.ERROR]
    message = record.getMessage()
    assert len(message.splitlines()) == 1 and "\x1b" not in message
    assert "oddforged" not in message


def test_an_unexpected_error_is_logged_with_where_it_was_raised(app, db, monkeypatch, caplog):
    def fail(*args, **kwargs):
        raise RuntimeError("something odd")

    monkeypatch.setattr("aiportal.frontdesk.app.load_matchup", fail)
    assert browser().get("/matchup/1").status_code == 500
    [record] = [record for record in caplog.records if record.levelno == logging.ERROR]
    message = record.getMessage()
    line = fail.__code__.co_firstlineno + 1
    assert message.endswith(f"RuntimeError (at {Path(__file__).name}:{line})")
    assert str(Path(__file__).parent) not in message


def test_a_database_error_s_text_is_cut(app, db, monkeypatch, caplog):
    def fail(*args, **kwargs):
        raise sqlite3.OperationalError("x" * 2000)

    monkeypatch.setattr("aiportal.frontdesk.app.load_matchup", fail)
    assert browser().get("/matchup/1").status_code == 503
    [record] = [record for record in caplog.records if record.levelno == logging.ERROR]
    message = record.getMessage()
    assert "x" * 300 in message and "x" * 301 not in message


def test_a_failure_outside_the_handlers_names_no_path(app, db, monkeypatch, caplog):
    add_matchup(db)
    calls = []

    def fail_twice(*args, **kwargs):
        calls.append(None)
        if len(calls) <= 2:  # the page, then the error page: Flask's own handling is what is left
            raise RuntimeError("zq9marker")
        return render_template(*args, **kwargs)

    monkeypatch.setattr("aiportal.frontdesk.app.render_template", fail_twice)
    app.config["PROPAGATE_EXCEPTIONS"] = False
    assert browser().get("/matchup/1?q=zq9marker").status_code == 500
    records = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert len(records) == 2
    for record in records:
        assert "zq9marker" not in record.getMessage() and not record.exc_info


def test_a_failure_outside_the_handlers_names_the_route(app, db, monkeypatch, caplog):
    calls = []

    def fail_once(*args, **kwargs):
        calls.append(None)
        if len(calls) == 1:  # the "not found" page: Flask's own handling is what is left
            raise RuntimeError("something odd")
        return render_template(*args, **kwargs)

    monkeypatch.setattr("aiportal.frontdesk.app.render_template", fail_once)
    app.config["PROPAGATE_EXCEPTIONS"] = False
    assert browser().get("/models/zq9marker").status_code == 500
    [record] = [record for record in caplog.records if record.levelno == logging.ERROR]
    message = record.getMessage()
    assert message.startswith("GET profile: ") and "zq9marker" not in message


def test_a_failure_after_every_request_is_not_quoted(app, db, caplog):
    add_matchup(db)

    def fail(response):
        raise RuntimeError("zq9marker")

    app.after_request(fail)
    app.config["PROPAGATE_EXCEPTIONS"] = False
    assert browser().get("/matchup/1").status_code == 500
    records = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert records
    for record in records:
        assert "zq9marker" not in record.getMessage() and not record.exc_info


def test_a_database_error_s_text_stays_on_one_line(app, db, monkeypatch, caplog):
    def fail(*args, **kwargs):
        raise sqlite3.OperationalError("a\nb\x1b")

    monkeypatch.setattr("aiportal.frontdesk.app.load_matchup", fail)
    assert browser().get("/matchup/1").status_code == 503
    [record] = [record for record in caplog.records if record.levelno == logging.ERROR]
    message = record.getMessage()
    assert "ab" in message and "\n" not in message and "\x1b" not in message

def test_an_unknown_method_is_not_logged_as_sent(app, db, caplog):
    def fail():
        raise RuntimeError("something odd")

    app.before_request(fail)
    assert browser().open("/matchup/1", method="ZQ9MARKER").status_code == 500
    [record] = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert record.getMessage().startswith("OTHER -: ")


# Both languages.

NAMES = {"alpha-1": "Alpha One", "beta-2": "Beta Two", "gamma-3": "Gamma Three"}
FORMS = URLSafeSerializer(SECRET, salt="form")
NOT_TRANSLATED = words("not_translated", "el")


def withdraw_translations(db):
    db.execute("UPDATE translation SET state = 'withdrawn'")


def vote_in(client, prefix, matchup, choice="1"):
    token, _ = form(client.get(f"{prefix}/matchup/{matchup}"))
    response = client.post(f"{prefix}/matchup/{matchup}/react", data={"token": token, "choice": choice})
    assert response.status_code == 303 and response.headers["Location"] == f"{prefix}/matchup/{matchup}"


def test_the_vote_stores_the_language_of_the_answers_and_counts_when_it_changes_meanwhile(app, db):
    matchup = add_matchup(db)
    client = browser()
    token, _ = form(client.get(f"/el/matchup/{matchup}"))      # not translated yet: English answers
    add_translation(db, "duel", matchup)                        # arrives while the reader reads
    response = client.post(f"/el/matchup/{matchup}/react", data={"token": token, "choice": "2"})
    assert response.status_code == 303 and response.headers["Location"] == f"/el/matchup/{matchup}"
    (row,) = reactions(db)
    assert (row["language"], row["counted"]) == ("en", 1)
    assert row["entry_id"] == int(row["entry_order"].split(",")[1])


def test_a_vote_on_greek_answers_stays_greek_when_the_translation_is_withdrawn_meanwhile(app, db):
    matchup = add_matchup(db)
    add_translation(db, "duel", matchup)
    client = browser()
    token, _ = form(client.get(f"/el/matchup/{matchup}"))
    withdraw_translations(db)
    response = client.post(f"/el/matchup/{matchup}/react", data={"token": token, "choice": "2"})
    assert response.status_code == 303 and response.headers["Location"] == f"/el/matchup/{matchup}"
    (row,) = reactions(db)
    assert (row["language"], row["counted"]) == ("el", 1)
    assert row["entry_id"] == int(row["entry_order"].split(",")[1])


def test_one_network_has_one_counted_vote_over_both_languages(app, db):
    matchup = add_matchup(db)
    add_translation(db, "duel", matchup)
    vote_in(browser(), "/el", matchup)
    vote_in(browser("203.0.113.8"), "", matchup, "skip")
    vote_in(browser("198.51.100.9"), "", matchup)
    assert [(row["language"], row["counted"]) for row in reactions(db)] == [("el", 1), ("en", 0), ("en", 1)]


def test_a_form_opened_before_the_release_counts_as_english(app, db):
    matchup = add_matchup(db)
    add_translation(db, "duel", matchup)
    client = browser()
    payload = FORMS.loads(form(client.get(f"/matchup/{matchup}"))[0])
    assert payload.pop("l") == "en"
    assert react(client, matchup, FORMS.dumps(payload), "1").status_code == 303
    (row,) = reactions(db)
    assert (row["language"], row["counted"]) == ("en", 1)


@pytest.mark.parametrize("wrong", [{"x": 1}, {"l": "de"}, {"l": ""}, {"l": 1}])
def test_a_token_with_another_key_or_language_is_out_of_date(app, db, wrong):
    matchup = add_matchup(db)
    payload = FORMS.loads(form(browser().get(f"/matchup/{matchup}"))[0])
    assert_refused(react(browser(), matchup, FORMS.dumps(payload | wrong), "1"), 400, OUT_OF_DATE, matchup)
    assert reactions(db) == []


def test_a_refused_vote_under_el_leads_back_to_the_greek_page(app, db, clock):
    matchup = add_matchup(db)
    token, _ = form(browser().get(f"/el/matchup/{matchup}"))
    clock.now = T0 + timedelta(hours=24)
    refused = browser().post(f"/el/matchup/{matchup}/react", data={"token": token, "choice": "1"})
    text = text_of(refused)
    assert refused.status_code == 409 and words("voting_closed", "el") in text
    assert f'href="/el/matchup/{matchup}"' in text and f'href="/matchup/{matchup}"' not in text


VERSE = ("One line,\nthe next.  Then\tone.\nAnd more.\n \t \nLast & <b>least</b>.",
         "  Lead.\r\n\r\n\r\nHe said \"No.\" Yes.", "No end mark")


def test_an_english_answer_is_shown_as_its_author_laid_it_out(app, db):
    matchup = add_matchup(db, texts=VERSE)
    for prefix in ("", "/el"):
        shown = [paragraphs_of(card) for card in cards(page(f"{prefix}/matchup/{matchup}"))]
        assert shown == [[one.strip() for one in paragraphs(text)] for text in reversed(VERSE)]


def test_the_blanks_between_sentences_stand_outside_their_elements(app, db):
    matchup = add_matchup(db, texts=["One.\nTwo.  Three.", "b", "c"])
    assert ('<p><span id="a3-0">One.</span>\n<span id="a3-1">Two.</span>  <span id="a3-2">Three.</span></p>'
            in page(f"/matchup/{matchup}"))


def test_an_untranslated_duel_on_a_greek_page_says_so_and_marks_the_english(app, db):
    matchup = add_matchup(db)
    text = page(f"/el/matchup/{matchup}")
    assert NOT_TRANSLATED in text and text.count('<div class="text" lang="en">') == 3
    assert "<details" not in text
    english = page(f"/matchup/{matchup}")
    assert words("not_translated", "en") not in english and NOT_TRANSLATED not in english
    assert '<div class="text">' in english and "<details" not in english


def test_a_translated_duel_shows_greek_with_its_credit_and_the_original(app, db):
    matchup = add_matchup(db, texts=VERSE)
    add_translation(db, "duel", matchup, translator="Delta + Epsilon")
    text = page(f"/el/matchup/{matchup}")
    credit = words("translated_by_pair", "el", translator="Delta", proofreader="Epsilon")
    assert NOT_TRANSLATED not in text and len(cards(text)) == 3
    for card, answer in zip(cards(text), reversed(VERSE), strict=True):
        assert all("Ελληνικά: " in paragraph for paragraph in paragraphs_of(card))
        # Every card says the same: a duel has one translation, so its credit tells nothing of the authors.
        assert re.findall(r'<p class="meta">(.*?)</p>', card) == [credit]
        [details] = re.findall(r"<details>.*?</details>", card, re.DOTALL)
        assert f"<summary>{words('original', 'el')}</summary>" in details and "id=" not in details
        assert '<div class="text" lang="en">' in details
        assert paragraphs_of(details) == [one.strip() for one in paragraphs(answer)]
    assert "Ελληνικά: " not in page(f"/matchup/{matchup}")
    assert credit not in page(f"/matchup/{matchup}")


def test_the_prompt_is_greek_on_a_greek_page_where_it_is_stored(app, db):
    matchup = add_matchup(db, prompt="Why?")
    assert '<h1 lang="en">Why?</h1>' in page(f"/el/matchup/{matchup}")
    db.execute("UPDATE matchup SET prompt_text_el = 'Γιατί;'")
    text = page(f"/el/matchup/{matchup}")
    assert "<h1>Γιατί;</h1>" in text and "Why?" not in text
    assert words("description_matchup", "el", prompt="Γιατί;") in text
    text = page(f"/matchup/{matchup}")
    assert "<h1>Why?</h1>" in text and "Γιατί;" not in text


@pytest.mark.parametrize(("en", "el", "language", "expected"), [
    ("Why?", "Γιατί;", "en", ("Why?", "en")), ("Why?", "Γιατί;", "el", ("Γιατί;", "el")),
    ("Why?", None, "el", ("Why?", "en")), ("Why?", "", "el", ("Why?", "en"))])
def test_what_is_said_and_in_which_language(en, el, language, expected):
    assert pages.said(en, el, language) == expected


def painted(db, matchup, *, faces=("en", "el"), answers=("en", "el"), editors=tuple(NAMES)):
    """Portraits, faces and answer paintings of `editors`; the duel is translated when a Greek one is asked for."""
    entries = entry_ids(db, matchup)
    translation = add_translation(db, "duel", matchup) if "el" in answers else None
    for editor_id in editors:
        portrait = add_portrait(db, editor_id=editor_id, display_name=NAMES[editor_id])
        for language in faces:
            sources = [("translation", add_translation(db, "portrait", portrait))] if language == "el" else []
            add_painting(db, editor_id=editor_id, language=language, sources=sources)
        for language in answers:
            sources = [("entry", entries[editor_id])]
            if language == "el":
                sources.append(("translation", translation))
            add_painting(db, editor_id=editor_id, language=language, entry_id=entries[editor_id], sources=sources)


@pytest.mark.parametrize("prefix", ["", "/el"])
def test_the_open_page_holds_no_name_and_no_picture(app, db, monkeypatch, prefix):
    matchup = add_matchup(db, texts=["One.", "Two.", "Three."])
    painted(db, matchup)
    for name in ("faces", "answer_views"):
        monkeypatch.setattr(f"aiportal.frontdesk.face_store.{name}", lambda *a: pytest.fail("looked up"))
    for name in ("names", "public_portraits", "has_profile"):
        monkeypatch.setattr(f"aiportal.frontdesk.pages.{name}", lambda *a: pytest.fail("looked up"))
    text = page(f"{prefix}/matchup/{matchup}")
    for hidden in (*NAMES, *NAMES.values(), "<img", "<picture", "/answers/", "/paintings/", "/portraits/", "canvas",
                   "/models/"):
        assert hidden not in text


@pytest.mark.parametrize("translated", [False, True])
def test_open_duels_that_differ_only_in_their_authors_have_equal_pages(tmp_path, clock, roster, translated):
    seen = []
    for number, editors in enumerate((("alpha-1", "beta-2", "gamma-3"), ("gamma-3", "alpha-1", "beta-2"),
                                      ("gone-9", "beta-2", "alpha-1"))):
        path = tmp_path / f"{number}.db"
        with closing(open_db(path)) as db:
            matchup = add_matchup(db, editors=editors, texts=["One. Two.", "Three.", "Four."])
            # Alpha One alone has a portrait, a face and an answer painting: at another position in each duel.
            painted(db, matchup, editors=("alpha-1",), faces=("en",), answers=("en", "el") if translated else ("en",))
        client = create_app(db_file=path, config=CONFIG, roster=roster, secret=SECRET, clock=clock,
                            timezone=ZoneInfo("Europe/Athens"), operator=OPERATOR, shuffle=list.reverse).test_client()
        client.environ_base["REMOTE_ADDR"] = ADDRESS
        answers = [client.get(f"{prefix}/matchup/{matchup}") for prefix in ("", "/el")]
        seen.append([(text_of(answer).replace(form(answer)[0], ""),
                      {name: value for name, value in answer.headers if name != "Content-Length"})
                     for answer in answers])
    assert seen[0] == seen[1] == seen[2]


def picture_of(card):
    """The class around the card's picture and the picture's address; None without one."""
    found = re.findall(r'<div class="(\w+)"[^>]*><a href="[^"]*"><img src="([^"]*)"', card)
    assert len(found) == card.count("<img") <= 1
    return found[0] if found else None


def test_the_choice_of_picture_after_a_reaction(app, db):
    """One step after another is taken away, on a page of each language."""
    matchup = add_matchup(db)
    painted(db, matchup)
    voter, skipper = browser(), browser("198.51.100.9")
    vote_in(voter, "", matchup)
    vote_in(skipper, "/el", matchup, "skip")
    portraits = {row["editor_id"]: row["id"] for row in db.execute("SELECT id, editor_id FROM portrait")}

    def seen(prefix):
        both = [[picture_of(card) for card in cards(page(f"{prefix}/matchup/{matchup}", client))]
                for client in (voter, skipper)]
        assert both[0] == both[1]
        return both[0]

    order = ("gamma-3", "beta-2", "alpha-1")
    answer = {language: [("canvas", f"/matchup/{matchup}/answers/{position}/{language}.webp") for position in (1, 2, 3)]
              for language in ("en", "el")}
    face = {language: [("face", f"/paintings/{editor_id}/{language}/middle.webp") for editor_id in order]
            for language in ("en", "el")}
    assert seen("") == answer["en"] and seen("/el") == answer["el"]
    # Without the Greek answer painting: the face, not the painting of the English answer.
    db.execute("DELETE FROM painting WHERE kind = 'answer' AND language = 'el' AND editor_id = 'beta-2'")
    assert seen("/el") == [answer["el"][0], face["el"][1], answer["el"][2]] and seen("") == answer["en"]
    db.execute("DELETE FROM painting WHERE kind = 'answer' AND language = 'el'")
    assert seen("/el") == face["el"]
    db.execute("DELETE FROM painting WHERE kind = 'face' AND language = 'el'")
    assert seen("/el") == face["en"]
    withdraw_translations(db)  # English answers on the Greek page: their own paintings
    assert seen("/el") == answer["en"]
    db.execute("DELETE FROM painting WHERE kind = 'answer'")
    assert seen("") == seen("/el") == face["en"]
    db.execute("DELETE FROM painting")
    plain = [("portrait", f"/portraits/{portraits[editor_id]}") for editor_id in order]
    assert seen("") == seen("/el") == plain
    db.execute("UPDATE portrait SET state = 'withdrawn' WHERE editor_id = 'beta-2'")
    assert seen("") == [plain[0], None, plain[2]]


def test_a_closed_duel_shows_faces_then_portraits_and_never_an_answer_painting(app, db, clock):
    matchup = add_matchup(db)
    painted(db, matchup)
    clock.now = T0 + timedelta(hours=24)
    assert db.execute("SELECT count(*) FROM painting WHERE kind = 'answer'").fetchone()[0] == 6  # not yet deleted
    for prefix, language in (("", "en"), ("/el", "el")):
        text = page(f"{prefix}/matchup/{matchup}")
        assert [picture_of(card) for card in cards(text)] == [
            ("face", f"/paintings/{editor_id}/{language}/middle.webp") for editor_id in NAMES]
        assert "/answers/" not in text and "data-strokes" not in text
        assert words("share_many", language, votes=0, total=0) in text
    db.execute("DELETE FROM painting WHERE editor_id = 'alpha-1'")
    db.execute("UPDATE portrait SET state = 'withdrawn' WHERE editor_id = 'beta-2'")
    first, second, third = [picture_of(card) for card in cards(page(f"/matchup/{matchup}"))]
    assert first[0] == "portrait" and second is None and third[0] == "face"


def test_a_duel_erased_after_the_clock_was_read_shows_no_answer_painting(app, db, clock):
    matchup = add_matchup(db)
    painted(db, matchup)
    clock.now = T0 + timedelta(hours=24, microseconds=-1)  # by this time alone the paintings could still be seen
    erase(db, T0 + timedelta(hours=24))
    text = page(f"/matchup/{matchup}")
    assert [picture_of(card)[0] for card in cards(text)] == ["face"] * 3 and "/answers/" not in text


def test_each_picture_has_its_text_its_size_and_a_link_to_the_model(app, db, clock):
    matchup = add_matchup(db)
    painted(db, matchup, editors=("alpha-1",))
    reader = browser()
    vote_in(reader, "", matchup)
    for prefix, language in (("", "en"), ("/el", "el")):
        link = f'<a href="{prefix}/models/alpha-1">'
        card = cards(page(f"{prefix}/matchup/{matchup}", reader))[2]
        base = f"/matchup/{matchup}/answers/3/{language}"
        assert (f'<div class="canvas" data-strokes="{prefix}{base}.json">{link}<img src="{base}.webp"'
                f' alt="{words("answer_painting_alt", language, name="Alpha One")}" width="720" height="720"></a></div>'
                ) in card
    clock.now = T0 + timedelta(hours=24)
    base = "/paintings/alpha-1/en/"
    assert (f'<div class="face"><a href="/models/alpha-1"><img src="{base}middle.webp"'
            f' srcset="{base}small.webp 240w, {base}middle.webp 640w" sizes="(min-width: 50rem) 46vw, 100vw"'
            f' alt="{words("face_alt", "en", name="Alpha One")}" width="640" height="640"></a></div>'
            ) in page(f"/matchup/{matchup}")
    db.execute("DELETE FROM painting")
    number = db.execute("SELECT id FROM portrait").fetchone()[0]
    assert (f'<div class="portrait"><a href="/models/alpha-1"><img src="/portraits/{number}"'
            ' alt="Alpha One as a human, painted by flux-2-klein-9b" width="1024" height="1024"></a></div>'
            ) in page(f"/matchup/{matchup}")


def test_every_picture_on_the_page_is_there(app, db, clock):
    matchup = add_matchup(db, editors=("alpha-1", "beta-2", "gone-9"))
    painted(db, matchup, editors=("alpha-1",))
    add_portrait(db, editor_id="beta-2", display_name="Beta Two")
    reader = browser()
    vote_in(reader, "/el", matchup)
    for _ in range(2):  # after the vote, then closed
        for prefix in ("", "/el"):
            text = page(f"{prefix}/matchup/{matchup}", reader)
            addresses = re.findall(r'(?:src|data-strokes)="([^"]*)"', text)
            addresses += [one.split()[0] for found in re.findall(r'srcset="([^"]*)"', text) for one in found.split(",")]
            assert len(addresses) >= 2 and text.count("<img") == 2
            assert [reader.get(address).status_code for address in addresses] == [200] * len(addresses)
        clock.now = T0 + timedelta(hours=24)


@pytest.mark.parametrize("prefix", ["", "/el"])
@pytest.mark.parametrize("translated", [False, True])
def test_every_id_on_the_page_is_there_once(app, db, clock, prefix, translated):
    matchup = add_matchup(db, texts=VERSE)
    if translated:
        add_translation(db, "duel", matchup)
    reader = browser()
    opened = page(f"{prefix}/matchup/{matchup}", reader)
    vote_in(reader, prefix, matchup)
    voted = page(f"{prefix}/matchup/{matchup}", reader)
    clock.now = T0 + timedelta(hours=24)
    for text in (opened, voted, page(f"{prefix}/matchup/{matchup}")):
        ids = re.findall(r'\bid="([^"]*)"', text)
        assert len(ids) == len(set(ids)) >= 12
        assert all(re.fullmatch(r"a[123]-[0-9]+|card-[123]|card-head-[123]", one) for one in ids)


@pytest.mark.parametrize("prefix", ["", "/el"])
def test_what_the_script_finds_on_a_duel(app, db, clock, prefix):
    matchup = add_matchup(db)
    painted(db, matchup)
    reader = browser()

    def shown():
        text = page(f"{prefix}/matchup/{matchup}", reader)
        for number, card in enumerate(cards(text), 1):
            assert re.match(rf'<article class="[^"]*" id="card-{number}" aria-labelledby="card-head-{number}">', card)
            [head] = re.findall(r'<div class="card-head">(.*?)</div>', card, re.DOTALL)
            assert re.fullmatch(rf'\s*(<svg class="seal" .*</svg>)?\s*<h2 id="card-head-{number}">.*</h2>\s*', head,
                                re.DOTALL)
            assert "lazy" not in card  # the flight needs its picture at once
        return text, [re.match(r'<article class="([^"]*)"', card).group(1) for card in cards(text)]

    text, classes = shown()
    assert classes == ["card sealed"] * 3 and text.count('<svg class="seal"') == 3 and "reaction" not in text
    # Each seal is drawn alike: nothing of it tells one card from another.
    assert len(set(re.findall(r'<svg class="seal" viewBox="0 0 100 100" aria-hidden="true">.*?</svg>', text))) == 1
    assert re.search(rf'<form method="post" action="{prefix}/matchup/{matchup}/react" data-vote>', text)
    # All buttons say the same: each is told apart by its card's heading.
    assert re.findall(r'<button name="choice" value="(\d)" aria-describedby="card-head-(\d)">', text) == [
        (n, n) for n in "123"]
    vote_in(reader, prefix, matchup)
    text, classes = shown()
    assert classes == ["card chosen", "card", "card"] and "seal" not in text and "data-vote" not in text
    assert re.search(r'<p class="notice reaction" tabindex="-1" role="status">[^<]+</p>', text)
    clock.now = T0 + timedelta(hours=24)
    text, classes = shown()
    assert classes == ["card"] * 3 and "seal" not in text and "reaction" not in text


def test_a_duel_that_a_reader_cannot_vote_in_is_sealed_all_the_same(app, db):
    matchup = add_matchup(db)
    text = text_of(browser("2001:db8::1").get(f"/matchup/{matchup}"))
    assert UNAVAILABLE in text and text.count('class="card sealed"') == text.count('<svg class="seal"') == 3
    assert "<button" not in text and "data-vote" not in text


@pytest.mark.parametrize("prefix", ["", "/el"])
@pytest.mark.parametrize("closed", [False, True])
def test_a_duel_without_paintings_has_cards_of_words_alone(app, db, clock, prefix, closed):
    matchup = add_matchup(db)
    reader = browser()
    vote_in(reader, prefix, matchup)
    if closed:
        clock.now = T0 + timedelta(hours=24)
    text = page(f"{prefix}/matchup/{matchup}", reader)
    assert len(cards(text)) == 3 and all(name in text for name in NAMES.values())
    for card in cards(text):
        assert re.match(r'<article [^>]*>\s*<div class="card-head">', card)  # nothing stands where a picture would
        assert "<img" not in card and "seal" not in card


@pytest.mark.parametrize("prefix", ["", "/el"])
def test_a_refusal_can_take_the_focus(app, db, prefix):
    matchup = add_matchup(db)
    text = text_of(browser().post(f"{prefix}/matchup/{matchup}/react", data={"token": "x", "choice": "1"}))
    assert re.search(r'<main>\s*<p class="notice" tabindex="-1">[^<]+</p>', text)


def test_the_page_is_of_one_moment(app, db, monkeypatch):
    """A translation withdrawn while the page is made changes nothing of it: cards, token and pictures agree."""
    matchup = add_matchup(db)
    painted(db, matchup)
    reader = browser()
    read = pages.duel_readings

    def withdrawn_after(*asked):
        found = read(*asked)
        withdraw_translations(db)
        return found

    monkeypatch.setattr(pages, "duel_readings", withdrawn_after)
    opened = page(f"/el/matchup/{matchup}", reader)
    assert opened.count("<details>") == 3 and NOT_TRANSLATED not in opened
    token = re.search(r'name="token" value="([^"]+)"', opened).group(1)
    assert FORMS.loads(token)["l"] == "el"
    db.execute("UPDATE translation SET state = 'public'")
    assert react(reader, matchup, token, "1").status_code == 303
    voted = page(f"/el/matchup/{matchup}", reader)
    assert [picture_of(card)[0] for card in cards(voted)] == ["canvas"] * 3 and voted.count("<details>") == 3
