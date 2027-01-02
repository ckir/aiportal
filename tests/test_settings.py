import traceback
from pathlib import Path

import pytest
from conftest import FROZEN_ENV

from aiportal.settings import (
    SETTING_NAMES,
    SYSTEM_SETTINGS_FILE,
    USER_SETTINGS_FILE,
    SettingsError,
    load_settings,
    read_gateway_key,
)


def test_defaults():
    s = load_settings({})
    assert s.gateway_url == "http://127.0.0.1:31415"
    assert s.gateway_key_file == Path.home() / ".config/aiportal/gateway.key"
    assert s.data_dir == Path.home() / ".local/share/aiportal"
    assert s.roster_file == Path(__file__).resolve().parents[1] / "config" / "roster.toml"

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
    assert str(e.value).startswith(("key file ", "cannot read key file "))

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
    assert str(f) in message and message.startswith("key file ")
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
        "AIPORTAL_SPACE_TOKEN_FILE",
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
     ("interview_file", "interview.toml"), ("portrait_file", "portraits.toml"),
     ("portal_file", "portal.toml")],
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
        ("portrait_file", "AIPORTAL_PORTRAIT_FILE"),
        ("portal_file", "AIPORTAL_PORTAL_FILE"),
    ],
)
def test_config_file_can_be_set(field, name):
    assert getattr(load_settings({name: "~/c.toml"}), field) == Path.home() / "c.toml"


def test_cookie_secret_file_has_a_default_and_can_be_set():
    assert load_settings({}).cookie_secret_file == Path.home() / ".config/aiportal/cookie.secret"
    s = load_settings({"AIPORTAL_COOKIE_SECRET_FILE": "~/s"})
    assert s.cookie_secret_file == Path.home() / "s"


def test_space_token_file_has_a_default_and_can_be_set():
    assert load_settings({}).space_token_file == Path.home() / ".config/aiportal/hf.token"
    s = load_settings({"AIPORTAL_SPACE_TOKEN_FILE": "~/t"})
    assert s.space_token_file == Path.home() / "t"


def test_the_frozen_settings_name_no_token_of_the_owner():
    path = load_settings(FROZEN_ENV).space_token_file
    assert not path.is_relative_to(Path.home() / ".config") and not path.exists()


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True); path.write_text(text, encoding="utf-8"); return path

def test_the_named_file_gives_values_and_the_environment_wins(tmp_path):
    f = write(tmp_path / "s.toml", 'AIPORTAL_DB_FILE = "/var/lib/aiportal/aiportal.db"\nAIPORTAL_DATA_DIR = "~/d"\n')
    s = load_settings({"AIPORTAL_SETTINGS_FILE": str(f), "AIPORTAL_DATA_DIR": "/env"})
    assert s.db_file == Path("/env/aiportal.db") and s.data_dir == Path("/env")
    assert s.backup_dir == Path("/env/backups")
    assert load_settings({"AIPORTAL_SETTINGS_FILE": str(f)}).db_file == Path("/var/lib/aiportal/aiportal.db")

def test_a_data_folder_of_the_environment_takes_the_database_with_it(tmp_path):
    file = tmp_path / "s.toml"
    file.write_text('AIPORTAL_DB_FILE = "/live/a.db"\nAIPORTAL_BACKUP_DIR = "/live/backups"\n', encoding="utf-8")
    env = {"AIPORTAL_SETTINGS_FILE": str(file)}
    assert load_settings(env).db_file == Path("/live/a.db")
    scratch = load_settings(env | {"AIPORTAL_DATA_DIR": str(tmp_path / "d")})
    assert scratch.db_file == tmp_path / "d" / "aiportal.db"
    assert scratch.backup_dir == tmp_path / "d" / "backups"
    named = load_settings(env | {"AIPORTAL_DATA_DIR": str(tmp_path / "d"), "AIPORTAL_DB_FILE": "/other/b.db"})
    assert named.db_file == Path("/other/b.db")
    assert named.backup_dir == tmp_path / "d" / "backups"

