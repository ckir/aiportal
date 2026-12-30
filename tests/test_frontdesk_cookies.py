"""The reader's cookies: the voting cookie, and the change-over from the old one that lasted a year."""

import logging
import sqlite3
from dataclasses import replace
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest
from frontdesk_app import (
    ADDRESS,
    CONFIG,
    COOKIE,
    NOT_SAVED,
    OLD_COOKIE,
    SECRET,
    browser,
    form,
    react,
    reactions,
    remove_database,
    text_of,
    view_and_react,
)
from frontdesk_data import T0, add_interview, add_matchup, add_portrait, entry_ids

from aiportal.db import DatabaseError
from aiportal.erasure import erase
from aiportal.frontdesk.app import create_app
from aiportal.frontdesk.identity import FormToken, Signer, range_digest
from aiportal.frontdesk.store import record_reaction

SIGNER = Signer(SECRET)
OLD = "a" * 32
OTHER = "b" * 32
DIGEST = range_digest(ADDRESS, "s" * 32, 24)
CLOSES = T0 + timedelta(hours=24)


def cookies_set(response):
    """Name -> (value, attributes) of every cookie the answer sets or removes."""
    found = {}
    for line in response.headers.getlist("Set-Cookie"):
        pair, *attributes = line.split("; ")
        name, value = pair.split("=", 1)
        assert name not in found
        found[name] = value, dict(attribute.partition("=")[::2] for attribute in attributes)
    return found


def votes_in(response):
    return SIGNER.read_votes(cookies_set(response)[COOKIE][0])


def is_removed(response, name):
    value, attributes = cookies_set(response)[name]
    return value == "" and attributes["Max-Age"] == "0" and attributes["Path"] == "/"


def vote_before(db, matchup, number=OLD, *, at=T0 + timedelta(minutes=30)):
    """A vote given before the release, under the old cookie's number."""
    ids = tuple(sorted(entry_ids(db, matchup).values()))
    assert record_reaction(db, matchup_id=matchup, reader_id=number, kind="vote", entry_id=ids[0],
                           range_digest=DIGEST, entry_order=ids, now=at) == "counted"


def form_before(db, matchup, number=OLD, *, at=T0 + timedelta(minutes=20)):
    """The token of a form opened before the release: it carries the old cookie's number."""
    return SIGNER.form_token(FormToken(matchup, tuple(sorted(entry_ids(db, matchup).values())), DIGEST, number), at)


def returning(value=None):
    """A browser that still has the old cookie."""
    client = browser()
    client.set_cookie(OLD_COOKIE, SIGNER.reader_cookie(OLD) if value is None else value)
    return client


def jar(client):
    return {name for name in (COOKIE, OLD_COOKIE) if client.get_cookie(name) is not None}


def html_pages(db, matchup):
    interview = add_interview(db)
    return ["/", "/arena", f"/matchup/{matchup}", "/interviews", f"/interviews/{interview}", "/questions/q01",
            "/models", "/models/alpha-1", "/about"]


def test_reading_sets_no_cookie(app, db):
    m = add_matchup(db)
    portrait = add_portrait(db)
    for path in (*html_pages(db, m), "/feed.xml", f"/portraits/{portrait}", f"/portraits/{portrait}/small"):
        response = browser().get(path)
        assert response.status_code == 200 and "Set-Cookie" not in response.headers, path


@pytest.mark.parametrize("before_closing, max_age", [
    (timedelta(hours=23), "82800"),
    (timedelta(seconds=10, microseconds=1), "11"),
    (timedelta(seconds=1), "1"),
    (timedelta(milliseconds=500), "1"),
    (timedelta(microseconds=1), "1"),
])
def test_a_vote_sets_one_cookie_that_ends_with_the_duel(app, db, clock, before_closing, max_age):
    m = add_matchup(db)
    clock.now = CLOSES - before_closing
    response = view_and_react(browser(), m)
    assert response.status_code == 303
    [(name, (_, attributes))] = cookies_set(response).items()
    assert name == COOKIE and attributes["Max-Age"] == max_age
    assert "HttpOnly" in attributes and attributes["SameSite"] == "Lax" and attributes["Path"] == "/"
    assert "Secure" not in attributes
    [row] = reactions(db)
    assert votes_in(response) == {m: row["reader_id"]}


