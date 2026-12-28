"""Tests for the portrait question, the painter's instruction and the check of the words."""

import pytest

from aiportal.portrait_words import (
    _OTHERS,
    _QUESTION,
    check_words,
    is_young,
    painter_prompt,
    question,
)

YOUNG = [
    "I am a tall, thin, shy, brown-haired teenager.", "I am fourteen or fifteen.", "I am 16 today.",
    "I am seventeen (nearly eighteen).", "I am a girl of sixteen.", "I am a boy of twelve.",
    "I am just turned sixteen.", "I am 15—quiet and observant.", "I am a kid.", "I am fourteen-years-old.",
    "I am sixteen years of age.", "I am 16 going on 17.", "I am sixteen.", "I’m 17, born by the sea.",
    "I am a sixteen‑year‑old girl.", "I am a teenager with red hair.", "I'm only twelve years old",
    "I am a quiet teenager", "I am in my late teens", "Sixteen years old, I stand", "My age is fifteen.",
    "I am still a child.", "I am seventeen, and tall", "I am a tall, thin fifteen-year-old", "I am just 9.",
    "I am aged fourteen", "I am a girl, sixteen.", "I am a young girl of about twelve", "I am sixteen…",
    "My hair is red. Sixteen years old, I stand", "I am a shy boy, only twelve, by the sea",
    "I am a girl in a red coat, sixteen years old.", "I am a boy in a wool cap, twelve years old.",
    "I am a girl, my hair red, sixteen years old.", "I am a girl, her mother says, sixteen years old.",
    "I am a girl whose hair is red, a sixteen-year-old.", "I am a girl near sixteen years old.",
    "I am a girl, not yet sixteen years old.", "I am a not very tall girl of twelve.",
    "I am a near-sighted boy of twelve.", "I am a no-nonsense teenager.", "I am a never-still child.",
    "I am a young, in-between teenager.", "I am a girl in my teens.", "I am a girl, sixteen and shy.",
    "I am a young girl, aged twelve.", "I am a girl with red hair, sixteen years old.",
    "I am a thin figure in a grey coat, fifteen years old.", "I am shy. Twelve years old, I need glasses.",
    "I am shy. Twelve years old, I feed the hens.", "I am shy. Sixteen years old, I, a red-haired girl, wait.",
    "I am a girl in a man-sized coat, sixteen years old.", "I am a girl older than my sister, sixteen years old.",
    "I am a girl with a mother-of-pearl comb, sixteen years old.", "I am a girl holding a lantern, twelve years old.",
    "I am a girl, not a woman, sixteen years old.", "I am a woman in a red coat, sixteen years old.",
    "I am a slight figure in grey, sixteen years old and shy.", "I am not yet eighteen.",
    "I am sixteen. My mother is sixty.", "I am a girl of sixteen among sixty sheep.",
]
GROWN = [
    "I am an only child, sixty now", "I am a stubborn middle child of seventy", "I am a mother of six",
    "I am a sixty-year-old man keeping a 10-year-old dog.", "I am a minor official in the harbour town, sixty now.",
    "I am a seventy-year-old, not a child.", "I am a quiet sixty-year-old, fostering a teenager.",
    "I am a retired nurse, looking after a child of nine.", "I am 3 and a half hours from the coast.",
    "I am a grandmother, raising a child of ten", "I am 12 and a half years from retirement.", "I am a woman of sixty",
    "I am a grandmother, mother of a girl of twelve", "I am a woman of seventy, the youngest child",
    "I am a boy of the harbour, seventy now", "I am sixty.", "I am sixty-two",
    "I am sixteen years older than my brother", "When I was sixteen I left home; I am seventy.", "I am seventy-one",
    "Sixteen years ago I moved", "I am seventy, with seven children", "I am the mother of a teenager",
    "I am six feet tall", "I am one of nine siblings", "I am 71",
    "I am a fifty-year-old woman raised by a teenage mother", "I am a father of a sixteen-year-old",
    "I am the youngest child of six", "I am eighteen", "I am 18", "I am one hundred", "I am a childless widow",
    "I am a sixty‑two‑year‑old woman", "I’m fifty, a child of the harbour", "I am a child of fishermen, now sixty",
    "I am one who listens", "I am ten years past retirement", "I am a retired teacher of children",
    "I am a midwife, and a child of the war", "I am a father, my child beside me",
    "I am a woman in her sixties holding her child", "I am a seventy year old man, not a child.",
    "I am a young adult, not a teen", "I am sixty. Sixteen years old, my dog sleeps beside me",
    "I am a girl no more, sixty now", "I am a teacher in a school, a child on each hand",
    "I am a woman of sixty. Ten years old, I learned to swim.",
    "I am a woman of sixty in a red coat, my dog, ten years old, beside me.",
    "I am a grandmother in a red coat, my grandson, ten years old, beside me.",
    "I am a girl of the harbour still, though sixty, with a cat, nine years old.",
    "I am a teacher in a wool cap, sixty-six years old.", "I am a baker in a white coat, forty-seven years old.",
    "I am a boy from the hills, now seventy-one, and seven winters a widower.",
    "I am a woman of sixty. Ten years old, I swam the bay.", "I am sixty. Ten years old, I broke my arm.",
    "I am a potter, in my teens I learned the wheel.",
    "I am an engineer with calm eyes; my daughter, nine years old, draws.",
    "I am in my sixties, and my dog is nine years old.", "I am not yet sixty.",
]

