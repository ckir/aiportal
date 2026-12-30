"""The settings of the translations into Greek and of the paintings, and the translators.

A file of their own: a slip in it stops these two only, not an edition.
"""

import string
from collections.abc import Callable
from dataclasses import dataclass, fields
from pathlib import Path

from aiportal.newsroom_config import ConfigError, read_settings
from aiportal.roster import Roster

# The two limits of minutes: the timer's unit allows a firing 115 minutes in all.
_UPPER_BOUNDS = {
    "translation_timeout_s": 180,
    "painting_timeout_s": 300,
    "translation_minutes": 25,
    "painting_minutes": 15,
}
# As `authorship_ok` compares ids: without the case of ASCII letters only.
_ASCII_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)

_Refuse = Callable[[str, str], ConfigError]


@dataclass(frozen=True)
class Translator:
    name: str
    id: str
    upstream_ids: tuple[str, ...]


@dataclass(frozen=True)
class PortalConfig:
    translations_enabled: bool
    paintings_enabled: bool
    translation_timeout_s: int
    translation_max_tokens: int
    translation_sentences: int
    translation_older_calls: int
    translation_wait_s: int
    translation_tries: int
    translation_minutes: int
    painting_timeout_s: int
    painting_minutes: int
    painting_faces: int
    painting_words: int
    translators: tuple[Translator, ...]  # the first is asked first
    greek_names: tuple[tuple[str, bool], ...]  # with whether it is an ordinary word, as `Roster.names()`

    def translator(self, name: str) -> Translator | None:
        return next((translator for translator in self.translators if translator.name == name), None)


@dataclass(frozen=True)
class _Schema:
    """The keys of the file, typed as `read_settings` needs them: it checks the `int` ones."""

    translations_enabled: bool
    paintings_enabled: bool
    translation_timeout_s: int
    translation_max_tokens: int
    translation_sentences: int
    translation_older_calls: int
    translation_wait_s: int
    translation_tries: int
    translation_minutes: int
    painting_timeout_s: int
    painting_minutes: int
    painting_faces: int
    painting_words: int
    translators: tuple
    greek_names: tuple
    greek_ordinary_names: tuple


def load_portal_config(path: Path, roster: Roster) -> PortalConfig:
    values, refuse = read_settings(path, _Schema)
    for key, bound in _UPPER_BOUNDS.items():
        if values[key] > bound:
            raise refuse(key, f"must be a whole number, {bound} or less")
    for field in fields(_Schema):
        if field.type is bool and type(values[field.name]) is not bool:
            raise refuse(field.name, "must be true or false")
    values["translators"] = _translators(values["translators"], roster, refuse)
    plain = _names(values, "greek_names", refuse)
    ordinary = _names(values, "greek_ordinary_names", refuse)
    del values["greek_ordinary_names"]
    values["greek_names"] = (*((name, False) for name in plain), *((name, True) for name in ordinary))
    return PortalConfig(**values)


def _is_name(value: object) -> bool:
    return isinstance(value, str) and value.strip() != "" and value.isprintable()


def _names(values: dict[str, object], key: str, refuse: _Refuse) -> list[str]:
    names = values[key]
    if not isinstance(names, list) or not all(map(_is_name, names)):
        raise refuse(key, "must be a list of names, none blank")
    return names


def _translators(tables: object, roster: Roster, refuse: _Refuse) -> tuple[Translator, ...]:
    if not isinstance(tables, list) or not tables or not all(isinstance(table, dict) for table in tables):
        raise refuse("translators", "must be a non-empty list of tables")
    writers = {id.translate(_ASCII_LOWER) for editor in roster.editors for id in (editor.id, *editor.upstream_ids)}
    translators: list[Translator] = []
    for table in tables:
        for key in table:
            if key not in ("name", "id", "upstream_ids"):
                raise refuse(key, "is not a known key of a translator")
        for field in ("name", "id"):
            if not _is_name(table.get(field)):
                raise refuse(f"a translator's {field}", "is missing, blank or not a string that can be printed")
        name, id = table["name"], table["id"]
        if any(other.name == name for other in translators):
            raise refuse(f"the translator name {name!r}", "is a duplicate name")
        # The gateway would choose a translator itself, and the site names the one that translated.
        if id.strip().lower() == "auto":
            raise refuse(f"the id of {name}", "may not be auto")
        upstream_ids = table.get("upstream_ids")
        if not isinstance(upstream_ids, list) or not upstream_ids or not all(map(_is_name, upstream_ids)):
            raise refuse(f"the upstream_ids of {name}", "must be a non-empty list of ids, none blank")
        if any(known.strip().translate(_ASCII_LOWER) in writers for known in (id, *upstream_ids)):
            raise refuse(f"the translator {name!r}", "is on the roster: a translator may not write for the site")
        translators.append(Translator(name, id, tuple(upstream_ids)))
    return tuple(translators)
