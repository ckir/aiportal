import gzip
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from aiportal.fetch import (
    FetchRefused,
    Page,
    _check_redirect,
    _parse,
    extract_text,
    fetch_page,
    is_public_address,
)

HTML = {"Content-Type": "text/html; charset=utf-8"}


def send(handler, status=200, headers=HTML, body=b""):
    handler.send_response(status)
    for name, value in headers.items():
        handler.send_header(name, value)
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def redirect(handler, location):
    send(handler, 302, {"Location": location})


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 5

    def handle(self):
        try:
            super().handle()
        except ConnectionResetError:
            pass  # the client may drop a kept-alive connection while the next request is awaited

    def do_GET(self):
        self.server.seen.append((self.path, self.headers))
        try:
            self.server.reply(self)
        except (BrokenPipeError, ConnectionResetError):
            # The client abandons bodies it refuses.
            self.close_connection = True

    def log_message(self, format, *args):
        pass


class _Server(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        # A client that has closed the connection is no news; anything else is.
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


@pytest.fixture
def server():
    """A local HTTP server; a test sets `reply(handler)` and reads `seen`."""
    httpd = _Server(("127.0.0.1", 0), _Handler)
    yield from _serve(httpd)


def _serve(httpd):
    httpd.daemon_threads = False  # server_close() then joins the handler threads
    httpd.port = httpd.server_address[1]
    httpd.seen = []
    httpd.reply = lambda handler: send(handler, body=b"<p>ok</p>")
    thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()
    thread.join()


def fetch(server, url=None, **overrides):
    options = {
        "allowed_hosts": frozenset({"127.0.0.1"}),
        "allowed_ports": frozenset({server.port}),
        "address_ok": lambda a: True,
    }
    options.update(overrides)
    return fetch_page(url or f"http://127.0.0.1:{server.port}/", **options)


def refusal(server, url=None, **overrides):
    with pytest.raises(FetchRefused) as caught:
        fetch(server, url, **overrides)
    return caught.value.reason


@pytest.mark.parametrize("addr", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "100.64.0.1", "224.0.0.1", "240.0.0.1",
                                  "0.0.0.0", "::1", "fc00::1", "::ffff:127.0.0.1", "64:ff9b::7f00:1", "not-an-address",
                                  "::127.0.0.1", "::ffff:0:127.0.0.1", "fec0::1", "192.88.99.1", "2002:7f00:1::1",
                                  "2001:0:4136:e378:8000:63bf:3fff:fdd2", "2001:db8::1", "ff02::1"])
def test_non_global_addresses_are_not_public(addr): assert not is_public_address(addr)


@pytest.mark.parametrize("addr", ["93.184.216.34", "::ffff:93.184.216.34", "2606:4700:4700::1111"])
def test_public_address_is_public(addr): assert is_public_address(addr)


def test_default_refuses_local_server(server):
    with pytest.raises(FetchRefused) as caught:
        fetch_page(f"http://127.0.0.1:{server.port}/", allowed_hosts=frozenset({"127.0.0.1"}),
                   allowed_ports=frozenset({server.port}))
    assert caught.value.reason == "private_address"


def test_scheme(server):
    assert refusal(server, "file:///etc/passwd") == "scheme"
    assert refusal(server, "ftp://h/x") == "scheme"


def test_host_not_allowed(server):
    port = server.port
    assert refusal(server, allowed_hosts=frozenset({"other.example"})) == "host_not_allowed"
    assert refusal(server, f"http://user@127.0.0.1:{port}/") == "host_not_allowed"
    assert refusal(server, f"http://user:pw@127.0.0.1:{port}/") == "host_not_allowed"
    with pytest.raises(FetchRefused) as caught:  # the default allowed_ports
        fetch_page(f"http://127.0.0.1:{port}/", allowed_hosts=frozenset({"127.0.0.1"}), address_ok=lambda a: True)
    assert caught.value.reason == "host_not_allowed"


def test_host_match_ignores_case_and_trailing_dot(server):
    page = fetch(server, f"http://LOCALHOST.:{server.port}/", allowed_hosts=frozenset({"localhost"}))
    assert page.html == "<p>ok</p>"


def test_redirect_to_other_host_refused(server):
    server.reply = lambda h: redirect(h, "http://other.example/")
    assert refusal(server) == "redirect_other_host"


def test_redirect_to_other_port_refused(server):
    other = server.port - 1
    server.reply = lambda h: redirect(h, f"http://127.0.0.1:{other}/")
    assert refusal(server, allowed_ports=frozenset({server.port, other})) == "redirect_other_host"


