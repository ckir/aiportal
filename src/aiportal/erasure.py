"""Erases what the site may no longer keep: who voted in a closed duel, and who no longer agrees to be counted."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

from aiportal.db import checkpoint, to_db, transaction

# How long something may be due before `newsroom-status` warns: several firings have then passed it by.
_PATIENCE = timedelta(hours=2)

# By the closing time and not by the salt alone: a reaction may stand in a duel whose salt has gone already.
_DUE_DUELS = """
SELECT id FROM matchup WHERE voting_closes_at <= :moment
AND (range_salt IS NOT NULL
     OR EXISTS (SELECT 1 FROM reaction WHERE matchup_id = matchup.id AND reader_id IS NOT NULL))
"""


@dataclass(frozen=True)
class Due:
    duels: int  # closed, with a number, a digest or the salt still there
    readers: int  # counting numbers whose end day has come


def _values(moment: datetime) -> dict[str, str]:
    text = to_db(moment)
    return {"moment": text, "day": text[:10]}  # stored times are UTC text, so this is the UTC day


def erase(db: sqlite3.Connection, now: datetime) -> Due:
    """Erases, in one short transaction, all that is due at `now`; votes and results stay as they are."""
    values = _values(now)
    with transaction(db):
        duels = db.execute(_DUE_DUELS, values).fetchall()
        emptied = 0
        for (matchup_id,) in duels:
            emptied += db.execute(
                "UPDATE reaction SET reader_id = NULL, range_digest = NULL"
                " WHERE matchup_id = ? AND reader_id IS NOT NULL",
                (matchup_id,),
            ).rowcount
            db.execute("UPDATE matchup SET range_salt = NULL WHERE id = ?", (matchup_id,))
        if emptied:
            # `secure_delete` overwrites a removed key, but not the copies that split index pages keep of it.
            db.execute("REINDEX reaction")
        # Their days go with them: ON DELETE CASCADE.
        readers = db.execute("DELETE FROM counted_reader WHERE end_day <= :day", values).rowcount
    due = Due(len(duels), readers)
    if due.duels or due.readers:
        checkpoint(db)
    return due


def overdue(db: sqlite3.Connection, now: datetime) -> Due:
    """What was due two hours before `now` and is still there. Only reads."""
    values = _values(now - _PATIENCE)
    duels = db.execute(f"SELECT count(*) FROM ({_DUE_DUELS})", values).fetchone()[0]
    readers = db.execute("SELECT count(*) FROM counted_reader WHERE end_day <= :day", values).fetchone()[0]
    return Due(duels, readers)
