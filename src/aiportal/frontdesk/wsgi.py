"""The front desk's application, built from the settings: for gunicorn and for the `frontdesk` command."""

import sqlite3
import sys
from datetime import UTC, datetime

from flask import Flask

from aiportal.db import DatabaseError, open_db_frontdesk
from aiportal.frontdesk.app import create_app
from aiportal.frontdesk.config import FrontDeskConfig, load_frontdesk_config
from aiportal.frontdesk.identity import load_or_create_secret
from aiportal.newsroom_config import ConfigError
from aiportal.roster import RosterError, load_roster
from aiportal.settings import Settings, SettingsError, load_settings


def make_app(settings: Settings, config: FrontDeskConfig) -> Flask:
    roster = load_roster(settings.roster_file)
    open_db_frontdesk(settings.db_file).close()  # a missing or old database is refused at the start
    return create_app(
        db_file=settings.db_file,
        config=config,
        roster=roster,
        secret=load_or_create_secret(settings.cookie_secret_file),
        clock=lambda: datetime.now(UTC),
    )


def build_app() -> Flask:
    """For gunicorn: what cannot be used is said in one line, without a traceback, and stops the server."""
    try:
        settings = load_settings()
        return make_app(settings, load_frontdesk_config(settings.frontdesk_file))
    except (SettingsError, RosterError, ConfigError, DatabaseError, sqlite3.DatabaseError, OSError) as error:
        print(error, file=sys.stderr)
        sys.exit(3)  # on this code gunicorn's master stops instead of starting another worker