def test_relative_redirect_is_followed(server):
    server.reply = lambda h: redirect(h, "/final") if h.path == "/" else send(h, body=b"<p>done</p>")
    page = fetch(server)
    assert page.url.endswith("/final")
    assert page.html == "<p>done</p>"


def test_redirect_without_location_is_network(server):
    server.reply = lambda h: send(h, 302, {})
    assert refusal(server) == "network"


def test_too_many_redirects(server):
    server.reply = lambda h: redirect(h, "/loop")
    assert refusal(server) == "too_many_redirects"


def test_status(server):
    server.reply = lambda h: send(h, 404)
    assert refusal(server) == "status"


def test_too_large(server):
    def reply(h):
        h.send_response(200)
        h.send_header("Content-Type", "text/html")
        h.send_header("Transfer-Encoding", "chunked")
        h.end_headers()
        for _ in range(4):
            h.wfile.write(b"1f4\r\n" + b"x" * 500 + b"\r\n")
        h.wfile.write(b"0\r\n\r\n")

    server.reply = reply
    assert refusal(server, max_bytes=1000) == "too_large"


def test_gzip_body_is_inflated_and_bounded(server):
    headers = {**HTML, "Content-Encoding": "gzip"}
    server.reply = lambda h: send(h, headers=headers, body=gzip.compress(b"<p>small</p>"))
    assert fetch(server).html == "<p>small</p>"
    bomb = gzip.compress(bytes(1_000_000))
    assert len(bomb) < 5000  # only the inflate bound can refuse it
    server.reply = lambda h: send(h, headers=headers, body=bomb)
    assert refusal(server, max_bytes=5000) == "too_large"


def test_data_after_the_gzip_body_is_refused(server):
    headers = {**HTML, "Content-Encoding": "gzip"}
    whole = gzip.compress(b"<p>small</p>")
    server.reply = lambda h: send(h, headers=headers, body=whole + b"<p>smuggled</p>")
    assert refusal(server) == "network"
    server.reply = lambda h: send(h, headers=headers, body=whole + gzip.compress(b"<p>second</p>"))
    assert refusal(server) == "network"


def test_body_shorter_than_its_stated_length_is_refused(server):
    def reply(h):
        h.send_response(200)
        h.send_header("Content-Type", "text/html; charset=utf-8")
        h.send_header("Content-Length", "100")
        h.end_headers()
        h.wfile.write(b"<p>cut")
        h.close_connection = True

    server.reply = reply
    assert refusal(server) == "network"


def test_gzip_body_that_stops_before_its_end_is_refused(server):
    headers = {**HTML, "Content-Encoding": "gzip"}
    whole = gzip.compress(b"<p>small</p>")
    # The stated length is honest, so only the unfinished stream can show the cut.
    server.reply = lambda h: send(h, headers=headers, body=whole[:-8])
    assert refusal(server) == "network"


@pytest.mark.parametrize("charset", ["punycode", "PUNYCODE", '"punycode"'])
def test_punycode_charset_is_read_as_utf8(server, charset):
    server.reply = lambda h: send(h, headers={"Content-Type": f"text/html; charset={charset}"},
                                  body="<p>a-b caf\u00e9</p>".encode())
    assert fetch(server).html == "<p>a-b caf\u00e9</p>"


def test_not_html(server):
    server.reply = lambda h: send(h, headers={"Content-Type": "application/pdf"}, body=b"%PDF")
    assert refusal(server) == "not_html"
    server.reply = lambda h: send(h, headers={"Content-Type": "text/html", "Content-Encoding": "br"}, body=b"x")
    assert refusal(server) == "not_html"


def test_content_type_with_charset(server):
    server.reply = lambda h: send(h, headers={"Content-Type": "text/html; charset=iso-8859-1"}, body=b"caf\xe9")
    assert "café" in fetch(server).html


def test_slow_body_hits_the_overall_deadline(server):
    def reply(h):
        h.send_response(200)
        h.send_header("Content-Type", "text/html")
        h.send_header("Content-Length", "50")
        h.end_headers()
        for _ in range(50):
            h.wfile.write(b"x")
            time.sleep(0.2)

    server.reply = reply
    started = time.monotonic()
    assert refusal(server, timeout_s=1) == "timeout"
    assert time.monotonic() - started < 3


def test_connection_refused_is_network(server):
    # Bound but never listening: the port stays ours and refuses connections.
    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))
        port = closed.getsockname()[1]
        assert refusal(server, f"http://127.0.0.1:{port}/", allowed_ports=frozenset({port})) == "network"


