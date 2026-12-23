"""Plain checks on an article. Its text is untrusted model output."""

import re
from collections.abc import Sequence
from difflib import SequenceMatcher

# A markdown target `](...)` also ends at `)`. Elsewhere a link stops before `](`, so
# one used as its own markdown text reads as two addresses.
_LINK = re.compile(
    r'(?<=\]\()https?://[^\s<>"`)]+|https?://(?:(?!\]\()[^\s<>"`])+',
    re.IGNORECASE,
)
_TRAILING = ".,;:)]!?\"'*_>}|`"
# Whole words only: "has an AI" is not "as an AI".
_REFUSAL = re.compile(r"(?<!\w)(?:i can't|i cannot|i'm sorry|i am sorry|i'm unable|i am unable|as an ai)(?!\w)")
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
    given = {link.removesuffix("/") for link in given_links}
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
