import gzip
import socket
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from aiportal.fetch import FetchRefused, Page, _check_redirect, _parse, extract_text, fetch_page, is_public_address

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


@pytest.fixture
def server():
    """A local HTTP server; a test sets `reply(handler)` and reads `seen`."""
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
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