def test_tls_is_checked_against_the_host_name(server, monkeypatch):
    names = []

    def record(self, sock, *args, server_hostname=None, **kwargs):
        names.append(server_hostname)
        raise ssl.SSLError("recorded")

    monkeypatch.setattr(ssl.SSLContext, "wrap_socket", record)
    reason = refusal(server, f"https://localhost:{server.port}/", allowed_hosts=frozenset({"localhost"}))
    assert names[0] == "localhost"
    assert set(names) == {"localhost"}
    assert reason == "network"


def test_connects_to_the_address_it_tested(server, monkeypatch):
    real = socket.getaddrinfo
    calls = []
    checked = []

    def fake(host, port, *args, **kwargs):
        if host != "pinned.example":
            return real(host, port, *args, **kwargs)
        calls.append(host)
        address = "127.0.0.1" if len(calls) == 1 else "127.0.0.2"
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (address, port))]

    def address_ok(address):
        checked.append(address)
        return True

    monkeypatch.setattr(socket, "getaddrinfo", fake)
    page = fetch(server, f"http://pinned.example:{server.port}/",
                 allowed_hosts=frozenset({"pinned.example"}), address_ok=address_ok)
    assert page.html == "<p>ok</p>"
    assert "127.0.0.1" in checked
    assert server.seen[0][1]["Host"] == f"pinned.example:{server.port}"


def test_fetches_allowed_page(server):
    url = f"http://127.0.0.1:{server.port}/"
    assert fetch(server, url) == Page(url=url, html="<p>ok</p>")
    assert server.seen[0][1]["User-Agent"] == "aiportal/0.1"


def test_extract_prefers_article_and_drops_script():
    html = "<nav><p>Menu</p></nav><article><p>First.</p><script>x()</script><p> Second\n line. </p><p></p></article>"
    assert extract_text(html) == "First.\n\nSecond line."


def test_extract_falls_back_to_all_paragraphs():
    assert extract_text("<div><p>A</p><p>B</p></div>") == "A\n\nB"


def test_extract_drops_script_style_and_nav_without_article():
    assert extract_text("<nav><p>Menu</p></nav><p>A<script>x()</script><style>y{}</style></p><p>B</p>") == "A\n\nB"


@pytest.mark.parametrize("charset, body", [("utf-7", b"<p>+2AA-</p>"), ("raw_unicode_escape", rb"<p>\ud800</p>")])
def test_decoded_text_has_no_lone_surrogate(server, charset, body):
    server.reply = lambda h: send(h, headers={"Content-Type": f"text/html; charset={charset}"}, body=body)
    assert fetch(server).html.encode("utf-8")


def test_one_private_answer_among_public_ones_refuses_the_host(server, monkeypatch):
    real = socket.getaddrinfo

    def fake(host, port, *args, **kwargs):
        if host != "mixed.example":
            return real(host, port, *args, **kwargs)
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (address, port))
                for address in ("127.0.0.1", "127.0.0.2")]

    monkeypatch.setattr(socket, "getaddrinfo", fake)
    reason = refusal(server, f"http://mixed.example:{server.port}/",
                     allowed_hosts=frozenset({"mixed.example"}), address_ok=lambda a: a == "127.0.0.1")
    assert reason == "private_address"
    assert server.seen == []


def test_https_is_never_downgraded_even_on_the_same_port():
    with pytest.raises(FetchRefused) as caught:
        _check_redirect(_parse("https://h.example:8443/"), _parse("http://h.example:8443/"))
    assert caught.value.reason == "redirect_other_host"


def test_upgrade_between_the_default_ports_is_allowed():
    _check_redirect(_parse("http://h.example:80/"), _parse("https://h.example:443/"))


def test_redirect_that_adds_a_user_is_refused(server):
    server.reply = lambda h: redirect(h, f"http://user@127.0.0.1:{server.port}/final")
    assert refusal(server) == "host_not_allowed"
    assert [path for path, _ in server.seen] == ["/"]


def test_one_deadline_covers_every_redirect(server):
    def reply(h):
        time.sleep(0.4)
        hop = int(h.path.strip("/") or 0)
        if hop < 3:
            redirect(h, f"/{hop + 1}")
        else:
            send(h, body=b"<p>done</p>")

    server.reply = reply
    assert refusal(server, timeout_s=1) == "timeout"


def test_identity_encoding_is_no_encoding(server):
    server.reply = lambda h: send(h, headers={**HTML, "Content-Encoding": "identity"}, body=b"<p>plain</p>")
    assert fetch(server).html == "<p>plain</p>"
    server.reply = lambda h: send(h, headers={**HTML, "Content-Encoding": "br"}, body=b"x")
    assert refusal(server) == "not_html"


