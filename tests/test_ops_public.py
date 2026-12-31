"""The templates for the public installation: each value in them will be applied as root."""

import os
import re
import runpy
import shlex
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from frontdesk_data import T0, add_matchup, add_votes

from aiportal import counting
from aiportal.frontdesk.config import load_frontdesk_config
from aiportal.frontdesk.operator import OPERATOR_FILE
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


def test_the_release_checks_the_operators_file_that_the_front_desk_reads():
    release = runpy.run_path(str(_PUBLIC / "release.py"))
    settings = load_settings({"AIPORTAL_SETTINGS_FILE": str(_PUBLIC / "settings-web.toml")})

    assert release["PLACES"].operator == settings.frontdesk_file.parent / OPERATOR_FILE


def test_the_owners_settings_file_names_the_database_only():
    path = _PUBLIC / "settings-owner.toml"
    assert _toml(path) == {"AIPORTAL_DB_FILE": "/var/lib/aiportal/aiportal.db"}

    settings = load_settings({"AIPORTAL_SETTINGS_FILE": str(path)})

    assert settings.db_file == Path("/var/lib/aiportal/aiportal.db")


def test_the_gunicorn_configuration_is_whole_and_leaves_a_passed_socket_alone(monkeypatch):
    for name in ("PORT", "GUNICORN_CMD_ARGS", "AIPORTAL_SOCKET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LISTEN_FDS", "1")
    monkeypatch.setenv("LISTEN_PID", str(os.getpid()))

    values = runpy.run_path(str(_PUBLIC / "gunicorn.conf.py"))  # compiles it, writes no cache file

    # Whole: a setting added is as much a change as one altered, and `bind` must not be among them.
    assert {name: value for name, value in values.items() if not name.startswith("_") and name != "os"} == {
        "wsgi_app": "aiportal.frontdesk.wsgi:build_app()",
        "workers": 1,
        "worker_class": "gthread",
        "threads": 8,
        "worker_connections": 256,
        "keepalive": 5,
        "timeout": 30,
        "graceful_timeout": 30,
        "limit_request_line": 2048,
        "limit_request_fields": 50,
        "limit_request_field_size": 4096,
        "reuse_port": False,
        "preload_app": False,
        "control_socket_disable": True,
        "forwarder_headers": "",
        "http_parser": "python",
        "accesslog": None,
        "errorlog": "-",
        "loglevel": "info",
        "logger_class": "aiportal.frontdesk.gunicorn_log.QuietLogger",
    }


# Each unit whole: applied as root, so a line added is as much a fault as a line changed.
_UNITS = {
    "aiportal-frontdesk.socket": [
        "[Unit]",
        "Description=aiportal front desk socket",
        "[Socket]",
        "ListenStream=/run/aiportal/frontdesk.sock",
        "SocketUser=caddy",
        "SocketGroup=caddy",
        "SocketMode=0600",
        "DirectoryMode=0755",
        "[Install]",
        "WantedBy=sockets.target",
    ],
    "aiportal-frontdesk.service": [
        "[Unit]",
        "Description=aiportal front desk",
        "Requires=aiportal-frontdesk.socket",
        "[Service]",
        "Type=notify",
        "User=aiportal-web",
        "Group=aiportal",
        "UMask=0007",
        "WorkingDirectory=/opt/aiportal",
        "ExecStart=/opt/aiportal/.venv/bin/gunicorn -c /opt/aiportal/ops/public/gunicorn.conf.py",
        "StateDirectory=aiportal-web",
        "StateDirectoryMode=0700",
        "ProtectHome=yes",
        "ProtectSystem=strict",
        "ReadWritePaths=/var/lib/aiportal",
        "NoNewPrivileges=yes",
        "PrivateTmp=yes",
        "Restart=on-failure",
        "RestartSec=60",
        "[Install]",
        "WantedBy=multi-user.target",
    ],
    "aiportal-backup.service": [
        "[Unit]",
        "Description=aiportal database backup",
        "[Service]",
        "Type=oneshot",
        "UMask=0077",
        "ExecStart=%h/.local/share/aiportal-runtime/newsroom/.venv/bin/aiportal db-backup",
    ],
    "aiportal-backup.timer": [
        "[Unit]",
        "Description=aiportal database backup, daily",
        "[Timer]",
        "OnCalendar=*-*-* 03:20:00",
        "Persistent=true",
        "Unit=aiportal-backup.service",
        "[Install]",
        "WantedBy=timers.target",
    ],
}


