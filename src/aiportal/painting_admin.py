"""What the owner reads and does about the paintings.

As in `translation_admin`: each function takes an open connection and a refusal is a `ValueError` with the
message to print. Nothing here names the author of an answer painting.
"""

import sqlite3
from datetime import datetime
from pathlib import Path

from aiportal.db import to_db
from aiportal.paintings import VISIBLE
from aiportal.portrait_admin import one_line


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
