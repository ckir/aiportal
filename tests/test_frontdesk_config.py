import re

import pytest

from aiportal.frontdesk.config import load_frontdesk_config
from aiportal.newsroom_config import ConfigError
from aiportal.settings import load_settings

# The bad files are made from this, not from the shipped one, which its owner may edit.
GOOD = """\
host = "127.0.0.1"
port = 31420
site_url = "http://127.0.0.1:31420"
min_votes_per_matchup = 5
min_matchups_for_rating = 3
rating_prior = 1.0
reactions_per_minute = 10
form_token_hours = 12
cookie_secure = false
client_address_header = ""
"""
KEYS = tuple(line.split(" = ")[0] for line in GOOD.splitlines())
COUNTS = ("port", "min_votes_per_matchup", "min_matchups_for_rating", "reactions_per_minute", "form_token_hours")


def _set(key, value):
    """The good file with one line changed (`value` None drops the line),
    or with a line added for a key that is not one of the settings."""
    if key not in KEYS:
        return f"{GOOD}\n{key} = {value}\n"
    line = "" if value is None else f"{key} = {value}"
    changed, count = re.subn(rf"(?m)^{key} = .*$", lambda _: line, GOOD)
    assert count == 1
    return changed


def _load(tmp_path, content):
    path = tmp_path / "frontdesk.toml"
    path.write_text(content, encoding="utf-8")
    return load_frontdesk_config(path)


def _assert_refused(tmp_path, key, value, problem):
    with pytest.raises(ConfigError) as error:
        _load(tmp_path, _set(key, value))
    assert str(error.value) == f"{tmp_path / 'frontdesk.toml'}: {key} {problem}"


def test_the_shipped_file_loads():
    # Its owner may change the rest; the host is what keeps the server on this machine.
    assert load_frontdesk_config(load_settings({}).frontdesk_file).host == "127.0.0.1"


@pytest.mark.parametrize("key", KEYS)
def test_a_missing_key_is_refused(tmp_path, key):
    _assert_refused(tmp_path, key, None, "is missing")


def test_an_unknown_key_is_refused(tmp_path):
    _assert_refused(tmp_path, "vote_range_v6_bits", "48", "is not a known key")


@pytest.mark.parametrize("value", ["0", "-1", "1.5", "true", '"5"'])
@pytest.mark.parametrize("key", COUNTS)
def test_a_setting_that_is_no_whole_number_of_1_or_more_is_refused(tmp_path, key, value):
    _assert_refused(tmp_path, key, value, "must be a whole number, 1 or more")


@pytest.mark.parametrize("value", ["1", "1023", "3000", "3001", "65536"])
def test_a_port_that_may_not_be_used_is_refused(tmp_path, value):
    _assert_refused(tmp_path, "port", value, "must be between 1024 and 65535, and not 3000 or 3001")


@pytest.mark.parametrize("value", [1024, 2999, 3002, 65535])
def test_a_port_at_the_edge_is_accepted(tmp_path, value):
    assert _load(tmp_path, _set("port", value)).port == value


@pytest.mark.parametrize(
    "value",
    ["0", "0.0", "-1.0", "true", '"1.0"', "nan", "inf", "1" + "0" * 400],
    ids=["zero", "zero-float", "negative", "bool", "string", "nan", "inf", "huge-integer"],
)
def test_a_rating_prior_that_is_not_above_0_is_refused(tmp_path, value):
    _assert_refused(tmp_path, "rating_prior", value, "must be a number from 0.000001 up")


@pytest.mark.parametrize("value", ["1e-17", "1e-15", "9.99e-7"])
def test_a_rating_prior_too_small_for_the_fit_is_refused(tmp_path, value):
    _assert_refused(tmp_path, "rating_prior", value, "must be a number from 0.000001 up")


def test_the_smallest_rating_prior_is_accepted(tmp_path):
    assert _load(tmp_path, _set("rating_prior", "0.000001")).rating_prior == 1e-6


