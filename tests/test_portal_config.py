import re
from pathlib import Path

import pytest
from conftest import FROZEN_ENV

from aiportal.newsroom_config import ConfigError
from aiportal.portal_config import PortalConfig, Translator, load_portal_config
from aiportal.settings import load_settings

# The bad files are made from the frozen one with both switches on, not from the shipped one.
FROZEN = Path(FROZEN_ENV["AIPORTAL_PORTAL_FILE"]).with_name("portal.toml")
GOOD = FROZEN.read_text(encoding="utf-8")

SWITCHES = ("translations_enabled", "paintings_enabled")
NUMBERS = {
    "translation_timeout_s": 170,
    "translation_max_tokens": 20000,
    "translation_sentences": 20,
    "translation_older_calls": 2,
    "translation_wait_s": 180,
    "translation_tries": 3,
    "translation_minutes": 25,
    "painting_timeout_s": 120,
    "painting_minutes": 15,
    "painting_faces": 2,
    "painting_words": 6000,
}
GREEK_NAMES = (
    "Κλοντ", "Τζέμινι", "Τζεμινάι", "Τσατ Τζι Πι Τι", "Τσατζιπιτί", "Κουέν", "Νέμοτρον", "Ντιπσίκ", "Γκουγκλ",
    "Ενβίντια", "Αλιμπάμπα", "Πούλσαϊντ", "Όπεν Έι Άι",
)
ORDINARY = ("Μιστράλ", "Λαγκούνα", "Τζέμα", "Γκέμα")
NAMES = tuple((name, False) for name in GREEK_NAMES) + tuple((name, True) for name in ORDINARY)


def _set(key, value):
    """The good file with one line changed (`value` None drops the line)."""
    line = "" if value is None else f"{key} = {value}"
    changed, count = re.subn(rf"(?m)^{key} = .*$", lambda _: line, GOOD)
    assert count == 1
    return changed


def _change(old, new):
    assert GOOD.count(old) == 1
    return GOOD.replace(old, new)


def _load(tmp_path, roster, content):
    path = tmp_path / "portal.toml"
    path.write_text(content, encoding="utf-8")
    return load_portal_config(path, roster)


def _refusal(tmp_path, roster, content):
    with pytest.raises(ConfigError) as error:
        _load(tmp_path, roster, content)
    path = tmp_path / "portal.toml"
    assert str(error.value).startswith(f"{path}: ")
    return str(error.value).removeprefix(f"{path}: ")


def test_the_shipped_file_loads(shipped_roster):
    config = load_portal_config(load_settings({}).portal_file, shipped_roster)
    assert config == PortalConfig(
        translations_enabled=True,
        paintings_enabled=True,
        **NUMBERS,
        translators=(
            Translator("DeepSeek V4.1 Flash", "deepseek-v4.1-flash-1017", ("DeepSeek-V4.1-Flash-1017",)),
            Translator("Gemini 3.6 Flash", "gemini-3.6-flash", ("gemini-3.6-flash",)),
        ),
        greek_names=NAMES,
    )


@pytest.mark.parametrize(("file_name", "on"), [("portal.toml", True), ("portal-off.toml", False)])
def test_the_frozen_files_load(roster, file_name, on):
    config = load_portal_config(FROZEN.with_name(file_name), roster)
    assert (config.translations_enabled, config.paintings_enabled) == (on, on)
    assert [translator.name for translator in config.translators] == ["Translator One", "Gemini 3.6 Flash"]


def test_the_tests_run_with_both_switches_off(roster):
    config = load_portal_config(load_settings(FROZEN_ENV).portal_file, roster)
    assert not config.translations_enabled and not config.paintings_enabled


def test_a_translator_is_found_by_its_name(roster):
    config = load_portal_config(FROZEN, roster)
    assert config.translator("Gemini 3.6 Flash") == config.translators[1]
    assert config.translator("gemini-3.6-flash") is None


@pytest.mark.parametrize("key", [*SWITCHES, *NUMBERS, "greek_names", "greek_ordinary_names"])
def test_a_missing_key_is_refused(tmp_path, roster, key):
    content = re.sub(rf"(?m)^{key} = (\[\n[^\]]*\]|.*)$", "", GOOD)
    assert content != GOOD
    assert _refusal(tmp_path, roster, content) == f"{key} is missing"


@pytest.mark.parametrize("key", NUMBERS)
@pytest.mark.parametrize("value", ["0", "-1", "true", "1.5", '"5"'])
def test_a_number_that_is_not_one_or_more_is_refused(tmp_path, roster, key, value):
    assert key in _refusal(tmp_path, roster, _set(key, value))


