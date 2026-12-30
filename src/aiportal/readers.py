"""What readers did, computed from what is stored when asked.

A reaction loses its reader number when voting closes, so distinct readers cannot be told from reactions;
who comes back is known only of those who agreed to be counted."""

import sqlite3

_DAY = "substr(created_at, 1, 10)"  # stored times are UTC text, so this is the UTC day


def by_day(db: sqlite3.Connection) -> dict[str, tuple[int, int]]:
    """For each UTC day, the votes and the skips, those that did not count included."""
    rows = db.execute(f"SELECT {_DAY}, sum(kind = 'vote'), sum(kind = 'skip') FROM reaction GROUP BY 1")
    return {day: (votes, skips) for day, votes, skips in rows}


def agreed(db: sqlite3.Connection) -> tuple[int, int]:
    """How many numbers agreed to be counted, and how many of them acted on two or more different days."""
    numbers, returned = db.execute(
        "SELECT (SELECT count(*) FROM counted_reader),"
        " (SELECT count(*) FROM (SELECT 1 FROM counted_day GROUP BY number HAVING count(*) >= 2))"
    ).fetchone()
    return numbers, returned
