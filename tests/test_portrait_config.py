from pathlib import Path

import pytest
from conftest import FROZEN_ENV

from aiportal.newsroom_config import ConfigError
from aiportal.portrait_config import Painter, PortraitConfig, load_portrait_config
from aiportal.settings import load_settings

GOOD = Path(FROZEN_ENV["AIPORTAL_PORTRAIT_FILE"]).read_text(encoding="utf-8")

NUMBERS = (
    "portrait_min_words", "portrait_max_words", "portrait_max_tokens", "portrait_timeout_s", "painter_timeout_s",
)
FIRST = 'name = "flux-2-klein-9b"\nid = "@cf/black-forest-labs/flux-2-klein-9b"\n'


def _change(old, new):
    """The frozen file with one piece of it, found exactly once, replaced."""
    assert GOOD.count(old) == 1
    return GOOD.replace(old, new)


def _table(table):
    return "\n[[painters]]\n" + table


def _with(table):
    """The frozen file with one more painter at its end."""
    return GOOD + _table(table)


def load(tmp_path, content):
    path = tmp_path / "portraits.toml"
    path.write_text(content, encoding="utf-8")
    return load_portrait_config(path)


def _refusal(tmp_path, content):
    path = tmp_path / "portraits.toml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ConfigError) as error:
        load_portrait_config(path)
    assert str(error.value).startswith(f"{path}: ")
    return str(error.value)


def _top_level():
    return GOOD[: GOOD.index("[[painters]]")]


def test_the_frozen_file_loads():
    config = load_portrait_config(load_settings(FROZEN_ENV).portrait_file)
    assert config == PortraitConfig(
        portraits_enabled=True,
        portrait_min_words=50,
        portrait_max_words=150,
        portrait_max_tokens=8000,
        portrait_timeout_s=180,
        painter_timeout_s=120,
        painters=(
            Painter("flux-2-klein-9b", "@cf/black-forest-labs/flux-2-klein-9b"),
            Painter("flux-2-klein-4b", "@cf/black-forest-labs/flux-2-klein-4b"),
            Painter("flux-2-dev", "@cf/black-forest-labs/flux-2-dev"),
            Painter("flux-1-schnell", "@cf/black-forest-labs/flux-1-schnell"),
            Painter("lucid-origin", "@cf/leonardo/lucid-origin"),
            Painter("phoenix-1.0", "@cf/leonardo/phoenix-1.0"),
        ),
    )


def test_a_painter_is_found_by_its_name():
    config = load_portrait_config(load_settings(FROZEN_ENV).portrait_file)
    assert config.painter(None).name == "flux-2-klein-9b"
    assert config.painter("lucid-origin").id == "@cf/leonardo/lucid-origin"
    assert config.painter("auto") is None


def test_the_shipped_file_loads():
    config = load_portrait_config(load_settings({}).portrait_file)
    assert config.painters[0].name == "flux-2-klein-9b"
    klein = Painter("space-flux-2-klein-4b", "flux-2-klein-4b", "ckir/portrait-painter", "flux-2-klein-4b")
    turbo = Painter("space-z-image-turbo", "z-image-turbo", "ckir/portrait-painter", "z-image-turbo")
    assert config.backup == klein
    assert config.painter("space-z-image-turbo") == turbo
    assert config.painters[-2:] == (klein, turbo)


def test_the_switched_off_file_differs_only_in_the_switch():
    off = Path(FROZEN_ENV["AIPORTAL_PORTRAIT_FILE"]).with_name("portraits-off.toml")
    assert off.read_text(encoding="utf-8") == _change("portraits_enabled = true", "portraits_enabled = false")


@pytest.mark.parametrize("key", [*NUMBERS, "portraits_enabled"])
def test_a_missing_key_is_refused(tmp_path, key):
    lines = [line for line in GOOD.splitlines(keepends=True) if not line.startswith(f"{key} =")]
    assert f"{key} is missing" in _refusal(tmp_path, "".join(lines))


def test_an_unknown_key_is_refused(tmp_path):
    assert "extra is not a known key" in _refusal(tmp_path, "extra = 1\n" + GOOD)


@pytest.mark.parametrize(
    "old,new,why",
    [
        ("portrait_min_words = 50", "portrait_min_words = 150", "portrait_min_words must be below"),
        ("portrait_max_words = 150", "portrait_max_words = 10001", "portrait_max_words must be"),
        ("portrait_max_tokens = 8000", "portrait_max_tokens = 100001", "portrait_max_tokens must be"),
        ("portrait_timeout_s = 180", "portrait_timeout_s = 601", "portrait_timeout_s must be"),
        ("painter_timeout_s = 120", "painter_timeout_s = 601", "painter_timeout_s must be"),
        ("portraits_enabled = true", "portraits_enabled = 1", "portraits_enabled must be true or false"),
    ],
)
def test_a_wrong_value_is_refused(tmp_path, old, new, why):
    assert why in _refusal(tmp_path, _change(old, new))