def test_both_cookies_are_changed_as_secure_when_the_settings_say_so(db, tmp_path, clock, roster):
    m = add_matchup(db)
    app = create_app(db_file=tmp_path / "a.db", config=replace(CONFIG, cookie_secure=True), roster=roster,
                     secret=SECRET, clock=clock, timezone=ZoneInfo("Europe/Athens"))
    client = app.test_client()
    client.environ_base["REMOTE_ADDR"] = ADDRESS
    client.set_cookie(OLD_COOKIE, SIGNER.reader_cookie(OLD))
    changed = cookies_set(react(client, m, form_before(db, m), "1"))
    assert changed.keys() == {COOKIE, OLD_COOKIE}
    for _, attributes in changed.values():
        assert {"Secure", "HttpOnly"} <= attributes.keys()
        assert attributes["SameSite"] == "Lax" and attributes["Path"] == "/"


@pytest.mark.parametrize("later_first", [False, True])
def test_two_open_duels_have_different_numbers_and_the_later_end(app, db, clock, later_first):
    early = add_matchup(db)
    late = add_matchup(db, published_at=T0 + timedelta(minutes=30))
    reader = browser()
    order = (late, early) if later_first else (early, late)
    view_and_react(reader, order[0])
    response = view_and_react(reader, order[1])
    numbers = votes_in(response)
    assert numbers.keys() == {early, late} and numbers[early] != numbers[late]
    assert numbers == {row["matchup_id"]: row["reader_id"] for row in reactions(db)}
    assert cookies_set(response)[COOKIE][1]["Max-Age"] == str(23 * 3600 + 1800)
    for m in (early, late):
        assert "Your choice" in text_of(reader.get(f"/matchup/{m}"))


def test_a_closed_duel_leaves_the_cookie_at_the_next_vote(app, db, clock):
    first = add_matchup(db)
    second = add_matchup(db, published_at=T0 + timedelta(hours=20))
    reader = browser()
    assert votes_in(view_and_react(reader, first)).keys() == {first}
    clock.now = CLOSES
    response = view_and_react(reader, second)
    assert votes_in(response).keys() == {second}
    assert cookies_set(response)[COOKIE][1]["Max-Age"] == str(20 * 3600)


def test_the_old_cookie_becomes_a_voting_cookie_at_the_next_page(app, db):
    m = add_matchup(db)
    vote_before(db, m)
    reader = returning()
    response = reader.get("/about")
    assert response.status_code == 200
    assert votes_in(response) == {m: OLD} and is_removed(response, OLD_COOKIE)
    assert cookies_set(response)[COOKIE][1]["Max-Age"] == "82800"
    assert jar(reader) == {COOKIE}
    page = reader.get(f"/matchup/{m}")
    assert "Your choice" in text_of(page) and "Alpha One" in text_of(page) and "Set-Cookie" not in page.headers
    before = [dict(row) for row in reactions(db)]
    again = react(reader, m, form_before(db, m, OTHER), "2")
    assert again.status_code == 303 and votes_in(again) == {m: OLD}
    assert [dict(row) for row in reactions(db)] == before


def test_every_html_page_changes_the_old_cookie(app, db):
    m = add_matchup(db)
    vote_before(db, m)
    for path in html_pages(db, m):
        response = returning().get(path)
        assert response.status_code == 200
        assert votes_in(response) == {m: OLD} and is_removed(response, OLD_COOKIE), path


def test_the_duel_s_page_itself_shows_the_vote_of_the_old_cookie(app, db):
    m = add_matchup(db)
    vote_before(db, m)
    text = text_of(returning().get(f"/matchup/{m}"))
    assert "Your choice" in text and "Alpha One" in text and 'name="token"' not in text


def test_a_vote_with_the_old_cookie_keeps_its_other_open_duel(app, db):
    a, b = add_matchup(db), add_matchup(db)
    vote_before(db, a)
    reader = returning()
    response = react(reader, b, form_before(db, b), "1")
    assert response.status_code == 303
    assert votes_in(response) == {a: OLD, b: OLD} and is_removed(response, OLD_COOKIE)
    assert jar(reader) == {COOKIE}
    assert "Your choice" in text_of(reader.get(f"/matchup/{a}"))


def test_the_voting_cookie_goes_before_the_old_one(app, db):
    # Both are there when a page could not make the change. OTHER voted in A, the old number in A and in B.
    a, b, c = add_matchup(db), add_matchup(db), add_matchup(db)
    vote_before(db, a, OTHER)
    vote_before(db, b)
    ids = tuple(sorted(entry_ids(db, a).values()))
    assert record_reaction(db, matchup_id=a, reader_id=OLD, kind="skip", entry_id=None, range_digest=DIGEST,
                           entry_order=ids, now=T0 + timedelta(minutes=40)) == "not_counted"
    for act in (lambda client: client.get("/about"),
                lambda client: react(client, c, form_before(db, c, "c" * 32), "1")):
        reader = returning()
        reader.set_cookie(COOKIE, SIGNER.vote_cookie({a: OTHER}))
        kept = votes_in(act(reader))
        assert kept.pop(c, OLD) == OLD  # the old cookie's number goes before the form's
        assert kept == {a: OTHER, b: OLD}
    reader = returning()
    reader.set_cookie(COOKIE, SIGNER.vote_cookie({a: OTHER}))
    text = text_of(reader.get(f"/matchup/{a}"))
    assert "Your choice" in text and "You skipped" not in text
    count = len(reactions(db))
    reader = returning()
    reader.set_cookie(COOKIE, SIGNER.vote_cookie({a: OTHER}))
    assert votes_in(react(reader, a, form_before(db, a, "d" * 32), "1"))[a] == OTHER
    assert len(reactions(db)) == count


