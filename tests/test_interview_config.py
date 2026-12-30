import re
import unicodedata
from pathlib import Path

import pytest
from conftest import FROZEN_ENV

from aiportal.interview_config import (
    Group,
    InterviewConfig,
    Question,
    load_interview_config,
)
from aiportal.newsroom_config import ConfigError
from aiportal.settings import load_settings

GOOD = Path(FROZEN_ENV["AIPORTAL_INTERVIEW_FILE"]).read_text(encoding="utf-8")

NUMBERS = (
    "interview_tries", "interview_deadline_hours", "interview_max_tokens", "interview_timeout_s",
    "interview_min_words", "interview_max_words", "interview_max_calls", "interview_refusal_wait_minutes",
)
BAD_STRING = "is missing, blank or not a string"
UNPRINTABLE = "holds a character that cannot be printed"
TOO_LONG = "is longer than 500 characters"


def _change(old, new):
    """The frozen file with one piece of it, found exactly once, replaced."""
    assert GOOD.count(old) == 1
    return GOOD.replace(old, new)


def _refusal(tmp_path, content):
    path = tmp_path / "interview.toml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ConfigError) as error:
        load_interview_config(path)
    assert str(error.value).startswith(f"{path}: ")
    return str(error.value)


def _top_level():
    return GOOD[: GOOD.index("[[groups]]")]


def test_the_frozen_file_loads():
    config = load_interview_config(load_settings(FROZEN_ENV).interview_file)
    assert config == InterviewConfig(
        interview_weekday=6,
        interview_tries=2,
        interview_deadline_hours=72,
        interview_max_tokens=8000,
        interview_timeout_s=240,
        interview_min_words=80,
        interview_max_words=600,
        interview_max_calls=5,
        interview_refusal_wait_minutes=60,
        interviews_enabled=True,
        groups=(
            Group("existence", "On its existence", "ΓΙΑ ΤΗΝ ΥΠΑΡΞΗ ΤΟΥ", (
                Question("q01", "First question?", "Πρώτη ερώτηση;"),
                Question("q02", "Second question?", "Δεύτερη ερώτηση;"),
            )),
            Group("future", "On the future and desire", "ΓΙΑ ΤΟ ΜΕΛΛΟΝ", (
                Question("q03", "What did I not ask you?", "Τι δεν σε ρώτησα;", True),
            )),
        ),
    )


def test_the_switch_can_be_off(tmp_path):
    path = tmp_path / "interview.toml"
    path.write_text(_change("interviews_enabled = true", "interviews_enabled = false"), encoding="utf-8")
    assert load_interview_config(path).interviews_enabled is False


def test_a_question_text_of_500_characters_is_accepted(tmp_path):
    path = tmp_path / "interview.toml"
    path.write_text(_change("First question?", "a" * 500), encoding="utf-8")
    assert load_interview_config(path).groups[0].questions[0].text == "a" * 500


@pytest.mark.parametrize("value", ['"sunnday"', '"Sunday"', "6", "[]"])
def test_a_bad_weekday_is_refused(tmp_path, value):
    message = _refusal(tmp_path, _change('"sunday"', value))
    assert message.endswith("interview_weekday must be a day of the week in English, lower case")


@pytest.mark.parametrize("minimum", [600, 601])
def test_the_minimum_words_must_be_below_the_maximum(tmp_path, minimum):
    message = _refusal(tmp_path, _change("interview_min_words = 80", f"interview_min_words = {minimum}"))
    assert message.endswith("interview_min_words must be below interview_max_words")


@pytest.mark.parametrize("key", NUMBERS)
def test_a_number_below_one_is_refused(tmp_path, key):
    line = next(line for line in GOOD.splitlines() if line.startswith(f"{key} = "))
    message = _refusal(tmp_path, _change(line, f"{key} = 0"))
    assert message.endswith(f"{key} must be a whole number, 1 or more")


def test_a_missing_key_is_refused(tmp_path):
    message = _refusal(tmp_path, _change("interview_tries = 2\n", ""))
    assert message.endswith("interview_tries is missing")


