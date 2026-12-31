import re
from datetime import time
from zoneinfo import ZoneInfo

import pytest
from conftest import FROZEN_ENV

from aiportal.newsroom_config import (
    ConfigError,
    Prompt,
    load_newsroom_config,
    load_prompts,
)
from aiportal.settings import load_settings

NUMBERS = (
    "matchup_size", "deadline_minutes", "retry_limit_minutes", "voting_hours",
    "vote_range_v4_bits", "answer_min_words",
    "answer_max_words", "answer_max_tokens", "answer_timeout_s", "chief_max_tokens", "chief_timeout_s",
    "max_calls_per_edition",
)
KEYS = ("timezone", "not_before", *NUMBERS, "chiefs")


# The bad files are made from this, not from the shipped one, which its owner may edit.
GOOD = """\
timezone = "Europe/Athens"
not_before = "06:00"
matchup_size = 4
deadline_minutes = 180
retry_limit_minutes = 15
voting_hours = 24
vote_range_v4_bits = 24
answer_min_words = 80
answer_max_words = 600
answer_max_tokens = 8000
answer_timeout_s = 180
chief_max_tokens = 6000
chief_timeout_s = 120
max_calls_per_edition = 16
chiefs = ["gpt-oss-120b", "nemotron-3-ultra-550b", "deepseek-v4.1-flash-1017"]
"""


def _set(key, value):
    """The good file with one line changed (`value` None drops the line),
    or with a line added for a key that is not one of the settings."""
    text = GOOD
    if key not in KEYS:
        return f"{text}\n{key} = {value}\n"
    line = "" if value is None else f"{key} = {value}"
    changed, count = re.subn(rf"(?m)^{key} = .*$", lambda _: line, text)
    assert count == 1
    return changed


def _refusal(tmp_path, roster, content):
    path = tmp_path / "newsroom.toml"
    path.write_bytes(content.encode() if isinstance(content, str) else content)
    with pytest.raises(ConfigError) as error:
        load_newsroom_config(path, roster)
    assert str(path) in str(error.value)
    return str(error.value).replace(str(path), "")


def test_shipped_files_load(shipped_roster):
    settings = load_settings({})
    assert load_newsroom_config(settings.newsroom_file, shipped_roster).vote_range_v4_bits == 24
    load_prompts(settings.prompts_file)


def test_the_shipped_voting_time_is_what_the_privacy_page_says(shipped_roster):
    # "It ends when the last of them closes, at most a day after your vote or skip."
    assert load_newsroom_config(load_settings({}).newsroom_file, shipped_roster).voting_hours <= 24


def test_shipped_settings_fit_the_shipped_roster(shipped_roster):
    settings = load_settings({})
    assert len(load_prompts(settings.prompts_file)) >= 2
    config = load_newsroom_config(settings.newsroom_file, shipped_roster)
    assert 2 <= config.matchup_size <= len(shipped_roster.editors)
    assert config.chiefs and set(config.chiefs) <= {e.id for e in shipped_roster.editors}


def test_every_setting_is_read(tmp_path, roster):
    path = tmp_path / "newsroom.toml"
    path.write_text(GOOD, encoding="utf-8")
    config = load_newsroom_config(path, roster)
    assert (config.timezone, config.not_before) == (ZoneInfo("Europe/Athens"), time(6, 0))
    assert tuple(getattr(config, key) for key in NUMBERS) == (4, 180, 15, 24, 24, 80, 600, 8000, 180, 6000, 120, 16)
    assert config.chiefs == ("gpt-oss-120b", "nemotron-3-ultra-550b", "deepseek-v4.1-flash-1017")


def test_the_frozen_file_sets_the_vote_range(roster):
    path = load_settings(FROZEN_ENV).newsroom_file
    assert load_newsroom_config(path, roster).vote_range_v4_bits == 24


@pytest.mark.parametrize("bits", [7, 33])
def test_a_vote_range_outside_8_to_32_is_refused(tmp_path, roster, bits):
    refusal = _refusal(tmp_path, roster, _set("vote_range_v4_bits", str(bits)))
    assert refusal == ": vote_range_v4_bits must be between 8 and 32"


@pytest.mark.parametrize("bits", [8, 32])
def test_the_ends_of_the_vote_range_are_accepted(tmp_path, roster, bits):
    path = tmp_path / "newsroom.toml"
    path.write_text(_set("vote_range_v4_bits", str(bits)), encoding="utf-8")
    assert load_newsroom_config(path, roster).vote_range_v4_bits == bits


def test_prompts_are_read_in_order(tmp_path):
    path = tmp_path / "prompts.toml"
    path.write_text(_prompt(id='"b"', text='"Second?"') + _prompt(id='"a"', text='"First?"'), encoding="utf-8")
    assert load_prompts(path) == (Prompt("b", "Second?"), Prompt("a", "First?"))


