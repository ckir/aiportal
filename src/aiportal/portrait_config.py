"""The settings of the portraits and the painters to choose from.

A file of their own: a slip in the painters' list stops the portraits only, not an edition.
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from aiportal.newsroom_config import ConfigError, read_settings

_PAINTER_NAME = re.compile(r"[a-z0-9.-]+")
# Both parts go into the Space's host name, so neither may hold what a host name cannot.
_SPACE_PART = r"[a-z0-9]([a-z0-9-]*[a-z0-9])?"
_SPACE_NAME = re.compile(f"{_SPACE_PART}/{_SPACE_PART}")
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
    space: str | None = None  # "owner/name": on that Space, not behind the gateway
    credit: str | None = None  # as written in the file; None when the file has none

    @property
    def credited(self) -> str:
        """What is stored as the portrait's painter, and so what the site shows."""
        return self.name if self.credit is None else self.credit


def backup_of(painters: Sequence[Painter]) -> Painter | None:
    """The painter that steps in when the default fails: the first one on a Space."""
    return next((painter for painter in painters if painter.space is not None), None)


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

    @property
    def backup(self) -> Painter | None:
        return backup_of(self.painters)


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
            if key not in ("name", "id", "space", "credit"):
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
        space = table.get("space")
        if "space" in table and (not isinstance(space, str) or not _SPACE_NAME.fullmatch(space)):
            raise refuse(f"the space of {name}", "is not a valid space name")
        credit = table.get("credit")
        if "credit" in table and (not isinstance(credit, str) or not _PAINTER_NAME.fullmatch(credit)):
            raise refuse(f"the credit of {name}", "is not a valid name")
        # The default works behind the gateway; a Space is only ever the way round it.
        if space is not None and not painters:
            raise refuse("the first painter", "may not have a space")
        painters.append(Painter(name, table["id"], space, credit))
    return tuple(painters)
