"""The templates for the public installation: each value in them will be applied as root."""

import os
import re
import runpy
import tomllib
from pathlib import Path

import pytest

from aiportal.frontdesk.config import load_frontdesk_config
from aiportal.settings import load_settings

_ROOT = Path(__file__).resolve().parents[1]
_PUBLIC = _ROOT / "ops" / "public"


def _toml(path: Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ["frontdesk.toml", "settings-web.toml", "settings-owner.toml"])
def test_each_toml_file_parses(name):
    assert _toml(_PUBLIC / name)


def test_the_front_desk_settings_differ_from_the_shipped_ones_in_three_keys():
    public = _toml(_PUBLIC / "frontdesk.toml")
    shipped = _toml(_ROOT / "config" / "frontdesk.toml")
    loaded = load_frontdesk_config(_PUBLIC / "frontdesk.toml")

    assert (loaded.host, loaded.port) == (shipped["host"], shipped["port"])
    assert public.keys() == shipped.keys()
    assert {key: value for key, value in public.items() if value != shipped[key]} == {
        "site_url": "https://kirgoussios.com",
        "cookie_secure": True,
        "client_address_header": "X-Aiportal-Client-Address",
    }


def test_the_front_desks_settings_file_names_its_four_places():
    path = _PUBLIC / "settings-web.toml"
    assert _toml(path) == {
        "AIPORTAL_DB_FILE": "/var/lib/aiportal/aiportal.db",
        "AIPORTAL_DATA_DIR": "/var/lib/aiportal",
        "AIPORTAL_FRONTDESK_FILE": "/etc/aiportal/frontdesk.toml",
        "AIPORTAL_COOKIE_SECRET_FILE": "/var/lib/aiportal-web/cookie.secret",
    }

    settings = load_settings({"AIPORTAL_SETTINGS_FILE": str(path)})

    assert settings.db_file == Path("/var/lib/aiportal/aiportal.db")
    assert settings.data_dir == Path("/var/lib/aiportal")
    assert settings.frontdesk_file == Path("/etc/aiportal/frontdesk.toml")
    assert settings.cookie_secret_file == Path("/var/lib/aiportal-web/cookie.secret")


def test_the_owners_settings_file_names_the_database_only():
    path = _PUBLIC / "settings-owner.toml"
    assert _toml(path) == {"AIPORTAL_DB_FILE": "/var/lib/aiportal/aiportal.db"}

    settings = load_settings({"AIPORTAL_SETTINGS_FILE": str(path)})

    assert settings.db_file == Path("/var/lib/aiportal/aiportal.db")


def test_the_gunicorn_configuration_leaves_a_passed_socket_alone(monkeypatch):
    for name in ("PORT", "GUNICORN_CMD_ARGS", "AIPORTAL_SOCKET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LISTEN_FDS", "1")
    monkeypatch.setenv("LISTEN_PID", str(os.getpid()))

    values = runpy.run_path(str(_PUBLIC / "gunicorn.conf.py"))  # compiles it, writes no cache file

    assert "bind" not in values
    expected = {
        "threads": 8,
        "keepalive": 5,
        "timeout": 30,
        "graceful_timeout": 30,
        "limit_request_line": 2048,
        "limit_request_fields": 50,
        "limit_request_field_size": 4096,
        "worker_connections": 256,
    }
    assert {name: values.get(name) for name in expected} == expected


# Section by section: systemd ignores a directive written under the wrong one.
_UNITS = {
    "aiportal-frontdesk.socket": {
        "Socket": {
            "ListenStream": "/run/aiportal/frontdesk.sock",
            "SocketUser": "caddy",
            "SocketGroup": "caddy",
            "SocketMode": "0600",
            "DirectoryMode": "0755",
        },
        "Install": {"WantedBy": "sockets.target"},
    },
    "aiportal-frontdesk.service": {
        "Unit": {"Requires": "aiportal-frontdesk.socket"},
        "Service": {
            "Type": "notify",
            "User": "aiportal-web",
            "Group": "aiportal",
            "UMask": "0007",
            "WorkingDirectory": "/opt/aiportal",
            "ExecStart": "/opt/aiportal/.venv/bin/gunicorn -c /opt/aiportal/ops/public/gunicorn.conf.py",
            "StateDirectory": "aiportal-web",
            "StateDirectoryMode": "0700",
            "ProtectHome": "yes",
            "ProtectSystem": "strict",
            "ReadWritePaths": "/var/lib/aiportal",
            "NoNewPrivileges": "yes",
            "PrivateTmp": "yes",
            "Restart": "on-failure",
            "RestartSec": "60",
        },
        "Install": {"WantedBy": "multi-user.target"},
    },
    "aiportal-backup.service": {
        "Service": {
            "Type": "oneshot",
            "UMask": "0077",
            "ExecStart": "%h/.local/share/aiportal-runtime/newsroom/.venv/bin/aiportal db-backup",
        },
    },
    "aiportal-backup.timer": {
        "Timer": {"OnCalendar": "*-*-* 03:20:00", "Persistent": "true"},
        "Install": {"WantedBy": "timers.target"},
    },
}


def _directives(name: str) -> list[tuple[str, str]]:
    """Each line that is neither empty nor a comment nor a section's head, with its section."""
    section, found = "", []
    for line in (_PUBLIC / name).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("["):
            section = line.strip("[]")
        elif line and not line.startswith(("#", ";")):
            found.append((section, line))
    return found


@pytest.mark.parametrize("name", _UNITS)
def test_each_unit_gives_each_directive_once(name):
    found = _directives(name)
    for section, directives in _UNITS[name].items():
        for key, value in directives.items():
            given = [(where, line) for where, line in found if line.split("=")[0].strip() == key]
            assert given == [(section, f"{key}={value}")]


@pytest.mark.parametrize("name", _UNITS)
def test_no_unit_reloads_or_sets_an_environment(name):
    assert [line for _, line in _directives(name) if line.startswith(("ExecReload", "Environment"))] == []


def test_the_only_placeholder_is_the_owners():
    files = [path for path in _PUBLIC.rglob("*") if path.is_file() and "__pycache__" not in path.parts]
    assert files

    for path in files:
        placeholders = set(re.findall(r"@[A-Z][A-Z0-9_]*@", path.read_text(encoding="utf-8")))
        assert placeholders <= {"@OWNER@"}, path.name


def test_the_site_block_keeps_no_access_log_and_trusts_no_proxy():
    text = (_PUBLIC / "Caddyfile.site").read_text(encoding="utf-8")
    lines = [re.sub(r"(^|\s)#.*", "", line).strip() for line in text.splitlines()]

    assert [line for line in lines if line.split()[:1] == ["log"]] == []
    assert not any("trusted_proxies" in line for line in lines)
