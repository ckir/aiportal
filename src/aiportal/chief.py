"""The editor-in-chief's brief and the reading of its choice."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from aiportal.checker import read_one_object
from aiportal.newsroom_config import Prompt
from aiportal.roster import Editor

_SUGGESTION_LIMIT = 500
_SUGGESTIONS_KEPT = 5


@dataclass(frozen=True)
class Choice:
    prompt: Prompt
    editors: tuple[Editor, ...]
    suggestions: tuple[str, ...]
    planned_by: str  # the chief's editor id, or "fallback"


def chief_messages(prompt: Prompt, on_duty: Sequence[Editor], size: int) -> list[dict[str, str]]:
    system = "You are the editor-in-chief of a newsroom where several writers answer the same prompt."
    user = "\n".join([
        "Prompt:",
        prompt.text,
        "",
        "Editors on duty:",
        *(f"- {editor.id} (family {editor.family})" for editor in on_duty),
        "",
        (
            f"Pick up to {size} editors of different families to answer this prompt. "
            "You may also suggest new prompts for later."
        ),
        "Use this form:",
        '{"editors": ["<id>", ...], "suggest": ["<new prompt>", ...]}',
        "Answer with exactly one JSON object and nothing else.",
    ])
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _one_per_family(editors: Iterable[Editor], size: int) -> tuple[Editor, ...]:
    """The first `size` of the editors, skipping any whose family is already taken."""
    taken: dict[str, Editor] = {}
    for editor in editors:
        taken.setdefault(editor.family, editor)
    return tuple(taken.values())[:size]


def read_choice(text: str | None, prompt: Prompt, eligible: Sequence[Editor], size: int) -> Choice | None:
    """The chief's choice, repaired to fit what was offered, else None. `planned_by` is left empty."""
    found = read_one_object(text)
    if found is None or found.keys() != {"editors", "suggest"}:
        return None
    named, suggest = found["editors"], found["suggest"]
    if not isinstance(named, list) or not isinstance(suggest, list):
        return None
    by_id = {editor.id: editor for editor in eligible}
    picked = [by_id[id] for id in named if isinstance(id, str) and id in by_id]
    # The eligible editors follow the picked ones, to fill the places still empty.
    editors = _one_per_family([*picked, *eligible], size)
    if len(editors) < 2:
        return None
    stripped = (item.strip() for item in suggest if isinstance(item, str))
    suggestions = [item[:_SUGGESTION_LIMIT] for item in stripped if item]
    return Choice(prompt, editors, tuple(suggestions[:_SUGGESTIONS_KEPT]), "")


def fallback_choice(prompt: Prompt, eligible: Sequence[Editor], size: int) -> Choice | None:
    """The choice made without a chief: the first eligible families."""
    editors = _one_per_family(eligible, size)
    if len(editors) < 2:
        return None
    return Choice(prompt, editors, (), "fallback")
