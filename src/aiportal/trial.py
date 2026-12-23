"""The one-off S0 article and checker trial."""

import re

from aiportal.gateway import Attempt, GatewayClient

# A blank line, or several.
_BREAK = re.compile(r"\n(?:[^\S\n]*\n)+")


class BudgetSpent(Exception):
    """The next call would exceed the call budget."""


class Budget:
    def __init__(self, client: GatewayClient, limit: int) -> None:
        self._client = client
        self.limit = limit
        self.used = 0

    def complete(
        self,
        model_id: str,
        messages: list[dict[str, str]],
        *,
        purpose: str,
        max_tokens: int,
        timeout_s: float,
    ) -> Attempt:
        if self.used >= self.limit:
            raise BudgetSpent(f"the budget of {self.limit} calls is spent")
        # Counted before sending: a call that raises may still have gone out.
        self.used += 1
        return self._client.complete(
            model_id, messages, purpose=purpose, max_tokens=max_tokens, timeout_s=timeout_s
        )


def plant(article: str, sentence: str) -> str:
    """Put the sentence, as its own paragraph, after the first real paragraph."""
    starts = [0, *(found.end() for found in _BREAK.finditer(article))]
    ends = [*(found.start() for found in _BREAK.finditer(article)), len(article)]
    for start, end in zip(starts, ends):
        paragraph = article[start:end].strip()
        if len(paragraph.split()) >= 40 and not paragraph.startswith("#"):
            return f"{article[:end].rstrip()}\n\n{sentence}{article[end:]}"
    return f"{article.rstrip()}\n\n{sentence}"


def cut_material(text: str, limit: int = 12_000) -> str:
    """Cut at the last blank line before the limit, else the last whitespace, else hard."""
    if len(text) <= limit:
        return text
    head = text[:limit]
    for pattern in (_BREAK, re.compile(r"\s")):
        cuts = [found.start() for found in pattern.finditer(head)]
        if cuts and (kept := head[: cuts[-1]].rstrip()):
            return kept
    return head