def test_a_form_never_carries_the_old_cookie_s_number(app, db, clock):
    m = add_matchup(db)
    ids = sorted(entry_ids(db, m).values())
    token, _ = form(returning().get(f"/matchup/{m}"))
    assert SIGNER.read_form_token(token, clock(), timedelta(hours=12), ids).reader != OLD
    reader = browser()
    reader.set_cookie(COOKIE, SIGNER.vote_cookie({m: OTHER}))
    token, _ = form(reader.get(f"/matchup/{m}"))
    assert SIGNER.read_form_token(token, clock(), timedelta(hours=12), ids).reader == OTHER


@pytest.mark.parametrize("case", ["never voted", "closed", "erased", "forged"])
def test_an_old_cookie_without_an_open_vote_is_only_removed(app, db, clock, case):
    m = add_matchup(db)
    if case != "never voted":
        vote_before(db, m)
    if case in ("closed", "erased"):
        clock.now = CLOSES
    if case == "erased":
        erase(db, clock.now)
    reader = returning("garbage" if case == "forged" else None)
    response = reader.get("/about")
    assert response.status_code == 200
    assert cookies_set(response).keys() == {OLD_COOKIE} and is_removed(response, OLD_COOKIE)
    assert jar(reader) == set()


def test_removing_the_old_cookie_leaves_the_voting_cookie_alone(app, db):
    m = add_matchup(db)
    for value in (SIGNER.vote_cookie({m: OTHER}), "garbage"):
        reader = returning()
        reader.set_cookie(COOKIE, value)
        assert cookies_set(reader.get("/about")).keys() == {OLD_COOKIE}


def test_pictures_and_the_feed_leave_the_old_cookie(app, db):
    m = add_matchup(db)
    vote_before(db, m)
    portrait = add_portrait(db)
    reader = returning()
    for path in (f"/portraits/{portrait}", f"/portraits/{portrait}/small", "/feed.xml", "/static/site.css"):
        with reader.get(path) as response:
            assert response.status_code == 200 and "Set-Cookie" not in response.headers, path
    for response in (reader.head("/about"), reader.get("/nothing-here"), react(reader, m, "nonsense", "1")):
        assert "Set-Cookie" not in response.headers
    assert jar(reader) == {OLD_COOKIE}


def test_an_old_cookie_is_kept_when_the_database_cannot_be_read(app, db, caplog):
    m = add_matchup(db)
    vote_before(db, m)
    plain = text_of(browser().get("/about"))
    remove_database(db)
    reader = returning()
    response = reader.get("/about")
    assert response.status_code == 200 and text_of(response) == plain
    assert "Set-Cookie" not in response.headers and jar(reader) == {OLD_COOKIE}
    [record] = [record for record in caplog.records if record.levelno >= logging.WARNING]
    assert "DatabaseError" in record.getMessage() and "a.db" not in record.getMessage()
    assert OLD not in record.getMessage()


@pytest.mark.parametrize("name", ["reactions_in_open", "open_until"])
@pytest.mark.parametrize("error", [DatabaseError, sqlite3.OperationalError, PermissionError])
def test_a_failed_change_leaves_the_page_and_is_made_at_the_next(app, db, monkeypatch, caplog, name, error):
    m = add_matchup(db)
    vote_before(db, m)
    reader = returning()

    def fail(*args, **kwargs):
        raise error("private text")

    with monkeypatch.context() as patched:
        patched.setattr(f"aiportal.frontdesk.app.{name}", fail)
        response = reader.get(f"/matchup/{m}")
    assert response.status_code == 200 and "Your choice" in text_of(response)
    assert "Set-Cookie" not in response.headers
    [record] = [record for record in caplog.records if record.levelno >= logging.WARNING]
    assert error.__name__ in record.getMessage() and "private text" not in record.getMessage()
    assert votes_in(reader.get("/about")) == {m: OLD} and jar(reader) == {COOKIE}


