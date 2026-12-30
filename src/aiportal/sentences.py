"""The one way a text is cut into sentences: a translation and a painting count the same ones."""

import re
from dataclasses import dataclass

_BLANK_LINES = re.compile(r"\n\s*\n")
# Up to an end mark, with what closes after it, before a blank or the end; else the rest of the paragraph.
_SENTENCE = re.compile(r"""\S.*?[.!?]+["”’)]*(?=\s|$)|\S.*$""")


@dataclass(frozen=True)
class Sentence:
    paragraph: int  # from 0
    text: str


def split(text: str) -> tuple[Sentence, ...]:
    """The sentences in order. Paragraphs are parted by blank lines; white space inside one is joined."""
    paragraphs = [" ".join(part.split()) for part in _BLANK_LINES.split(text)]
    return tuple(
        Sentence(number, sentence)
        for number, paragraph in enumerate(filter(None, paragraphs))
        for sentence in _SENTENCE.findall(paragraph)
    )
