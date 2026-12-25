import traceback
from pathlib import Path

import pytest

from aiportal.settings import SettingsError, load_settings, read_gateway_key


def test_defaults():
    s = load_settings({})
    assert s.gateway_url == "http://127.0.0.1:31415"
    assert s.gateway_key_file == Path.home() / ".config/aiportal/gateway.key"
    assert s.data_dir == Path.home() / ".local/share/aiportal"
    assert s.roster_file.name == "roster.toml" and s.roster_file.parent.name == "config" and s.roster_file.is_absolute()

def test_environment_overrides_and_expands_home():
    s = load_settings({"AIPORTAL_GATEWAY_URL": "http://h:1", "AIPORTAL_GATEWAY_KEY_FILE": "~/k",
                       "AIPORTAL_DATA_DIR": "~/d", "AIPORTAL_ROSTER_FILE": "~/r.toml"})
    assert (s.gateway_url, s.gateway_key_file, s.data_dir, s.roster_file) == ("http://h:1", Path.home() / "k", Path.home() / "d", Path.home() / "r.toml")

def test_key_newline_is_stripped(tmp_path):
    f = tmp_path / "k"; f.write_text("freellmapi-abc\n"); f.chmod(0o600)
    assert read_gateway_key(f) == "freellmapi-abc"

@pytest.mark.parametrize("setup", ["missing", "empty", "blank", "group_readable", "other_readable"])
def test_bad_key_file_names_path_not_content(tmp_path, setup):
    f = tmp_path / "k"
    if setup == "empty": f.write_text(""); f.chmod(0o600)
    if setup == "blank": f.write_text(" \n"); f.chmod(0o600)
    if setup == "group_readable": f.write_text("freellmapi-SECRET"); f.chmod(0o640)
    if setup == "other_readable": f.write_text("freellmapi-SECRET"); f.chmod(0o604)
    with pytest.raises(SettingsError) as e: read_gateway_key(f)
    assert str(f) in str(e.value) and "SECRET" not in str(e.value)

@pytest.mark.parametrize("content", [
    b"freellmapi-Zq7\xff\xfeWv9",
    b"freellmapi-Zq7\nWv9",
    "freellmapi-Zq7\u03baWv9".encode(),
    b"freellmapi-Zq7 Wv9",
    b"freellmapi-Zq7\x00Wv9",
    b"freellmapi-Zq7\x7fWv9",
], ids=["not-utf-8", "inner-newline", "non-ascii", "inner-space", "nul", "delete"])
def test_unusable_key_is_refused_without_quoting_it(tmp_path, content):
    f = tmp_path / "k"; f.write_bytes(content); f.chmod(0o600)
    with pytest.raises(SettingsError) as e: read_gateway_key(f)
    message = str(e.value)
    assert str(f) in message
    assert not any(part in message for part in ("freellmapi-Zq7", "Wv9", "\\xff", "\u03ba"))


def test_an_undecodable_key_does_not_travel_with_the_error(tmp_path):
    f = tmp_path / "k"; f.write_bytes(b"freellmapi-Zq7\xff\xfeWv9"); f.chmod(0o600)
    with pytest.raises(SettingsError) as e: read_gateway_key(f)
    error = e.value
    assert error.__context__ is None and error.__cause__ is None
    shown = "".join(traceback.format_exception(error)) + repr(error)
    assert "Zq7" not in shown and "Wv9" not in shown


def test_an_unreadable_key_path_leaves_no_context(tmp_path):
    f = tmp_path / "k"; f.mkdir(); f.chmod(0o700)
    with pytest.raises(SettingsError) as e: read_gateway_key(f)
    assert "cannot read" in str(e.value)
    assert e.value.__context__ is None and e.value.__cause__ is None


@pytest.mark.parametrize("value", ["", "  "], ids=["empty", "blank"])
@pytest.mark.parametrize(
    "name",
    [
        "AIPORTAL_GATEWAY_URL",
        "AIPORTAL_GATEWAY_KEY_FILE",
        "AIPORTAL_DATA_DIR",
        "AIPORTAL_ROSTER_FILE",
        "AIPORTAL_DB_FILE",
        "AIPORTAL_NEWSROOM_FILE",
        "AIPORTAL_PROMPTS_FILE",
        "AIPORTAL_FRONTDESK_FILE",
        "AIPORTAL_COOKIE_SECRET_FILE",
    ],
)
def test_an_empty_variable_is_unset(name, value):
    assert load_settings({name: value}) == load_settings({})


def test_db_file_default_follows_data_dir():
    assert load_settings({"AIPORTAL_DATA_DIR": "/x"}).db_file == Path("/x/aiportal.db")


def test_db_file_can_be_set():
    s = load_settings({"AIPORTAL_DATA_DIR": "/x", "AIPORTAL_DB_FILE": "~/b.db"})
    assert s.db_file == Path.home() / "b.db"


@pytest.mark.parametrize(
    "field,file_name",
    [("newsroom_file", "newsroom.toml"), ("prompts_file", "prompts.toml"), ("frontdesk_file", "frontdesk.toml"),
     ("interview_file", "interview.toml")],
)
def test_config_file_default_sits_beside_the_roster(field, file_name):
    s = load_settings({})
    assert getattr(s, field) == s.roster_file.parent / file_name


@pytest.mark.parametrize(
    "field,name",
    [
        ("newsroom_file", "AIPORTAL_NEWSROOM_FILE"),
        ("prompts_file", "AIPORTAL_PROMPTS_FILE"),
        ("frontdesk_file", "AIPORTAL_FRONTDESK_FILE"),
        ("interview_file", "AIPORTAL_INTERVIEW_FILE"),
    ],
)
def test_config_file_can_be_set(field, name):
    assert getattr(load_settings({name: "~/c.toml"}), field) == Path.home() / "c.toml"


def test_cookie_secret_file_has_a_default_and_can_be_set():
    assert load_settings({}).cookie_secret_file == Path.home() / ".config/aiportal/cookie.secret"
    s = load_settings({"AIPORTAL_COOKIE_SECRET_FILE": "~/s"})
    assert s.cookie_secret_file == Path.home() / "s"
