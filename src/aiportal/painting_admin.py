"""What the owner reads and does about the paintings.

As in `translation_admin`: each function takes an open connection and a refusal is a `ValueError` with the
message to print. No line of the status names a model, so that none can give away the author of an open
duel; the export writes the public faces only.
"""

import sqlite3
from collections import Counter
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from aiportal.db import from_db, to_db
from aiportal.paintings import VISIBLE, said_reason
from aiportal.portal_config import PortalConfig
from aiportal.portrait_admin import one_line
from aiportal.translations import TRANSLATED_LANGUAGES


def _refuse_as_name(editor_id: str) -> None:
    """An id that would leave the folder, hide the file or end the name."""
    if "/" in editor_id or "\0" in editor_id or editor_id.startswith("."):
        raise ValueError(f"{one_line(editor_id)!r} cannot be part of a file name: nothing written")


def _empty_folder(folder: Path) -> None:
    """Makes `folder`, or takes an empty one; `ValueError` for anything else."""
    try:
        folder.mkdir(exist_ok=True)
    except FileExistsError:
        pass  # not a folder: looking into it says so
    except OSError as error:
        raise ValueError(f"cannot use the folder {one_line(str(folder))}: {error.strerror}") from None
    try:
        held = any(folder.iterdir())
    except OSError as error:
        raise ValueError(f"cannot use the folder {one_line(str(folder))}: {error.strerror}") from None
    if held:
        raise ValueError(f"the folder {one_line(str(folder))} is not empty: nothing written")


def _write(path: Path, data: bytes) -> None:
    try:
        with path.open("xb") as file:  # never over a file that is there, nor through a link
            file.write(data)
    except OSError as error:
        raise ValueError(
            f"cannot write {one_line(str(path))}: {error.strerror}; the export is not complete"
        ) from None


def export(db: sqlite3.Connection, folder: Path, now: datetime) -> list[str]:
    """Writes every visible face into a new or empty folder. Answer paintings are never written out."""
    faces = db.execute(
        f"SELECT editor_id, language, large, near FROM painting WHERE kind = 'face' AND {VISIBLE}"
        " ORDER BY editor_id, language",
        {"now": to_db(now)},
    ).fetchall()
    for face in faces:  # all of them first: a refusal must not leave half a set
        _refuse_as_name(face["editor_id"])
    _empty_folder(folder)
    lines = []
    for face in faces:
        large = f"{face['editor_id']}-{face['language']}.webp"
        near = f"{face['editor_id']}-{face['language']}-near.webp"
        _write(folder / large, face["large"])
        _write(folder / near, face["near"])
        lines.append(f"face {one_line(face['editor_id'])} {face['language']}: {one_line(large)} and {one_line(near)}")
    number = f"{len(faces)} face{'' if len(faces) == 1 else 's'}"
    lines.append(f"{number} written to {one_line(str(folder))}")
    if db.execute("SELECT 1 FROM painting WHERE kind = 'answer'").fetchone():
        lines.append("answer paintings of duels are not written out")
    return lines


def _painted(number: int, duel: int | None, language: str) -> str:
    """Faces, or answer paintings of one duel. An answer painting's entry would tell its author."""
    if duel is None:
        return f"{'a face' if number == 1 else f'{number} faces'} ({language})"
    return f"{'an answer' if number == 1 else f'{number} answers'} of duel {duel} ({language})"


def _joined(rows: list[tuple[date, int | None, str, str]], today: date) -> list[str]:
    """One line for all that is equal: day, duel (None for a face), language and what happened."""
    counted = Counter(rows)
    # Yesterday first, then the faces before the answers.
    order = sorted(counted, key=lambda row: (row[0], row[1] or 0, row[2], row[3]))
    lines = []
    for day, duel, language, what in order:
        verb, _, reason = what.partition(": ")
        line = f"{_painted(counted[day, duel, language, what], duel, language)} {verb}"
        line += " today" if day == today else " yesterday"
        lines.append(f"{line}: {reason}" if reason else line)
    return lines


def status_lines(
    db: sqlite3.Connection, timezone: ZoneInfo, now: datetime, config: PortalConfig | None
) -> list[str]:
    """What failed today and yesterday; while painting is switched on also how many faces there are and what
    was painted on those days.
    """
    today = now.astimezone(timezone).date()
    days = (today - timedelta(days=1), today)
    lines = []
    if config is not None and config.paintings_enabled:
        possible = db.execute("SELECT count(*) FROM portrait WHERE state = 'public'").fetchone()[0]
        present = dict(
            db.execute(
                f"SELECT language, count(*) FROM painting WHERE kind = 'face' AND {VISIBLE} GROUP BY language",
                {"now": to_db(now)},
            ).fetchall()
        )
        lines = [
            f"faces ({language}): {present.get(language, 0)} of {possible}"
            for language in ("en", *TRANSLATED_LANGUAGES)
        ]
        window = tuple(
            to_db(datetime.combine(day, time(), timezone)) for day in (days[0], today + timedelta(days=1))
        )
        made = [
            (from_db(row["painted_at"]).astimezone(timezone).date(), row["duel"], row["language"], "painted")
            for row in db.execute(
                "SELECT painting.painted_at, painting.language, entry.matchup_id AS duel FROM painting"
                " LEFT JOIN entry ON entry.id = painting.entry_id"
                " WHERE painting.painted_at >= ? AND painting.painted_at < ?",
                window,
            )
        ]
        lines += _joined(made, today)
    failed = [
        # An entry that is gone leaves duel 0, never the line of a face.
        (date.fromisoformat(row["day"]), row["duel"], row["language"], f"failed: {one_line(said_reason(row['reason']))}")
        for row in db.execute(
            "SELECT day, language, reason, CASE kind WHEN 'answer' THEN coalesce(entry.matchup_id, 0) END AS duel"
            " FROM painting_failure LEFT JOIN entry ON entry.id = painting_failure.entry_id WHERE day IN (?, ?)",
            tuple(day.isoformat() for day in days),
        )
    ]
    return lines + _joined(failed, today)
