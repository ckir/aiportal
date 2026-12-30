"""The readers who agreed to be counted: a random number for each and the UTC days on which it acted.

Nothing here says what was voted on or how, or at what time of day. The front desk and the `readers`
command use this, so it must not need Flask."""

import secrets
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from aiportal.db import to_db, transaction

DAYS = 180  # how long a tick holds; later visits do not lengthen it

# A day and not a moment: the moment of the tick is that of a vote, and would tie the number to it.
_NOTE_DAY = "INSERT OR IGNORE INTO counted_day (number, day) VALUES (?, ?)"


@dataclass(frozen=True)
class Consent:
    number: str
    end_day: date  # UTC; from this day on the number counts nothing


def _day(now: datetime) -> date:
    return date.fromisoformat(to_db(now)[:10])  # stored times are UTC text, so this is the UTC day


def agree(db: sqlite3.Connection, now: datetime) -> Consent:
    """Stores a new number with its end and with today."""
    today = _day(now)
    consent = Consent(secrets.token_hex(16), today + timedelta(days=DAYS))
    with transaction(db):
        db.execute("INSERT INTO counted_reader (number, end_day) VALUES (?, ?)",
                   (consent.number, consent.end_day.isoformat()))
        db.execute(_NOTE_DAY, (consent.number, today.isoformat()))
    return consent


def is_counted(db: sqlite3.Connection, consent: Consent, now: datetime) -> bool:
    """Whether the number is stored and its stored end has not come. Only reads."""
    row = db.execute("SELECT end_day FROM counted_reader WHERE number = ?", (consent.number,)).fetchone()
    return row is not None and _day(now) < date.fromisoformat(row[0])


def act(db: sqlite3.Connection, consent: Consent, now: datetime) -> bool:
    """Notes that the number acted today; False, and nothing written, when it is not counted."""
    # Looked up under the write lock: an erasing or a stop may run at the same time,
    # and a number that is gone must not come back.
    with transaction(db):
        if not is_counted(db, consent, now):
            return False
        db.execute(_NOTE_DAY, (consent.number, _day(now).isoformat()))
    return True


def stop(db: sqlite3.Connection, number: str) -> None:
    """Erases the number; its days go with it: ON DELETE CASCADE."""
    with transaction(db):
        db.execute("DELETE FROM counted_reader WHERE number = ?", (number,))
