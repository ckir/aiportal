"""Where the gateway, key file, roster file, data directory and database are; reading the key.

The environment says, then the settings file, then the built-in defaults.
"""

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

_REPOSITORY_ROOT = Path(__file__).resolve().parents[2]

# Where the settings file is looked for when `AIPORTAL_SETTINGS_FILE` names none.
USER_SETTINGS_FILE = Path("~/.config/aiportal/settings.toml").expanduser()
SYSTEM_SETTINGS_FILE = Path("/etc/aiportal/settings.toml")

# What a settings file may hold: the environment's own names.
SETTING_NAMES = frozenset({
    "AIPORTAL_GATEWAY_URL",
    "AIPORTAL_GATEWAY_KEY_FILE",
    "AIPORTAL_SPACE_TOKEN_FILE",
    "AIPORTAL_DATA_DIR",
    "AIPORTAL_ROSTER_FILE",
    "AIPORTAL_DB_FILE",
    "AIPORTAL_NEWSROOM_FILE",
    "AIPORTAL_PROMPTS_FILE",
    "AIPORTAL_FRONTDESK_FILE",
    "AIPORTAL_INTERVIEW_FILE",
    "AIPORTAL_PORTRAIT_FILE",
    "AIPORTAL_PORTAL_FILE",
    "AIPORTAL_COOKIE_SECRET_FILE",
    "AIPORTAL_BACKUP_DIR",
})


class SettingsError(Exception):
    """A setting or the key file cannot be used. Never carries key text."""


@dataclass(frozen=True)
class Settings:
    gateway_url: str
    gateway_key_file: Path
    space_token_file: Path
    data_dir: Path
    roster_file: Path
    db_file: Path
    newsroom_file: Path
    prompts_file: Path
    frontdesk_file: Path
    interview_file: Path
    portrait_file: Path
    portal_file: Path
    cookie_secret_file: Path
    backup_dir: Path


def _expanded(value: str | Path, setting: str) -> Path:
    """The path with `~` expanded; `setting` is what the message calls its source."""
    if "\0" in str(value):  # no file system takes it, and the call that finds out raises a traceback
        raise SettingsError(f"{setting} holds a NUL character")
    try:
        return Path(value).expanduser()
    except RuntimeError:  # `~name` for a user the machine does not know
        pass
    raise SettingsError(f"{setting} names a home directory that cannot be found")


def _read_settings_file(path: Path) -> dict[str, str] | None:
    """The file's values, or None where there is no file. A file that is there is used or refused."""
    # Raised after the `try`, as for the key file: the error must not carry the file's contents.
    failure = None
    try:
        with path.open("rb") as file:
            values = tomllib.load(file)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as error:
        failure = f"cannot read settings file {path}: {error.strerror}"
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        failure = f"settings file {path} is not valid TOML"
    if failure is not None:
        raise SettingsError(failure)
    for name, value in values.items():
        if name not in SETTING_NAMES:
            raise SettingsError(f"settings file {path} may not set {name!r}")
        if not isinstance(value, str) or not value.strip():
            raise SettingsError(f"settings file {path}: {name} must be a string that is not empty")
        # All but the URL are paths. A relative one would mean another file in every folder.
        if name != "AIPORTAL_GATEWAY_URL" and not _expanded(value, f"settings file {path}: {name}").is_absolute():
            raise SettingsError(f"settings file {path}: {name} must be an absolute path")
    return values


def _settings_file_values(named: str | None) -> dict[str, str]:
    """What the one settings file gives: the named one, else the first of the fixed places."""
    if named is not None:
        path = _expanded(named, "AIPORTAL_SETTINGS_FILE")
        values = _read_settings_file(path)
        if values is None:
            raise SettingsError(f"settings file {path}, named by AIPORTAL_SETTINGS_FILE, does not exist")
        return values
    for path in (USER_SETTINGS_FILE, SYSTEM_SETTINGS_FILE):
        values = _read_settings_file(path)
        if values is not None:
            return values
    return {}


def load_settings(env: Mapping[str, str] = os.environ) -> Settings:
    # An empty variable is unset: an empty path would mean the current directory.
    env = {name: value for name, value in env.items() if value.strip()}
    values = _settings_file_values(env.get("AIPORTAL_SETTINGS_FILE"))
    if "AIPORTAL_DATA_DIR" in env:
        # A data folder named in the environment takes the database and its backups with it:
        # the file's may be the live ones.
        values.pop("AIPORTAL_DB_FILE", None)
        values.pop("AIPORTAL_BACKUP_DIR", None)
    env = values | env

    def path(name: str, default: str | Path) -> Path:
        return _expanded(env.get(name, default), name)

    data_dir = path("AIPORTAL_DATA_DIR", "~/.local/share/aiportal")

    return Settings(
        gateway_url=env.get("AIPORTAL_GATEWAY_URL", "http://127.0.0.1:31415"),
        gateway_key_file=path("AIPORTAL_GATEWAY_KEY_FILE", "~/.config/aiportal/gateway.key"),
        space_token_file=path("AIPORTAL_SPACE_TOKEN_FILE", "~/.config/aiportal/hf.token"),
        data_dir=data_dir,
        roster_file=path("AIPORTAL_ROSTER_FILE", _REPOSITORY_ROOT / "config" / "roster.toml"),
        db_file=path("AIPORTAL_DB_FILE", data_dir / "aiportal.db"),
        newsroom_file=path("AIPORTAL_NEWSROOM_FILE", _REPOSITORY_ROOT / "config" / "newsroom.toml"),
        prompts_file=path("AIPORTAL_PROMPTS_FILE", _REPOSITORY_ROOT / "config" / "prompts.toml"),
        frontdesk_file=path("AIPORTAL_FRONTDESK_FILE", _REPOSITORY_ROOT / "config" / "frontdesk.toml"),
        interview_file=path("AIPORTAL_INTERVIEW_FILE", _REPOSITORY_ROOT / "config" / "interview.toml"),
        portrait_file=path("AIPORTAL_PORTRAIT_FILE", _REPOSITORY_ROOT / "config" / "portraits.toml"),
        portal_file=path("AIPORTAL_PORTAL_FILE", _REPOSITORY_ROOT / "config" / "portal.toml"),
        cookie_secret_file=path("AIPORTAL_COOKIE_SECRET_FILE", "~/.config/aiportal/cookie.secret"),
        backup_dir=path("AIPORTAL_BACKUP_DIR", data_dir / "backups"),
    )


def read_gateway_key(path: Path, *, kind: str = "key file") -> str:
    """The secret text in a private file; `kind` is what the messages call that file."""
    # Raised after the `try`: inside `except` the new error would keep the old one as its
    # context, and a decoding error holds the file's bytes.
    failure = None
    try:
        if path.stat().st_mode & 0o077:
            raise SettingsError(f"{kind} {path} is readable or writable by group or others; run chmod 600")
        key = path.read_text(encoding="utf-8").strip()
    except OSError as error:
        failure = f"cannot read {kind} {path}: {error.strerror}"
    except UnicodeDecodeError:
        failure = f"{kind} {path} is not UTF-8 text"
    if failure is not None:
        raise SettingsError(failure)
    if not key:
        raise SettingsError(f"{kind} {path} is empty")
    # Printable ASCII without space: anything else cannot go into a header.
    if not all("!" <= character <= "~" for character in key):
        raise SettingsError(f"{kind} {path} holds whitespace, a control character or a non-ASCII character")
    return key
