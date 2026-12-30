"""The newsroom's settings file and the prompt bank."""

import re
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, fields
from datetime import time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aiportal.roster import Roster

_PROMPT_ID = re.compile(r"[a-z0-9-]+")
_PROMPT_TEXT_LIMIT = 500


class ConfigError(Exception):
    """A newsroom settings file or prompt bank cannot be used."""


@dataclass(frozen=True)
class NewsroomConfig:
    timezone: ZoneInfo
    not_before: time
    matchup_size: int
    deadline_minutes: int
    retry_limit_minutes: int
    voting_hours: int
    vote_range_v4_bits: int
    answer_min_words: int
    answer_max_words: int
    answer_max_tokens: int
    answer_timeout_s: int
    chief_max_tokens: int
    chief_timeout_s: int
    max_calls_per_edition: int
    chiefs: tuple[str, ...]


@dataclass(frozen=True)
class Prompt:
    id: str
    text: str
    text_el: str | None = None


def _read_toml(path: Path) -> dict[str, object]:
    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except (OSError, ValueError) as error:  # ValueError covers bad TOML and bad UTF-8
        raise ConfigError(f"cannot load {path}: {error}") from error


def read_settings(path: Path, schema: type) -> tuple[dict[str, object], Callable[[str, str], ConfigError]]:
    """The values of a settings file whose keys are exactly the fields of the dataclass `schema`,
    its `int` fields checked, and the maker of errors for the caller's own checks."""
    values = _read_toml(path)
    names = [field.name for field in fields(schema)]

    def refuse(key: str, problem: str) -> ConfigError:
        return ConfigError(f"{path}: {key} {problem}")

    for key in names:
        if key not in values:
            raise refuse(key, "is missing")
    for key in values:
        if key not in names:
            raise refuse(key, "is not a known key")
    for field in fields(schema):
        # `type`, not `isinstance`: a bool is an int to Python.
        if field.type is int and (type(values[field.name]) is not int or values[field.name] < 1):
            raise refuse(field.name, "must be a whole number, 1 or more")
    return values, refuse


def load_newsroom_config(path: Path, roster: Roster) -> NewsroomConfig:
    values, refuse = read_settings(path, NewsroomConfig)
    if values["matchup_size"] < 2:
        raise refuse("matchup_size", "must be 2 or more")
    if values["answer_min_words"] >= values["answer_max_words"]:
        raise refuse("answer_min_words", "must be below answer_max_words")
    if not 8 <= values["vote_range_v4_bits"] <= 32:
        raise refuse("vote_range_v4_bits", "must be between 8 and 32")

    zone = values["timezone"]
    if not isinstance(zone, str):
        raise refuse("timezone", "must be a string")
    try:
        values["timezone"] = ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise refuse("timezone", "is not a known time zone") from None

    clock = values["not_before"]
    if not isinstance(clock, str) or not re.fullmatch(r"[0-9]{2}:[0-9]{2}", clock):
        raise refuse("not_before", 'must be a string "HH:MM"')
    try:
        values["not_before"] = time(int(clock[:2]), int(clock[3:]))
    except ValueError:
        raise refuse("not_before", "is not a time of day") from None

    chiefs = values["chiefs"]
    if not isinstance(chiefs, list) or not chiefs or not all(isinstance(chief, str) for chief in chiefs):
        raise refuse("chiefs", "must be a non-empty list of editor ids")
    if len(set(chiefs)) != len(chiefs):
        raise refuse("chiefs", "repeats an id")
    for chief in chiefs:
        if roster.get(chief) is None:
            raise refuse("chiefs", f"names {chief!r}, which is not on the roster")
    values["chiefs"] = tuple(chiefs)

    return NewsroomConfig(**values)


def load_prompts(path: Path) -> tuple[Prompt, ...]:
    document = _read_toml(path)
    for key in document:
        if key != "prompt":
            raise ConfigError(f"{path}: {key} is not a known key")
    tables = document.get("prompt")
    if not isinstance(tables, list) or not tables:
        raise ConfigError(f"{path}: no [[prompt]] list, or an empty one")
    prompts: list[Prompt] = []
    for table in tables:
        if not isinstance(table, dict):
            raise ConfigError(f"{path}: a prompt is not a table")
        for key in table:
            if key not in ("id", "text", "text_el"):
                raise ConfigError(f"{path}: {key} is not a known key of a prompt")
        for field in ("id", "text"):
            value = table.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ConfigError(f"{path}: a prompt's {field} is missing, blank or not a string")
        text_el = table.get("text_el")
        if text_el is not None and (not isinstance(text_el, str) or not text_el.strip() or not text_el.isprintable()):
            raise ConfigError(f"{path}: a prompt's text_el is blank, not a string or cannot be printed")
        prompt = Prompt(table["id"], table["text"], text_el)
        if not _PROMPT_ID.fullmatch(prompt.id):
            raise ConfigError(f"{path}: id {prompt.id!r} is not [a-z0-9-]+")
        if len(prompt.text) > _PROMPT_TEXT_LIMIT:
            raise ConfigError(f"{path}: the text of {prompt.id} is longer than {_PROMPT_TEXT_LIMIT} characters")
        if text_el is not None and len(text_el) > _PROMPT_TEXT_LIMIT:
            raise ConfigError(f"{path}: the text_el of {prompt.id} is longer than {_PROMPT_TEXT_LIMIT} characters")
        if any(other.id == prompt.id for other in prompts):
            raise ConfigError(f"{path}: duplicate id {prompt.id}")
        prompts.append(prompt)
    return tuple(prompts)
