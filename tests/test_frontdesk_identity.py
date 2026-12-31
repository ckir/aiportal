import base64
import hashlib
import hmac
import json
import logging
import os
import re
import zlib
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from itsdangerous import URLSafeSerializer

from aiportal.counting import Consent
from aiportal.db import to_db
from aiportal.frontdesk.identity import (
    FormToken,
    Signer,
    load_or_create_secret,
    new_reader_id,
    range_digest,
)
from aiportal.settings import SettingsError

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)

def flip(text):
    """`text` with its middle character changed. Not the last two: base64 leaves spare bits there,
    and about one such change in a thousand still verifies (measured)."""
    middle = len(text) // 2
    return text[:middle] + ("A" if text[middle] != "A" else "B") + text[middle + 1:]

TOKEN = FormToken(matchup_id=7, order=(12, 10, 11), digest="d" * 64, reader="b" * 32, language="el")
ENTRIES = (10, 11, 12)  # the matchup's entry ids, as the caller reads them


ISSUED = to_db(NOW)


def tag(entry_id, secret=b"secret-one", matchup=7, reader="b" * 32, issued=ISSUED):
    message = f"order:{matchup}:{reader}:{issued}:{entry_id}".encode()
    return hmac.new(secret, message, "sha256").hexdigest()[:16]


def payload_of(text):
    """What anybody holding the token can read in it."""
    part = text.rsplit(".", 1)[0]
    packed = part.startswith(".")
    part = part.removeprefix(".")
    data = base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))
    return json.loads(zlib.decompress(data) if packed else data)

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
    assert signer.read_form_token(text, NOW + timedelta(hours=11, minutes=59), twelve, ENTRIES) == TOKEN
    assert signer.read_form_token(text, NOW + timedelta(hours=12, seconds=1), twelve, ENTRIES) is None
    assert signer.read_form_token(text, NOW - timedelta(seconds=1), twelve, ENTRIES) is None
    assert signer.read_form_token(flip(text), NOW, twelve, ENTRIES) is None
    assert signer.read_form_token(None, NOW, twelve, ENTRIES) is None
    assert Signer("secret-two").read_form_token(text, NOW, twelve, ENTRIES) is None
    assert signer.read_form_token(signer.reader_cookie("a" * 32), NOW, twelve, ENTRIES) is None   # a cookie is not a token

GOOD_PAYLOAD = {"m": 7, "o": [tag(12), tag(10), tag(11)], "d": "d" * 64, "r": "b" * 32, "t": to_db(NOW), "l": "el"}

@pytest.mark.parametrize(
    "payload",
    [
        "text",
        [],
        {key: value for key, value in GOOD_PAYLOAD.items() if key != "r"},
        {**GOOD_PAYLOAD, "x": 1},
        {**{key: value for key, value in GOOD_PAYLOAD.items() if key != "l"}, "x": 1},
        {**GOOD_PAYLOAD, "l": "de"},
        {**GOOD_PAYLOAD, "l": ""},
        {**GOOD_PAYLOAD, "l": 1},
        {**GOOD_PAYLOAD, "l": None},
        {**GOOD_PAYLOAD, "l": ["el"]},
        {**GOOD_PAYLOAD, "m": "7"},
        {**GOOD_PAYLOAD, "m": True},
        {**GOOD_PAYLOAD, "o": "12"},
        {**GOOD_PAYLOAD, "o": [tag(12), 10, tag(11)]},
        {**GOOD_PAYLOAD, "o": [tag(12), [], tag(11)]},
        {**GOOD_PAYLOAD, "o": [12, 10, 11]},
        {**GOOD_PAYLOAD, "o": [tag(12), tag(10)]},
        {**GOOD_PAYLOAD, "o": [tag(12), tag(10), tag(10)]},
        {**GOOD_PAYLOAD, "o": [tag(12), tag(10), tag(11), tag(11)]},
        {**GOOD_PAYLOAD, "d": 1},
        {**GOOD_PAYLOAD, "r": None},
        {**GOOD_PAYLOAD, "t": 0},
        {**GOOD_PAYLOAD, "t": "yesterday"},
    ],
)
def test_a_signed_payload_of_another_shape_is_no_form_token(payload):
    text = URLSafeSerializer("secret-one", salt="form").dumps(payload)
    assert Signer("secret-one").read_form_token(text, NOW, timedelta(hours=12), ENTRIES) is None

