"""Fetch a web page without ever reaching a local or private address.

The addresses come from untrusted feeds and this runs on a public server, so
every rule here is a security boundary. Standard library only.
"""

import codecs
import http.client
import io
import ipaddress
import re
import socket
import ssl
import threading
import time
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import NamedTuple
from urllib.parse import quote, urljoin, urlsplit

_DEFAULT_PORTS = {"http": 80, "https": 443}
_REDIRECTS = frozenset({301, 302, 303, 307, 308})
_MAX_REDIRECTS = 3
_HTML_TYPES = frozenset({"text/html", "application/xhtml+xml"})
# Translates IPv4 addresses, private ones included, yet counts as global.
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
# The only IPv6 block handed out as global unicast; outside it `is_global` is
# also true for loopback look-alikes and the old site-local range.
_GLOBAL_UNICAST_V6 = ipaddress.ip_network("2000::/3")
# The retired 6to4 relay anycast block, which `is_global` accepts.
_RELAY_ANYCAST = ipaddress.ip_network("192.88.99.0/24")
_CHUNK = 65536
# A request line carries neither; control characters stay, for http.client to refuse.
_TO_ENCODE_IN_PATH = re.compile("[ \x80-\U0010ffff]")
# http.client reads a header as latin-1: each of these stands for one byte sent.
_HIGH_BYTE = re.compile("[\x80-\xff]")
# As in the HTML standard, a start or end tag of these ends an open paragraph.
_ENDS_PARAGRAPH = frozenset({
    "address", "article", "aside", "blockquote", "center", "details", "dialog", "dir", "div", "dl",
    "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header",
    "hgroup", "hr", "li", "dt", "dd", "main", "menu", "nav", "ol", "p", "pre", "search", "section", "summary",
    "table", "ul",
})


@dataclass(frozen=True)
class Page:
    url: str
    html: str


class FetchRefused(Exception):
    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


