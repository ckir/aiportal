"""The front desk's application, built from the settings: for gunicorn and for the `frontdesk` command."""

import atexit
import sqlite3
import sys
from collections.abc import Callable
from datetime import UTC, datetime

from flask import Flask

from aiportal.db import DatabaseError, error_text, open_db_frontdesk, refuse_unwritable
from aiportal.frontdesk.app import create_app
from aiportal.frontdesk.config import FrontDeskConfig, load_frontdesk_config
from aiportal.frontdesk.identity import load_or_create_secret
from aiportal.frontdesk.operator import OPERATOR_FILE, load_operator
from aiportal.newsroom_config import ConfigError, load_newsroom_config
from aiportal.page_totals import PageTotals, totals_file
from aiportal.roster import RosterError, load_roster
from aiportal.settings import Settings, SettingsError, load_settings


def _now() -> datetime:
    return datetime.now(UTC)


def make_app(settings: Settings, config: FrontDeskConfig, *,
             count_page: Callable[[str], None] | None = None) -> Flask:
    roster = load_roster(settings.roster_file)
    refuse_unwritable(settings.db_file)
    open_db_frontdesk(settings.db_file).close()  # a missing or old database is refused at the start
    operator = load_operator(settings.frontdesk_file.parent / OPERATOR_FILE,
                             public=config.site_url.startswith("https://"))
    return create_app(
        db_file=settings.db_file,
        config=config,
        roster=roster,
        secret=load_or_create_secret(settings.cookie_secret_file),
        clock=_now,
        timezone=load_newsroom_config(settings.newsroom_file, roster).timezone,
        operator=operator,
        count_page=count_page,
    )


def build_app() -> Flask:
    """For gunicorn: what cannot be used is said in one line, without a traceback, and stops the server."""
    try:
        settings = load_settings()
        totals = PageTotals(totals_file(settings.db_file), _now)
        app = make_app(settings, load_frontdesk_config(settings.frontdesk_file), count_page=totals.count)
        atexit.register(totals.flush)  # gunicorn's worker runs these when the server stops
        return app
    except (SettingsError, RosterError, ConfigError, DatabaseError, OSError) as error:
        print(error, file=sys.stderr)
        sys.exit(3)  # on this code gunicorn's master stops instead of starting another worker
    except sqlite3.DatabaseError as error:  # only after the settings are loaded; SQLite does not name the file
        print(f"cannot use database {settings.db_file}: {error_text(error)}", file=sys.stderr)
        sys.exit(3)