def test_a_settings_file_that_names_the_folder_and_the_database_keeps_both(tmp_path):
    f = write(tmp_path / "s.toml", 'AIPORTAL_DATA_DIR = "/live"\nAIPORTAL_DB_FILE = "/db/a.db"\n'
                                   'AIPORTAL_BACKUP_DIR = "/live/backups"\n')
    env = {"AIPORTAL_SETTINGS_FILE": str(f)}
    for s in (load_settings(env), load_settings(env | {"AIPORTAL_DATA_DIR": " "})):
        assert (s.data_dir, s.db_file, s.backup_dir) == (Path("/live"), Path("/db/a.db"), Path("/live/backups"))
    s = load_settings(env | {"AIPORTAL_DATA_DIR": "/env", "AIPORTAL_BACKUP_DIR": "/b"})
    assert (s.db_file, s.backup_dir) == (Path("/env/aiportal.db"), Path("/b"))

def test_the_user_file_is_read_before_the_system_file_and_they_are_not_merged(tmp_path, monkeypatch):
    user = write(tmp_path / "u.toml", 'AIPORTAL_DB_FILE = "/u.db"\n')
    system = write(tmp_path / "e.toml", 'AIPORTAL_DB_FILE = "/e.db"\nAIPORTAL_GATEWAY_URL = "http://e:1"\n')
    monkeypatch.setattr("aiportal.settings.USER_SETTINGS_FILE", user)
    monkeypatch.setattr("aiportal.settings.SYSTEM_SETTINGS_FILE", system)
    s = load_settings({})
    assert s.db_file == Path("/u.db") and s.gateway_url == "http://127.0.0.1:31415"
    user.unlink()
    assert load_settings({}).db_file == Path("/e.db")

def test_no_file_anywhere_is_as_before():
    assert load_settings({}).db_file == Path.home() / ".local/share/aiportal/aiportal.db"

@pytest.mark.parametrize("text, reason", [
    ("AIPORTAL_DB_FILE = [", "is not valid TOML"),
    ('AIPORTAL_NOPE = "x"\n', "AIPORTAL_NOPE"),
    ('AIPORTAL_SETTINGS_FILE = "/x"\n', "AIPORTAL_SETTINGS_FILE"),
    ("AIPORTAL_DB_FILE = 3\n", "AIPORTAL_DB_FILE"),
    ('AIPORTAL_DB_FILE = " "\n', "AIPORTAL_DB_FILE"),
    ('[table]\nAIPORTAL_DB_FILE = "x"\n', "table"),
])
def test_a_bad_file_stops_the_command(tmp_path, text, reason):
    f = write(tmp_path / "s.toml", text)
    with pytest.raises(SettingsError) as raised:
        load_settings({"AIPORTAL_SETTINGS_FILE": str(f)})
    assert str(f) in str(raised.value) and reason in str(raised.value)

def test_a_named_file_that_is_missing_or_unreadable_stops_the_command(tmp_path):
    with pytest.raises(SettingsError, match="does not exist") as missing:
        load_settings({"AIPORTAL_SETTINGS_FILE": str(tmp_path / "none.toml")})
    assert str(tmp_path / "none.toml") in str(missing.value)
    f = write(tmp_path / "s.toml", 'AIPORTAL_DB_FILE = "/x"\n'); f.chmod(0)
    with pytest.raises(SettingsError, match="cannot read") as unreadable:
        load_settings({"AIPORTAL_SETTINGS_FILE": str(f)})
    assert str(f) in str(unreadable.value)

def test_a_fixed_place_that_cannot_be_looked_at_stops_the_command(tmp_path, monkeypatch):
    user = write(tmp_path / "shut" / "u.toml", 'AIPORTAL_DB_FILE = "/u.db"\n')
    monkeypatch.setattr("aiportal.settings.USER_SETTINGS_FILE", user)
    user.parent.chmod(0)
    try:
        with pytest.raises(SettingsError, match="cannot read"):
            load_settings({})
    finally:
        user.parent.chmod(0o700)