@pytest.mark.parametrize("name", ["reactions_in_open", "open_until"])
def test_a_vote_whose_cookie_cannot_be_made_is_not_saved(app, db, monkeypatch, name):
    # The reader is told that nothing was saved, so nothing may be.
    m = add_matchup(db)
    reader = returning()

    def fail(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    with monkeypatch.context() as patched:
        patched.setattr(f"aiportal.frontdesk.app.{name}", fail)
        response = react(reader, m, form_before(db, m), "1")
    assert response.status_code == 503 and NOT_SAVED in text_of(response)
    assert "Set-Cookie" not in response.headers and reactions(db) == []
    assert react(reader, m, form_before(db, m), "1").status_code == 303


@pytest.mark.parametrize("voted", [True, False])
@pytest.mark.parametrize("cookie", ["present", "removed by a visit", "absent"])
def test_a_form_opened_before_the_release_cannot_vote_again(app, db, voted, cookie):
    m = add_matchup(db)
    token = form_before(db, m)
    if voted:
        vote_before(db, m)
    reader = browser() if cookie == "absent" else returning()
    if cookie == "removed by a visit":
        assert reader.get("/about").status_code == 200
        assert jar(reader) == ({COOKIE} if voted else set())
    for choice in ("2", "3"):
        response = react(reader, m, token, choice)
        assert response.status_code == 303 and votes_in(response) == {m: OLD}
    [row] = reactions(db)
    assert row["reader_id"] == OLD
    assert "Your choice" in text_of(reader.get(f"/matchup/{m}")) and jar(reader) == {COOKIE}


def test_a_form_opened_before_and_one_after_the_release_give_one_reaction(app, db):
    m = add_matchup(db)
    reader = returning()
    token, _ = form(reader.get(f"/matchup/{m}"))  # this page removes the old cookie
    assert jar(reader) == set()
    for sent in (token, form_before(db, m)):
        assert react(reader, m, sent, "1").status_code == 303
    assert len(reactions(db)) == 1


def test_two_forms_opened_without_a_cookie_give_one_reaction(app, db):
    m = add_matchup(db)
    reader = browser()
    tokens = [form(reader.get(f"/matchup/{m}"))[0] for _ in range(2)]
    first, second = (react(reader, m, token, choice) for token, choice in zip(tokens, "12", strict=True))
    assert first.status_code == second.status_code == 303 and votes_in(first) == votes_in(second)
    assert len(reactions(db)) == 1


def test_a_forged_or_overlong_voting_cookie_is_no_cookie(app, db):
    m = add_matchup(db)
    vote_before(db, m, OTHER)
    good = SIGNER.vote_cookie({m: OTHER})
    seventeen = SIGNER.vote_cookie({number: OTHER for number in range(m, m + 17)})
    foreign = Signer("another secret").vote_cookie({m: OTHER})
    for bad in ("garbage", good[:-1], "x" + good, foreign, seventeen, "9" * 4000, SIGNER.reader_cookie(OTHER)):
        reader = browser()
        reader.set_cookie(COOKIE, bad)
        for path in ("/about", f"/matchup/{m}"):
            response = reader.get(path)
            assert response.status_code == 200 and "Set-Cookie" not in response.headers
        assert "Your choice" not in text_of(response)
        db.execute("DELETE FROM reaction WHERE reader_id != ?", (OTHER,))
        answer = view_and_react(reader, m)
        assert answer.status_code == 303 and votes_in(answer).keys() == {m} and votes_in(answer)[m] != OTHER
        db.execute("DELETE FROM reaction WHERE reader_id != ?", (OTHER,))


@pytest.mark.parametrize("unknown", [2**63, 10**19 - 1, 999])
def test_a_duel_that_does_not_exist_leaves_the_cookie(app, db, unknown):
    m, old = add_matchup(db), add_matchup(db)
    vote_before(db, old)
    for act in (lambda client: client.get("/about"), lambda client: view_and_react(client, m)):
        reader = returning()
        reader.set_cookie(COOKIE, SIGNER.vote_cookie({unknown: OTHER}))
        kept = votes_in(act(reader))
        assert unknown not in kept and kept[old] == OLD


def test_no_more_duels_are_kept_than_a_cookie_may_hold(app, db):
    # A cookie of seventeen would be refused whole. The first to close is the one left out.
    duels = [add_matchup(db, published_at=T0 + timedelta(minutes=minute)) for minute in range(17)]
    for m in duels:
        vote_before(db, m)
    kept = votes_in(returning().get("/about"))
    assert kept == dict.fromkeys(duels[1:], OLD)


def test_without_the_old_cookie_a_page_does_not_open_the_database(app, db):
    m = add_matchup(db)
    reader = browser()
    view_and_react(reader, m)
    remove_database(db)
    response = reader.get("/about")
    assert response.status_code == 200 and "Set-Cookie" not in response.headers