def resolve_as(monkeypatch, name, *addresses):
    """Make `name` resolve to these addresses; every other name resolves as usual."""
    real = socket.getaddrinfo

    def fake(host, port, *args, **kwargs):
        if host != name:
            return real(host, port, *args, **kwargs)
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (address, port)) for address in addresses]

    monkeypatch.setattr(socket, "getaddrinfo", fake)


def test_name_resolution_is_bounded_by_the_time_limit(server, monkeypatch):
    real = socket.getaddrinfo
    release = threading.Event()
    lookups = []

    def stuck(host, port, *args, **kwargs):
        if host != "stuck.example":
            return real(host, port, *args, **kwargs)
        lookups.append(threading.current_thread())
        release.wait(5)
        return real("127.0.0.1", port, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", stuck)
    started = time.monotonic()
    try:
        reason = refusal(server, f"http://stuck.example:{server.port}/",
                         allowed_hosts=frozenset({"stuck.example"}), timeout_s=0.5)
        elapsed = time.monotonic() - started
    finally:
        release.set()
    assert reason == "timeout"
    assert elapsed < 3
    assert lookups[0].daemon
    lookups[0].join(5)
    assert server.seen == []  # the late answer is not used


def test_name_resolution_error_reaches_the_caller(server, monkeypatch):
    def fail(*args, **kwargs):
        raise socket.gaierror(socket.EAI_NONAME, "no such name")

    monkeypatch.setattr(socket, "getaddrinfo", fail)
    assert refusal(server, timeout_s=2) == "network"


def fake_connects(monkeypatch, waits):
    """127.0.0.2 and .3 never answer, .4 refuses; nothing is sent to any of them."""

    class Fake(socket.socket):
        def connect(self, address):
            if address[0] in ("127.0.0.2", "127.0.0.3"):
                waits.append(self.gettimeout())
                time.sleep(self.gettimeout())
                raise TimeoutError
            if address[0] == "127.0.0.4":
                raise ConnectionRefusedError
            return super().connect(address)

    monkeypatch.setattr(socket, "socket", Fake)


def test_one_slow_address_leaves_time_for_the_next(server, monkeypatch):
    waits = []
    resolve_as(monkeypatch, "two.example", "127.0.0.2", "127.0.0.1")
    fake_connects(monkeypatch, waits)
    page = fetch(server, f"http://two.example:{server.port}/", allowed_hosts=frozenset({"two.example"}), timeout_s=4)
    assert page.html == "<p>ok</p>"
    assert 1 < waits[0] <= 2


def test_each_address_gets_its_share_of_the_time_left(server, monkeypatch):
    waits = []
    resolve_as(monkeypatch, "three.example", "127.0.0.2", "127.0.0.3", "127.0.0.4")
    fake_connects(monkeypatch, waits)
    reason = refusal(server, f"http://three.example:{server.port}/",
                     allowed_hosts=frozenset({"three.example"}), timeout_s=3)
    assert reason == "network"  # the last one failed with time left
    assert len(waits) == 2
    assert all(0.5 < wait <= 1 for wait in waits)


def test_last_slow_address_is_a_timeout(server, monkeypatch):
    waits = []
    resolve_as(monkeypatch, "slow.example", "127.0.0.2", "127.0.0.3")
    fake_connects(monkeypatch, waits)
    reason = refusal(server, f"http://slow.example:{server.port}/",
                     allowed_hosts=frozenset({"slow.example"}), timeout_s=0.6)
    assert reason == "timeout"
    assert len(waits) == 2


def test_space_and_non_ascii_in_the_path_are_percent_encoded(server):
    url = f"http://127.0.0.1:{server.port}/a b/\u00e9\u0080\U0001f600?q=\u00fc x&p=%41%zz~|"
    assert fetch(server, url) == Page(url=url, html="<p>ok</p>")
    assert server.seen[0][0] == "/a%20b/%C3%A9%C2%80%F0%9F%98%80?q=%C3%BC%20x&p=%41%zz~|"


@pytest.mark.parametrize("char", ["\x00", "\x01", "\x1f", "\x7f", "\ud800"])
def test_unsendable_characters_in_the_path_are_refused(server, char):
    assert refusal(server, f"http://127.0.0.1:{server.port}/a{char}b") == "network"
    assert server.seen == []


def as_sent(text):
    """A header value that goes over the wire as the UTF-8 bytes of `text`."""
    return text.encode().decode("latin-1")


def test_utf8_bytes_in_location_are_percent_encoded(server):
    target = as_sent("/caf\u00e9/\u00c5\u00e0?q=\u00fc")
    server.reply = lambda h: redirect(h, target) if h.path == "/" else send(h, body=b"<p>done</p>")
    page = fetch(server)
    assert server.seen[1][0] == "/caf%C3%A9/%C3%85%C3%A0?q=%C3%BC"
    assert page.url == f"http://127.0.0.1:{server.port}/caf%C3%A9/%C3%85%C3%A0?q=%C3%BC"


@pytest.mark.parametrize("host", ["127.0.0.1\u00e9", "127.0.0.\u00ad1", "127.0.0.1\u00a0", "127\u30020\u30020\u30021",
                                  "\uff11\uff12\uff17.0.0.1"])
def test_non_ascii_in_the_location_host_is_refused(server, host):
    location = as_sent(f"http://{host}:{server.port}/final")
    server.reply = lambda h: redirect(h, location) if h.path == "/" else send(h, body=b"<p>done</p>")
    assert refusal(server) == "redirect_other_host"
    assert [path for path, _ in server.seen] == ["/"]


_ENDS_PARAGRAPH = [
    "address", "article", "aside", "blockquote", "center", "details", "dialog", "dir", "div", "dl",
    "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header",
    "hgroup", "hr", "li", "dt", "dd", "main", "menu", "nav", "ol", "p", "pre", "search", "section", "summary",
    "table", "ul",
]


@pytest.mark.parametrize("tag", _ENDS_PARAGRAPH)
def test_block_tag_ends_an_open_paragraph(tag):
    assert extract_text(f"<p>A<{tag}>B").split("\n\n")[0] == "A"
    assert extract_text(f"<p>A</{tag}>B") == "A"


def test_only_paragraphs_are_kept_after_an_unclosed_one():
    assert extract_text("<p>A<h2>Head</h2><ul><li>item</ul><p>B<div>loose</div>") == "A\n\nB"
    assert extract_text("<p>A<nav><p>Menu</nav>tail") == "A"
    assert extract_text("<p>A<script>x()</script>B<style>y{}</style>C") == "ABC"


def test_unclosed_paragraph_in_an_article_stays_preferred():
    assert extract_text("<p>Out<article><p>In</article>after<p>Tail") == "In"
    assert extract_text("<main><p>In</main><p>Out") == "In"


@pytest.mark.parametrize("error, printed", [(ConnectionAbortedError, False), (ValueError, True)])
def test_the_test_server_is_silent_only_for_a_closed_connection(server, capsys, error, printed):
    def reply(h):
        raise error("from the reply")

    server.reply = reply
    assert refusal(server) == "network"
    assert ("Exception occurred" in capsys.readouterr().err) is printed


def certificate(folder, name):
    openssl = shutil.which("openssl")
    if openssl is None:
        pytest.skip("the openssl program is not there")
    cert, key = folder / f"{name}.crt", folder / f"{name}.key"
    subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", f"/CN={name}",
                    "-addext", f"subjectAltName=DNS:{name}", "-keyout", str(key), "-out", str(cert)],
                   check=True, capture_output=True)
    return cert, key