@pytest.mark.parametrize("painters", ["painters = []\n", 'painters = "x"\n', 'painters = ["x"]\n'])
def test_painters_must_be_a_list_of_tables(tmp_path, painters):
    assert "painters must be a non-empty list of tables" in _refusal(tmp_path, _top_level() + painters)


@pytest.mark.parametrize(
    "new,why",
    [
        ('name = "flux-2-klein-9b"\n', "id is missing, blank or not a string"),
        (FIRST + "extra = 1\n", "extra is not a known key of a painter"),
        ('name = " "\nid = "x"\n', "name is missing, blank or not a string"),
        ('name = "Flux 2"\nid = "x"\n', "'Flux 2' is not a valid name"),
        ('name = "flux-2-klein-9b"\nid = "auto"\n', "may not be auto"),
        ('name = "flux-2-klein-4b"\nid = "x"\n', "'flux-2-klein-4b' is a duplicate name"),
    ],
)
def test_a_wrong_painter_is_refused(tmp_path, new, why):
    assert why in _refusal(tmp_path, _change(FIRST, new))


@pytest.mark.parametrize("id", ["AUTO", "Auto", " auto ", "auto\\t"])
def test_auto_in_any_dress_is_no_painters_id(tmp_path, id):
    new = f'name = "flux-2-klein-9b"\nid = "{id}"\n'
    assert "may not be auto" in _refusal(tmp_path, _change(FIRST, new))


def test_a_file_without_painters_is_refused(tmp_path):
    assert "painters is missing" in _refusal(tmp_path, _top_level())


def test_a_file_with_bad_toml_is_refused(tmp_path):
    path = tmp_path / "portraits.toml"
    path.write_text("painters = ", encoding="utf-8")
    with pytest.raises(ConfigError) as error:
        load_portrait_config(path)
    assert str(error.value).startswith(f"cannot load {path}: ")


SPACE = 'name = "space-x"\nid = "x-4b"\nspace = "ckir/portrait-painter"\n'


def test_a_painter_on_a_space_is_the_backup(tmp_path):
    config = load(tmp_path, _with(SPACE + 'credit = "x-4b"\n') + _table(SPACE.replace("space-x", "space-y")))
    assert config.backup == Painter("space-x", "x-4b", "ckir/portrait-painter", "x-4b")
    assert config.backup.credited == "x-4b"
    assert config.painter("space-y").credited == "space-y"
    assert config.painter(None).space is None and config.painter(None).credited == "flux-2-klein-9b"


def test_a_credit_without_a_space_is_shown_but_makes_no_backup(tmp_path):
    config = load(tmp_path, _with('name = "own-name"\nid = "x-4b"\ncredit = "x-4b"\n'))
    assert config.painter("own-name").credited == "x-4b"
    assert config.backup is None


def test_without_a_space_there_is_no_backup():
    assert load_portrait_config(Path(FROZEN_ENV["AIPORTAL_PORTRAIT_FILE"])).backup is None


@pytest.mark.parametrize(
    "space",
    ["", "ckir", "ckir/", "/x", "a/b/c", "Ckir/x", "-a/x", "a-/x", "a/-x", "a/x-", "a.b/x", "a/x\\n", "a/x y"],
)
def test_a_space_that_is_no_space_name_is_refused(tmp_path, space):
    table = SPACE.replace('"ckir/portrait-painter"', f'"{space}"')
    assert "the space of space-x is not a valid space name" in _refusal(tmp_path, _with(table))


@pytest.mark.parametrize("value", ["1", "true", '["a/b"]'])
@pytest.mark.parametrize("key,why", [("space", "is not a valid space name"), ("credit", "is not a valid name")])
def test_a_space_or_credit_that_is_no_string_is_refused(tmp_path, key, why, value):
    table = f'name = "space-x"\nid = "x-4b"\n{key} = {value}\n'
    assert f"the {key} of space-x {why}" in _refusal(tmp_path, _with(table))


@pytest.mark.parametrize("credit", ["", "a b", "A", "a/b"])
def test_a_credit_of_other_characters_is_refused(tmp_path, credit):
    table = SPACE + f'credit = "{credit}"\n'
    assert "the credit of space-x is not a valid name" in _refusal(tmp_path, _with(table))


def test_the_first_painter_may_not_be_on_a_space(tmp_path):
    content = _change(FIRST, FIRST + 'space = "ckir/portrait-painter"\n')
    assert "the first painter may not have a space" in _refusal(tmp_path, content)
