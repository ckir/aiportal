import pytest

from aiportal.gateway import ModelEntry, RoutedVia, parse_routed_via
from aiportal.roster import RosterError, authorship_ok, load_roster

NINE_IDS = [
    "glm-5.3",
    "deepseek-v4.1-flash-1017",
    "gpt-oss-120b",
    "minimax-m3.1-flash",
    "nemotron-3-ultra-550b",
    "gemma-4-31b",
    "qwen3.5-397b",
    "llama-3.3-70b",
    "mistral-small-3.2-24b",
]


def test_split_at_first_slash_only():
    assert parse_routed_via("kilo/nvidia/nemotron-3-ultra-550b-a55b:free") == RoutedVia("kilo", "nvidia/nemotron-3-ultra-550b-a55b:free")

@pytest.mark.parametrize("v", [None, "", "noslash", "/x", "x/"])
def test_unusable_header_is_none(v): assert parse_routed_via(v) is None

def test_authorship_ignores_case(roster):
    assert authorship_ok(roster.get("deepseek-v4.1-flash-1017"), RoutedVia("ovh", "deepseek-v4.1-flash-1017"))

@pytest.mark.parametrize("upstream", ["openai/gpt-oss-20b", "openai/gpt-oss-120b-mini", "evil/openai/gpt-oss-120b", "gpt-oss-120", ""])
def test_authorship_needs_the_whole_id(roster, upstream):
    assert not authorship_ok(roster.get("gpt-oss-120b"), RoutedVia("groq", upstream))

def test_authorship_fails_closed(roster):
    assert not authorship_ok(roster.get("gpt-oss-120b"), None)
    assert not authorship_ok(roster.get("minimax-m3.1-flash"), RoutedVia("groq", "anything"))  # no upstream ids yet

def test_on_duty_needs_ready(roster):
    models = [ModelEntry("gpt-oss-120b", "x", 1, "ready"), ModelEntry("glm-5.3", "x", 1, "exhausted"),
              ModelEntry("auto", "x", 1, None), ModelEntry("not-on-roster", "x", 1, "ready")]
    assert [e.id for e in roster.on_duty(models)] == ["gpt-oss-120b"]

def test_shipped_roster_has_the_nine_ids_one_per_family(roster):
    assert [e.id for e in roster.editors] == NINE_IDS and len({e.family for e in roster.editors}) == 9

@pytest.mark.parametrize("fault", ["duplicate_id", "duplicate_family", "missing_field"])
def test_bad_roster_file_is_refused(tmp_path, fault):
    # a two-editor file with that fault -> RosterError
    first = {"id": "a", "display_name": "A", "family": "FA", "maker": "MA", "upstream_ids": []}
    second = {"id": "b", "display_name": "B", "family": "FB", "maker": "MB", "upstream_ids": []}
    if fault == "duplicate_id":
        second["id"] = first["id"]
    elif fault == "duplicate_family":
        second["family"] = first["family"]
    else:
        del second["maker"]
    path = tmp_path / "roster.toml"
    # repr() of these strings and empty lists is valid TOML
    path.write_text(
        "".join(
            "[[editor]]\n" + "".join(f"{key} = {value!r}\n" for key, value in editor.items())
            for editor in (first, second)
        ),
        encoding="utf-8",
    )
    with pytest.raises(RosterError):
        load_roster(path)
