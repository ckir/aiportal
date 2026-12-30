"""The operator's details. The tables of files are also those of the release script's test, which holds its copy of
the rules to these."""

from dataclasses import fields
from pathlib import Path

import pytest
from frontdesk_app import OPERATOR, OPERATOR_TOML

from aiportal.frontdesk.operator import OPERATOR_FILE, Operator, load_operator
from aiportal.newsroom_config import ConfigError

SHIPPED = Path(__file__).resolve().parents[1] / "config" / "operator.toml"
KEYS = ("name", "name_el", "address", "address_el", "email", "host", "host_el")
LINES = dict(line.split(" = ", 1) for line in OPERATOR_TOML.splitlines())


def _set(key: str, value: str | None) -> bytes:
    """The good file with one value changed or one line added; None drops the line."""
    lines = LINES | {key: value}
    return "".join(f"{name} = {text}\n" for name, text in lines.items() if text is not None).encode()


GOOD = OPERATOR_TOML.encode()
NO_TOML = " is not valid TOML in UTF-8"
NOT_TEXT = "must be a text that is not blank"
NOT_ONE_LINE = "must be one line of printable characters"
TOO_LONG = "must be at most 200 characters"
NO_EMAIL = "must be an e-mail address"
UNKNOWN = ": a key that is not one of the seven"

GOOD_FILES = {
    "as written": GOOD,
    "windows line ends": GOOD.replace(b"\n", b"\r\n"),
    "no line end at the end": GOOD.rstrip(b"\n"),
    "blank lines and comments": b"\n\n# a note: \xce\xb1\n" + GOOD + b"\n\n",
    "keys in another order": b"".join(reversed(GOOD.splitlines(keepends=True))),
    "apostrophes": _set("name", '''"Maro O'Testaki"'''),
    "typographic apostrophe": _set("name", '"Maro O\u2019Testaki"'),
    "literal string": _set("name", """'Maro "the test" Dokimaki'"""),
    "greek in the english value": _set("name", '"Μάρω Δοκιμάκη"'),
    "capital greek": _set("name_el", '"ΜΑΡΩ ΔΟΚΙΜΑΚΗ"'),
    "accents as characters of their own": _set("name_el", '"Μα\u0301ρω Δοκιμα\u0301κη"'),
    "escaped letters": _set("name", '"M\\u0061ro"'),
    "200 characters": _set("address", f'"{"a" * 200}"'),
    "200 greek characters, 400 bytes": _set("address_el", f'"{"α" * 200}"'),
    "spaces around a value": _set("name", '"  Maro  "'),
    "three quotes on one line": _set("name", '"""Maro"""'),
    "greek e-mail address": _set("email", '"μάρω@δοκιμή.test"'),
}

# Files that hold the text of an example: good in development only.
EXAMPLE_FILES = {
    f"{text} in {key}": (_set(key, f'"{text}"'), key) for key, text in [
        ("name", "Example Operator"), ("name", "EXAMPLE"), ("host", "Counterexamples Ltd"),
        ("email", "maro@example.org"), ("email", "maro@test.Example"), ("address", "1 eXaMpLe Street"), ("name", "\uff25xample"),
        ("name", "Παράδειγμα"), ("name_el", "Παράδειγμα Υπευθύνου"), ("name_el", "παραδειγμα"),
        ("address_el", "ΟΔΟΣ ΠΑΡΑΔΕΙΓΜΑ 1"), ("address_el", "ΟΔΟΣ ΠΑΡΆΔΕΙΓΜΑ 1"), ("host_el", "Παραδείγματος Χάριν"),
        ("host_el", "Παρα\u0301δειγμα"),
    ]
}

