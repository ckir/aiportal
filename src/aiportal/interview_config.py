"""The settings and questions of the weekly interview."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from aiportal.newsroom_config import ConfigError, read_settings

_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_GROUP_ID = re.compile(r"[a-z0-9-]+")
_QUESTION_ID = re.compile(r"q[0-9]{2,}")
_QUESTION_TEXT_LIMIT = 500
_UPPER_BOUNDS = {
    "interview_tries": 10,
    "interview_deadline_hours": 720,
    "interview_max_tokens": 100_000,
    "interview_timeout_s": 600,
    "interview_min_words": 10_000,
    "interview_max_words": 10_000,
    "interview_max_calls": 100,
    "interview_refusal_wait_minutes": 10_080,
}

_Refuse = Callable[[str, str], ConfigError]


@dataclass(frozen=True)
class Question:
    id: str
    text: str
    text_el: str
    asks_for_questions: bool = False


@dataclass(frozen=True)
class Group:
    id: str
    title: str
    title_el: str
    questions: tuple[Question, ...]


@dataclass(frozen=True)
class InterviewConfig:
    interview_weekday: int  # 0 is Monday, 6 is Sunday, as date.weekday()
    interview_tries: int
    interview_deadline_hours: int
    interview_max_tokens: int
    interview_timeout_s: int
    interview_min_words: int
    interview_max_words: int
    interview_max_calls: int
    interview_refusal_wait_minutes: int
    interviews_enabled: bool
    groups: tuple[Group, ...]


@dataclass(frozen=True)
class _Schema:
    """The keys of the file, typed as `read_settings` needs them: it checks the `int` ones."""

    interview_weekday: str
    interview_tries: int
    interview_deadline_hours: int
    interview_max_tokens: int
    interview_timeout_s: int
    interview_min_words: int
    interview_max_words: int
    interview_max_calls: int
    interview_refusal_wait_minutes: int
    interviews_enabled: bool
    groups: tuple


def load_interview_config(path: Path) -> InterviewConfig:
    values, refuse = read_settings(path, _Schema)
    if values["interview_weekday"] not in _DAYS:
        raise refuse("interview_weekday", "must be a day of the week in English, lower case")
    values["interview_weekday"] = _DAYS.index(values["interview_weekday"])
    for key, bound in _UPPER_BOUNDS.items():
        if values[key] > bound:
            raise refuse(key, f"must be a whole number, {bound} or less")
    if values["interview_min_words"] >= values["interview_max_words"]:
        raise refuse("interview_min_words", "must be below interview_max_words")
    if type(values["interviews_enabled"]) is not bool:
        raise refuse("interviews_enabled", "must be true or false")
    values["groups"] = _groups(values["groups"], refuse)
    return InterviewConfig(**values)


def _groups(tables: object, refuse: _Refuse) -> tuple[Group, ...]:
    if not isinstance(tables, list) or not tables or not all(isinstance(table, dict) for table in tables):
        raise refuse("groups", "must be a non-empty list of tables")
    groups: list[Group] = []
    question_ids: set[str] = set()  # unique across all groups, not only within one
    for table in tables:
        for key in table:
            if key not in ("id", "title", "title_el", "questions"):
                raise refuse(key, "is not a known key of a group")
        for field in ("id", "title", "title_el"):
            _check_string(table, field, "a group", refuse)
        group_id = table["id"]
        if not _GROUP_ID.fullmatch(group_id):
            raise refuse(f"the group id {group_id!r}", "is not a valid id")
        if any(other.id == group_id for other in groups):
            raise refuse(f"the group id {group_id!r}", "is a duplicate id")
        for field in ("title", "title_el"):
            _check_printable(table[field], f"the {field} of {group_id}", refuse)
        questions = table.get("questions")
        if not isinstance(questions, list) or not questions:
            raise refuse(f"the group {group_id!r}", "has no questions")
        groups.append(Group(
            group_id, table["title"], table["title_el"],
            tuple(_question(question, question_ids, refuse) for question in questions),
        ))
    return tuple(groups)


def _question(table: object, seen_ids: set[str], refuse: _Refuse) -> Question:
    """One checked question; its id is added to `seen_ids`."""
    if not isinstance(table, dict):
        raise refuse("a question", "is not a table")
    for key in table:
        if key not in ("id", "text", "text_el", "asks_for_questions"):
            raise refuse(key, "is not a known key of a question")
    for field in ("id", "text", "text_el"):
        _check_string(table, field, "a question", refuse)
    question_id = table["id"]
    if not _QUESTION_ID.fullmatch(question_id):
        raise refuse(f"the question id {question_id!r}", "is not a valid id")
    if question_id in seen_ids:
        raise refuse(f"the question id {question_id!r}", "is a duplicate id")
    seen_ids.add(question_id)
    for field in ("text", "text_el"):
        if len(table[field]) > _QUESTION_TEXT_LIMIT:
            raise refuse(f"the {field} of {question_id}", f"is longer than {_QUESTION_TEXT_LIMIT} characters")
        _check_printable(table[field], f"the {field} of {question_id}", refuse)
    asks = table.get("asks_for_questions", False)
    if type(asks) is not bool:
        raise refuse(f"{question_id}: asks_for_questions", "must be true or false")
    return Question(question_id, table["text"], table["text_el"], asks)


def _check_string(table: dict[str, object], field: str, owner: str, refuse: _Refuse) -> None:
    value = table.get(field)
    if not isinstance(value, str) or not value.strip():
        raise refuse(f"{owner}'s {field}", "is missing, blank or not a string")


def _check_printable(text: str, name: str, refuse: _Refuse) -> None:
    if not text.isprintable():
        raise refuse(name, "holds a character that cannot be printed")
