"""The front desk's test settings and requests, shared by its test files. The fixtures are in conftest.py."""

import html
import re
import xml.etree.ElementTree as ET
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path

from frontdesk_data import T0

from aiportal.frontdesk.config import FrontDeskConfig
from aiportal.frontdesk.operator import Operator

SECRET = "test-secret"
COOKIE = "aiportal_vote"
OLD_COOKIE = "aiportal_reader"  # of the releases before the voting cookie
COUNT_COOKIE = "aiportal_count"
ADDRESS = "203.0.113.7"
OUT_OF_DATE = "This page is out of date. Reload it and try again."
UNAVAILABLE = "Voting is unavailable on your connection."
NOT_SAVED = "Your vote could not be saved. Please try again later."
NOT_FOUND = "There is no such page."
BANNER = "Everything on this site is written by AI models."
CONFIG = FrontDeskConfig(
    host="127.0.0.1",
    port=31420,
    site_url="http://127.0.0.1:31420",
    min_votes_per_matchup=5,
    min_matchups_for_rating=3,
    rating_prior=1.0,
    reactions_per_minute=10,
    form_token_hours=12,
    cookie_secure=False,
    client_address_header="",
)
# Invented, as all details in these tests: the operator's own stand in no test.
OPERATOR = Operator(
    name="Maro Dokimaki",
    name_el="Μάρω Δοκιμάκη",
    address="1 Dokimi Road, 100 00 Dokimi",
    address_el="Οδός Δοκιμής 1, 100 00 Δοκιμή",
    email="maro@dokimi.test",
    host="Dokimi Hosting, Dokimi",
    host_el="Φιλοξενία Δοκιμή, Δοκιμή",
)
OPERATOR_TOML = "".join(f'{key} = "{value}"\n' for key, value in asdict(OPERATOR).items())
SITE = "http://127.0.0.1:31420"
APPS = {}  # the current test's application, for `browser`


class Clock:
    def __init__(self):
        self.now = T0 + timedelta(hours=1)

    def __call__(self):
        return self.now

    def advance(self, **delta):
        self.now += timedelta(**delta)


def browser(address=ADDRESS):
    client = APPS["app"].test_client()
    client.environ_base["REMOTE_ADDR"] = address
    return client


def remove_database(db):
    Path(db.execute("PRAGMA database_list").fetchone()["file"]).unlink()


def text_of(response):
    return response.get_data(as_text=True)


def text_lines(page_text):
    """The text of the page's own part, tags removed: one paragraph, heading, list item or button per line."""
    main = re.search(r"<main>(.*)</main>", page_text, re.DOTALL).group(1)
    ended = re.sub(r"</(h[1-6]|p|li|button)>", "\n", " ".join(main.split()))
    lines = (" ".join(html.unescape(re.sub(r"<[^>]+>", "", line)).split()) for line in ended.split("\n"))
    return "".join(f"{line}\n" for line in lines if line)


def form(page):
    """The token and the positions of the page's voting form."""
    text = text_of(page)
    token = re.search(r'name="token" value="([^"]+)"', text).group(1)
    positions = re.findall(r'name="choice" value="([0-9]+)"', text)
    return token, positions


def react(client, matchup, token, choice, **kwargs):
    return client.post(f"/matchup/{matchup}/react", data={"token": token, "choice": choice}, **kwargs)


def view_and_react(client, matchup, choice="1", **kwargs):
    token, _ = form(client.get(f"/matchup/{matchup}"))
    return react(client, matchup, token, choice, **kwargs)


def reactions(db):
    return db.execute("SELECT * FROM reaction ORDER BY id").fetchall()


def page(path, client=None):
    response = (client or browser()).get(path)
    assert response.status_code == 200
    return text_of(response)


def feed():
    response = browser().get("/feed.xml")
    assert response.status_code == 200
    assert response.headers["Content-Type"] == "application/rss+xml; charset=utf-8"
    return ET.fromstring(response.data).find("channel")


def items():
    return {item.findtext("guid"): item for item in feed().findall("item")}