BAD_FILES = {
    **{f"{key} missing": (_set(key, None), f": {key} is missing") for key in KEYS},
    **{f"{key} {what}": (_set(key, value), f": {key} {NOT_TEXT}") for key in KEYS for what, value in {
        "empty": '""', "blank": '"  "', "number": "7", "true": "true", "list": '["Maro"]', "table": '{ a = "Maro" }',
        "date": "2026-12-30", "only a no-break space": '"\u00a0"'}.items()},
    **{f"{key} with {what}": (_set(key, value), f": {key} {NOT_ONE_LINE}") for key in KEYS for what, value in {
        "escaped line break": '"Maro\\nDokimaki"', "line break": '"""Maro\nDokimaki"""',
        "tab": '"Maro\tDokimaki"', "zero-width space": '"Maro\u200bDokimaki"', "escaped NUL": '"Maro\\u0000"',
        "carriage return": '"Maro\\rDokimaki"', "no-break space": '"Maro\u00a0Dokimaki"',
        "line separator": '"Maro\u2028Dokimaki"', "right-to-left mark": '"Maro\u202e"',
        "line break at the end": '"Maro\\n"'}.items()},
    **{f"{key} of 201 characters": (_set(key, f'"{"a" * 201}"'), f": {key} {TOO_LONG}") for key in KEYS},
    **{f"e-mail {value}": (_set("email", f'"{value}"'), f": email {NO_EMAIL}") for value in (
        "maro", "maro@test", "@dokimi.test", "maro@.", "maro@dokimi.", "ma ro@dokimi.test", "maro@@dokimi.test",
        "maro@dokimi.test, m@dokimi.test", " maro@dokimi.test", "maro@dokimi.test ",
        # None may change the page's `mailto:` link.
        "maro@dokimi.test?subject=x", "maro?cc=x@dokimi.test", "maro#x@dokimi.test", "maro@dokimi.test#x",
        "maro%0A@dokimi.test", "maro@dokimi%2Etest", "maro&x@dokimi.test", "maro@dokimi.test&bcc=x",
        # Either would make two recipients of it.
        "maro,m@dokimi.test", "maro@dokimi.test;m")},
    # No unknown key is named: it may be a detail that stands where a key belongs.
    "unknown key": (_set("phone", '"2100000000"'), UNKNOWN),
    "key in capitals": (_set("Name", '"Maro"'), UNKNOWN),
    "an unknown key of 41 letters": (_set("a" * 41, '"x"'), UNKNOWN),
    "a value as a key": (_set('"1 Dokimi Road"', '"Maro"'), UNKNOWN),
    "a line break in a key": (_set('"Maro\\nDokimaki"', '"x"'), UNKNOWN),
    "all in a table": (b"[operator]\n" + GOOD, ": name is missing"),
    "a table after the keys": (GOOD + b"[more]\n", UNKNOWN),
    "empty file": (b"", ": name is missing"),
    "no quotes": (_set("name", "Maro Dokimaki"), NO_TOML),
    "open quote": (_set("address", '"1 Dokimi Road'), NO_TOML),
    "a key twice": (GOOD + b'name = "Maro"\n', NO_TOML),
    "plain text": (b"Maro Dokimaki, 1 Dokimi Road\n", NO_TOML),
    "impossible date": (_set("name", "2026-13-45"), NO_TOML),
    "nested too deep": (b"name = " + b"[" * 100_000, NO_TOML),
    "byte order mark": (b"\xef\xbb\xbf" + GOOD, NO_TOML),
    "utf-16": (OPERATOR_TOML.encode("utf-16"), NO_TOML),
    "greek of windows": (OPERATOR_TOML.encode("cp1253"), NO_TOML),
    "a byte that is no UTF-8 in a value": (GOOD.replace(b"Maro", b"Ma\xffro"), NO_TOML),
    "a byte that is no UTF-8 in a comment": (b"# \xff\n" + GOOD, NO_TOML),
    "a carriage return alone": (b"# a note\r" + GOOD, NO_TOML),
    "a form feed first": (b"\x0c" + GOOD, NO_TOML),
    "a no-break space last": (GOOD + "\u00a0".encode(), NO_TOML),
}


def _write(folder: Path, content: bytes) -> Path:
    path = folder / OPERATOR_FILE
    path.write_bytes(content)
    return path


def _refusal(path: Path, public: bool) -> str:
    with pytest.raises(ConfigError) as raised:
        load_operator(path, public=public)
    # A chained error would show the file's text in a traceback.
    assert raised.value.__cause__ is None and raised.value.__context__ is None
    return str(raised.value)


def test_a_good_file_gives_the_details(tmp_path):
    path = _write(tmp_path, GOOD)
    assert load_operator(path, public=True) == load_operator(path, public=False) == OPERATOR


def test_the_details_are_these_seven_and_do_not_change():
    assert tuple(field.name for field in fields(Operator)) == KEYS
    with pytest.raises(AttributeError):
        OPERATOR.name = "another"


@pytest.mark.parametrize("which", GOOD_FILES)
def test_an_unusual_but_good_file_is_taken(tmp_path, which):
    assert isinstance(load_operator(_write(tmp_path, GOOD_FILES[which]), public=True), Operator)


@pytest.mark.parametrize("public", [True, False], ids=["public", "development"])
@pytest.mark.parametrize("which", BAD_FILES)
def test_a_bad_file_is_refused_by_file_and_key_alone(tmp_path, which, public):
    content, problem = BAD_FILES[which]
    path = _write(tmp_path, content)
    assert _refusal(path, public) == f"{path}{problem}"


@pytest.mark.parametrize("which", EXAMPLE_FILES)
def test_an_example_is_refused_in_public_and_taken_in_development(tmp_path, which):
    content, key = EXAMPLE_FILES[which]
    path = _write(tmp_path, content)
    assert _refusal(path, True) == f"{path}: {key} is still an example"
    assert load_operator(path, public=False)


@pytest.mark.parametrize("which", ["missing", "folder", "not readable"])
def test_a_file_that_cannot_be_read_is_named(tmp_path, which):
    path = tmp_path / OPERATOR_FILE
    if which == "folder":
        path.mkdir()
    elif which == "not readable":
        _write(tmp_path, GOOD).chmod(0)
    reason = {"missing": "No such file or directory", "folder": "Is a directory",
              "not readable": "Permission denied"}[which]
    assert _refusal(path, False) == f"cannot read {path}: {reason}"


@pytest.mark.parametrize("key", KEYS)
def test_every_value_of_the_shipped_file_is_an_example(tmp_path, key):
    shipped = load_operator(SHIPPED, public=False)
    assert _refusal(SHIPPED, True) == f"{SHIPPED}: name is still an example"
    # Alone among good values, so that none hides behind another.
    path = _write(tmp_path, _set(key, f'"{getattr(shipped, key)}"'))
    assert _refusal(path, True) == f"{path}: {key} is still an example"
