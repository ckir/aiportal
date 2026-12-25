import hashlib
import re
from datetime import UTC, datetime, timedelta

import pytest
from itsdangerous import URLSafeSerializer

from aiportal.db import to_db
from aiportal.frontdesk.identity import FormToken, Signer, load_or_create_secret, new_reader_id, range_digest
from aiportal.settings import SettingsError

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)

def flip(text):
    """`text` with its middle character changed. Not the last two: base64 leaves spare bits there,
    and about one such change in a thousand still verifies (measured)."""
    middle = len(text) // 2
    return text[:middle] + ("A" if text[middle] != "A" else "B") + text[middle + 1:]

TOKEN = FormToken(matchup_id=7, order=(12, 10, 11), digest="d" * 64, reader="b" * 32)

def test_one_range_gives_one_digest():
    assert range_digest("203.0.113.7", "salt", 24) == range_digest("203.0.113.250", "salt", 24)
    assert range_digest("203.0.113.7", "salt", 24) != range_digest("203.0.114.7", "salt", 24)
    assert range_digest("203.0.113.7", "salt", 24) != range_digest("203.0.113.7", "other", 24)
    assert range_digest("203.0.113.7", "salt", 24) == hashlib.sha256(b"salt:203.0.113.0").hexdigest()
    assert range_digest("203.0.113.7", "salt", 16) == hashlib.sha256(b"salt:203.0.0.0").hexdigest()

@pytest.mark.parametrize("address", ["2001:db8::1", "::1", "not an address", "", "203.0.113.7:80"])
def test_no_digest_without_an_ipv4_address(address):
    assert range_digest(address, "salt", 24) is None

def test_a_mapped_ipv4_address_counts_as_ipv4():
    assert range_digest("::ffff:203.0.113.7", "salt", 24) == range_digest("203.0.113.9", "salt", 24)

def test_form_token_round_trip_and_its_refusals():
    signer = Signer("secret-one")
    text = signer.form_token(TOKEN, NOW)
    twelve = timedelta(hours=12)
    assert signer.read_form_token(text, NOW + timedelta(hours=11, minutes=59), twelve) == TOKEN
    assert signer.read_form_token(text, NOW + timedelta(hours=12, seconds=1), twelve) is None
    assert signer.read_form_token(text, NOW - timedelta(seconds=1), twelve) is None
    assert signer.read_form_token(flip(text), NOW, twelve) is None
    assert signer.read_form_token(None, NOW, twelve) is None
    assert Signer("secret-two").read_form_token(text, NOW, twelve) is None
    assert signer.read_form_token(signer.reader_cookie("a" * 32), NOW, twelve) is None   # a cookie is not a token

GOOD_PAYLOAD = {"m": 7, "o": [12, 10, 11], "d": "d" * 64, "r": "b" * 32, "t": to_db(NOW)}

@pytest.mark.parametrize(
    "payload",
    [
        "text",
        [],
        {key: value for key, value in GOOD_PAYLOAD.items() if key != "r"},
        {**GOOD_PAYLOAD, "x": 1},
        {**GOOD_PAYLOAD, "m": "7"},
        {**GOOD_PAYLOAD, "m": True},
        {**GOOD_PAYLOAD, "o": "12"},
        {**GOOD_PAYLOAD, "o": [12, "10"]},
        {**GOOD_PAYLOAD, "d": 1},
        {**GOOD_PAYLOAD, "r": None},
        {**GOOD_PAYLOAD, "t": 0},
        {**GOOD_PAYLOAD, "t": "yesterday"},
    ],
)
def test_a_signed_payload_of_another_shape_is_no_form_token(payload):
    text = URLSafeSerializer("secret-one", salt="form").dumps(payload)
    assert Signer("secret-one").read_form_token(text, NOW, timedelta(hours=12)) is None

def test_the_form_payload_and_its_last_moment():
    signer = Signer("secret-one")
    text = signer.form_token(TOKEN, NOW)
    assert URLSafeSerializer("secret-one", salt="form").loads(text) == GOOD_PAYLOAD
    assert signer.read_form_token(text, NOW + timedelta(hours=12), timedelta(hours=12)) == TOKEN

def test_reader_cookie_round_trip_and_its_refusals():
    signer = Signer("secret-one")
    reader = new_reader_id()
    assert re.fullmatch(r"[0-9a-f]{32}", reader)
    assert signer.read_reader(signer.reader_cookie(reader)) == reader
    for bad in (None, "", "garbage", flip(signer.reader_cookie(reader)), signer.form_token(TOKEN, NOW)):
        assert signer.read_reader(bad) is None
    assert Signer("secret-two").read_reader(signer.reader_cookie(reader)) is None

@pytest.mark.parametrize("payload", [7, None, "a" * 31, "a" * 33, "A" * 32, "g" * 32, "a" * 32 + "\n"])
def test_a_signed_cookie_that_is_no_reader_id_is_refused(payload):
    cookie = URLSafeSerializer("secret-one", salt="reader").dumps(payload)
    assert Signer("secret-one").read_reader(cookie) is None

def test_a_reader_cookie_that_is_no_text_is_refused():
    assert Signer("secret-one").read_reader("\udc80") is None

def test_a_form_token_that_is_no_text_is_refused():
    assert Signer("secret-one").read_form_token("\udc80", NOW, timedelta(hours=12)) is None

def test_secret_file_is_created_private_and_reused(tmp_path):
    path = tmp_path / "conf" / "cookie.secret"
    first = load_or_create_secret(path)
    assert len(first) >= 48 and path.stat().st_mode & 0o777 == 0o600
    assert load_or_create_secret(path) == first

def test_secret_file_readable_by_others_is_refused(tmp_path):
    path = tmp_path / "cookie.secret"
    load_or_create_secret(path)
    path.chmod(0o644)
    with pytest.raises(SettingsError):
        load_or_create_secret(path)

def test_a_secret_file_that_cannot_be_created_is_refused(tmp_path):
    (tmp_path / "conf").write_text("a file, not a directory")
    path = tmp_path / "conf" / "cookie.secret"
    with pytest.raises(SettingsError) as error:
        load_or_create_secret(path)
    assert str(error.value).startswith(f"cannot create cookie secret file {path}: ")
    assert error.value.__context__ is None and error.value.__cause__ is None