@pytest.mark.parametrize("key", SWITCHES)
@pytest.mark.parametrize("value", ["1", '"true"'])
def test_a_switch_that_is_not_a_bool_is_refused(tmp_path, roster, key, value):
    assert _refusal(tmp_path, roster, _set(key, value)) == f"{key} must be true or false"


@pytest.mark.parametrize(("key", "bound"), [
    ("translation_timeout_s", 180), ("painting_timeout_s", 300), ("translation_minutes", 25), ("painting_minutes", 15),
])
def test_a_time_above_its_bound_is_refused(tmp_path, roster, key, bound):
    assert getattr(_load(tmp_path, roster, _set(key, str(bound))), key) == bound
    assert key in _refusal(tmp_path, roster, _set(key, str(bound + 1)))


def test_an_unknown_key_is_refused(tmp_path, roster):
    assert _refusal(tmp_path, roster, "surprise = 1\n" + GOOD) == "surprise is not a known key"
    assert "surprise" in _refusal(tmp_path, roster, GOOD + 'surprise = "x"\n')


TOP = GOOD[: GOOD.index("[[translators]]")]
ONE = 'name = "Translator One"\nid = "translator-one"\nupstream_ids = ["Translator-One"]'


@pytest.mark.parametrize(
    "content",
    [TOP, TOP + "translators = []\n", TOP + 'translators = "x"\n', TOP + "translators = [1]\n"],
    ids=["missing", "empty", "text", "not-a-table"],
)
def test_a_file_without_translators_is_refused(tmp_path, roster, content):
    assert "translators" in _refusal(tmp_path, roster, content)


@pytest.mark.parametrize(
    ("old", "new", "part"),
    [
        ('name = "Translator One"', "", "name"),
        ('name = "Translator One"', 'name = " "', "name"),
        ('name = "Translator One"', 'name = "a\\nb"', "name"),
        ('name = "Translator One"', 'name = "Gemini 3.6 Flash"', "duplicate name"),
        ('id = "translator-one"', "", "id"),
        ('id = "translator-one"', "id = 5", "id"),
        ('id = "translator-one"', 'id = "auto"', "may not be auto"),
        ('id = "translator-one"', 'id = " AUTO "', "may not be auto"),
        ('upstream_ids = ["Translator-One"]', "", "upstream_ids"),
        ('upstream_ids = ["Translator-One"]', "upstream_ids = []", "upstream_ids"),
        ('upstream_ids = ["Translator-One"]', 'upstream_ids = "x"', "upstream_ids"),
        ('upstream_ids = ["Translator-One"]', 'upstream_ids = [" "]', "upstream_ids"),
        ('upstream_ids = ["Translator-One"]', 'upstream_ids = ["x"]\nnote = "y"', "note"),
    ],
)
def test_a_bad_translator_is_refused(tmp_path, roster, old, new, part):
    assert part in _refusal(tmp_path, roster, _change(old, new))


@pytest.mark.parametrize(
    "new",
    [
        ONE.replace('"translator-one"', '"gpt-oss-120b"'),
        ONE.replace('"translator-one"', '"openai/GPT-OSS-120B"'),
        ONE.replace('["Translator-One"]', '["x", "DeepSeek-V4.1-Flash-1017"]'),
        ONE.replace('["Translator-One"]', '["gpt-oss-120b"]'),
        ONE.replace('"translator-one"', '" gpt-oss-120b "'),
        # An editor without an upstream id is on the roster all the same.
        ONE.replace('["Translator-One"]', '["minimax-m3.1-flash"]'),
    ],
    ids=["id", "id-as-upstream", "upstream", "blanks", "upstream-as-id", "no-upstream-editor"],
)
def test_a_translator_on_the_roster_is_refused(tmp_path, roster, new):
    message = _refusal(tmp_path, roster, _change(ONE, new))
    assert message.endswith("is on the roster: a translator may not write for the site")


@pytest.mark.parametrize("key", ["greek_names", "greek_ordinary_names"])
@pytest.mark.parametrize("value", ['"x"', "[1]", '[" "]'])
def test_a_bad_list_of_names_is_refused(tmp_path, roster, key, value):
    content, count = re.subn(rf"(?m)^{key} = \[\n[^\]]*\]$", f"{key} = {value}", GOOD)
    assert count == 1
    assert key in _refusal(tmp_path, roster, content)


def test_a_file_with_bad_toml_is_refused(tmp_path, roster):
    path = tmp_path / "portal.toml"
    path.write_text("translators = ", encoding="utf-8")
    with pytest.raises(ConfigError, match=re.escape(f"cannot load {path}: ")):
        load_portal_config(path, roster)
