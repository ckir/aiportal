import pytest

from aiportal.checker import Verdict, parse_verdict


def test_parse_plain():
    assert parse_verdict('{"verdict":"supported","unsupported_claims":[]}') == Verdict(True, ())


OBJECT = '{"verdict":"unsupported","unsupported_claims":["X"]}'
SUPPORTED = '{"verdict":"supported","unsupported_claims":[]}'


@pytest.mark.parametrize("text", [
    f"\n  {OBJECT}\n\n",
    f"```json\n{OBJECT}\n```",
    f"```\n{OBJECT}\n```",
    f"  ```json\n{OBJECT}\n```\n",
])
def test_parse_wrapped(text):
    assert parse_verdict(text) == Verdict(False, ("X",))


@pytest.mark.parametrize("text", [
    f"Sure!\n```json\n{OBJECT}\n```",
    f'Given {{"a": 1}}: {SUPPORTED}',
    f"Let me think. {SUPPORTED}",
    f"{SUPPORTED} However, the second paragraph is invented.",
    f"```json\n{SUPPORTED}\n```\nThat said, one date is wrong.",
    f"{SUPPORTED}\n{SUPPORTED}",
    f"```\n```json\n{SUPPORTED}\n```\n```",
    f"[{SUPPORTED}]",
    '{"result":' + SUPPORTED + "}",
    '{"verdict":"supported","unsupported_claims":[],"note":"one date is wrong"}',
    "[" * 100_000,
])
def test_parse_nothing_but_the_object(text):
    assert parse_verdict(text) is None


@pytest.mark.parametrize("t", [None, "", "looks fine", '{"verdict":"maybe","unsupported_claims":[]}',
    '{"verdict":"unsupported","unsupported_claims":[]}', '{"verdict":"supported","unsupported_claims":["X"]}', '{"verdict":',
    '{"verdict":"unsupported","unsupported_claims":[1]}', '{"verdict":"supported"}',
    'The article says {"verdict":"supported","unsupported_claims":[]} but {"verdict":"unsupported","unsupported_claims":["X"]}'])
def test_parse_no_verdict(t):
    assert parse_verdict(t) is None


@pytest.mark.parametrize("text", [
    '{"verdict": "unsupported", "unsupported_claims": ["x"], "verdict": "supported", "unsupported_claims": []}',
    '{"verdict": "supported", "unsupported_claims": ["x"], "unsupported_claims": []}',
])
def test_parse_refuses_a_repeated_key(text):
    assert parse_verdict(text) is None


@pytest.mark.parametrize("claims", ['[""]', '["  "]', '["a real claim", ""]'])
def test_parse_refuses_a_blank_claim(claims):
    assert parse_verdict('{"verdict": "unsupported", "unsupported_claims": ' + claims + "}") is None


def test_parse_reads_a_real_claim():
    text = '{"verdict": "unsupported", "unsupported_claims": ["a real claim"]}'
    assert parse_verdict(text) == Verdict(False, ("a real claim",))
