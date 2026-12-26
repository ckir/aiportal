"""Readers who voted or skipped, computed from the stored reactions when asked."""

import sqlite3

_DAY = "substr(created_at, 1, 10)"  # stored times are UTC text, so this is the UTC day


def by_day(db: sqlite3.Connection) -> dict[str, int]:
    """For each UTC day, how many distinct readers acted."""
    return dict(db.execute(f"SELECT {_DAY}, count(DISTINCT reader_id) FROM reaction GROUP BY 1"))


def returning(db: sqlite3.Connection) -> int:
    """How many readers acted on two or more different days."""
    return db.execute(
        f"SELECT count(*) FROM (SELECT 1 FROM reaction GROUP BY reader_id HAVING count(DISTINCT {_DAY}) >= 2)"
    ).fetchone()[0]
