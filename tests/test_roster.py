import re

import pytest

from aiportal.gateway import ModelEntry, RoutedVia, parse_routed_via
from aiportal.roster import Editor, RosterError, authorship_ok, load_roster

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

@pytest.mark.parametrize(
    ("upstream", "same"),
    [("KILO/STRASSE-K", True), ("\u212ailo/strasse-k", False), ("kilo/stra\u00dfe-k", False),
     ("kilo/strasse-\u212a", False)],
)
def test_authorship_ignores_the_case_of_ascii_letters_only(upstream, same):
    editor = Editor("e", "E", "F", "M", ("Kilo/Strasse-K",))
    assert authorship_ok(editor, RoutedVia("p", upstream)) is same

def test_authorship_fails_closed(roster):
    assert not authorship_ok(roster.get("gpt-oss-120b"), None)
    assert not authorship_ok(roster.get("minimax-m3.1-flash"), RoutedVia("groq", "anything"))  # no upstream ids yet

def test_on_duty_needs_ready(roster):
    models = [ModelEntry("gpt-oss-120b", "x", 1, "ready"), ModelEntry("glm-5.3", "x", 1, "exhausted"),
              ModelEntry("auto", "x", 1, None), ModelEntry("not-on-roster", "x", 1, "ready")]
    assert [e.id for e in roster.on_duty(models)] == ["gpt-oss-120b"]

def test_frozen_roster_has_the_nine_ids_one_per_family(roster):
    assert [e.id for e in roster.editors] == NINE_IDS and len({e.family for e in roster.editors}) == 9

def test_shipped_roster_can_staff_a_matchup(shipped_roster):
    editors = shipped_roster.editors
    assert len({e.family for e in editors}) == len(editors) >= 2
    assert all(e.upstream_ids for e in editors)  # an editor with none can never be given a byline

def _refused(path, message):
    """The whole message: a part of it could match another one, or the test's name in the path."""
    return pytest.raises(RosterError, match=re.escape(f"roster {path}: {message}") + "$")


@pytest.mark.parametrize(
    ("fault", "message"),
    [(None, None), ("duplicate_id", "duplicate id a"), ("duplicate_family", "duplicate family FA"),
     ("missing_field", "an editor lacks the field 'maker'")],
)
def test_bad_roster_file_is_refused(tmp_path, fault, message):
    # a two-editor file with that fault -> RosterError; without one it loads
    first = {"id": "a", "display_name": "A", "family": "FA", "maker": "MA", "upstream_ids": []}
    second = {"id": "b", "display_name": "B", "family": "FB", "maker": "MB", "upstream_ids": []}
    if fault == "duplicate_id":
        second["id"] = first["id"]
    elif fault == "duplicate_family":
        second["family"] = first["family"]
    elif fault == "missing_field":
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
    if fault is None:
        assert [editor.id for editor in load_roster(path).editors] == ["a", "b"]
        return
    with _refused(path, message):
        load_roster(path)


_GOOD_EDITOR = {"id": '"a"', "display_name": '"A"', "family": '"FA"', "maker": '"MA"', "upstream_ids": '["x"]'}


@pytest.mark.parametrize(
    ("key", "toml_value", "message"),
    [("upstream_ids", '"abc"', "upstream_ids must be a list of non-empty strings"),
     ("upstream_ids", "[1]", "upstream_ids must be a list of non-empty strings"),
     ("upstream_ids", '[""]', "upstream_ids must be a list of non-empty strings"),
     ("upstream_ids", '["x", " "]', "upstream_ids must be a list of names, none blank"),
     ("id", '""', "id must be a non-empty string"),
     ("id", '" \\t"', "id must be a non-empty string, not blank"),
     ("family", "3", "family must be a non-empty string"),
     ("display_name", "3", "display_name must be a non-empty string"),
     ("maker", '["MA"]', "maker must be a non-empty string"),
     (None, None, "title is not a known key")],
)
def test_malformed_roster_values_are_refused(tmp_path, key, toml_value, message):
    path = tmp_path / "roster.toml"
    if key is None:  # no [[editor]] at all
        text = 'title = "no editors"\n'
    else:
        editor = _GOOD_EDITOR | {key: toml_value}
        text = "[[editor]]\n" + "".join(f"{name} = {value}\n" for name, value in editor.items())
    path.write_text(text, encoding="utf-8")
    with _refused(path, message):
        load_roster(path)


def test_the_good_editor_without_a_fault_loads(tmp_path):
    path = tmp_path / "roster.toml"
    _write_editor(path)
    assert load_roster(path).get("a") == Editor("a", "A", "FA", "MA", ("x",))


@pytest.mark.parametrize(
    ("text", "message"),
    [("editor = [1]\n", "an editor is not a table"), ('title = "no editors"\n', "title is not a known key"),
     ("", "no [[editor]] list"), ("editor = 1\n", "no [[editor]] list")],
    ids=["not-a-table", "unknown-key", "no-list", "not-a-list"],
)
def test_a_file_without_editor_tables_is_refused(tmp_path, text, message):
    path = tmp_path / "roster.toml"
    path.write_text(text, encoding="utf-8")
    with _refused(path, message):
        load_roster(path)


