import json
from itertools import groupby
from pathlib import Path

import pytest

from aiportal.sentences import Sentence, split

_DATA = Path(__file__).parent / "data"
_RECORDED = json.loads((_DATA / "gateway_recorded.json").read_text(encoding="utf-8"))
TEXTS = (
    _RECORDED["answer"]["choices"][0]["message"]["content"],
    (_DATA / "about.txt").read_text(encoding="utf-8"),
    (_DATA / "privacy.txt").read_text(encoding="utf-8"),
    "He said “No.” Then he left",
    "Wait... what?! Yes",
    "no end mark",
    "1.5 is a number.",
    "  One.\r\n \r\n\n  Two, on\ta line.  And three!\n\n",
)


@pytest.mark.parametrize("text", TEXTS, ids=range(len(TEXTS)))
def test_the_sentences_of_a_paragraph_joined_give_it_back(text):
    paragraphs = [" ".join(part.split()) for part in text.replace("\r", "").split("\n")]
    # Parted by blank lines: the lines between two of them are one paragraph.
    expected = [" ".join(lines) for blank, lines in groupby(paragraphs, key=lambda line: not line) if not blank]
    sentences = split(text)
    joined = [" ".join(s.text for s in group) for _, group in groupby(sentences, key=lambda s: s.paragraph)]
    assert joined == expected
    assert sorted({s.paragraph for s in sentences}) == list(range(len(expected)))


@pytest.mark.parametrize(
    ("text", "sentences"),
    [
        ("He said “No.” Then he left", ["He said “No.”", "Then he left"]),
        ('(He said "No.") Then', ['(He said "No.")', "Then"]),
        ("Wait... what?! Yes", ["Wait...", "what?!", "Yes"]),
        ("no end mark", ["no end mark"]),
        ("1.5 is a number.", ["1.5 is a number."]),
    ],
)
def test_where_a_paragraph_is_cut(text, sentences):
    assert split(text) == tuple(Sentence(0, sentence) for sentence in sentences)


def test_a_line_break_inside_a_paragraph_does_not_cut():
    assert split("A line\nand  its end. Next\n \nLast") == (
        Sentence(0, "A line and its end."), Sentence(0, "Next"), Sentence(1, "Last"),
    )


@pytest.mark.parametrize("text", ["", " ", "\n\n \t\n"])
def test_blank_text_has_no_sentences(text):
    assert split(text) == ()
