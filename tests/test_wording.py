import pytest
from frontdesk_data import add_interview, add_matchup

from aiportal import wording
from aiportal.interview_config import load_interview_config
from aiportal.newsroom_config import Prompt, load_prompts
from aiportal.settings import load_settings


@pytest.fixture
def interview():
    return load_interview_config(load_settings({}).interview_file)


def _column(db, table, column):
    return [row[0] for row in db.execute(f"SELECT {column} FROM {table} ORDER BY id")]


def test_every_shipped_prompt_and_group_has_its_greek(interview):
    for prompt in load_prompts(load_settings({}).prompts_file):
        assert prompt.text_el is not None and prompt.text_el.endswith((";", ".")), prompt.id
    for group in interview.groups:
        assert group.title_el != group.title_el.upper(), group.id


def test_older_rows_are_given_the_repositorys_greek(db, interview):
    prompts = (Prompt("a-prompt", "What would you change?", "Τι θα άλλαζες;"), Prompt("b", "No Greek?"))
    add_matchup(db)
    add_matchup(db, prompt="What would you have changed?")  # not the bank's English
    add_interview(db)
    add_interview(db, group_id="gone", group_title_el="ΠΑΛΙΟ")  # a group the settings no longer hold

    assert wording.update(db, prompts, interview) == [
        "matchup prompts changed: 1",
        "interview group titles changed: 1",
    ]
    assert _column(db, "matchup", "prompt_text_el") == ["Τι θα άλλαζες;", None]
    assert _column(db, "interview", "group_title_el") == [interview.groups[0].title_el, "ΠΑΛΙΟ"]

    assert wording.update(db, prompts, interview) == [
        "matchup prompts changed: 0",
        "interview group titles changed: 0",
    ]
    assert not db.in_transaction


def test_a_row_of_another_prompt_id_keeps_its_null(db, interview):
    add_matchup(db)
    wording.update(db, (Prompt("other", "What would you change?", "Τι;"),), interview)
    assert _column(db, "matchup", "prompt_text_el") == [None]


def test_a_prompt_without_greek_takes_none_away(db, interview):
    add_matchup(db)
    wording.update(db, (Prompt("a-prompt", "What would you change?", "Τι;"),), interview)
    wording.update(db, (Prompt("a-prompt", "What would you change?"),), interview)
    assert _column(db, "matchup", "prompt_text_el") == ["Τι;"]
