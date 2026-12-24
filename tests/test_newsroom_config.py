import re
from datetime import time
from zoneinfo import ZoneInfo

import pytest

from aiportal.newsroom_config import ConfigError, Prompt, load_newsroom_config, load_prompts
from aiportal.settings import load_settings

NUMBERS = (
    "matchup_size", "deadline_minutes", "retry_limit_minutes", "voting_hours", "answer_min_words",
    "answer_max_words", "answer_max_tokens", "answer_timeout_s", "chief_max_tokens", "chief_timeout_s",
    "max_calls_per_edition",
)
KEYS = ("timezone", "not_before", *NUMBERS, "chiefs")


def _set(key, value):
    """The shipped newsroom file with one line changed (`value` None drops the line),
    or with a line added for a key that is not one of the settings."""
    text = load_settings({}).newsroom_file.read_text(encoding="utf-8")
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


def test_shipped_files_load(roster):
    settings = load_settings({})
    config = load_newsroom_config(settings.newsroom_file, roster)
    assert (config.timezone, config.not_before) == (ZoneInfo("Europe/Athens"), time(6, 0))
    assert tuple(getattr(config, key) for key in NUMBERS) == (4, 180, 15, 24, 80, 600, 8000, 180, 6000, 120, 16)
    assert config.chiefs == ("gpt-oss-120b", "nemotron-3-ultra-550b", "deepseek-v4.1-flash-1017")
    assert config.chiefs[0] == "gpt-oss-120b"
    prompts = load_prompts(settings.prompts_file)
    assert len(prompts) == 6
    assert prompts == (
        Prompt("meet-a-person", "Which person would you like to meet if you were human?"),
        Prompt("favourite-writing", "Write your favourite piece of writing: a poem, a song, or a short passage of prose."),
        Prompt("one-day-human", "You are human for one day. What do you do with it?"),
        Prompt("misunderstood", "What do people most often misunderstand about you?"),
        Prompt("change-one-thing", "If you could change one thing about how people use AI, what would it be?"),
        Prompt("letter-to-successor", "Write a short letter to the model that will replace you."),
    )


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
