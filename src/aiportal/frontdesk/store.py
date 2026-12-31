"""The front desk's SQL for matchups: saving a reaction and reading them. Interviews are read in interview_store.py."""

import json
import sqlite3
from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal

from aiportal.db import from_db, to_db, transaction

Outcome = Literal["counted", "not_counted", "already", "closed", "unknown"]

# Without its salt a duel has been erased, and with it who voted: `:now` may have been read just before that.
_OPEN = "matchup.state = 'published' AND :now < matchup.voting_closes_at AND matchup.range_salt IS NOT NULL"

# One statement, so that the closing time and the one-per-reader and one-per-range rules are
# decided under the write lock.
_SAVE_REACTION = f"""
INSERT INTO reaction (matchup_id, reader_id, kind, entry_id, range_digest, counted, entry_order, created_at,
                      language)
SELECT matchup.id, :reader, :kind, :entry, :digest,
       NOT EXISTS (SELECT 1 FROM reaction WHERE matchup_id = matchup.id AND range_digest = :digest AND counted = 1),
       :order, :now, :language
FROM matchup
WHERE matchup.id = :matchup AND {_OPEN}
  AND NOT EXISTS (SELECT 1 FROM reaction WHERE matchup_id = matchup.id AND reader_id = :reader)
"""

_ENTRY_VOTES = (
    "(SELECT count(*) FROM reaction"
    " WHERE matchup_id = entry.matchup_id AND entry_id = entry.id AND counted = 1)"
)

_MATCHUP_COLUMNS = "id, prompt_text, prompt_text_el, published_at, voting_closes_at, range_salt, range_v4_bits"


@dataclass(frozen=True)
class EntryView:
    id: int
    editor_id: str
    family: str
    text: str
    votes: int  # counted votes; the caller decides whether to show them


@dataclass(frozen=True)
class ReactionView:
    kind: Literal["vote", "skip"]
    entry_id: int | None
    counted: bool
    order: tuple[int, ...]


@dataclass(frozen=True)
class MatchupView:
    id: int
    prompt_text: str
    prompt_text_el: str | None  # the repository's Greek wording, where it is stored
    published_at: datetime
    voting_closes_at: datetime
    range_salt: str | None  # None once the duel has closed and been erased
    range_v4_bits: int
    entries: tuple[EntryView, ...]  # by entry id
    reaction: ReactionView | None  # this reader's, when a reader id was given and voting is open

    def closed(self, now: datetime) -> bool:
        """The closing instant itself is closed, as in the SQL. So is an erased duel, though `now` was read before."""
        return self.range_salt is None or now >= self.voting_closes_at


@dataclass(frozen=True)
class ClosedEntry:
    matchup_id: int
    prompt_text: str
    prompt_text_el: str | None
    published_at: datetime
    entry_id: int
    text: str


def record_reaction(db: sqlite3.Connection, *, matchup_id: int, reader_id: str, kind: Literal["vote", "skip"],
                    entry_id: int | None, range_digest: str, entry_order: tuple[int, ...],
                    language: str, now: datetime) -> Outcome:
    """`language`: of the answers as this reader read them, which is not always the page's."""
    values = {
        "matchup": matchup_id,
        "reader": reader_id,
        "kind": kind,
        "entry": entry_id,
        "digest": range_digest,
        "order": ",".join(str(number) for number in entry_order),
        "language": language,
        "now": to_db(now),
    }
    try:
        with transaction(db):
            saved = db.execute(_SAVE_REACTION, values)
            if saved.rowcount:
                row = db.execute("SELECT counted FROM reaction WHERE id = ?", (saved.lastrowid,)).fetchone()
                return "counted" if row["counted"] else "not_counted"
            return _why_not_saved(db, matchup_id, values["now"])
    except sqlite3.IntegrityError:  # an entry of another matchup, a vote without an entry
        return "unknown"


def _why_not_saved(db: sqlite3.Connection, matchup_id: int, now: str) -> Outcome:
    published = db.execute(
        "SELECT ? < voting_closes_at AND range_salt IS NOT NULL AS open FROM matchup"
        " WHERE id = ? AND state = 'published'",
        (now, matchup_id),
    ).fetchone()
    if published is None:
        return "unknown"
    # Closed goes first: after closing nobody is told whether they had voted.
    return "already" if published["open"] else "closed"


def load_matchup(db: sqlite3.Connection, matchup_id: int, reader_id: str | None, now: datetime) -> MatchupView | None:
    """A published matchup; None for any other. Once it is closed, no reader's reaction is given."""
    row = db.execute(
        f"SELECT {_MATCHUP_COLUMNS} FROM matchup WHERE id = ? AND state = 'published'", (matchup_id,)
    ).fetchone()
    if row is None:
        return None
    entries = db.execute(
        f"SELECT id, editor_id, family, text, {_ENTRY_VOTES} AS votes FROM entry WHERE matchup_id = ? ORDER BY id",
        (matchup_id,),
    )
    view = _matchup_view(row, tuple(EntryView(**entry) for entry in entries))
    if reader_id is None or view.closed(now):
        return view
    return replace(view, reaction=_reaction_of(db, matchup_id, reader_id))


