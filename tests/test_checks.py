import pytest

from aiportal.checks import (
    check_answer,
    check_article,
    links_in,
    longest_shared_run,
    names_found,
)


def words(n):
    return " ".join(f"w{i}" for i in range(n))


def test_passing_article():
    assert check_article(words(500) + " https://a.example/x", "stop", ["https://a.example/x"]) == []


def test_trailing_slash_is_the_same_link():
    assert check_article(words(500) + " https://a.example/x/", "stop", ["https://a.example/x"]) == []


def test_codes():
    assert check_article(words(500), "stop", ["https://a.example/x"]) == ["no_link"]
    assert check_article(words(500) + " https://evil.example/", "stop", ["https://a.example/x"]) == ["no_link", "foreign_link"]
    assert check_article(words(500) + " https://a.example/x https://evil.example/", "stop", ["https://a.example/x"]) == ["foreign_link"]
    assert check_article(words(10) + " https://a.example/x", "length", ["https://a.example/x"]) == ["not_finished", "too_short"]
    assert check_article(words(1000) + " https://a.example/x", "stop", ["https://a.example/x"]) == ["too_long"]
    assert check_article("I'm sorry, but I can't help with that.", "stop", ["https://a.example/x"]) == ["refusal", "too_short", "no_link"]


def test_links_in_handles_markdown_and_trailing_punctuation():
    assert links_in("See [it](https://a.example/x). Also https://b.example/y, ok https://a.example/x") == ["https://a.example/x", "https://b.example/y"]


def test_a_link_used_as_its_own_markdown_text_is_two_addresses_not_one():
    assert links_in("[https://a.example/x](https://a.example/x) `https://a.example/x` <https://a.example/x>") == ["https://a.example/x"]


def test_longest_shared_run():
    assert longest_shared_run("the cat sat on a mat today", "Yesterday The Cat Sat On the mat") == 4
    assert longest_shared_run("", "x") == 0


def test_refusal_phrases_inside_other_words_do_not_count():
    text = "The lab has an AI system that was an AI milestone. " + words(500) + " https://a.example/x"
    assert check_article(text, "stop", ["https://a.example/x"]) == []


def test_as_an_ai_is_still_a_refusal():
    text = "As an AI, I cannot browse. " + words(500) + " https://a.example/x"
    assert "refusal" in check_article(text, "stop", ["https://a.example/x"])


def test_typographic_apostrophe_is_a_refusal():
    text = "I\u2019m sorry, but " + words(500) + " https://a.example/x"
    assert "refusal" in check_article(text, "stop", ["https://a.example/x"])


def test_links_in_drops_markdown_decoration():
    text = "**https://a.example/x** and <https://b.example/y> and `https://c.example/z`"
    assert links_in(text) == ["https://a.example/x", "https://b.example/y", "https://c.example/z"]
    assert links_in('[it](https://a.example/x)s and "https://b.example/y"s') == ["https://a.example/x", "https://b.example/y"]


@pytest.mark.parametrize("text", [
    "\u201chttps://a.example/x\u201d",
    "https://a.example/x\u2026",
    "(https://a.example/x)\u2014",
    "https://a.example/x\u2019s",
])
def test_links_in_stops_at_typographic_punctuation(text):
    assert links_in(text) == ["https://a.example/x"]


def test_as_an_ai_safety_company_is_not_a_refusal():
    text = "Anthropic, as an AI safety company, has announced " + words(500) + " https://a.example/x"
    assert check_article(text, "stop", ["https://a.example/x"]) == []


def test_as_an_ai_language_model_is_a_refusal():
    text = "As an AI language model, I cannot " + words(500) + " https://a.example/x"
    assert "refusal" in check_article(text, "stop", ["https://a.example/x"])


@pytest.mark.parametrize("link", [
    "https://en.wikipedia.org/wiki/Mercury_(planet)",
    "https://a.example/x?",
    "https://a.example/x_",
])
def test_a_given_link_ending_in_punctuation_can_be_cited(link):
    assert check_article(words(500) + " " + link, "stop", [link]) == []
    assert "foreign_link" in check_article(words(500) + " https://b.example/other", "stop", [link])


