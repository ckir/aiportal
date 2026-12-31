"""What readers did, computed from what is stored when asked.

A reaction loses its reader number when voting closes, so distinct readers cannot be told from reactions;
who comes back is known only of those who agreed to be counted."""

import sqlite3
from datetime import datetime

from aiportal.db import to_db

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


_COUNTED = "reaction.kind = 'vote' AND reaction.counted = 1"


def votes_by_language(db: sqlite3.Connection) -> dict[str, int]:
    """For each language in which the answers were read, the counted votes so far, open duels included: the
    number alone names nobody."""
    rows = db.execute(f"SELECT language, count(*) FROM reaction WHERE {_COUNTED} GROUP BY language")
    return dict(rows.fetchall())


def by_language(db: sqlite3.Connection, now: datetime) -> list[tuple[int, dict[str, dict[str, int]]]]:
    """Of each closed duel with counted votes in more than one language, newest first, the votes by language and
    editor id. Never an open one: its votes would tell something of its authors."""
    # Closed as `MatchupView.closed` has it: an erased duel is closed, though `now` was read before.
    rows = db.execute(
        "SELECT matchup.id, reaction.language, entry.editor_id, count(*)"
        " FROM matchup JOIN reaction ON reaction.matchup_id = matchup.id JOIN entry ON entry.id = reaction.entry_id"
        f" WHERE matchup.state = 'published' AND {_COUNTED}"
        " AND (matchup.voting_closes_at <= ? OR matchup.range_salt IS NULL)"
        " GROUP BY matchup.id, reaction.language, entry.editor_id"
        " ORDER BY matchup.published_at DESC, matchup.id DESC",
        (to_db(now),),
    )
    duels: dict[int, dict[str, dict[str, int]]] = {}
    for matchup_id, language, editor_id, votes in rows:
        duels.setdefault(matchup_id, {}).setdefault(language, {})[editor_id] = votes
    return [(matchup_id, votes) for matchup_id, votes in duels.items() if len(votes) > 1]
