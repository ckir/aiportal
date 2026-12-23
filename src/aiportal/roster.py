"""Who may write, and the authorship test."""

import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path

from aiportal.gateway import ModelEntry, RoutedVia


class RosterError(Exception):
    """The roster file cannot be used."""


@dataclass(frozen=True)
class Editor:
    id: str
    display_name: str
    family: str
    maker: str
    upstream_ids: tuple[str, ...]


@dataclass(frozen=True)
class Roster:
    editors: tuple[Editor, ...]

    def get(self, id: str) -> Editor | None:
        return next((editor for editor in self.editors if editor.id == id), None)

    def on_duty(self, models: Iterable[ModelEntry]) -> list[Editor]:
        ready = {model.id for model in models if model.is_ready}
        return [editor for editor in self.editors if editor.id in ready]


def _is_text(value: object) -> bool:
    return isinstance(value, str) and value != ""


def load_roster(path: Path) -> Roster:
    try:
        with path.open("rb") as file:
            tables = tomllib.load(file).get("editor")
    except (OSError, ValueError) as error:  # ValueError covers bad TOML and bad UTF-8
        raise RosterError(f"cannot load roster {path}: {error}") from error
    if not isinstance(tables, list):
        raise RosterError(f"roster {path}: no [[editor]] list")
    if not tables:
        raise RosterError(f"roster {path}: the [[editor]] list is empty")
    editors: list[Editor] = []
    for table in tables:
        if not isinstance(table, dict):
            raise RosterError(f"roster {path}: an editor is not a table")
        try:
            editor = Editor(
                id=table["id"],
                display_name=table["display_name"],
                family=table["family"],
                maker=table["maker"],
                upstream_ids=table["upstream_ids"],
            )
        except KeyError as error:
            raise RosterError(f"roster {path}: an editor lacks the field {error}") from None
        for field in ("id", "display_name", "family", "maker"):
            if not _is_text(getattr(editor, field)):
                raise RosterError(f"roster {path}: {field} must be a non-empty string")
        if not isinstance(editor.upstream_ids, list) or not all(map(_is_text, editor.upstream_ids)):
            raise RosterError(f"roster {path}: upstream_ids must be a list of non-empty strings")
        editor = replace(editor, upstream_ids=tuple(editor.upstream_ids))
        if any(other.id == editor.id for other in editors):
            raise RosterError(f"roster {path}: duplicate id {editor.id}")
        if any(other.family == editor.family for other in editors):
            raise RosterError(f"roster {path}: duplicate family {editor.family}")
        editors.append(editor)
    return Roster(tuple(editors))


def authorship_ok(editor: Editor, routed_via: RoutedVia | None) -> bool:
    """True only when the upstream id equals one of the editor's, ignoring case."""
    if routed_via is None:
        return False
    upstream_id = routed_via.upstream_id.casefold()
    return any(upstream_id == known.casefold() for known in editor.upstream_ids)
