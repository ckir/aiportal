from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from frontdesk_app import APPS, CONFIG, OPERATOR, SECRET, Clock

from aiportal.db import open_db
from aiportal.frontdesk.app import create_app
from aiportal.gateway import GatewayClient
from aiportal.roster import Editor, Roster, load_roster
from aiportal.settings import load_settings
from aiportal.testing.standin import StandInGateway

# Frozen copies of the shipped files, so that their owner may edit those freely.
_DATA = Path(__file__).parent / "data"
FROZEN_ENV = {
    "AIPORTAL_ROSTER_FILE": str(_DATA / "roster.toml"),
    "AIPORTAL_NEWSROOM_FILE": str(_DATA / "newsroom.toml"),
    "AIPORTAL_PROMPTS_FILE": str(_DATA / "prompts.toml"),
    "AIPORTAL_INTERVIEW_FILE": str(_DATA / "interview.toml"),
    "AIPORTAL_PORTRAIT_FILE": str(_DATA / "portraits.toml"),
    # Both switches off: a test of translating or painting names `portal.toml` itself.
    "AIPORTAL_PORTAL_FILE": str(_DATA / "portal-off.toml"),
    # No such file: without an entry these settings would name the owner's real token.
    "AIPORTAL_SPACE_TOKEN_FILE": str(_DATA / "no-such-hf.token"),
}


@pytest.fixture(autouse=True)
def no_settings_file(monkeypatch, tmp_path_factory):
    """Never the owner's or the machine's settings file: it would change what a test run reads."""
    nowhere = tmp_path_factory.mktemp("no-settings")
    monkeypatch.setattr("aiportal.settings.USER_SETTINGS_FILE", nowhere / "user.toml")
    monkeypatch.setattr("aiportal.settings.SYSTEM_SETTINGS_FILE", nowhere / "system.toml")
    monkeypatch.delenv("AIPORTAL_SETTINGS_FILE", raising=False)
    # Nor the owner's token: with it a test could reach the Space.
    monkeypatch.setenv("AIPORTAL_SPACE_TOKEN_FILE", str(nowhere / "hf.token"))


@pytest.fixture
def roster():
    """The frozen nine-editor roster the tests are written against."""
    return load_roster(load_settings(FROZEN_ENV).roster_file)


@pytest.fixture
def shipped_roster():
    """The roster in config/, which its owner re-picks: assert little about it."""
    return load_roster(load_settings({}).roster_file)


KEY = "freellmapi-test-secret-999"
MSG = [{"role": "user", "content": "private-prompt-4f1c"}]


@pytest.fixture
def g():
    return StandInGateway()


@pytest.fixture
def client(g, tmp_path):
    with GatewayClient(
        "http://standin",
        KEY,
        transport=g.transport,
        call_log=tmp_path / "logs" / "calls.jsonl",
        clock=lambda: datetime(2026, 12, 23, 12, 0, tzinfo=UTC),
    ) as gateway_client:
        yield gateway_client


@pytest.fixture
def db(tmp_path):
    with closing(open_db(tmp_path / "a.db")) as connection:
        yield connection


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def app(db, tmp_path, clock, roster, monkeypatch):
    added = tuple(
        Editor(editor_id, name, name.split()[0], "A maker", ())
        for editor_id, name in (("alpha-1", "Alpha One"), ("beta-2", "Beta Two"), ("gamma-3", "Gamma Three"))
    )
    application = create_app(
        db_file=tmp_path / "a.db",
        config=CONFIG,
        roster=Roster(roster.editors + added),
        secret=SECRET,
        clock=clock,
        timezone=ZoneInfo("Europe/Athens"),
        operator=OPERATOR,
        shuffle=list.reverse,
    )
    monkeypatch.setitem(APPS, "app", application)
    return application
