"""Plain checks on an article. Its text is untrusted model output."""

import re
from collections.abc import Sequence
from difflib import SequenceMatcher

# Stops before `](`, so a link used as its own markdown text reads as two addresses.
_LINK = re.compile(r"https?://(?:(?!\]\()[^\s<>`])+", re.IGNORECASE)
_TRAILING = ".,;:)]!?\"'"
_REFUSALS = ("i can't", "i cannot", "i'm sorry", "i am sorry", "i'm unable", "i am unable", "as an ai")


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
    opening = text[:200].lower()
    count = len(text.split())
    given = {link.removesuffix("/") for link in given_links}
    found = {link.removesuffix("/") for link in links_in(text)}
    failed = (
        ("not_finished", finish_reason != "stop"),
        ("refusal", any(phrase in opening for phrase in _REFUSALS)),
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
