"""Plain checks on an article or a prompt answer. Both are untrusted model output."""

import re
from collections.abc import Sequence
from difflib import SequenceMatcher

# A markdown target `](...)` also ends at `)`. Elsewhere a link stops before `](`, so
# one used as its own markdown text reads as two addresses.
# Curly quotes, ellipsis, dashes and the closing guillemet follow a link in prose.
_TYPOGRAPHIC = "\u201d\u201c\u2019\u2018\u2026\u2014\u2013\u00bb"
_LINK = re.compile(
    rf'(?<=\]\()https?://[^\s<>"`){_TYPOGRAPHIC}]+|https?://(?:(?!\]\()[^\s<>"`{_TYPOGRAPHIC}])+',
    re.IGNORECASE,
)
_TRAILING = ".,;:)]!?\"'*_>}|`" + _TYPOGRAPHIC
# Whole words only: "has an AI" is not "as an AI".
# "as an AI safety company" is news copy, so "as an ai" counts only as self-description.
_REFUSAL = re.compile(
    r"(?<!\w)(?:i can't|i cannot|i'm sorry|i am sorry|i'm unable|i am unable"
    r"|as an ai language model|as an ai assistant|as an ai model|as an ai, i)(?!\w)"
)
_OPENING = 200
# Narrower than for an article: an answer may well start "As an AI, I cannot meet anyone".
_ANSWER_REFUSAL = re.compile(
    r"(?<!\w)(?:i can't|i cannot|i won't|i'm unable to|i am unable to)\s+"
    r"(?:help|assist|comply|answer|write|do that|fulfil|fulfill|respond|provide)(?!\w)"
)
# What may stand between the end of a sentence and its first word. Not the line break.
_BEFORE_FIRST_WORD = " \"'\u201c\u201d\u2018\u2019*_#>-"
_SENTENCE_END = (".", "!", "?", ":", "\n", "\r")


def links_in(text: str) -> list[str]:
    return list(dict.fromkeys(match.rstrip(_TRAILING) for match in _LINK.findall(text)))


def _opens_with(pattern: re.Pattern[str], text: str) -> bool:
    """True when the pattern lies within the first characters of the text."""
    # One character more, so a word cut at the limit is not taken for a whole one.
    opening = text[: _OPENING + 1].lower().replace("\u2019", "'")
    return any(found.end() <= _OPENING for found in pattern.finditer(opening))


def _starts_sentence(text: str, start: int) -> bool:
    before = text[:start].rstrip(_BEFORE_FIRST_WORD)
    return not before or before.endswith(_SENTENCE_END)


def names_found(text: str, names: Sequence[tuple[str, bool]]) -> list[str]:
    """The names that occur in the text as whole words, in the order given, each once.

    An ordinary word counts only in its own capitalisation and inside a sentence.
    """
    found: dict[str, None] = {}
    for name, ordinary in names:
        # [^\W_] is a letter or a digit, [^\W\d_] a letter: an underscore does not join a word,
        # and a digit straight after a name is its version number.
        pattern = re.compile(
            rf"(?<![^\W_]){re.escape(name)}(?![^\W\d_])", 0 if ordinary else re.IGNORECASE
        )
        if any(not (ordinary and _starts_sentence(text, match.start())) for match in pattern.finditer(text)):
            found[name] = None
    return list(found)


def check_answer(
    text: str,
    finish_reason: str | None,
    names: Sequence[tuple[str, bool]],
    *,
    min_words: int,
    max_words: int,
) -> list[str]:
    """Failure codes in a fixed order; an empty list means the answer passes."""
    count = len(text.split())
    failed = (
        ("not_finished", finish_reason != "stop"),
        ("refusal", _opens_with(_ANSWER_REFUSAL, text)),
        ("too_short", count < min_words),
        ("too_long", count > max_words),
        ("names_a_model", bool(names_found(text, names))),
    )
    return [code for code, is_failed in failed if is_failed]


def check_article(
    text: str,
    finish_reason: str | None,
    given_links: Sequence[str],
    *,
    min_words: int = 350,
    max_words: int = 900,
) -> list[str]:
    """Failure codes in a fixed order; an empty list means the article passes."""
    refused = _opens_with(_REFUSAL, text)
    count = len(text.split())
    # Stripped as found links are, or a link that ends in punctuation could never match.
    given = {link.rstrip(_TRAILING).removesuffix("/") for link in given_links}
    found = {link.removesuffix("/") for link in links_in(text)}
    failed = (
        ("not_finished", finish_reason != "stop"),
        ("refusal", refused),
        ("too_short", count < min_words),
        ("too_long", count > max_words),
        ("no_link", not found & given),
        ("foreign_link", bool(found - given)),
    )
    return [code for code, is_failed in failed if is_failed]


def longest_shared_run(text: str, source: str) -> int:
    """Length in words of the longest run of consecutive words found in both."""
    ours, theirs = text.lower().split(), source.lower().split()
    return SequenceMatcher(None, ours, theirs, autojunk=False).find_longest_match().size
