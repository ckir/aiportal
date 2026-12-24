"""The checker's fixed answer form and its parser."""

import json
import re
from dataclasses import dataclass

CHECKER_FORM = (
    "Answer with exactly one JSON object and nothing else, in this form:\n"
    '{"verdict": "supported" | "unsupported", "unsupported_claims": ["..."]}\n'
    'Use "supported" with an empty list when the material supports every claim in the article. '
    'Otherwise use "unsupported" and list each unsupported claim as one string.'
)

# One code fence around the whole answer.
_FENCE = re.compile(r"```(?:json)?(.*)```", re.DOTALL)


@dataclass(frozen=True)
class Verdict:
    supported: bool
    unsupported_claims: tuple[str, ...]


def _no_repeated_key(pairs: list[tuple[str, object]]) -> dict:
    # Left alone, the last value wins and can overturn an earlier one.
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError("repeated key")
    return found


def read_one_object(text: str | None) -> dict | None:
    """The object when the answer is nothing but one JSON object with no repeated key, else None."""
    answer = (text or "").strip()
    if fenced := _FENCE.fullmatch(answer):
        answer = fenced[1]
    try:
        found = json.loads(answer, object_pairs_hook=_no_repeated_key)
    except (ValueError, RecursionError):
        return None
    return found if isinstance(found, dict) else None


def parse_verdict(text: str | None) -> Verdict | None:
    """The verdict when the answer is nothing but a well-formed one, else None."""
    found = read_one_object(text)
    if found is None or found.keys() != {"verdict", "unsupported_claims"}:
        return None
    verdict = found["verdict"]
    claims = found["unsupported_claims"]
    if not isinstance(claims, list) or not all(isinstance(claim, str) and claim.strip() for claim in claims):
        return None
    if verdict == "supported" and not claims:
        return Verdict(True, ())
    if verdict == "unsupported" and claims:
        return Verdict(False, tuple(claims))
    return None
