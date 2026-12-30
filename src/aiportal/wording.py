"""The repository's Greek wording of prompts and interview titles, given to rows stored before it."""

import sqlite3
from collections.abc import Sequence

from aiportal.db import transaction
from aiportal.interview_config import InterviewConfig
from aiportal.newsroom_config import Prompt


def update(db: sqlite3.Connection, prompts: Sequence[Prompt], interview: InterviewConfig) -> list[str]:
    """One line per kind with the number of rows changed."""
    with transaction(db):
        # The English too: a prompt reworded since the matchup asked for something else.
        matchups = sum(
            db.execute(
                "UPDATE matchup SET prompt_text_el = ?"
                " WHERE prompt_id = ? AND prompt_text = ? AND prompt_text_el IS NOT ?",
                (prompt.text_el, prompt.id, prompt.text, prompt.text_el),
            ).rowcount
            for prompt in prompts
            if prompt.text_el is not None
        )
        interviews = sum(
            db.execute(
                "UPDATE interview SET group_title_el = ? WHERE group_id = ? AND group_title_el != ?",
                (group.title_el, group.id, group.title_el),
            ).rowcount
            for group in interview.groups
        )
    return [f"matchup prompts changed: {matchups}", f"interview group titles changed: {interviews}"]