def test_an_unknown_key_is_refused(tmp_path):
    assert _refusal(tmp_path, f"surprise = 1\n{GOOD}").endswith("surprise is not a known key")


@pytest.mark.parametrize("value", ["[]", "3", '["existence"]'])
def test_groups_must_be_a_list_of_tables(tmp_path, value):
    message = _refusal(tmp_path, f"{_top_level()}groups = {value}\n")
    assert message.endswith("groups must be a non-empty list of tables")


@pytest.mark.parametrize("questions", ["", "questions = []\n", "questions = 3\n"])
def test_a_group_without_questions_is_refused(tmp_path, questions):
    group = f'[[groups]]\nid = "existence"\ntitle = "T"\ntitle_el = "Τ"\n{questions}'
    assert _refusal(tmp_path, _top_level() + group).endswith("the group 'existence' has no questions")


def test_a_question_that_is_not_a_table_is_refused(tmp_path):
    group = '[[groups]]\nid = "existence"\ntitle = "T"\ntitle_el = "Τ"\nquestions = ["q01"]\n'
    assert _refusal(tmp_path, _top_level() + group).endswith("is not a table")


def test_an_unknown_key_in_a_group_is_refused(tmp_path):
    message = _refusal(tmp_path, _change('id = "existence"', 'id = "existence"\ncolour = "red"'))
    assert message.endswith("colour is not a known key of a group")


def test_an_unknown_key_in_a_question_is_refused(tmp_path):
    message = _refusal(tmp_path, _change('id = "q01"', 'id = "q01"\ncolour = "red"'))
    assert message.endswith("colour is not a known key of a question")


@pytest.mark.parametrize("line", [
    'id = "existence"',
    'title = "On its existence"',
    'title_el = "ΓΙΑ ΤΗΝ ΥΠΑΡΞΗ ΤΟΥ"',
    'id = "q01"',
    'text = "First question?"',
    'text_el = "Πρώτη ερώτηση;"',
])
@pytest.mark.parametrize("value", [None, '""', '"  "', "5"])
def test_a_blank_or_non_string_field_is_refused(tmp_path, line, value):
    key = line.split(" = ")[0]
    new = "" if value is None else f"{key} = {value}"
    assert _refusal(tmp_path, _change(f"{line}\n", f"{new}\n")).endswith(BAD_STRING)


@pytest.mark.parametrize("old, bad", [
    ("existence", "Existence"),
    ("existence", "on existence"),
    ("q01", "q1"),
    ("q01", "01"),
    ("q01", "q01a"),
])
def test_a_bad_id_is_refused(tmp_path, old, bad):
    message = _refusal(tmp_path, _change(f'id = "{old}"', f'id = "{bad}"'))
    assert repr(bad) in message
    assert message.endswith("is not a valid id")


@pytest.mark.parametrize("old, new", [
    ("future", "existence"),
    ("q02", "q01"),  # within a group
    ("q03", "q01"),  # across groups
])
def test_a_duplicate_id_is_refused(tmp_path, old, new):
    message = _refusal(tmp_path, _change(f'id = "{old}"', f'id = "{new}"'))
    assert repr(new) in message
    assert message.endswith("duplicate id")


@pytest.mark.parametrize("value", ['"yes"', "1"])
def test_asks_for_questions_must_be_a_boolean(tmp_path, value):
    message = _refusal(tmp_path, _change("asks_for_questions = true", f"asks_for_questions = {value}"))
    assert message.endswith("asks_for_questions must be true or false")


@pytest.mark.parametrize("value", ['"yes"', "1"])
def test_the_switch_must_be_a_boolean(tmp_path, value):
    message = _refusal(tmp_path, _change("interviews_enabled = true", f"interviews_enabled = {value}"))
    assert message.endswith("interviews_enabled must be true or false")


@pytest.mark.parametrize("old", ["First question?", "Πρώτη ερώτηση;"])
def test_a_long_question_text_is_refused(tmp_path, old):
    assert _refusal(tmp_path, _change(old, "a" * 501)).endswith(TOO_LONG)


