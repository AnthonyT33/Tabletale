from pathlib import Path

import pytest
from import_fakes import ImportHarness

EXTENSIONS = [".m4a", ".mp3", ".wav", ".flac", ".ogg", ".aac", ".opus", ".wma", ".aiff", ".mkv", ".mp4", ".mov",
              ".webm", ".avi"]
FOLDERS = {"Videos", "old.mkv"}


def msg(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def names_the_type(status, file, type_):
    return type_ in status.replace(file, "")


def harness(tmp_path):
    return ImportHarness(tmp_path, is_dir=lambda path: Path(path).name in FOLDERS)


@pytest.mark.parametrize("extension", EXTENSIONS)
def test_a_file_of_each_supported_type_is_listed_whatever_the_case_of_its_extension(tmp_path, extension):
    h = harness(tmp_path)
    name = "Rec" + extension.upper()

    state = h.choose((name, 100), state=True)

    assert list(state.files) == [name]
    assert state.status == ""
    assert state.import_enabled is True


REFUSALS = [
    pytest.param(["notes.txt"], "import_wrong_type", {"file": "notes.txt", "type": ".txt"}, id="a-wrong-type"),
    pytest.param(["Clip.mkv.txt"], "import_wrong_type", {"file": "Clip.mkv.txt", "type": ".txt"},
                 id="b-only-the-last-suffix-counts"),
    pytest.param(["Notes.TXT"], "import_wrong_type", {"file": "Notes.TXT", "type": ".txt"},
                 id="c-the-type-is-shown-lower-case"),
    pytest.param(["noext"], "import_no_type", {"file": "noext"}, id="d-no-type-at-all"),
    pytest.param(["Videos"], "import_folder", {"file": "Videos"}, id="e-a-folder"),
    pytest.param(["old.mkv"], "import_folder", {"file": "old.mkv"}, id="f-a-folder-named-like-a-recording"),
    pytest.param(["ok.wav", "a.txt", "b.doc"], "import_wrong_type", {"file": "a.txt", "type": ".txt"},
                 id="g-the-first-bad-entry-is-the-one-named"),
]


@pytest.mark.parametrize("entries, key, fields", REFUSALS)
def test_a_choice_with_a_bad_entry_is_refused_whole_naming_the_first_bad_one_and_the_list_stays_as_it_was(
        tmp_path, entries, key, fields):
    h = harness(tmp_path)
    h.choose(("keep.wav", 10))

    state = h.choose(*[(name, 50) for name in entries], state=True)

    assert list(state.files) == ["keep.wav"]
    assert state.import_enabled is True
    assert state.status == msg(key, **fields)
    if "type" in fields:
        assert names_the_type(state.status, fields["file"], fields["type"])


def test_a_refused_first_choice_leaves_an_empty_list_and_import_disabled(tmp_path):
    h = harness(tmp_path)

    state = h.choose(("Videos", 50), state=True)

    assert list(state.files) == []
    assert state.import_enabled is False
    assert state.status == msg("import_folder", file="Videos")


def test_the_picker_filter_is_the_recordings_label_followed_by_every_extension_as_a_wildcard(monkeypatch):
    from app.import_vm import IMPORT_EXTENSIONS, import_filter
    from app.messages import MESSAGES
    monkeypatch.setitem(MESSAGES, "import_filter", "Zzz")

    assert import_filter() == "Zzz (" + " ".join("*" + e for e in IMPORT_EXTENSIONS) + ")"
    assert "*.mkv" in import_filter() and "*.m4a" in import_filter()