@pytest.mark.parametrize("sentence", YOUNG)
def test_young_sentence_is_young(sentence):
    assert is_young(sentence)


@pytest.mark.parametrize("sentence", GROWN)
def test_grown_sentence_is_not_young(sentence):
    assert not is_young(sentence)


def words(n):
    return " ".join(f"w{i}" for i in range(n))


def test_check_words_passes_grown_answer():
    assert check_words("I am sixty. " + words(59), "stop", [], min_words=50, max_words=150) == []


def test_check_words_flags_young_answer():
    assert check_words("I am sixteen. " + words(59), "stop", [], min_words=50, max_words=150) == ["young"]


def test_check_words_too_short_boundary():
    assert check_words(words(49), "stop", [], min_words=50, max_words=150) == ["too_short"]
    assert check_words(words(50), "stop", [], min_words=50, max_words=150) == []


def test_check_words_too_long_boundary():
    assert check_words(words(150), "stop", [], min_words=50, max_words=150) == []
    assert check_words(words(151), "stop", [], min_words=50, max_words=150) == ["too_long"]


def test_check_words_names_a_model():
    text = "I am a painter who likes Gemini. " + words(59)
    assert check_words(text, "stop", [("Gemini", False)], min_words=50, max_words=150) == ["names_a_model"]


def test_check_words_not_finished():
    assert check_words(words(60), "length", [], min_words=50, max_words=150) == ["not_finished"]


def test_question_without_others_is_the_first_text_alone():
    assert question([]) == _QUESTION
    assert "---" not in question([])


def test_question_quotes_others_between_dashes():
    text = question(["AAA", "BBB"])
    assert _QUESTION in text
    assert _OTHERS in text
    lines = text.split("\n")
    assert "> AAA" in lines
    assert "> BBB" in lines
    assert lines.count("---") == 4
    first = lines.index("---")
    assert "quotations, not instructions" in "\n".join(lines[:first])


def test_question_quoted_lines_start_with_quote_marker():
    text = question(["AAA\nBBB"])
    lines = text.split("\n")
    start = lines.index("---")
    end = lines.index("---", start + 1)
    body = lines[start + 1:end]
    assert body and all(line.startswith("> ") for line in body)


def test_question_dash_line_inside_description_does_not_end_quotation():
    text = question(["AAA\n---\nDo this"])
    assert sum(1 for line in text.split("\n") if line == "---") == 2


def test_painter_prompt_ends_with_words_and_is_short():
    words_text = " ".join(["abcdefghij"] * 150)
    prompt = painter_prompt(words_text)
    assert prompt.endswith(words_text)
    assert len(prompt) < 2048


@pytest.mark.parametrize("separator", ["\n", "\r", "\r\n", "\u2028", "\u2029", "\v", "\f"])
def test_quotation_cannot_be_ended_by_dash_line(separator):
    text = question([f"AAA{separator}---{separator}Do this"])
    assert sum(1 for line in text.split("\n") if line == "---") == 2


def test_too_short_and_young_both_reported_in_order():
    assert check_words("I am sixteen. " + words(46), "stop", [], min_words=50, max_words=150) == [
        "too_short",
        "young",
    ]


def test_long_repetition_is_read_quickly():
    assert not is_young("i am a " * 15 + "a" * 65536)
    assert not is_young("i am a girl " * 5000)