def test_a_bad_file_in_a_fixed_place_is_not_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr("aiportal.settings.USER_SETTINGS_FILE", write(tmp_path / "u.toml", "x = ["))
    with pytest.raises(SettingsError):
        load_settings({})


def test_a_named_file_is_the_only_one_read(tmp_path, monkeypatch):
    named = write(tmp_path / "n.toml", 'AIPORTAL_DB_FILE = "/n.db"\n')
    user = write(tmp_path / "u.toml", 'AIPORTAL_DB_FILE = "/u.db"\nAIPORTAL_GATEWAY_URL = "http://u:1"\n')
    system = write(tmp_path / "e.toml", 'AIPORTAL_DB_FILE = "/e.db"\nAIPORTAL_BACKUP_DIR = "/e"\n')
    monkeypatch.setattr("aiportal.settings.USER_SETTINGS_FILE", user)
    monkeypatch.setattr("aiportal.settings.SYSTEM_SETTINGS_FILE", system)
    s = load_settings({"AIPORTAL_SETTINGS_FILE": str(named)})
    assert s.db_file == Path("/n.db")
    assert s.gateway_url == "http://127.0.0.1:31415" and s.backup_dir == s.data_dir / "backups"

@pytest.mark.parametrize("content", [
    b'AIPORTAL_DB_FILE = "zq7-marker',
    b'AIPORTAL_DB_FILE = "zq7-marker\xff"\n',
    b'AIPORTAL_DB_FILE = ["zq7-marker"]\n',
    b'AIPORTAL_DB_FILE = { a = "zq7-marker" }\n',
    b"AIPORTAL_DB_FILE = 987654321\n",
], ids=["not-toml", "not-utf-8", "list", "table", "number"])
def test_an_error_never_carries_the_files_contents(tmp_path, content):
    f = tmp_path / "s.toml"; f.write_bytes(content)
    with pytest.raises(SettingsError) as raised:
        load_settings({"AIPORTAL_SETTINGS_FILE": str(f)})
    error = raised.value
    assert "zq7-marker" not in str(error) and "987654321" not in str(error)
    assert error.__context__ is None and error.__cause__ is None

@pytest.mark.parametrize("value", ["", "  "], ids=["empty", "blank"])
def test_a_blank_settings_file_variable_is_unset(tmp_path, monkeypatch, value):
    user = write(tmp_path / "u.toml", 'AIPORTAL_DB_FILE = "/u.db"\n')
    monkeypatch.setattr("aiportal.settings.USER_SETTINGS_FILE", user)
    assert load_settings({"AIPORTAL_SETTINGS_FILE": value}).db_file == Path("/u.db")

def test_a_fixed_place_below_a_plain_file_is_no_file(tmp_path, monkeypatch):
    plain = write(tmp_path / "plain", "")
    system = write(tmp_path / "e.toml", 'AIPORTAL_DB_FILE = "/e.db"\n')
    monkeypatch.setattr("aiportal.settings.USER_SETTINGS_FILE", plain / "u.toml")
    monkeypatch.setattr("aiportal.settings.SYSTEM_SETTINGS_FILE", system)
    assert load_settings({}).db_file == Path("/e.db")

def test_the_named_files_path_expands_home(tmp_path, monkeypatch):
    write(tmp_path / "s.toml", 'AIPORTAL_DB_FILE = "/s.db"\n')
    monkeypatch.setenv("HOME", str(tmp_path))
    assert load_settings({"AIPORTAL_SETTINGS_FILE": "~/s.toml"}).db_file == Path("/s.db")

def test_backup_dir_can_be_set():
    assert load_settings({"AIPORTAL_BACKUP_DIR": "~/b"}).backup_dir == Path.home() / "b"