def test_a_token_from_before_the_two_languages_is_english():
    payload = {key: value for key, value in GOOD_PAYLOAD.items() if key != "l"}
    text = URLSafeSerializer("secret-one", salt="form").dumps(payload)
    read = Signer("secret-one").read_form_token(text, NOW, timedelta(hours=12), ENTRIES)
    assert read == replace(TOKEN, language="en")

def test_the_form_payload_and_its_last_moment():
    signer = Signer("secret-one")
    text = signer.form_token(TOKEN, NOW)
    assert URLSafeSerializer("secret-one", salt="form").loads(text) == GOOD_PAYLOAD
    assert signer.read_form_token(text, NOW + timedelta(hours=12), timedelta(hours=12), ENTRIES) == TOKEN

def test_the_token_does_not_hold_entry_ids():
    payload = payload_of(Signer("secret-one").form_token(TOKEN, NOW))
    assert len(payload["o"]) == 3
    for value, entry_id in zip(payload["o"], TOKEN.order):
        assert re.fullmatch(r"[0-9a-f]{16}", value) and value != str(entry_id)


def test_tags_differ_between_two_tokens():
    signer = Signer("secret-one")
    other = replace(TOKEN, reader="c" * 32)
    first = payload_of(signer.form_token(TOKEN, NOW))["o"]
    assert not set(first) & set(payload_of(signer.form_token(other, NOW))["o"])
    later = payload_of(signer.form_token(TOKEN, NOW + timedelta(microseconds=1)))["o"]
    assert not set(first) & set(later)
    elsewhere = payload_of(signer.form_token(replace(TOKEN, matchup_id=8), NOW))["o"]
    assert not set(first) & set(elsewhere)


@pytest.mark.parametrize("entries", [(10, 11, 13), (10, 11), (10, 11, 12, 13)])
def test_a_token_for_other_entries_is_refused(entries):
    signer = Signer("secret-one")
    text = signer.form_token(TOKEN, NOW)
    assert signer.read_form_token(text, NOW, timedelta(hours=12), entries) is None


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
    assert Signer("secret-one").read_form_token("\udc80", NOW, timedelta(hours=12), ENTRIES) is None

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


@pytest.mark.parametrize("mode", [0o600, 0o640])
@pytest.mark.parametrize("content", ["", " \n"])
def test_an_empty_secret_file_is_replaced(tmp_path, caplog, content, mode):
    path = tmp_path / "cookie.secret"
    path.write_text(content)
    path.chmod(mode)
    secret = load_or_create_secret(path)
    assert len(secret) == 64
    assert path.read_text(encoding="utf-8") == secret
    assert path.stat().st_mode & 0o777 == 0o600
    assert list(tmp_path.iterdir()) == [path]
    [record] = caplog.records
    assert (record.name, record.levelno) == ("aiportal.frontdesk", logging.WARNING)
    assert record.getMessage() == f"created a new cookie secret at {path}"
    assert secret not in caplog.text and secret not in str(record.__dict__)