# What is installed and read by another program; gunicorn's settings are Python, the README is for people.
_TEMPLATES = [*_UNITS, "frontdesk.toml", "settings-web.toml", "settings-owner.toml", "Caddyfile",
              "aiportal.tmpfiles.conf"]


def test_the_folder_holds_the_thirteen_files_and_nothing_else():
    # A unit or a drop-in folder added here would be installed with the rest, and no other test reads it.
    found = {path.relative_to(_PUBLIC).as_posix() for path in _PUBLIC.rglob("*")
             if "__pycache__" not in path.parts}
    assert found == {*_TEMPLATES, "gunicorn.conf.py", "README.md", "release.py", "undo.py"}


@pytest.mark.parametrize("name", _TEMPLATES)
def test_each_template_holds_only_plain_bytes(name):
    # A backslash joins lines, in Caddy even from inside a comment, and a byte that ends a line for
    # Python but not for the program reading the file would hide what follows from the tests below.
    # Caddy puts a variable's value in place of `{$NAME}` before it removes comments, across lines.
    allowed = {ord("\t"), ord("\n"), *range(0x20, 0x7F)} - {ord("\\"), ord("$")}
    content = (_PUBLIC / name).read_bytes()  # as text, a carriage return would read as a line feed
    assert [(at, bytes([byte])) for at, byte in enumerate(content) if byte not in allowed] == []


def _lines(name: str) -> list[str]:
    return (_PUBLIC / name).read_text(encoding="utf-8").splitlines()


def _unit_lines(name: str) -> list[str]:
    """Section heads and directives: what is neither empty nor a comment."""
    return [line.strip() for line in _lines(name) if line.strip() and not line.strip().startswith(("#", ";"))]


@pytest.mark.parametrize("name", _UNITS)
def test_each_unit_holds_exactly_the_expected_lines(name):
    assert _unit_lines(name) == _UNITS[name]


@pytest.mark.parametrize("name", _UNITS)
def test_no_unit_reloads_or_sets_an_environment(name):
    assert [line for line in _unit_lines(name) if line.startswith(("ExecReload", "Environment"))] == []


def test_the_only_placeholder_is_the_owners():
    files = [path for path in _PUBLIC.rglob("*") if path.is_file() and "__pycache__" not in path.parts]
    assert files

    for path in files:
        placeholders = set(re.findall(r"@[A-Z][A-Z0-9_]*@", path.read_text(encoding="utf-8")))
        assert placeholders <= {"@OWNER@"}, path.name


