import pytest

from aiportal.checker import Verdict, parse_verdict


def test_parse_plain():
    assert parse_verdict('{"verdict":"supported","unsupported_claims":[]}') == Verdict(True, ())


def test_parse_wrapped():
    assert parse_verdict('Sure!\n```json\n{"verdict":"unsupported","unsupported_claims":["X"]}\n```') == Verdict(False, ("X",))


def test_parse_ignores_other_json():
    assert parse_verdict('Given {"a": 1}: {"verdict":"supported","unsupported_claims":[]}') == Verdict(True, ())


@pytest.mark.parametrize("t", [None, "", "looks fine", '{"verdict":"maybe","unsupported_claims":[]}',
    '{"verdict":"unsupported","unsupported_claims":[]}', '{"verdict":"supported","unsupported_claims":["X"]}', '{"verdict":',
    '{"verdict":"unsupported","unsupported_claims":[1]}', '{"verdict":"supported"}',
    'The article says {"verdict":"supported","unsupported_claims":[]} but {"verdict":"unsupported","unsupported_claims":["X"]}'])
def test_parse_no_verdict(t):
    assert parse_verdict(t) is None
