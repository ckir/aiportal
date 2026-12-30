import io
from dataclasses import replace

import pytest
from newsroom_data import rows
from PIL import Image
from test_paintings import (
    EDITOR,
    OTHER,
    Engine,
    add_duel,
    add_interview,
    add_portrait,
    newsroom,  # noqa: F401 - a fixture
)

from aiportal import painting_admin
from aiportal.painting_admin import export
from aiportal.paintings import paint_faces, work_paintings


def webp(side):
    out = io.BytesIO()
    Image.new("RGB", (side, side), "white").save(out, "WEBP")
    return out.getvalue()


class Pictures(Engine):
    """The stand-in with real pictures of the engine's sizes."""

    def __call__(self, picture, sentences, **options):
        painted = super().__call__(picture, sentences, **options)
        if options["answer"]:
            return replace(painted, pictures={720: webp(720)})
        return replace(painted, pictures={side: webp(side) for side in (240, 640, 1120)}, near=webp(720))


def names(folder):
    return sorted(path.name for path in folder.iterdir())


def size(path):
    with Image.open(path) as image:
        image.load()
        return image.format, image.size


def test_every_visible_face_is_written_at_its_size(newsroom, tmp_path):  # noqa: F811
    add_portrait(newsroom)
    add_portrait(newsroom, OTHER)
    paint_faces(newsroom, None, Pictures())
    folder = tmp_path / "out"

    lines = export(newsroom.db, folder, newsroom.clock.now)

    assert names(folder) == sorted(
        [f"{EDITOR}-en.webp", f"{EDITOR}-en-near.webp", f"{OTHER}-en.webp", f"{OTHER}-en-near.webp"]
    )
    assert size(folder / f"{EDITOR}-en.webp") == ("WEBP", (1120, 1120))
    assert size(folder / f"{EDITOR}-en-near.webp") == ("WEBP", (720, 720))
    assert lines == [
        *(f"face {editor} en: {editor}-en.webp and {editor}-en-near.webp" for editor in sorted((EDITOR, OTHER))),
        f"2 faces written to {folder}",
    ]


def test_an_empty_folder_will_do_and_without_a_face_nothing_is_written(newsroom, tmp_path):  # noqa: F811
    folder = tmp_path / "out"
    folder.mkdir()
    add_portrait(newsroom)  # not painted
    assert export(newsroom.db, folder, newsroom.clock.now) == [f"0 faces written to {folder}"]
    assert names(folder) == []


def test_a_hidden_face_is_not_written(newsroom, tmp_path):  # noqa: F811
    portrait = add_portrait(newsroom)
    paint_faces(newsroom, None, Pictures())
    newsroom.db.execute("UPDATE portrait SET state = 'withdrawn' WHERE id = ?", (portrait,))
    export(newsroom.db, tmp_path / "out", newsroom.clock.now)
    assert names(tmp_path / "out") == []


def test_a_folder_that_holds_a_file_is_refused_and_untouched(newsroom, tmp_path):  # noqa: F811
    add_portrait(newsroom)
    paint_faces(newsroom, None, Pictures())
    folder = tmp_path / "out"
    folder.mkdir()
    (folder / f"{EDITOR}-en.webp").write_bytes(b"mine")

    with pytest.raises(ValueError, match="is not empty: nothing written"):
        export(newsroom.db, folder, newsroom.clock.now)

    assert names(folder) == [f"{EDITOR}-en.webp"] and (folder / f"{EDITOR}-en.webp").read_bytes() == b"mine"


@pytest.mark.parametrize("there", ["a file", "no parent"])
def test_a_folder_that_cannot_be_used(newsroom, tmp_path, there):  # noqa: F811
    folder = tmp_path / "out" if there == "a file" else tmp_path / "none" / "out"
    if there == "a file":
        folder.write_bytes(b"mine")
    with pytest.raises(ValueError, match=f"cannot use the folder {folder}: "):
        export(newsroom.db, folder, newsroom.clock.now)


@pytest.mark.parametrize("editor", ["a/b", "../b", ".hidden", "nul\0byte"])
def test_an_editor_id_that_cannot_name_a_file_is_refused_before_anything(newsroom, tmp_path, editor):  # noqa: F811
    add_portrait(newsroom)
    add_portrait(newsroom, editor)
    paint_faces(newsroom, None, Pictures())
    folder = tmp_path / "out"

    with pytest.raises(ValueError, match="cannot be part of a file name: nothing written"):
        export(newsroom.db, folder, newsroom.clock.now)

    assert not folder.exists()


def test_a_write_that_fails_names_the_file_and_deletes_nothing(newsroom, tmp_path, monkeypatch):  # noqa: F811
    add_portrait(newsroom)
    paint_faces(newsroom, None, Pictures())
    folder = tmp_path / "out"
    opened = painting_admin.Path.open

    def full(path, *arguments, **options):
        if path.name.endswith("-near.webp"):
            raise OSError(28, "No space left on device")
        return opened(path, *arguments, **options)

    monkeypatch.setattr(painting_admin.Path, "open", full)
    with pytest.raises(ValueError) as refused:
        export(newsroom.db, folder, newsroom.clock.now)

    assert str(refused.value) == (
        f"cannot write {folder / f'{EDITOR}-en-near.webp'}: No space left on device; the export is not complete"
    )
    assert names(folder) == [f"{EDITOR}-en.webp"]


def test_an_existing_file_is_never_followed(newsroom, tmp_path, monkeypatch):  # noqa: F811
    add_portrait(newsroom)
    paint_faces(newsroom, None, Pictures())
    folder, target = tmp_path / "out", tmp_path / "target"
    folder.mkdir()
    (folder / f"{EDITOR}-en.webp").symlink_to(target)
    # As if the link came after the folder was found empty.
    monkeypatch.setattr(painting_admin.Path, "iterdir", lambda path: iter(()))

    with pytest.raises(ValueError, match="the export is not complete"):
        export(newsroom.db, folder, newsroom.clock.now)

    assert not target.exists()


def test_answer_paintings_are_never_written_and_the_last_line_says_so(newsroom, tmp_path):  # noqa: F811
    add_duel(newsroom, hours=1)
    add_portrait(newsroom)
    add_interview(newsroom)
    work_paintings(newsroom, Pictures())
    assert rows(newsroom, "SELECT 1 FROM painting WHERE kind = 'answer'")

    lines = export(newsroom.db, tmp_path / "out", newsroom.clock.now)

    assert names(tmp_path / "out") == [f"{EDITOR}-en-near.webp", f"{EDITOR}-en.webp"]
    assert lines[-1] == "answer paintings of duels are not written out"