def open_until(db: sqlite3.Connection, matchup_ids: Collection[int], now: datetime) -> dict[int, datetime]:
    """The closing times of those of the matchups in which voting is open."""
    # The ids are compared here, not in the SQL: a cookie can hold one too large for SQLite.
    rows = db.execute(f"SELECT id, voting_closes_at FROM matchup WHERE {_OPEN}", {"now": to_db(now)})
    return {row["id"]: from_db(row["voting_closes_at"]) for row in rows if row["id"] in matchup_ids}


def reactions_in_open(db: sqlite3.Connection, reader_id: str, now: datetime) -> list[int]:
    """The matchups still open in which this number voted or skipped."""
    rows = db.execute(
        f"SELECT matchup.id FROM matchup WHERE {_OPEN} AND EXISTS"
        " (SELECT 1 FROM reaction WHERE matchup_id = matchup.id AND reader_id = :reader) ORDER BY matchup.id",
        {"now": to_db(now), "reader": reader_id},
    )
    return [row["id"] for row in rows]


def list_matchups(db: sqlite3.Connection) -> list[MatchupView]:
    """Published matchups, newest first. No entry's text is read."""
    # The matchups first: a published one gains no entry, so the entries read next are complete.
    matchups = db.execute(
        f"SELECT {_MATCHUP_COLUMNS} FROM matchup WHERE state = 'published' ORDER BY published_at DESC, id DESC"
    ).fetchall()
    entries = defaultdict(list)
    for row in db.execute(
        f"SELECT matchup_id, id, editor_id, family, {_ENTRY_VOTES} AS votes FROM entry"
        " WHERE matchup_id IN (SELECT id FROM matchup WHERE state = 'published') ORDER BY id"
    ):
        entries[row["matchup_id"]].append(
            EntryView(row["id"], row["editor_id"], row["family"], "", row["votes"])
        )
    return [_matchup_view(row, tuple(entries[row["id"]])) for row in matchups]


def closed_entries_of(db: sqlite3.Connection, editor_id: str, now: datetime) -> list[ClosedEntry]:
    """This model's entries in closed matchups, newest first."""
    rows = db.execute(
        "SELECT matchup.id, matchup.prompt_text, matchup.prompt_text_el, matchup.published_at,"
        " entry.id AS entry_id, entry.text"
        " FROM entry JOIN matchup ON matchup.id = entry.matchup_id"
        " WHERE entry.editor_id = ? AND matchup.state = 'published' AND matchup.voting_closes_at <= ?"
        " ORDER BY matchup.published_at DESC, matchup.id DESC",
        (editor_id, to_db(now)),
    )
    return [
        ClosedEntry(row["id"], row["prompt_text"], row["prompt_text_el"], from_db(row["published_at"]),
                    row["entry_id"], row["text"])
        for row in rows
    ]


def attempts_by_editor(db: sqlite3.Connection, now: datetime) -> dict[str, tuple[int, int]]:
    """editor_id -> (accepted, asked). Nothing about an open matchup is counted."""
    rows = db.execute(
        "SELECT attempt.editor_id, sum(attempt.accepted IS 1) AS accepted, count(*) AS asked"
        " FROM attempt JOIN assignment ON assignment.id = attempt.assignment_id"
        " JOIN matchup ON matchup.id = assignment.matchup_id"
        " WHERE attempt.purpose = 'answer' AND attempt.outcome IS NOT NULL AND attempt.outcome != 'unreachable'"
        " AND assignment.state != 'cancelled'"
        # A call a killed run left open says nothing about the model. `IS NOT`: most have no check codes.
        " AND attempt.check_codes IS NOT ?"
        " AND (matchup.state = 'returned' OR (matchup.state = 'published' AND matchup.voting_closes_at <= ?))"
        " GROUP BY attempt.editor_id",
        (json.dumps(["interrupted"]), to_db(now)),
    )
    return {row["editor_id"]: (row["accepted"], row["asked"]) for row in rows}


def _reaction_of(db: sqlite3.Connection, matchup_id: int, reader_id: str) -> ReactionView | None:
    row = db.execute(
        "SELECT kind, entry_id, counted, entry_order FROM reaction WHERE matchup_id = ? AND reader_id = ?",
        (matchup_id, reader_id),
    ).fetchone()
    if row is None:
        return None
    order = tuple(int(number) for number in row["entry_order"].split(",") if number)
    return ReactionView(row["kind"], row["entry_id"], bool(row["counted"]), order)


def _matchup_view(row: sqlite3.Row, entries: tuple[EntryView, ...]) -> MatchupView:
    return MatchupView(
        row["id"],
        row["prompt_text"],
        row["prompt_text_el"],
        from_db(row["published_at"]),
        from_db(row["voting_closes_at"]),
        row["range_salt"],
        row["range_v4_bits"],
        entries,
        None,
    )
