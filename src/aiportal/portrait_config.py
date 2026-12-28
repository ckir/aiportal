"""The settings of the portraits and the painters to choose from.

A file of their own: a slip in the painters' list stops the portraits only, not an edition.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from aiportal.newsroom_config import ConfigError, read_settings

_PAINTER_NAME = re.compile(r"[a-z0-9.-]+")
_UPPER_BOUNDS = {
    "portrait_min_words": 10_000,
    "portrait_max_words": 10_000,
    "portrait_max_tokens": 100_000,
    "portrait_timeout_s": 600,
    "painter_timeout_s": 600,
}

_Refuse = Callable[[str, str], ConfigError]


@dataclass(frozen=True)
class Painter:
    name: str
    id: str


@dataclass(frozen=True)
class PortraitConfig:
    portraits_enabled: bool
    portrait_min_words: int
    portrait_max_words: int
    portrait_max_tokens: int
    portrait_timeout_s: int
    painter_timeout_s: int
    painters: tuple[Painter, ...]  # the first is the default

    def painter(self, name: str | None) -> Painter | None:
        """The painter of that name, the default for None, or None where no painter has the name."""
        if name is None:
            return self.painters[0]
        return next((painter for painter in self.painters if painter.name == name), None)


@dataclass(frozen=True)
class _Schema:
    """The keys of the file, typed as `read_settings` needs them: it checks the `int` ones."""

    portraits_enabled: bool
    portrait_min_words: int
    portrait_max_words: int
    portrait_max_tokens: int
    portrait_timeout_s: int
    painter_timeout_s: int
    painters: tuple


def load_portrait_config(path: Path) -> PortraitConfig:
    values, refuse = read_settings(path, _Schema)
    for key, bound in _UPPER_BOUNDS.items():
        if values[key] > bound:
            raise refuse(key, f"must be a whole number, {bound} or less")
    if values["portrait_min_words"] >= values["portrait_max_words"]:
        raise refuse("portrait_min_words", "must be below portrait_max_words")
    if type(values["portraits_enabled"]) is not bool:
        raise refuse("portraits_enabled", "must be true or false")
    values["painters"] = _painters(values["painters"], refuse)
    return PortraitConfig(**values)


def _painters(tables: object, refuse: _Refuse) -> tuple[Painter, ...]:
    if not isinstance(tables, list) or not tables or not all(isinstance(table, dict) for table in tables):
        raise refuse("painters", "must be a non-empty list of tables")
    painters: list[Painter] = []
    for table in tables:
        for key in table:
            if key not in ("name", "id"):
                raise refuse(key, "is not a known key of a painter")
        for field in ("name", "id"):
            value = table.get(field)
            if not isinstance(value, str) or not value.strip():
                raise refuse(f"a painter's {field}", "is missing, blank or not a string")
        name = table["name"]
        if not _PAINTER_NAME.fullmatch(name):
            raise refuse(f"the painter name {name!r}", "is not a valid name")
        if any(other.name == name for other in painters):
            raise refuse(f"the painter name {name!r}", "is a duplicate name")
        # The gateway would choose a painter itself, and the site names the one that painted.
        if table["id"].strip().lower() == "auto":
            raise refuse(f"the id of {name}", "may not be auto")
        painters.append(Painter(name, table["id"]))
    return tuple(painters)
