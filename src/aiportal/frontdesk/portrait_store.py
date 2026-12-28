"""Every portrait read of the front desk, with the one rule for what a reader may see. It writes nothing."""

import sqlite3
from dataclasses import dataclass

_VISIBLE = "portrait.state = 'public'"


@dataclass(frozen=True)
class PortraitView:
    id: int
    editor_id: str
    display_name: str
    maker: str
    family: str
    words: str
    painter: str

    def alt(self, name: str) -> str:
        """The text for those who cannot see a picture; `name` is the model as the page names it."""
        return f"{name} as a human, painted by {self.painter}"


def public_portraits(db: sqlite3.Connection) -> dict[str, PortraitView]:
    """Editor id to that model's public portrait, without its pictures: a page only links to them."""
    rows = db.execute(
        "SELECT portrait.id, portrait.editor_id, portrait.display_name, portrait.maker, portrait.family,"
        f" portrait.words, portrait.painter FROM portrait WHERE {_VISIBLE}"
    )
    return {row["editor_id"]: PortraitView(**row) for row in rows}


def picture(db: sqlite3.Connection, portrait_id: int, *, small: bool) -> bytes | None:
    """One picture of a public portrait; None for any other."""
    column = "small" if small else "picture"
    row = db.execute(
        f"SELECT portrait.{column} FROM portrait WHERE portrait.id = ? AND {_VISIBLE}", (portrait_id,)
    ).fetchone()
    return None if row is None else row[0]