def is_public_address(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if not ip.is_global or ip.is_multicast:
        return False
    if ip.version == 4:
        return ip not in _RELAY_ANYCAST
    return ip in _GLOBAL_UNICAST_V6 and ip not in _NAT64


def fetch_page(
    url: str,
    *,
    allowed_hosts: frozenset[str],
    allowed_ports: frozenset[int] = frozenset({80, 443}),
    max_bytes: int = 2_000_000,
    timeout_s: float = 15.0,
    address_ok: Callable[[str], bool] = is_public_address,
) -> Page:
    deadline = time.monotonic() + timeout_s
    try:
        hosts = frozenset(_normalise_host(host) for host in allowed_hosts)
        return _follow(url, hosts, allowed_ports, max_bytes, deadline, address_ok)
    except FetchRefused:
        raise
    except TimeoutError:
        raise FetchRefused("timeout", "the fetch took too long") from None
    except Exception:  # noqa: BLE001 - see below
        # Whatever a hostile server or address provokes, only FetchRefused leaves.
        if time.monotonic() >= deadline:
            raise FetchRefused("timeout", "the fetch took too long") from None
        raise FetchRefused("network", "the page could not be fetched") from None


class _Target(NamedTuple):
    url: str
    scheme: str
    host: str
    port: int
    has_user: bool
    path: str


def _normalise_host(host: str) -> str:
    return host.lower().removesuffix(".")


def _parse(url: str) -> _Target:
    """The one reading of an address; every later step uses only this."""
    try:
        parts = urlsplit(url)
        if parts.scheme not in _DEFAULT_PORTS:
            raise FetchRefused("scheme", "only http and https are fetched")
        port = parts.port
    except ValueError:
        raise FetchRefused("host_not_allowed", "the address cannot be read") from None
    path = parts.path or "/"
    if parts.query:
        path = f"{path}?{parts.query}"
    path = _TO_ENCODE_IN_PATH.sub(lambda found: quote(found[0]), path)
    return _Target(
        url=url,
        scheme=parts.scheme,
        host=_normalise_host(parts.hostname or ""),
        port=_DEFAULT_PORTS[parts.scheme] if port is None else port,
        has_user="@" in parts.netloc,
        path=path,
    )


def _follow(url, hosts, allowed_ports, max_bytes, deadline, address_ok) -> Page:
    target = _parse(url)
    redirects = 0
    while True:
        if target.host not in hosts or target.has_user or target.port not in allowed_ports:
            raise FetchRefused("host_not_allowed", "the host or port is not allowed")
        location, html = _get(target, max_bytes, deadline, address_ok)
        if location is None:
            _remaining(deadline)
            return Page(url=target.url, html=html)
        location = _HIGH_BYTE.sub(lambda found: f"%{ord(found[0]):02X}", location)
        following = _parse(urljoin(target.url, location))
        _check_redirect(target, following)
        redirects += 1
        if redirects > _MAX_REDIRECTS:
            raise FetchRefused("too_many_redirects", "too many redirects")
        target = following


def _check_redirect(old: _Target, new: _Target) -> None:
    upgrade_between_defaults = (old.scheme, old.port, new.scheme, new.port) == ("http", 80, "https", 443)
    if (
        new.host != old.host
        or (old.scheme == "https" and new.scheme == "http")
        or (new.port != old.port and not upgrade_between_defaults)
    ):
        raise FetchRefused("redirect_other_host", "redirect to another host, port or a weaker scheme")


def _remaining(deadline: float) -> float:
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError
    return left


def _resolve(host: str, port: int, deadline: float) -> list:
    """getaddrinfo takes no time limit, so a thread runs it and is abandoned when the time is up."""
    outcome: list = []

    def look_up() -> None:
        try:
            outcome.append((socket.getaddrinfo(host, port, type=socket.SOCK_STREAM), None))
        except BaseException as error:  # noqa: BLE001 - handed to the caller, which raises it
            outcome.append((None, error))

    thread = threading.Thread(target=look_up, daemon=True)
    thread.start()
    thread.join(_remaining(deadline))
    if not outcome:
        raise TimeoutError
    answers, error = outcome[0]
    if error is not None:
        raise error
    return answers


def _connect(target: _Target, deadline: float, address_ok: Callable[[str], bool]) -> socket.socket:
    """Resolve once, test every answer, and connect only to a tested address."""
    answers = _resolve(target.host, target.port, deadline)
    if not all(address_ok(answer[4][0]) for answer in answers):
        raise FetchRefused("private_address", "the host resolves to an address that is not public")
    for tried, (family, kind, protocol, _, address) in enumerate(answers):
        sock = None
        try:
            sock = socket.socket(family, kind, protocol)
            # A share of the time left, so that one silent address cannot use it all.
            sock.settimeout(_remaining(deadline) / (len(answers) - tried))
            sock.connect(address)
            return sock
        except OSError:
            if sock is not None:
                sock.close()
            _remaining(deadline)
    raise FetchRefused("network", "no address accepted the connection")


class _DeadlineReader(io.RawIOBase):
    """Gives every single receive only the time left, so a trickle cannot outlast it."""

    def __init__(self, sock: socket.socket, deadline: float) -> None:
        self._sock = sock
        self._deadline = deadline

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        self._sock.settimeout(_remaining(self._deadline))
        return self._sock.recv_into(buffer)


class _DeadlineSocket:
    """The three socket methods http.client uses, on an already connected socket."""

    def __init__(self, sock: socket.socket, deadline: float) -> None:
        self._sock = sock
        self._deadline = deadline

    def sendall(self, data: bytes) -> None:
        self._sock.settimeout(_remaining(self._deadline))
        self._sock.sendall(data)

    def makefile(self, mode: str) -> io.BufferedReader:
        return io.BufferedReader(_DeadlineReader(self._sock, self._deadline))

    def close(self) -> None:
        """Nothing: http.client closes before the body is read; the owner closes."""


def _get(target: _Target, max_bytes: int, deadline: float, address_ok) -> tuple[str | None, str]:
    """One request. Returns (Location, "") for a redirect, else (None, html)."""
    with _connect(target, deadline, address_ok) as sock:
        if target.scheme != "https":
            return _exchange(sock, target, max_bytes, deadline)
        context = ssl.create_default_context()
        sock.settimeout(_remaining(deadline))
        with context.wrap_socket(sock, server_hostname=target.host) as secured:
            return _exchange(secured, target, max_bytes, deadline)


def _exchange(sock: socket.socket, target: _Target, max_bytes: int, deadline: float) -> tuple[str | None, str]:
    host = f"[{target.host}]" if ":" in target.host else target.host
    if target.port != _DEFAULT_PORTS[target.scheme]:
        host = f"{host}:{target.port}"
    connection = http.client.HTTPConnection(target.host, target.port)
    connection.sock = _DeadlineSocket(sock, deadline)
    connection.request(
        "GET",
        target.path,
        headers={"Host": host, "User-Agent": "aiportal/0.1", "Accept-Encoding": "identity"},
    )
    with connection.getresponse() as response:
        if response.status in _REDIRECTS:
            location = response.getheader("Location")
            if location is None:
                raise FetchRefused("network", "redirect without a Location")
            return location, ""
        if response.status != 200:
            raise FetchRefused("status", f"the server answered {response.status}")
        content_type = response.getheader("Content-Type", "")
        if content_type.split(";")[0].strip().lower() not in _HTML_TYPES:
            raise FetchRefused("not_html", "the answer is not an HTML page")
        encoding = response.getheader("Content-Encoding", "").strip().lower()
        if encoding not in ("", "identity", "gzip"):
            raise FetchRefused("not_html", "the content encoding is not supported")
        body = _read_body(response, encoding == "gzip", max_bytes, deadline)
        return None, _decode(body, content_type)


def _read_body(response: http.client.HTTPResponse, gzipped: bool, max_bytes: int, deadline: float) -> bytes:
    inflater = zlib.decompressobj(wbits=16 + zlib.MAX_WBITS) if gzipped else None
    body = bytearray()
    received = 0
    while True:
        _remaining(deadline)
        chunk = response.read1(_CHUNK)
        if not chunk:
            break
        received += len(chunk)
        if received > max_bytes:
            raise FetchRefused("too_large", "the page is too large")
        if inflater is None:
            body += chunk
            continue
        while chunk:
            # One byte over the limit is enough to know; max_length 0 would mean none.
            body += inflater.decompress(chunk, max_bytes - len(body) + 1)
            if len(body) > max_bytes:
                raise FetchRefused("too_large", "the page is too large")
            if inflater.unused_data:
                raise FetchRefused("network", "data after the end of the gzip body")
            chunk = inflater.unconsumed_tail
    # read1 reports an early close as a plain end of body.
    if response.length or (inflater is not None and not inflater.eof):
        raise FetchRefused("network", "the body ended early")
    return bytes(body)


def _decode(body: bytes, content_type: str) -> str:
    charset = "utf-8"
    for parameter in content_type.split(";")[1:]:
        name, _, value = parameter.partition("=")
        if name.strip().lower() == "charset":
            charset = value.strip().strip("\"'")
    try:
        # The server picks the name, and punycode takes quadratic time.
        if codecs.lookup(charset).name == "punycode":
            charset = "utf-8"
        text = body.decode(charset, "replace")
    except (LookupError, ValueError):
        text = body.decode("utf-8", "replace")
    # Some codecs decode to lone surrogates, which cannot be written as UTF-8.
    return text.encode("utf-8", "replace").decode("utf-8")


class _Paragraphs(HTMLParser):
    _DROPPED = frozenset({"script", "style", "nav"})
    _PREFERRED = frozenset({"article", "main"})

    def __init__(self) -> None:
        super().__init__()
        self.everywhere: list[str] = []
        self.preferred: list[str] = []
        self._dropped = 0
        self._inside = 0
        self._open: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in _ENDS_PARAGRAPH:
            self.flush()
        if tag in self._DROPPED:
            self._dropped += 1
        elif self._dropped:
            return
        elif tag in self._PREFERRED:
            self._inside += 1
        elif tag == "p":
            self._open = []
        elif tag == "br" and self._open is not None:
            self._open.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in _ENDS_PARAGRAPH:
            self.flush()
        if tag in self._DROPPED:
            self._dropped = max(self._dropped - 1, 0)
        elif self._dropped:
            return
        elif tag in self._PREFERRED:
            self._inside = max(self._inside - 1, 0)

    def handle_data(self, data: str) -> None:
        if not self._dropped and self._open is not None:
            self._open.append(data)

    def flush(self) -> None:
        if self._open is None:
            return
        text = " ".join("".join(self._open).split())
        self._open = None
        if text:
            self.everywhere.append(text)
            if self._inside:
                self.preferred.append(text)


def extract_text(html: str) -> str:
    parser = _Paragraphs()
    parser.feed(html)
    parser.close()
    parser.flush()
    return "\n\n".join(parser.preferred or parser.everywhere)