def test_two_processes_creating_a_secret_agree(tmp_path, monkeypatch):
    path = tmp_path / "cookie.secret"
    other = "o" * 64
    link = os.link

    def beaten(source, target):
        with open(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
            file.write(other)
        link(source, target)

    monkeypatch.setattr(os, "link", beaten)
    assert load_or_create_secret(path) == other
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("content, mode", [(b"a" * 64, 0o640), (b"\xff\xfe", 0o600), (b"two words", 0o600)])
def test_secret_errors_say_cookie_secret(tmp_path, content, mode):
    path = tmp_path / "cookie.secret"
    path.write_bytes(content)
    path.chmod(mode)
    with pytest.raises(SettingsError) as error:
        load_or_create_secret(path)
    assert "cookie secret file" in str(error.value) and "key file" not in str(error.value)
    assert path.read_bytes() == content


def test_a_secret_file_that_cannot_be_read_is_not_replaced(tmp_path):
    path = tmp_path / "cookie.secret"
    path.write_bytes(b"s" * 64)
    path.chmod(0)
    with pytest.raises(SettingsError) as error:
        load_or_create_secret(path)
    assert "cookie secret file" in str(error.value)
    path.chmod(0o600)
    assert path.read_bytes() == b"s" * 64
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize(("before", "naming"), [(None, "link"), ("", "replace")])
def test_a_new_secret_is_on_disk_before_it_has_its_name(tmp_path, monkeypatch, before, naming):
    path = tmp_path / "cookie.secret"
    if before is not None:
        path.write_text(before)
        path.chmod(0o600)
    done = []

    def recorded(name, real):
        def call(*args, **kwargs):
            done.append((name, os.fstat(args[0]).st_size > 0 if name == "fsync" else None))
            return real(*args, **kwargs)
        return call

    for name in ("fsync", "link", "replace"):
        monkeypatch.setattr(os, name, recorded(name, getattr(os, name)))
    load_or_create_secret(path)
    assert done == [("fsync", True), (naming, None)]


def test_the_secret_s_folder_is_made_private_and_one_that_is_there_keeps_its_mode(tmp_path):
    there = tmp_path / "there"
    there.mkdir()
    there.chmod(0o755)
    previous = os.umask(0o022)
    try:
        load_or_create_secret(tmp_path / "made" / "cookie.secret")
        load_or_create_secret(there / "cookie.secret")
    finally:
        os.umask(previous)
    assert (tmp_path / "made").stat().st_mode & 0o777 == 0o700
    assert there.stat().st_mode & 0o777 == 0o755


VOTES = {7: "a" * 32, 9223372036854775807: "0123456789abcdef" * 2}
CONSENT = Consent("c" * 32, date(2027, 6, 28))
COUNT_PAYLOAD = {"n": "c" * 32, "e": "2027-06-28"}


def signed(payload, salt):
    return URLSafeSerializer("secret-one", salt=salt).dumps(payload)


def test_the_vote_cookie_round_trip_and_its_payload():
    signer = Signer("secret-one")
    cookie = signer.vote_cookie(VOTES)
    assert signer.read_votes(cookie) == VOTES
    assert URLSafeSerializer("secret-one", salt="vote").loads(cookie) == {str(key): VOTES[key] for key in VOTES}
    sixteen = {matchup: "a" * 32 for matchup in range(1, 17)}
    assert signer.read_votes(signer.vote_cookie(sixteen)) == sixteen
    assert signer.read_votes(signer.vote_cookie({})) == {}


def test_the_count_cookie_round_trip_and_its_payload():
    signer = Signer("secret-one")
    cookie = signer.count_cookie(CONSENT)
    assert signer.read_count(cookie, NOW) == CONSENT
    assert URLSafeSerializer("secret-one", salt="count").loads(cookie) == COUNT_PAYLOAD


def test_the_count_cookie_at_its_last_moment_and_at_its_end():
    signer = Signer("secret-one")
    cookie = signer.count_cookie(CONSENT)
    last = datetime(2027, 6, 27, 23, 59, 59, 999999, tzinfo=UTC)
    assert signer.read_count(cookie, last) == CONSENT
    assert signer.read_count(cookie, last + timedelta(microseconds=1)) is None
    assert signer.read_count(cookie, last + timedelta(days=30)) is None
    athens = datetime(2027, 6, 28, 1, 0, tzinfo=timezone(timedelta(hours=3)))  # still the 27th in UTC
    assert signer.read_count(cookie, athens) == CONSENT


@pytest.mark.parametrize("cookie", [None, "", "garbage", "\udc80", "κείμενο", "x" * 100_000, "." * 100_000])
def test_what_no_server_signed_is_no_cookie_of_either_kind(cookie):
    signer = Signer("secret-one")
    assert signer.read_votes(cookie) == {}
    assert signer.read_count(cookie, NOW) is None


def test_no_cookie_passes_as_another_kind():
    signer = Signer("secret-one")
    votes, count = signer.vote_cookie(VOTES), signer.count_cookie(CONSENT)
    old, token = signer.reader_cookie("a" * 32), signer.form_token(TOKEN, NOW)
    for other in (count, old, token, flip(votes), votes[:-1], votes[: len(votes) // 2],
                  Signer("secret-two").vote_cookie(VOTES)):
        assert signer.read_votes(other) == {}
    for other in (votes, old, token, flip(count), count[:-1], count[: len(count) // 2],
                  Signer("secret-two").count_cookie(CONSENT)):
        assert signer.read_count(other, NOW) is None
    for other in (votes, count):
        assert signer.read_reader(other) is None
        assert signer.read_form_token(other, NOW, timedelta(hours=12), ENTRIES) is None
    # The right shape under another kind's salt: only the salt tells them apart.
    for salt in ("reader", "form", "count"):
        assert signer.read_votes(signed({"7": "a" * 32}, salt)) == {}
    for salt in ("reader", "form", "vote"):
        assert signer.read_count(signed(COUNT_PAYLOAD, salt), NOW) is None


@pytest.mark.parametrize(
    "payload",
    [
        None,
        7,
        "text",
        [],
        [["7", "a" * 32]],
        {"": "a" * 32},
        {"0": "a" * 32},
        {"07": "a" * 32},
        {"-7": "a" * 32},
        {"+7": "a" * 32},
        {" 7": "a" * 32},
        {"7\n": "a" * 32},
        {"seven": "a" * 32},
        {"\u0667": "a" * 32},  # a digit, but not one of 0-9
        {"1\u0667": "a" * 32},
        {"1" * 20: "a" * 32},
        {"7": "a" * 31},
        {"7": "a" * 33},
        {"7": "A" * 32},
        {"7": "a" * 32 + "\n"},
        {"7": 7},
        {"7": None},
        {"7": ["a" * 32]},
        {"7": "a" * 32, "8": "b"},  # one bad entry voids the cookie
        {str(matchup): "a" * 32 for matchup in range(1, 18)},
    ],
)
def test_a_signed_payload_of_another_shape_is_no_vote_cookie(payload):
    assert Signer("secret-one").read_votes(signed(payload, "vote")) == {}


@pytest.mark.parametrize(
    "payload",
    [
        None,
        7,
        "text",
        [],
        ["n", "e"],
        {"n": "c" * 32},
        {"e": "2027-06-28"},
        {**COUNT_PAYLOAD, "x": 1},
        {**COUNT_PAYLOAD, "n": "c" * 31},
        {**COUNT_PAYLOAD, "n": "C" * 32},
        {**COUNT_PAYLOAD, "n": "c" * 32 + "\n"},
        {**COUNT_PAYLOAD, "n": 7},
        {**COUNT_PAYLOAD, "n": None},
        {**COUNT_PAYLOAD, "e": 20270628},
        {**COUNT_PAYLOAD, "e": None},
        {**COUNT_PAYLOAD, "e": "20270628"},
        {**COUNT_PAYLOAD, "e": "2027-W26-1"},
        {**COUNT_PAYLOAD, "e": "2027-6-28"},
        {**COUNT_PAYLOAD, "e": "2027-02-30"},
        {**COUNT_PAYLOAD, "e": "2027-06-28\n"},
        {**COUNT_PAYLOAD, "e": "2027-06-28T00:00:00Z"},
        {**COUNT_PAYLOAD, "e": "\u0662027-06-28"},
    ],
)
def test_a_signed_payload_of_another_shape_is_no_count_cookie(payload):
    assert Signer("secret-one").read_count(signed(payload, "count"), NOW) is None


def test_the_stop_value_and_its_refusals():
    signer = Signer("secret-one")
    number = "c" * 32
    value = signer.stop_value(number)
    assert value == hmac.new(b"secret-one", f"stop:{number}".encode(), "sha256").hexdigest()
    assert signer.is_stop_value(value, number) is True
    wrong = [None, "", value[:-1], value + "0", value.upper(), flip(value), signer.stop_value("d" * 32),
             Signer("secret-two").stop_value(number), "κ" * 64, "\udc80", "x" * 100_000]
    for other in wrong:
        assert signer.is_stop_value(other, number) is False