BAD_NEWSROOM = (
    [(f"missing-{key}", key, None) for key in KEYS]
    + [(f"bool-{key}", key, "true") for key in NUMBERS]
    + [(f"zero-{key}", key, "0") for key in NUMBERS]
    + [(f"text-{key}", key, '"5"') for key in NUMBERS]
    + [
        ("float", "voting_hours", "24.0"),
        ("negative", "voting_hours", "-1"),
        ("matchup-of-one", "matchup_size", "1"),
        ("min-equals-max", "answer_min_words", "600"),
        ("min-above-max", "answer_min_words", "601"),
        ("zone-unknown", "timezone", '"Nowhere/Zone"'),
        ("zone-empty", "timezone", '""'),
        ("zone-directory", "timezone", '"Europe"'),
        ("zone-path", "timezone", '"../x"'),
        ("zone-number", "timezone", "5"),
        ("time-hour-only", "not_before", '"06"'),
        ("time-seconds", "not_before", '"06:00:00"'),
        ("time-one-digit", "not_before", '"6:00"'),
        ("time-out-of-range", "not_before", '"24:00"'),
        ("time-newline", "not_before", '"06:00\\n"'),
        ("time-not-text", "not_before", "06:00:00"),
        ("chiefs-empty", "chiefs", "[]"),
        ("chiefs-repeat", "chiefs", '["gpt-oss-120b", "gpt-oss-120b"]'),
        ("chiefs-unknown", "chiefs", '["nobody"]'),
        ("chiefs-text", "chiefs", '"gpt-oss-120b"'),
        ("chiefs-number", "chiefs", "[1]"),
        ("chiefs-nested", "chiefs", "[[]]"),
        ("unknown-key", "surprise", "1"),
    ]
)


@pytest.mark.parametrize("key,value", [case[1:] for case in BAD_NEWSROOM], ids=[case[0] for case in BAD_NEWSROOM])
def test_bad_newsroom_file_names_its_key(tmp_path, roster, key, value):
    assert key in _refusal(tmp_path, roster, _set(key, value))


@pytest.mark.parametrize("content", ["timezone = ", b"\xff\xfe"], ids=["not-toml", "not-utf-8"])
def test_unreadable_newsroom_file_is_refused(tmp_path, roster, content):
    _refusal(tmp_path, roster, content)


def test_missing_newsroom_file_is_refused(tmp_path, roster):
    path = tmp_path / "absent.toml"
    with pytest.raises(ConfigError, match=re.escape(str(path))):
        load_newsroom_config(path, roster)


def test_bool_is_not_a_number(tmp_path, roster):
    assert "matchup_size" in _refusal(tmp_path, roster, _set("matchup_size", "true"))


def _prompt(id='"a-1"', text='"Why?"'):
    return "[[prompt]]\n" + (f"id = {id}\n" if id else "") + (f"text = {text}\n" if text else "")


def test_a_prompts_greek_is_optional(tmp_path):
    path = tmp_path / "prompts.toml"
    greek = _prompt(id='"b"') + f'text_el = "{"ω" * 500}"\n'
    path.write_text(_prompt() + greek, encoding="utf-8")
    assert load_prompts(path) == (Prompt("a-1", "Why?"), Prompt("b", "Why?", "ω" * 500))
    assert load_prompts(path)[0].text_el is None


@pytest.mark.parametrize(
    "value",
    ['""', '"  "', "5", '"a\\nb"', '"a\\u001b"', f'"{"ω" * 501}"'],
    ids=["empty", "blank", "number", "newline", "escape", "too-long"],
)
def test_a_bad_greek_of_a_prompt_is_refused(tmp_path, value):
    path = tmp_path / "prompts.toml"
    path.write_text(_prompt() + f"text_el = {value}\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="text_el"):
        load_prompts(path)


def test_a_text_of_500_characters_is_accepted(tmp_path):
    path = tmp_path / "prompts.toml"
    path.write_text(_prompt(text=f'"{"x" * 500}"'), encoding="utf-8")
    assert load_prompts(path) == (Prompt("a-1", "x" * 500),)


@pytest.mark.parametrize(
    "content",
    [
        None,
        "prompt = ",
        b"\xff\xfe",
        "",
        "prompt = []",
        'prompt = "x"',
        "prompt = [1]",
        _prompt(id=None),
        _prompt(text=None),
        _prompt(id='""'),
        _prompt(id='"  "'),
        _prompt(text='""'),
        _prompt(text='" \\n "'),
        _prompt(id="5"),
        _prompt(text="5"),
        _prompt() + _prompt(),
        _prompt(id='"Upper"'),
        _prompt(id='"a_b"'),
        _prompt(id='"a\\n"'),
        _prompt(text=f'"{"x" * 501}"'),
    ],
    ids=[
        "missing-file", "not-toml", "not-utf-8", "no-list", "empty-list", "not-a-list", "not-a-table",
        "no-id", "no-text", "empty-id", "blank-id", "empty-text", "blank-text", "id-number", "text-number",
        "repeated-id", "id-upper-case", "id-underscore", "id-newline", "text-too-long",
    ],
)
def test_bad_prompt_file_is_refused(tmp_path, content):
    path = tmp_path / "prompts.toml"
    if content is not None:
        path.write_bytes(content.encode() if isinstance(content, str) else content)
    with pytest.raises(ConfigError, match=re.escape(str(path))):
        load_prompts(path)


@pytest.mark.parametrize(
    ("content", "key"),
    [(_prompt() + 'note = "x"\n', "note"), (_prompt() + _prompt(id='"b"') + "weight = 2\n", "weight")],
)
def test_unknown_prompt_key_is_refused(tmp_path, content, key):
    path = tmp_path / "prompts.toml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ConfigError, match=key):
        load_prompts(path)


@pytest.mark.parametrize(
    ("content", "key"),
    [('title = "x"\n' + _prompt(), "title"), (_prompt() + "[[prompts]]\n", "prompts")],
)
def test_unknown_top_level_key_in_prompts_is_refused(tmp_path, content, key):
    path = tmp_path / "prompts.toml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ConfigError, match=f"{key} is not a known key"):
        load_prompts(path)