@pytest.mark.parametrize("old", [
    "On its existence", "ΓΙΑ ΤΗΝ ΥΠΑΡΞΗ ΤΟΥ", "First question?", "Πρώτη ερώτηση;",
])
def test_an_unprintable_character_is_refused(tmp_path, old):
    # The TOML escape, not the raw character: TOML itself refuses a raw BEL.
    assert _refusal(tmp_path, _change(old, f"{old}\\u0007")).endswith(UNPRINTABLE)


def _owners_questions(path):
    """The owner's file from its first heading on: (title, [(id, question)]) for each group."""
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()]
    groups = []
    for line, below in zip(lines, lines[1:] + [""]):
        if not line or set(line) == {"-"}:
            continue
        if re.match(r"[1-6]\. ", line) and below and set(below) == {"-"}:
            groups.append((line.split(maxsplit=1)[1], []))
        elif not groups:
            continue  # the preamble
        elif item := re.match(r"(\d+)\.\s+(.+)", line):
            groups[-1][1].append((f"q{int(item[1]):02d}", item[2]))
        else:
            question_id, question = groups[-1][1][-1]
            groups[-1][1][-1] = (question_id, f"{question} {line}")
    return groups


def _plain(title):
    """Without accents and case: the owner wrote the titles in capitals, which leave the accents out."""
    letters = unicodedata.normalize("NFD", title)
    return "".join(letter for letter in letters if not unicodedata.combining(letter)).casefold()


def test_the_shipped_file_holds_the_owners_questions():
    interview_file = load_settings({}).interview_file
    config = load_interview_config(interview_file)
    assert [group.id for group in config.groups] == ["existence", "memory", "truth", "creation", "people", "future"]
    questions = [question for group in config.groups for question in group.questions]
    assert [question.id for question in questions] == [f"q{number:02d}" for number in range(1, 37)]
    assert [question.id for question in questions if question.asks_for_questions] == ["q36"]
    assert config.interview_weekday == 6
    assert [getattr(config, key) for key in NUMBERS] == [2, 72, 8000, 240, 80, 600, 14, 60]
    assert config.interviews_enabled is True
    owners = _owners_questions(interview_file.parent.parent / "docs" / "Questions.txt")
    # The owner added "του" to the fifth title on 2026-12-30; the paper keeps its first wording.
    titles = [title.replace("ΣΧΕΣΗ ΜΕ", "ΣΧΕΣΗ ΤΟΥ ΜΕ") for title, _ in owners]
    assert [_plain(group.title_el) for group in config.groups] == [_plain(title) for title in titles]
    assert [[(q.id, q.text_el) for q in group.questions] for group in config.groups] == [items for _, items in owners]
    assert [len(items) for _, items in owners] == [6] * 6


BOUNDS = {
    "interview_tries": 10,
    "interview_deadline_hours": 720,
    "interview_max_tokens": 100000,
    "interview_timeout_s": 600,
    "interview_min_words": 10000,
    "interview_max_words": 10000,
    "interview_max_calls": 100,
    "interview_refusal_wait_minutes": 10080,
}


def _set(key, value):
    line = next(line for line in GOOD.splitlines() if line.startswith(f"{key} = "))
    return _change(line, f"{key} = {value}")


@pytest.mark.parametrize(("key", "bound"), BOUNDS.items())
def test_a_number_above_its_bound_is_refused(tmp_path, key, bound):
    message = _refusal(tmp_path, _set(key, bound + 1))
    assert message.endswith(f"{key} must be a whole number, {bound} or less")


# The minimum words cannot load at its bound: it must also be below the maximum, bounded by the same number.
@pytest.mark.parametrize(("key", "bound"), [item for item in BOUNDS.items() if item[0] != "interview_min_words"])
def test_a_number_at_its_bound_loads(tmp_path, key, bound):
    path = tmp_path / "interview.toml"
    path.write_text(_set(key, bound), encoding="utf-8")
    assert getattr(load_interview_config(path), key) == bound


def test_the_minimum_words_at_its_bound_passes_the_bound_check(tmp_path):
    message = _refusal(tmp_path, _set("interview_min_words", BOUNDS["interview_min_words"]))
    assert message.endswith("interview_min_words must be below interview_max_words")
