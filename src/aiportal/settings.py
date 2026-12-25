"""Where the gateway, key file, roster file, data directory and database are; reading the key."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

_REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


class SettingsError(Exception):
    """A setting or the key file cannot be used. Never carries key text."""


@dataclass(frozen=True)
class Settings:
    gateway_url: str
    gateway_key_file: Path
    data_dir: Path
    roster_file: Path
    db_file: Path
    newsroom_file: Path
    prompts_file: Path
    frontdesk_file: Path
    interview_file: Path
    cookie_secret_file: Path


def load_settings(env: Mapping[str, str] = os.environ) -> Settings:
    # An empty variable is unset: an empty path would mean the current directory.
    env = {name: value for name, value in env.items() if value.strip()}

    def path(name: str, default: str | Path) -> Path:
        return Path(env.get(name, default)).expanduser()

    data_dir = path("AIPORTAL_DATA_DIR", "~/.local/share/aiportal")

    return Settings(
        gateway_url=env.get("AIPORTAL_GATEWAY_URL", "http://127.0.0.1:31415"),
        gateway_key_file=path("AIPORTAL_GATEWAY_KEY_FILE", "~/.config/aiportal/gateway.key"),
        data_dir=data_dir,
        roster_file=path("AIPORTAL_ROSTER_FILE", _REPOSITORY_ROOT / "config" / "roster.toml"),
        db_file=path("AIPORTAL_DB_FILE", data_dir / "aiportal.db"),
        newsroom_file=path("AIPORTAL_NEWSROOM_FILE", _REPOSITORY_ROOT / "config" / "newsroom.toml"),
        prompts_file=path("AIPORTAL_PROMPTS_FILE", _REPOSITORY_ROOT / "config" / "prompts.toml"),
        frontdesk_file=path("AIPORTAL_FRONTDESK_FILE", _REPOSITORY_ROOT / "config" / "frontdesk.toml"),
        interview_file=path("AIPORTAL_INTERVIEW_FILE", _REPOSITORY_ROOT / "config" / "interview.toml"),
        cookie_secret_file=path("AIPORTAL_COOKIE_SECRET_FILE", "~/.config/aiportal/cookie.secret"),
    )


def read_gateway_key(path: Path) -> str:
    # Raised after the `try`: inside `except` the new error would keep the old one as its
    # context, and a decoding error holds the file's bytes.
    failure = None
    try:
        if path.stat().st_mode & 0o077:
            raise SettingsError(f"key file {path} is readable or writable by group or others; run chmod 600")
        key = path.read_text(encoding="utf-8").strip()
    except OSError as error:
        failure = f"cannot read key file {path}: {error.strerror}"
    except UnicodeDecodeError:
        failure = f"key file {path} is not UTF-8 text"
    if failure is not None:
        raise SettingsError(failure)
    if not key:
        raise SettingsError(f"key file {path} is empty")
    # Printable ASCII without space: anything else cannot go into a header.
    if not all("!" <= character <= "~" for character in key):
        raise SettingsError(f"key file {path} holds whitespace, a control character or a non-ASCII character")
    return key
