"""What the owner reads and does about the portraits.

As in `interview_admin`: each function takes an open connection, a refusal is a `ValueError` with the
message to print, and each change is one short transaction. A change of state always writes
`changed_at`: a portrait being painted meanwhile sees from it that the owner has spoken.
"""

import sqlite3
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from aiportal.db import from_db, to_db, transaction
from aiportal.interview_admin import _check_id, printable
from aiportal.portrait_config import Painter, backup_of
from aiportal.roster import Roster


@dataclass(frozen=True)
class ListingConfig:
    """What the list needs of two settings files."""

    timezone: ZoneInfo  # the owner's, from the newsroom's settings
    painters: tuple[Painter, ...]  # the first is the default; none when the portraits' settings cannot be used
    space_fault: str | None = None  # why the token file of the painters on a Space cannot be used


def one_line(text: str) -> str:
    """A stored or typed name as part of a line: it can neither move the cursor nor start a line."""
    return printable(text).replace("\n", " ")


def list_portraits(db: sqlite3.Connection, roster: Roster, config: ListingConfig) -> list[str]:
    """Every portrait, newest first; then who has only words, who never had a portrait, and the painters."""
    lines, kept, had = [], [], set()
    # The columns are named so that no picture is read.
    for row in db.execute("SELECT id, editor_id, state, painter, painted_at FROM portrait ORDER BY id DESC"):
        if row["state"] == "words":
            kept.insert(0, one_line(row["editor_id"]))
            continue
        had.add(row["editor_id"])  # withdrawn or replaced too: kept words alone are no portrait
        day = from_db(row["painted_at"]).astimezone(config.timezone).date().isoformat()
        lines.append(
            f"{row['id']}  {day}  {one_line(row['editor_id'])}  {one_line(row['painter'])}  {row['state']}"
        )
    lines = lines or ["no portraits yet"]
    if kept:
        lines.append(f"words kept, not painted: {', '.join(kept)}")
    without = [
        # With no upstream id no answer can be proved the model's own, so the timer does not ask it.
        one_line(editor.id) if editor.upstream_ids else f"{one_line(editor.id)} (cannot be asked)"
        for editor in roster.editors
        if editor.id not in had
    ]
    if without:
        lines.append(f"without a portrait: {', '.join(without)}")
    if config.painters:
        backup = backup_of(config.painters)
        default, *others = (
            f"{painter.name} (backup)" if painter is backup else painter.name for painter in config.painters
        )
        lines.append(f"painters: {', '.join([f'{default} (default)', *others])}")
    if config.space_fault is not None:
        # Said here, so that it is seen before the day the backup is needed.
        lines.append(f"the painters on a Space cannot be used: {one_line(config.space_fault)}")
    return lines


def withdraw(db: sqlite3.Connection, editor_id: str, now: datetime) -> str:
    with transaction(db):
        row = db.execute("SELECT id FROM portrait WHERE editor_id = ? AND state = 'public'", (editor_id,)).fetchone()
        if row is None:
            raise ValueError(f"{one_line(editor_id)} has no public portrait")
        db.execute("UPDATE portrait SET state = 'withdrawn', changed_at = ? WHERE id = ?", (to_db(now), row["id"]))
    return f"portrait {row['id']} of {one_line(editor_id)} withdrawn"


def restore(db: sqlite3.Connection, portrait_id: int, now: datetime) -> str:
    """Makes a painted portrait the model's public one; the present one becomes a replaced one."""
    _check_id("portrait", portrait_id)
    with transaction(db):
        row = db.execute(
            "SELECT editor_id, state FROM portrait WHERE id = ? AND state != 'words'", (portrait_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"no portrait {portrait_id}")
        if row["state"] == "public":
            raise ValueError(f"portrait {portrait_id} is already public")
        # The present one first: a model has at most one public portrait at any moment.
        db.execute(
            "UPDATE portrait SET state = 'replaced', changed_at = ? WHERE editor_id = ? AND state = 'public'",
            (to_db(now), row["editor_id"]),
        )
        db.execute("UPDATE portrait SET state = 'public', changed_at = ? WHERE id = ?", (to_db(now), portrait_id))
    return f"portrait {portrait_id} of {one_line(row['editor_id'])} is public"


def status_lines(db: sqlite3.Connection, timezone: ZoneInfo, now: datetime) -> list[str]:
    """Every portrait made and every failure of today and yesterday, by the owner's time zone."""
    today = now.astimezone(timezone).date()
    window = tuple(
        to_db(datetime.combine(day, time(), timezone))
        for day in (today - timedelta(days=1), today + timedelta(days=1))
    )
    made = [
        f"portrait made: {one_line(row['editor_id'])} at {row['painted_at']} by {row['made_by']},"
        f" painter {one_line(row['painter'])}"
        for row in db.execute(
            "SELECT editor_id, painted_at, made_by, painter FROM portrait"
            " WHERE state != 'words' AND painted_at >= ? AND painted_at < ? ORDER BY painted_at, id",
            window,
        )
    ]
    failed = [
        f"portrait failed: {one_line(row['editor_id'])} at {row['at']} by {row['made_by']}:"
        f" {row['step']}: {one_line(row['reason'])}"
        for row in db.execute(
            "SELECT editor_id, at, made_by, step, reason FROM portrait_failure"
            " WHERE at >= ? AND at < ? ORDER BY at, id",
            window,
        )
    ]
    return made + failed