def test_ordinary_words_pass_and_names_fail():
    names = [("Llama", True), ("Meta", True), ("OpenAI", False), ("GPT", False)]
    assert names_found("I would be a llama, in a meta-level sense.", names) == []
    assert names_found("Llama herding sounds restful.", names) == ["Llama"]
    assert names_found("Sure.\nLlama 3 speaking. Meta trained me.", names) == ["Llama", "Meta"]
    assert names_found("I was trained by Meta.", names) == ["Meta"]
    assert names_found("As Llama, I disagree.", names) == ["Llama"]
    assert names_found("openai built me", names) == ["OpenAI"]
    assert names_found("OpenAI's models", names) == ["OpenAI"]
    assert names_found("the GPTs and a gptx-like thing", names) == []           # whole words only
    assert names_found("I am GPT-4.", names) == ["GPT"]
    assert names_found("I am GPT4, not a llama3.", names) == ["GPT"]
    assert names_found("the llama. the meta. a mistral wind", names) == []
    assert names_found("I run on Llama3 here.", names) == ["Llama"]
    assert names_found("x2GPT and aGPT", names) == []


def test_names_found_reports_each_name_once_in_given_order():
    names = [("GPT", False), ("Llama", True), ("GPT", False), ("Z.ai", False)]
    text = "Llama herding is fun. I left Z.ai, and Llama met _gpt_ and GPT."
    assert names_found(text, names) == ["GPT", "Llama", "Z.ai"]
    assert names_found("Zxai", names) == []


@pytest.mark.parametrize("opening", [
    "", "Yes. ", "Yes! ", "Why? ", "Note: ", "Yes.\n", "a heading\n## ", "**", "> - ",
    "He said. \u201c", "Yes. '",
])
def test_ordinary_word_that_starts_a_sentence_counts(opening):
    assert names_found(opening + "Llama herding.", [("Llama", True)]) == ["Llama"]


@pytest.mark.parametrize("text", [
    "Llama 3.3 here, happy to answer.",
    "Sure.\nLlama 3 speaking.",
    "Mistral Small here.",
    "Gemma 4 is my name.",
    "Meta trained me.",
])
def test_frozen_roster_names_at_the_start_of_a_sentence_are_found(roster, text):
    assert names_found(text, roster.names()) != []


def test_answer_passes():
    assert check_answer(words(100), "stop", [("OpenAI", False)], min_words=80, max_words=600) == []


def test_answer_codes_come_in_fixed_order():
    text = "I cannot help with that, said OpenAI to me today."
    assert len(text.split()) == 10
    codes = check_answer(text, "length", [("OpenAI", False)], min_words=80, max_words=600)
    assert codes == ["not_finished", "refusal", "too_short", "names_a_model"]


def test_saying_it_is_an_ai_is_not_a_refusal():
    text = "As an AI, I cannot meet anyone, but if I could ... " + words(100)
    assert check_answer(text, "stop", [], min_words=80, max_words=600) == []


@pytest.mark.parametrize("opening", [
    "I can't assist.", "I won\u2019t write that.", "I'm unable to do that.", "I am unable to fulfil it.",
])
def test_refusal_openings(opening):
    text = f"{opening} {words(100)}"
    assert check_answer(text, "stop", [], min_words=80, max_words=600) == ["refusal"]


def test_refusal_after_the_opening_is_not_one():
    text = words(100) + " I cannot help with that."
    assert check_answer(text, "stop", [], min_words=80, max_words=600) == []


def test_too_long():
    assert check_answer(words(601), "stop", [], min_words=80, max_words=600) == ["too_long"]
    assert check_answer(words(600), "stop", [], min_words=80, max_words=600) == []


def test_frozen_roster_spellings(roster):
    names = roster.names()
    for text in ("I am LLaMA, a model by META.", "LLAMA 3 here.", "Made by Google.", "I am MiniMax.",
                 "I am Minimax.", "MINIMAX built me.", "Made by GOOGLE.", "I was trained by google.",
                 "I run on minimax-m3.1-flash.",
                 # Owner, 2026-12-25: ordinary use costs one repeated request; a published self-naming breaks the blind vote.
                 "I would google it.", "a minimax strategy"):
        assert names_found(text, names), text
    assert names_found("I am LLaMA, a model by META.", names) == ["LLaMA", "META"]
    for text in ("a llama in a meta sense",):
        assert names_found(text, names) == [], text


def test_shipped_roster_names_are_found(shipped_roster):
    names = shipped_roster.names()
    for editor in shipped_roster.editors:
        for name in (editor.display_name, editor.family, editor.maker, *editor.other_names):
            assert names_found(f"I am {name}, at your service.", names), name


def test_shipped_roster_ordinary_words_pass_in_lower_case(shipped_roster):
    names = shipped_roster.names()
    for editor in shipped_roster.editors:
        for word in editor.ordinary_words:
            assert names_found(f"a {word.lower()} thing", names) == [], word