_CADDYFILE = [
    "{",
    "log default {",
    "exclude http.log.error.aiportal",
    "format filter {",
    "wrap json",
    "request>remote_ip delete",
    "request>client_ip delete",
    "request>remote_port delete",
    "request>headers delete",
    "request>uri delete",
    "error delete",
    "}",
    "}",
    "}",
    "https://kirgoussios.com {",
    "tls {",
    "issuer acme {",
    "dir https://acme-v02.api.letsencrypt.org/directory",
    "}",
    "}",
    "log aiportal {",
    "output discard",
    "}",
    'header Strict-Transport-Security "max-age=31536000"',
    "request_header -Incremental",
    "encode zstd gzip",
    "reverse_proxy unix//run/aiportal/frontdesk.sock {",
    "request_buffers 32k",
    "response_buffers 4MiB",
    "header_up X-Aiportal-Client-Address {remote_host}",
    "transport http {",
    "keepalive 3s",
    "}",
    "}",
    "}",
    "https://www.kirgoussios.com {",
    "tls {",
    "issuer acme {",
    "dir https://acme-v02.api.letsencrypt.org/directory",
    "}",
    "}",
    "log aiportal {",
    "output discard",
    "}",
    "redir https://kirgoussios.com{uri} permanent",
    "}",
    "http://kirgoussios.com, http://www.kirgoussios.com {",
    "log aiportal {",
    "output discard",
    "}",
    "redir https://{host}{uri} permanent",
    "}",
    "http://kirgoussios.com., http://www.kirgoussios.com. {",
    "log aiportal {",
    "output discard",
    "}",
    "redir https://kirgoussios.com{uri} permanent",
    "}",
    ":80 {",
    "@hostname host aishelter.kirgoussios.com",
    "redir @hostname https://{host}{uri} permanent",
    "respond 404",
    "log {",
    "output file /var/log/caddy/access-http.log {",
    "roll_size 20MiB",
    "roll_keep 10",
    "}",
    "format json",
    "}",
    "}",
    "https://aishelter.kirgoussios.com {",
    "encode zstd gzip",
    "@metrics path /metrics /metrics/*",
    "respond @metrics 404",
    "reverse_proxy 127.0.0.1:3010",
    "tls {",
    "issuer acme {",
    "dir https://acme-v02.api.letsencrypt.org/directory",
    "}",
    "}",
    "log {",
    "output file /var/log/caddy/aishelter.log {",
    "roll_size 20MiB",
    "roll_keep 10",
    "}",
    "format json",
    "}",
    "}",
]


def _site_lines() -> list[str]:
    """The Caddyfile's lines without their comments."""
    stripped = (re.sub(r"(^|\s)#.*", "", line).strip() for line in _lines("Caddyfile"))
    return [line for line in stripped if line]


def test_the_caddyfile_holds_exactly_the_expected_lines():
    assert _site_lines() == _CADDYFILE


def test_the_caddyfile_names_the_units_socket_and_the_front_desks_header():
    socket = dict(line.split("=", 1) for line in _unit_lines("aiportal-frontdesk.socket") if "=" in line)
    header = _toml(_PUBLIC / "frontdesk.toml")["client_address_header"]

    assert f"reverse_proxy unix/{socket['ListenStream']} {{" in _site_lines()
    assert f"header_up {header} {{remote_host}}" in _site_lines()


def _caddy_blocks() -> list[tuple[str, list[str]]]:
    """Each top-level block of the Caddyfile: its head, and the lines inside it."""
    blocks, depth = [], 0
    for line in _site_lines():
        if line == "}":
            depth -= 1
            if depth:
                blocks[-1][1].append(line)
            continue
        if depth:
            blocks[-1][1].append(line)
        else:
            blocks.append((line.removesuffix("{").strip(), []))
        if line.endswith("{"):  # braces inside a line are placeholders such as {uri}
            depth += 1
    assert depth == 0
    return blocks


def test_no_block_of_this_site_writes_an_access_log():
    names = {"kirgoussios.com", "www.kirgoussios.com"}
    ours = [(head, body) for head, body in _caddy_blocks()
            if names & {host.strip().split("://")[-1].removesuffix(".") for host in head.split(",")}]

    # Named, so that a block this test no longer finds is not passed over.
    assert [head for head, _ in ours] == [
        "https://kirgoussios.com",
        "https://www.kirgoussios.com",
        "http://kirgoussios.com, http://www.kirgoussios.com",
        "http://kirgoussios.com., http://www.kirgoussios.com.",
    ]
    for head, body in ours:
        logs = [at for at, line in enumerate(body) if line.split()[0] == "log"]
        assert [body[at:at + 3] for at in logs] == [["log aiportal {", "output discard", "}"]], head


