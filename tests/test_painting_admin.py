import io
from dataclasses import replace
from datetime import timedelta

import pytest
from newsroom_data import START, rows
from PIL import Image
from test_paintings import (
    EDITOR,
    OTHER,
    Engine,
    add_duel,
    add_interview,
    add_portrait,
    configure,
    newsroom,  # noqa: F401 - a fixture
)

from aiportal import painting_admin
from aiportal.db import to_db
from aiportal.painting_admin import export, status_lines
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


# What `newsroom-status` says. No line names a model.


def status(newsroom, config="its own"):  # noqa: F811
    portal = newsroom.portal if config == "its own" else config
    return status_lines(newsroom.db, newsroom.config.timezone, newsroom.clock.now, portal)


def add_failure(newsroom, kind="face", language="en", editor=EDITOR, entry=None, ago=0, reason="too slow"):  # noqa: F811
    moment = newsroom.clock.now - timedelta(days=ago)
    newsroom.db.execute(
        "INSERT INTO painting_failure (kind, language, editor_id, entry_id, day, at, reason)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (kind, language, editor, entry, moment.astimezone(newsroom.config.timezone).date().isoformat(),
         to_db(moment), reason),
    )


def names_no_model(newsroom, lines):  # noqa: F811
    text = "\n".join(lines)
    return not any(editor.id in text or editor.display_name in text for editor in newsroom.roster.editors)


def test_status_counts_the_visible_faces_of_the_public_portraits(newsroom):  # noqa: F811
    assert status(newsroom) == ["faces (en): 0 of 0", "faces (el): 0 of 0"]
    add_portrait(newsroom)
    hidden = add_portrait(newsroom, OTHER)
    paint_faces(newsroom, EDITOR, Pictures())
    assert status(newsroom) == ["faces (en): 1 of 2", "faces (el): 0 of 2", "a face (en) painted today"]
    newsroom.db.execute("UPDATE portrait SET state = 'withdrawn' WHERE id != ?", (hidden,))
    assert status(newsroom)[:2] == ["faces (en): 0 of 1", "faces (el): 0 of 1"]


def test_status_joins_equal_lines_of_a_day_and_keeps_two_days(newsroom):  # noqa: F811
    for editor in (EDITOR, OTHER):
        add_failure(newsroom, editor=editor)
    add_failure(newsroom, ago=1)
    add_failure(newsroom, ago=2, reason="old")
    add_failure(newsroom, reason="Key\x1bError")
    add_failure(newsroom, language="el")
    assert status(newsroom, None) == [
        "a face (en) failed yesterday: too slow",
        "a face (el) failed today: too slow",
        "a face (en) failed today: the painting program failed (KeyError)",
        "2 faces (en) failed today: too slow",
    ]


def test_status_says_what_was_painted_today_and_yesterday(newsroom):  # noqa: F811
    add_portrait(newsroom)
    add_portrait(newsroom, OTHER)
    paint_faces(newsroom, None, Pictures())
    assert status(newsroom)[2:] == ["2 faces (en) painted today"]
    newsroom.clock.now += timedelta(days=1)
    assert status(newsroom)[2:] == ["2 faces (en) painted yesterday"]
    newsroom.clock.now += timedelta(days=1)
    assert status(newsroom)[2:] == []


@pytest.mark.parametrize(
    ("stored", "said"),
    [
        ("too_few_words", "too few words to paint with"),
        ("too slow", "too slow"),
        ("stopped", "stopped"),
        ("MemoryError", "the painting program failed (MemoryError)"),
    ],
)
def test_status_says_a_reason_in_plain_words(newsroom, stored, said):  # noqa: F811
    add_failure(newsroom, reason=stored)
    assert status(newsroom, None) == [f"a face (en) failed today: {said}"]
    assert [row["reason"] for row in rows(newsroom, "SELECT reason FROM painting_failure")] == [stored]


def test_status_counts_by_the_local_day(newsroom):  # noqa: F811
    newsroom.clock.now = START.replace(hour=22, minute=30)  # 00:30 of the 26th in Athens
    add_portrait(newsroom)
    paint_faces(newsroom, None, Pictures())
    add_failure(newsroom)
    assert status(newsroom)[2:] == ["a face (en) painted today", "a face (en) failed today: too slow"]
    newsroom.clock.now = START.replace(day=26, hour=21, minute=59)  # 23:59 of the same local day
    assert status(newsroom)[2:] == ["a face (en) painted today", "a face (en) failed today: too slow"]
    newsroom.clock.now = START.replace(day=26, hour=22, minute=1)
    assert status(newsroom)[2:] == ["a face (en) painted yesterday", "a face (en) failed yesterday: too slow"]


@pytest.mark.parametrize("switched", ["off", "no settings"])
def test_status_without_painting_says_the_failures_only(newsroom, switched):  # noqa: F811
    add_portrait(newsroom)
    paint_faces(newsroom, None, Pictures())
    add_failure(newsroom)
    configure(newsroom, paintings_enabled=False)
    config = None if switched == "no settings" else newsroom.portal
    assert status(newsroom, config) == ["a face (en) failed today: too slow"]


@pytest.mark.parametrize("hours", [1, -1], ids=["open duel", "closed duel"])
def test_no_status_line_names_a_model(newsroom, hours):  # noqa: F811
    add_duel(newsroom, hours=hours)
    add_portrait(newsroom)
    add_portrait(newsroom, OTHER)
    work_paintings(newsroom, Pictures())
    for editor in (EDITOR, OTHER):
        add_failure(newsroom, editor=editor)
    lines = status(newsroom)
    assert "2 faces (en) painted today" in lines and "2 faces (en) failed today: too slow" in lines
    assert names_no_model(newsroom, lines)


def test_status_names_an_answer_by_its_duel_only(newsroom):  # noqa: F811
    duel, entries = add_duel(newsroom, hours=1)
    add_portrait(newsroom)
    add_portrait(newsroom, OTHER)
    work_paintings(newsroom, Pictures())
    add_failure(newsroom, "answer", "el", EDITOR, entries[0])
    for editor, entry in zip((EDITOR, OTHER), entries, strict=True):
        add_failure(newsroom, "answer", "en", editor, entry, reason="stopped")
    lines = status(newsroom)
    assert f"2 answers of duel {duel} (en) painted today" in lines
    assert lines[-2:] == [
        f"an answer of duel {duel} (el) failed today: too slow",
        f"2 answers of duel {duel} (en) failed today: stopped",
    ]
    assert names_no_model(newsroom, lines)
