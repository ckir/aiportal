"""Who may write, and the authorship test."""

import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, fields, replace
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
    other_names: tuple[str, ...] = ()  # further names that identify this model
    ordinary_words: tuple[str, ...] = ()  # those of its names that are also English words
    interviews: bool = True  # whether the newsroom may interview this model


@dataclass(frozen=True)
class Roster:
    editors: tuple[Editor, ...]

    def get(self, id: str) -> Editor | None:
        return next((editor for editor in self.editors if editor.id == id), None)

    def on_duty(self, models: Iterable[ModelEntry]) -> list[Editor]:
        ready = {model.id for model in models if model.is_ready}
        return [editor for editor in self.editors if editor.id in ready]

    def names(self) -> tuple[tuple[str, bool], ...]:
        """Every name of every editor, with whether it is an ordinary word, longest first."""
        names: dict[str, bool] = {}
        for editor in self.editors:
            for name in (editor.display_name, editor.family, editor.maker, *editor.other_names):
                names[name] = names.get(name, False) or name in editor.ordinary_words
        return tuple(sorted(names.items(), key=lambda item: len(item[0]), reverse=True))


def _is_text(value: object) -> bool:
    return isinstance(value, str) and value != ""


def load_roster(path: Path) -> Roster:
    try:
        with path.open("rb") as file:
            document = tomllib.load(file)
    except (OSError, ValueError) as error:  # ValueError covers bad TOML and bad UTF-8
        raise RosterError(f"cannot load roster {path}: {error}") from error
    for key in document:
        if key != "editor":
            raise RosterError(f"roster {path}: {key} is not a known key")
    tables = document.get("editor")
    if not isinstance(tables, list):
        raise RosterError(f"roster {path}: no [[editor]] list")
    if not tables:
        raise RosterError(f"roster {path}: the [[editor]] list is empty")
    known = {field.name for field in fields(Editor)}
    editors: list[Editor] = []
    for table in tables:
        if not isinstance(table, dict):
            raise RosterError(f"roster {path}: an editor is not a table")
        for key in table:
            if key not in known:
                raise RosterError(f"roster {path}: {key} is not a known key of an editor")
        try:
            editor = Editor(
                id=table["id"],
                display_name=table["display_name"],
                family=table["family"],
                maker=table["maker"],
                upstream_ids=table["upstream_ids"],
                other_names=table.get("other_names", []),
                ordinary_words=table.get("ordinary_words", []),
                interviews=table.get("interviews", True),
            )
        except KeyError as error:
            raise RosterError(f"roster {path}: an editor lacks the field {error}") from None
        for field in ("id", "display_name", "family", "maker"):
            if not _is_text(getattr(editor, field)):
                raise RosterError(f"roster {path}: {field} must be a non-empty string")
        for field in ("display_name", "family", "maker"):
            if not getattr(editor, field).strip():
                raise RosterError(f"roster {path}: {field} must be a non-empty string, not blank")
        for field in ("upstream_ids", "other_names", "ordinary_words"):
            values = getattr(editor, field)
            if not isinstance(values, list) or not all(map(_is_text, values)):
                raise RosterError(f"roster {path}: {field} must be a list of non-empty strings")
        for field in ("other_names", "ordinary_words"):
            if not all(name.strip() for name in getattr(editor, field)):
                raise RosterError(f"roster {path}: {field} must be a list of names, none blank")
        if type(editor.interviews) is not bool:
            raise RosterError(f"roster {path}: interviews must be true or false")
        editor = replace(
            editor,
            upstream_ids=tuple(editor.upstream_ids),
            other_names=tuple(editor.other_names),
            ordinary_words=tuple(editor.ordinary_words),
        )
        own = {editor.display_name, editor.family, editor.maker, *editor.other_names}
        if not own.issuperset(editor.ordinary_words):
            raise RosterError(f"roster {path}: an ordinary word of {editor.id} is not one of its names")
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
