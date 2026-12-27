"""The editor-in-chief's brief and the reading of its suggestions."""

from collections.abc import Sequence

from aiportal.checker import read_one_object
from aiportal.newsroom_config import Prompt

_SUGGESTION_LIMIT = 500
_SUGGESTIONS_KEPT = 5


def chief_messages(prompts: Sequence[Prompt]) -> list[dict[str, str]]:
    system = "You are the editor-in-chief of a newsroom where several writers answer the same prompt."
    user = "\n".join([
        "Prompts the newsroom already has:",
        *(f"- {prompt.text}" for prompt in prompts),
        "",
        f"Suggest up to {_SUGGESTIONS_KEPT} new prompts for later, each unlike those above.",
        "Use this form:",
        '{"suggest": ["<new prompt>", ...]}',
        "Answer with exactly one JSON object and nothing else.",
    ])
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def read_suggestions(text: str | None) -> tuple[str, ...]:
    """The prompts the chief suggested, cut to what is kept; none when its answer cannot be used."""
    found = read_one_object(text)
    if found is None or found.keys() != {"suggest"} or not isinstance(found["suggest"], list):
        return ()
    stripped = (item.strip() for item in found["suggest"] if isinstance(item, str))
    return tuple([item[:_SUGGESTION_LIMIT] for item in stripped if item][:_SUGGESTIONS_KEPT])
