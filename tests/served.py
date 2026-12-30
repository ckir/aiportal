"""A real gunicorn serving the front desk on a Unix socket under the shipped configuration, for the tests."""

import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, suppress
from pathlib import Path

import httpx
from conftest import FROZEN_ENV
from frontdesk_app import OPERATOR_TOML
from test_frontdesk_config import GOOD

CONFIGURATION = Path(__file__).resolve().parents[1] / "ops" / "public" / "gunicorn.conf.py"
SOURCE_TREE = Path(__file__).resolve().parents[1] / "src"


def with_setting(text: str, key: str, value: str) -> str:
    """The front desk's settings with one line changed."""
    changed, count = re.subn(rf"(?m)^{key} = .*$", lambda _: f"{key} = {value}", text)
    assert count == 1
    return changed


FRONTDESK = with_setting(
    with_setting(with_setting(GOOD, "site_url", '"https://kirgoussios.com"'), "cookie_secure", "true"),
    "client_address_header", '"X-Aiportal-Client-Address"',
)


def command(app: str | None = None) -> list[str]:
    return [sys.executable, "-m", "gunicorn", "-c", str(CONFIGURATION), *([app] if app else [])]


def environment(folder: Path, socket_path: Path, frontdesk: str | None = None) -> dict[str, str]:
    """The server's whole environment, and the files it names: nothing of the test's or of the machine's."""
    for name in ("home", "run"):
        (folder / name).mkdir(exist_ok=True)
    (folder / "settings.toml").write_text("", encoding="utf-8")
    (folder / "frontdesk.toml").write_text(FRONTDESK if frontdesk is None else frontdesk, encoding="utf-8")
    (folder / "operator.toml").write_text(OPERATOR_TOML, encoding="utf-8")
    return {
        "PATH": os.environ.get("PATH", os.defpath),
        "HOME": str(folder / "home"),
        "XDG_RUNTIME_DIR": str(folder / "run"),
        # Then this tree's source: without it gunicorn imports whatever aiportal is installed.
        "PYTHONPATH": os.pathsep.join([str(folder), str(SOURCE_TREE)]),
        "PYTHONDONTWRITEBYTECODE": "1",  # no `__pycache__` beside gunicorn's settings in the repository
        **FROZEN_ENV,
        "AIPORTAL_SETTINGS_FILE": str(folder / "settings.toml"),
        "AIPORTAL_DB_FILE": str(folder / "a.db"),
        "AIPORTAL_DATA_DIR": str(folder / "data"),
        "AIPORTAL_COOKIE_SECRET_FILE": str(folder / "cookie.secret"),
        "AIPORTAL_FRONTDESK_FILE": str(folder / "frontdesk.toml"),
        "AIPORTAL_SOCKET": str(socket_path),
    }


@contextmanager
def socket_folder() -> Iterator[Path]:
    # A Unix socket's path may hold about 107 characters; pytest's folders can be longer.
    folder = Path(tempfile.mkdtemp(prefix="fd-"))
    try:
        yield folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def start(arguments: list[str], env: Mapping[str, str], folder: Path) -> subprocess.Popen:
    """Everything the process writes goes to `folder`/output.log."""
    with (folder / "output.log").open("wb") as output:
        # A session of its own, so that the workers can be killed with the master.
        return subprocess.Popen(arguments, env=env, cwd=folder, stdin=subprocess.DEVNULL, stdout=output,
                                stderr=output, start_new_session=True)


def end(process: subprocess.Popen) -> int:
    """SIGTERM, then SIGKILL after 40 s; the exit code."""
    process.terminate()
    try:
        return process.wait(40)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        return process.wait()
    finally:
        with suppress(ProcessLookupError):  # nothing is left of the group after a clean stop
            os.killpg(process.pid, signal.SIGKILL)


def wait_until_up(process: subprocess.Popen, socket_path: Path) -> None:
    """Returns when the socket accepts, or when the process has ended: some tests want that."""
    deadline = time.monotonic() + 15
    while process.poll() is None:
        with socket.socket(socket.AF_UNIX) as connection, suppress(OSError):
            connection.connect(str(socket_path))
            return
        assert time.monotonic() < deadline, "the server did not open its socket within 15 s"
        time.sleep(0.05)


class Served:
    def __init__(self, process: subprocess.Popen, socket_path: Path, output_file: Path) -> None:
        self.process = process
        self.client = httpx.Client(transport=httpx.HTTPTransport(uds=str(socket_path)), base_url="http://frontdesk")
        self._socket_path = socket_path
        self._output_file = output_file
        self._code: int | None = None

    def raw(self, data: bytes, *, close: bool = False) -> bytes:
        """Sends the bytes (with `close`, then shuts down the writing side) and reads to the end or for 5 s."""
        deadline = time.monotonic() + 5
        answer = b""
        with socket.socket(socket.AF_UNIX) as connection:
            connection.settimeout(5)
            connection.connect(str(self._socket_path))
            # The server may answer and close with part of an over-long request unread.
            with suppress(ConnectionError, TimeoutError):
                connection.sendall(data)
                if close:
                    connection.shutdown(socket.SHUT_WR)
            with suppress(ConnectionError, TimeoutError):
                while (left := deadline - time.monotonic()) > 0:
                    connection.settimeout(left)
                    if not (chunk := connection.recv(65536)):
                        break
                    answer += chunk
        return answer

    def output(self) -> str:
        return self._output_file.read_text(encoding="utf-8", errors="replace")

    def stop(self) -> int:
        if self._code is None:
            self.client.close()  # an idle connection would hold up the server's stop
            self._code = end(self.process)
        return self._code


@contextmanager
def serve(folder: Path, *, frontdesk: str | None = None, app: str | None = None,
          env: Mapping[str, str] = {}) -> Iterator[Served]:
    with socket_folder() as sockets:
        socket_path = sockets / "s.sock"
        process = start(command(app), environment(folder, socket_path, frontdesk) | dict(env), folder)
        server = Served(process, socket_path, folder / "output.log")
        try:
            wait_until_up(process, socket_path)
            yield server
        finally:
            server.stop()
