"""Who may write, and the authorship test."""

import tomllib
from collections.abc import Iterable
from dataclasses import dataclass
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


def load_roster(path: Path) -> Roster:
    with path.open("rb") as file:
        tables = tomllib.load(file).get("editor", [])
    editors: list[Editor] = []
    for table in tables:
        try:
            editor = Editor(
                id=table["id"],
                display_name=table["display_name"],
                family=table["family"],
                maker=table["maker"],
                upstream_ids=tuple(table["upstream_ids"]),
            )
        except KeyError as error:
            raise RosterError(f"roster {path}: an editor lacks the field {error}") from None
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