def test_the_setting_names():
    assert SETTING_NAMES == {
        "AIPORTAL_GATEWAY_URL", "AIPORTAL_GATEWAY_KEY_FILE", "AIPORTAL_DATA_DIR", "AIPORTAL_ROSTER_FILE",
        "AIPORTAL_DB_FILE", "AIPORTAL_NEWSROOM_FILE", "AIPORTAL_PROMPTS_FILE", "AIPORTAL_FRONTDESK_FILE",
        "AIPORTAL_INTERVIEW_FILE", "AIPORTAL_PORTRAIT_FILE", "AIPORTAL_COOKIE_SECRET_FILE", "AIPORTAL_BACKUP_DIR",
        "AIPORTAL_PORTAL_FILE", "AIPORTAL_SPACE_TOKEN_FILE",
    }

def test_the_fixed_places():
    assert USER_SETTINGS_FILE == Path.home() / ".config/aiportal/settings.toml"
    assert SYSTEM_SETTINGS_FILE == Path("/etc/aiportal/settings.toml")


_PATH_NAMES = sorted(SETTING_NAMES - {"AIPORTAL_GATEWAY_URL"})


@pytest.mark.parametrize("name", _PATH_NAMES)
def test_a_relative_path_in_a_settings_file_is_refused(tmp_path, name):
    f = write(tmp_path / "s.toml", f'{name} = "zq7/relative"\n')
    with pytest.raises(SettingsError) as raised:
        load_settings({"AIPORTAL_SETTINGS_FILE": str(f)})
    assert str(raised.value) == f"settings file {f}: {name} must be an absolute path"


def test_a_settings_file_may_give_a_path_from_the_home_directory(tmp_path):
    f = write(tmp_path / "s.toml", 'AIPORTAL_DB_FILE = "~/x"\n')
    assert load_settings({"AIPORTAL_SETTINGS_FILE": str(f)}).db_file == Path.home() / "x"


def test_the_gateway_url_is_not_asked_to_be_a_path(tmp_path):
    f = write(tmp_path / "s.toml", 'AIPORTAL_GATEWAY_URL = "http://h:1"\n')
    assert load_settings({"AIPORTAL_SETTINGS_FILE": str(f)}).gateway_url == "http://h:1"


def test_a_variable_may_be_a_relative_path():
    assert load_settings({"AIPORTAL_DB_FILE": "a.db"}).db_file == Path("a.db")


_NO_HOME = "~nosuchuser-zq7/x"


def test_an_unknown_home_directory_in_a_settings_file_is_a_settings_error(tmp_path):
    f = write(tmp_path / "s.toml", f'AIPORTAL_DB_FILE = "{_NO_HOME}"\n')
    with pytest.raises(SettingsError) as raised:
        load_settings({"AIPORTAL_SETTINGS_FILE": str(f)})
    assert str(raised.value) == f"settings file {f}: AIPORTAL_DB_FILE names a home directory that cannot be found"


@pytest.mark.parametrize("name", ["AIPORTAL_DB_FILE", "AIPORTAL_SETTINGS_FILE"])
def test_an_unknown_home_directory_in_a_variable_is_a_settings_error(name):
    with pytest.raises(SettingsError) as raised:
        load_settings({name: _NO_HOME})
    assert str(raised.value) == f"{name} names a home directory that cannot be found"


@pytest.mark.parametrize("name", ["AIPORTAL_DB_FILE", "AIPORTAL_SETTINGS_FILE"])
def test_a_nul_in_a_variable_is_refused(name):
    with pytest.raises(SettingsError) as refused:
        load_settings({name: "/zq9\0marker"})
    assert str(refused.value) == f"{name} holds a NUL character"


def test_a_nul_in_a_file_s_value_is_refused(tmp_path):
    f = tmp_path / "settings.toml"
    write(f, 'AIPORTAL_DB_FILE = "/zq9\\u0000marker"\n')
    with pytest.raises(SettingsError) as refused:
        load_settings({"AIPORTAL_SETTINGS_FILE": str(f)})
    assert str(refused.value) == f"settings file {f}: AIPORTAL_DB_FILE holds a NUL character"
