import json
from dataclasses import replace

import pytest

from aiportal.chief import Choice, chief_messages, fallback_choice, read_choice
from aiportal.newsroom_config import Prompt

PROMPTS = (Prompt("first", "Why do cities grow?"), Prompt("second", "What makes bread rise?"), Prompt("third", "Is silence useful?"))


def with_two_of_one_family(roster):
    """Three editors, the second given the first one's family."""
    first = roster.get("gpt-oss-120b")
    twin = replace(roster.get("glm-5.3"), family=first.family)
    return [first, twin, roster.get("deepseek-v4.1-flash-1017")]


def answer(prompt=2, editors=("gpt-oss-120b", "glm-5.3"), suggest=()):
    return json.dumps({"prompt": prompt, "editors": list(editors), "suggest": list(suggest)})


def ids(choice):
    return [editor.id for editor in choice.editors]


def test_messages_list_every_prompt_and_editor(roster):
    system, user = chief_messages(PROMPTS, roster.editors, 4)
    assert (system["role"], user["role"]) == ("system", "user")
    text = user["content"]
    for number, prompt in enumerate(PROMPTS, 1):
        assert f"{number}. {prompt.text}" in text
    for editor in roster.editors:
        assert f"{editor.id} (family {editor.family})" in text
    assert "up to 4 editors" in text
    assert "different families" in text
    assert '{"prompt": <number>, "editors": ["<id>", ...], "suggest": ["<new prompt>", ...]}' in text
    assert text.endswith("Answer with exactly one JSON object and nothing else.")


def test_choice_is_read(roster):
    choice = read_choice(answer(), PROMPTS, roster.editors, 2)
    assert choice == Choice(PROMPTS[1], (roster.get("gpt-oss-120b"), roster.get("glm-5.3")), (), "")


def test_choice_outside_the_lists_is_ignored(roster):
    choice = read_choice(answer(editors=["nobody", "gpt-oss-120b", "glm-5.3"]), PROMPTS, roster.editors, 2)
    assert ids(choice) == ["gpt-oss-120b", "glm-5.3"]
    for prompt in (99, 0, -1, True, "2", 2.0, None):
        assert read_choice(answer(prompt=prompt), PROMPTS, roster.editors, 2) is None


def test_chief_answer_with_prose_around_it_is_no_answer(roster):
    assert read_choice(f"Sure! {answer()}", PROMPTS, roster.editors, 2) is None
    assert read_choice(f"{answer()} Hope that helps.", PROMPTS, roster.editors, 2) is None
    assert read_choice(f"```json\n{answer()}\n```", PROMPTS, roster.editors, 2).prompt == PROMPTS[1]


def test_repeated_key_is_no_answer(roster):
    text = '{"prompt": 1, "prompt": 2, "editors": ["gpt-oss-120b", "glm-5.3"], "suggest": []}'
    assert read_choice(text, PROMPTS, roster.editors, 2) is None


def test_same_family_and_repeats_are_repaired(roster):
    eligible = with_two_of_one_family(roster)
    text = answer(editors=["gpt-oss-120b", "gpt-oss-120b", "glm-5.3"])
    choice = read_choice(text, PROMPTS, eligible, 3)
    assert ids(choice) == ["gpt-oss-120b", "deepseek-v4.1-flash-1017"]
    # A repeat keeps its first place, and the list is cut to size.
    text = answer(editors=["glm-5.3", "deepseek-v4.1-flash-1017", "glm-5.3", "gemma-4-31b"])
    assert ids(read_choice(text, PROMPTS, roster.editors, 2)) == ["glm-5.3", "deepseek-v4.1-flash-1017"]


def test_fewer_than_two_editors_after_repair_is_no_answer(roster):
    one_family = with_two_of_one_family(roster)[:2]
    assert read_choice(answer(), PROMPTS, one_family, 4) is None
    assert read_choice(answer(editors=[]), PROMPTS, [], 4) is None


def test_suggestions_are_bounded(roster):
    suggest = ["a" * 900, "  ", 7, " " * 500 + "idea", " b\n", "c", "d", "e", "f"]
    choice = read_choice(answer(suggest=suggest), PROMPTS, roster.editors, 2)
    assert choice.suggestions == ("a" * 500, "idea", "b", "c", "d")


@pytest.mark.parametrize("text", [
    None,
    "",
    "[]",
    "7",
    "[" * 100_000,
    '{"prompt": ' + "9" * 10_000 + ', "editors": [], "suggest": []}',
    '{"prompt": 1, "editors": []}',
    '{"prompt": 1, "editors": [], "suggest": [], "note": "x"}',
    '{"prompt": [1], "editors": [], "suggest": []}',
    '{"prompt": 1, "editors": "gpt-oss-120b", "suggest": []}',
    '{"prompt": 1, "editors": {"gpt-oss-120b": 1}, "suggest": []}',
    '{"prompt": 1, "editors": [], "suggest": "abc"}',
    '{"prompt": 1, "editors": [], "suggest": null}',
])
def test_malformed_shapes_are_no_answer(roster, text):
    assert read_choice(text, PROMPTS, roster.editors, 2) is None


def test_junk_inside_the_lists_is_dropped(roster):
    text = '{"prompt": 1, "editors": [["x"], {"a": 1}, 3, null, "glm-5.3"], "suggest": [["x"], {"a": 1}, null]}'
    choice = read_choice(text, PROMPTS, roster.editors, 2)
    assert ids(choice) == ["glm-5.3", roster.editors[1].id]
    assert choice.suggestions == ()


def test_fallback_takes_first_prompt_and_first_families(roster):
    choice = fallback_choice(PROMPTS, with_two_of_one_family(roster), 2)
    assert choice.prompt == PROMPTS[0]
    assert ids(choice) == ["gpt-oss-120b", "deepseek-v4.1-flash-1017"]
    assert choice.suggestions == ()
    assert choice.planned_by == "fallback"


def test_fallback_with_one_family_is_none(roster):
    assert fallback_choice(PROMPTS, with_two_of_one_family(roster)[:2], 4) is None
    assert fallback_choice((), roster.editors, 4) is None
