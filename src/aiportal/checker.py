"""The checker's fixed answer form and its parser."""

import json
from dataclasses import dataclass

CHECKER_FORM = (
    "Answer with exactly one JSON object and nothing else, in this form:\n"
    '{"verdict": "supported" | "unsupported", "unsupported_claims": ["..."]}\n'
    'Use "supported" with an empty list when the material supports every claim in the article. '
    'Otherwise use "unsupported" and list each unsupported claim as one string.'
)


@dataclass(frozen=True)
class Verdict:
    supported: bool
    unsupported_claims: tuple[str, ...]


def _verdict_objects(text: str) -> list[dict]:
    """Every JSON object in the text, nested ones included, that has a `verdict` key."""
    decoder = json.JSONDecoder()
    found: list[dict] = []
    start = text.find("{")
    while start != -1:
        try:
            value, end = decoder.raw_decode(text, start)
        except (ValueError, RecursionError):
            end = start + 1
        else:
            pending = [value]
            while pending:
                item = pending.pop()
                if isinstance(item, dict):
                    if "verdict" in item:
                        found.append(item)
                    pending.extend(item.values())
                elif isinstance(item, list):
                    pending.extend(item)
        start = text.find("{", end)
    return found


def parse_verdict(text: str | None) -> Verdict | None:
    """The one well-formed verdict in the text, or None for no verdict."""
    found = _verdict_objects(text or "")
    if len(found) != 1:
        return None
    verdict = found[0]["verdict"]
    claims = found[0].get("unsupported_claims")
    if not isinstance(claims, list) or not all(isinstance(claim, str) for claim in claims):
        return None
    if verdict == "supported" and not claims:
        return Verdict(True, ())
    if verdict == "unsupported" and claims:
        return Verdict(False, tuple(claims))
    return None