def test_a_whole_rating_prior_is_read_as_a_float(tmp_path):
    prior = _load(tmp_path, _set("rating_prior", "2")).rating_prior
    assert prior == 2.0 and type(prior) is float


@pytest.mark.parametrize("value", ["1", "0", '"false"'])
def test_a_cookie_secure_that_is_not_a_bool_is_refused(tmp_path, value):
    _assert_refused(tmp_path, "cookie_secure", value, "must be true or false")


@pytest.mark.parametrize(
    "value",
    [
        '"127.0.0.1:31420"',
        '"ftp://host"',
        '"ftp://x"',
        '"http://host/"',
        '"http://host/sub"',
        '"https://"',
        '"http://:8080"',
        '"http://Example.org"',
        '"HTTP://example.org"',
        '"http://example.org:80"',
        '"https://example.org:443"',
        '"http://user@example.org"',
        '"http://example.org?a=1"',
        '"http://example.org#top"',
        '"http://example.org:"',
        '"http://example.org:08"',
        '"http://example.org:65536"',
        '"http://exa mple.org"',
        '"http://bücher.example"',
        '"http://127.1"',
        '"http://[::ffff:1.2.3.4]"',
        '"http://0x7f000001"',
        '"http://0x7f000001."',
        '"http://0x"',
        '"http://example.0x1f"',
        '"http://[0:0:0:0:0:0:0:1]"',
        '"http://[nonsense]"',
        '""',
        "5",
    ],
)
def test_a_bad_site_url_is_refused(tmp_path, value):
    _assert_refused(
        tmp_path, "site_url", value,
        "must be the site's origin as a browser sends it, like https://example.org"
        " (no path, no trailing slash, lower case)",
    )


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:31420",
        "https://example.org",
        "https://example.org:8443",
        "http://example.org:443",
        "https://example.org:80",
        "http://[::1]:31420",
        "http://[::ffff:102:304]",
        "http://0xg",
        "http://0x1.example",
    ],
)
def test_an_origin_is_accepted_as_site_url(tmp_path, url):
    assert _load(tmp_path, _set("site_url", f'"{url}"')).site_url == url


@pytest.mark.parametrize("value", ['""', "5"])
def test_a_host_that_is_no_string_is_refused(tmp_path, value):
    _assert_refused(tmp_path, "host", value, "must be a string")


@pytest.mark.parametrize("value", ["", "X-Aiportal-Client-Address"])
def test_an_address_header_or_none_is_accepted(tmp_path, value):
    assert _load(tmp_path, _set("client_address_header", f'"{value}"')).client_address_header == value


@pytest.mark.parametrize("value", ["3", "true", '"X_Under"', '"Bad Name"', '"-x"'])
def test_an_address_header_that_is_no_header_name_is_refused(tmp_path, value):
    _assert_refused(
        tmp_path, "client_address_header", value,
        "must be empty or a header name of letters, digits and hyphens",
    )


@pytest.mark.parametrize("host", ["127.0.0.1", "::1"])
def test_a_loopback_host_is_accepted(tmp_path, host):
    assert _load(tmp_path, _set("host", f'"{host}"')).host == host


@pytest.mark.parametrize("value", ['"0.0.0.0"', '"localhost"', '"192.168.1.5"'])
def test_a_host_that_is_not_this_machine_is_refused(tmp_path, value):
    _assert_refused(tmp_path, "host", value, "must be 127.0.0.1 or ::1: this command is for this machine only")


@pytest.mark.parametrize("content", [None, "port ="], ids=["missing-file", "bad-toml"])
def test_a_file_that_cannot_be_read_is_refused(tmp_path, content):
    path = tmp_path / "frontdesk.toml"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    with pytest.raises(ConfigError) as error:
        load_frontdesk_config(path)
    assert str(error.value).startswith(f"cannot load {path}: ")