def test_the_shared_folders_rules_are_exactly_the_expected_two():
    assert _unit_lines("aiportal.tmpfiles.conf") == [
        "d /var/lib/aiportal 2770 @OWNER@ aiportal -",
        ("a+ /var/lib/aiportal - - - - "
         "default:user::rwx,default:user:@OWNER@:rwx,default:group::rwx,default:mask::rwx,default:other::---"),
    ]


def test_the_newsrooms_unit_holds_exactly_the_expected_lines():
    # Its umask leaves new files to the group. No line names the database: the owner's settings file alone does.
    assert _unit_lines(str(_ROOT / "ops" / "dev" / "aiportal-newsroom.service")) == [
        "[Unit]",
        "Description=aiportal newsroom (one firing)",
        "[Service]",
        "Type=oneshot",
        "UMask=0007",
        "TimeoutStartSec=115min",  # release.py and undo.py wait 120 minutes for a firing to end
        "WorkingDirectory=%h/.local/share/aiportal-runtime/newsroom",
        "ExecStart=%h/.local/share/aiportal-runtime/newsroom/.venv/bin/aiportal newsroom-run",
    ]


def _readme_commands() -> list[str]:
    """The lines of the README's shell blocks."""
    text = (_PUBLIC / "README.md").read_text(encoding="utf-8")
    return [line for block in re.findall(r"```sh\n(.*?)```", text, re.DOTALL) for line in block.splitlines()]


def test_the_readme_never_installs_over_an_operator_s_file():
    [line] = [line for line in _readme_commands() if "install " in line and "operator.toml" in line]
    assert shlex.split(line) == [
        "sudo", "sh", "-c", ("test -e /etc/aiportal/operator.toml || install -o root -g root -m 644"
                             " config/operator.toml /etc/aiportal/operator.toml")]


def test_the_readme_s_command_after_a_restore_erases_every_counted_reader(db, tmp_path):
    matchup = add_matchup(db)
    add_votes(db, matchup, {"alpha-1": 2})
    counting.agree(db, T0)
    [line] = [line for line in _readme_commands() if "counted_reader" in line]
    arguments = shlex.split(line.replace("/var/lib/aiportal/aiportal.db", str(tmp_path / "a.db")))
    assert arguments[:2] == ["python3", "-c"]

    subprocess.run([sys.executable, *arguments[1:]], check=True)

    counts = [db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
              for table in ("counted_reader", "counted_day", "reaction")]
    assert counts == [0, 0, 2]


def test_the_command_after_a_restore_makes_no_database(tmp_path):
    [line] = [line for line in _readme_commands() if "counted_reader" in line]
    arguments = shlex.split(line.replace("/var/lib/aiportal/aiportal.db", str(tmp_path / "none.db")))
    assert subprocess.run([sys.executable, *arguments[1:]], capture_output=True, check=False).returncode != 0
    assert not (tmp_path / "none.db").exists()


def test_the_readme_deletes_the_replaced_database_and_its_companions():
    [line] = [line for line in _readme_commands() if line.startswith("rm ")]
    names = {f"/var/lib/aiportal/aiportal.db.replaced{end}" for end in ("", "-wal", "-shm", "-journal")}
    assert set(shlex.split(line)[2:]) == names


def test_the_newsrooms_time_limit_says_what_it_holds():
    lines = (_ROOT / "ops" / "dev" / "aiportal-newsroom.service").read_text(encoding="utf-8").splitlines()
    at = lines.index("TimeoutStartSec=115min")
    assert lines[at - 1] == "# 70 minutes for the edition, the interview and the lists; 25 for translations, 15 for paintings"
    assert "# 16 calls" not in "\n".join(lines)


def test_the_readme_says_when_to_begin_a_release():
    text = " ".join((_PUBLIC / "README.md").read_text(encoding="utf-8").split())
    assert "Begin a release while `aiportal-newsroom.service` is inactive" in text