def test_empty_editor_list_is_refused(tmp_path):
    path = tmp_path / "roster.toml"
    path.write_text("editor = []\n", encoding="utf-8")
    with _refused(path, "the [[editor]] list is empty"):
        load_roster(path)


@pytest.mark.parametrize("content", [None, "not = [valid toml"], ids=["missing", "invalid_toml"])
def test_missing_or_invalid_roster_file_is_roster_error(tmp_path, content):
    path = tmp_path / "roster.toml"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    with pytest.raises(RosterError, match=re.escape(f"cannot load roster {path}: ")):
        load_roster(path)


def test_roster_names_are_longest_first_and_distinct(roster):
    names = roster.names()
    texts = [name for name, _ in names]
    assert texts == sorted(texts, key=len, reverse=True)
    assert len(texts) == len(set(texts))
    assert names.index(("Mistral AI", False)) < names.index(("Mistral", True))
    assert [ordinary for name, ordinary in names if name == "Meta"] == [True]
    assert {("ChatGPT", False), ("GPT", False), ("Gemini", False), ("Tongyi", False), ("ChatGLM", False),
            ("Zhipu", False), ("Qwen", False), ("Gemma", True), ("Llama", True)} <= set(names)


def _write_editor(path, **extra):
    editor = _GOOD_EDITOR | extra
    path.write_text("[[editor]]\n" + "".join(f"{name} = {value}\n" for name, value in editor.items()), encoding="utf-8")


@pytest.mark.parametrize("toml_value", ['["Other"]', '["fa"]'])
def test_ordinary_word_must_be_one_of_the_editors_names(tmp_path, toml_value):
    path = tmp_path / "roster.toml"
    _write_editor(path, ordinary_words=toml_value)
    with _refused(path, "an ordinary word of a is not one of its names"):
        load_roster(path)


@pytest.mark.parametrize(
    ("key", "toml_value"),
    [("ordinary_words", '"A"'), ("ordinary_words", '[""]'),
     ("other_names", '"abc"'), ("other_names", "[1]"), ("other_names", '[""]')],
)
def test_malformed_name_lists_are_refused(tmp_path, key, toml_value):
    path = tmp_path / "roster.toml"
    _write_editor(path, **{key: toml_value})
    with _refused(path, f"{key} must be a list of non-empty strings"):
        load_roster(path)


def test_existing_roster_file_without_the_new_fields_still_loads(tmp_path):
    path = tmp_path / "roster.toml"
    _write_editor(path)
    editor = load_roster(path).get("a")
    assert editor.other_names == () and editor.ordinary_words == ()


@pytest.mark.parametrize("key", ["ordinary_word", "other_name", "zzz"])
def test_unknown_editor_key_is_refused(tmp_path, key):
    path = tmp_path / "roster.toml"
    _write_editor(path, **{key: '["A"]'})
    with _refused(path, f"{key} is not a known key of an editor"):
        load_roster(path)


@pytest.mark.parametrize(
    ("key", "toml"),
    [("title", 'title = "x"\n[[editor]]\n{editor}'), ("editors", '[[editor]]\n{editor}[[editors]]\nid = "b"\n'),
     ("settings", "[[editor]]\n{editor}[settings]\n")],
)
def test_unknown_top_level_key_is_refused(tmp_path, key, toml):
    path = tmp_path / "roster.toml"
    editor = "".join(f"{name} = {value}\n" for name, value in _GOOD_EDITOR.items())
    path.write_text(toml.format(editor=editor), encoding="utf-8")
    with _refused(path, f"{key} is not a known key"):
        load_roster(path)


@pytest.mark.parametrize(
    ("key", "toml_value", "rest"),
    [("display_name", '" "', "a non-empty string, not blank"), ("family", '"\\t"', "a non-empty string, not blank"),
     ("maker", '"  "', "a non-empty string, not blank"), ("other_names", '[" "]', "a list of names, none blank"),
     ("ordinary_words", '[" "]', "a list of names, none blank")],
)
def test_blank_name_is_refused(tmp_path, key, toml_value, rest):
    path = tmp_path / "roster.toml"
    _write_editor(path, **{key: toml_value})
    with _refused(path, f"{key} must be {rest}"):
        load_roster(path)


def test_interviews_defaults_to_true(tmp_path):
    path = tmp_path / "roster.toml"
    _write_editor(path)
    assert load_roster(path).get("a").interviews is True


def test_interviews_false_is_read(tmp_path):
    path = tmp_path / "roster.toml"
    _write_editor(path, interviews="false")
    assert load_roster(path).get("a").interviews is False


@pytest.mark.parametrize("toml_value", ['"no"', "0", "1"])
def test_interviews_must_be_true_or_false(tmp_path, toml_value):
    path = tmp_path / "roster.toml"
    _write_editor(path, interviews=toml_value)
    with pytest.raises(RosterError, match="interviews must be true or false"):
        load_roster(path)
