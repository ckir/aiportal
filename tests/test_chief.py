import json

import pytest

from aiportal.chief import chief_messages, read_suggestions
from aiportal.newsroom_config import Prompt

BANK = (Prompt("first", "What makes bread rise?"), Prompt("second", "Why is the sea salt?"))


def answer(*suggest):
    return json.dumps({"suggest": list(suggest)})


def test_messages_show_the_bank_and_ask_only_for_suggestions():
    system, user = chief_messages(BANK)
    assert (system["role"], user["role"]) == ("system", "user")
    assert user["content"].splitlines() == [
        "Prompts the newsroom already has:",
        "- What makes bread rise?",
        "- Why is the sea salt?",
        "",
        "Suggest up to 5 new prompts for later, each unlike those above.",
        "Use this form:",
        '{"suggest": ["<new prompt>", ...]}',
        "Answer with exactly one JSON object and nothing else.",
    ]


def test_suggestions_are_read_alone_or_fenced():
    assert read_suggestions(answer("One?", "Two?")) == ("One?", "Two?")
    assert read_suggestions(f"```json\n{answer('One?')}\n```") == ("One?",)


def test_suggestions_are_bounded():
    suggest = ["a" * 900, "  ", 7, " " * 500 + "idea", " b\n", "c", "d", "e", "f"]
    assert read_suggestions(answer(*suggest)) == ("a" * 500, "idea", "b", "c", "d")


def test_junk_inside_the_list_is_dropped():
    assert read_suggestions(answer(["x"], {"a": 1}, None, "One?")) == ("One?",)


@pytest.mark.parametrize("text", [
    None,
    "",
    "[]",
    "7",
    "[" * 100_000,
    '{"suggest": [' + "9" * 10_000 + "]}",
    "{}",
    '{"suggest": "abc"}',
    '{"suggest": null}',
    '{"suggest": {"abc": 1}}',
    '{"suggest": ["One?"], "note": "x"}',
    '{"suggest": ["One?"], "suggest": ["Two?"]}',
    'Sure! {"suggest": ["One?"]}',
    '{"suggest": ["One?"]} Hope that helps.',
])
def test_an_unusable_answer_suggests_nothing(text):
    assert read_suggestions(text) == ()
