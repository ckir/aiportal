"""Plain checks on an article. Its text is untrusted model output."""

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


def links_in(text: str) -> list[str]:
    return list(dict.fromkeys(match.rstrip(_TRAILING) for match in _LINK.findall(text)))


def check_article(
    text: str,
    finish_reason: str | None,
    given_links: Sequence[str],
    *,
    min_words: int = 350,
    max_words: int = 900,
) -> list[str]:
    """Failure codes in a fixed order; an empty list means the article passes."""
    # One character more, so a word cut at the limit is not taken for a whole one.
    opening = text[: _OPENING + 1].lower().replace("\u2019", "'")
    refused = any(found.end() <= _OPENING for found in _REFUSAL.finditer(opening))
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