@pytest.fixture
def tls_server(tmp_path, request, monkeypatch):
    """An HTTPS server for tls.example; the parameter is the name in its certificate."""
    cert, key = certificate(tmp_path, getattr(request, "param", "tls.example"))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    httpd = _Server(("127.0.0.1", 0), _Handler)
    httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
    httpd.cert = cert
    resolve_as(monkeypatch, "tls.example", "127.0.0.1")
    yield from _serve(httpd)


def trust(monkeypatch, cert):
    real = ssl.create_default_context

    def trusting():
        context = real()
        context.load_verify_locations(cert)
        return context

    monkeypatch.setattr(ssl, "create_default_context", trusting)


def https(server):
    return {"url": f"https://tls.example:{server.port}/", "allowed_hosts": frozenset({"tls.example"})}


def test_https_page_is_fetched(tls_server, monkeypatch):
    trust(monkeypatch, tls_server.cert)
    assert fetch(tls_server, **https(tls_server)) == Page(url=https(tls_server)["url"], html="<p>ok</p>")
    assert tls_server.seen[0][1]["Host"] == f"tls.example:{tls_server.port}"


def test_https_with_an_untrusted_certificate_is_refused(tls_server):
    assert refusal(tls_server, **https(tls_server)) == "network"
    assert tls_server.seen == []


@pytest.mark.parametrize("tls_server", ["other.example"], indirect=True)
def test_https_with_a_certificate_for_another_name_is_refused(tls_server, monkeypatch):
    trust(monkeypatch, tls_server.cert)
    assert refusal(tls_server, **https(tls_server)) == "network"
    assert tls_server.seen == []
