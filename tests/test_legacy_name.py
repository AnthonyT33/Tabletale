from pathlib import Path

import pytest
from legacy_fakes import RenameSpy, tree_bytes

DEFAULT = Path("/h/Documents/Tabletale")
OLD_DEFAULT_SPELLINGS = [
    pytest.param("/h/Documents/DnD Transcriber", id="a-exact-old-default"),
    pytest.param("/H/documents/DND TRANSCRIBER", id="b-other-case"),
    pytest.param("\\h\\Documents\\DnD Transcriber", id="c-backslashes"),
    pytest.param("/h/Documents/DnD Transcriber/", id="d-trailing-slash"),
]
NOT_THE_OLD_DEFAULT = [
    pytest.param("/h/Other/DnD Transcriber", id="a-same-last-name-other-parent"),
    pytest.param("/h/Documents/DnD Transcriber/Campaigns", id="b-folder-inside-the-old-default"),
    pytest.param("/h/Documents/DnD Transcriber2", id="c-name-with-the-old-name-as-prefix"),
    pytest.param("/h/Documents/DnD", id="d-shorter-name"),
    pytest.param("/h/Documents/Tabletale", id="e-the-new-default-itself"),
]


def populate(folder, files=None):
    for name, data in (files or {"a.txt": b"A", "sub/b.bin": b"\x00\xffB", "sub/deeper/c.txt": b"C"}).items():
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def test_moving_an_old_folder_renames_it_exactly_once_and_returns_the_new_path(tmp_path):
    from core.legacy_name import move_legacy_folder
    old, new = tmp_path / "DnD Transcriber", tmp_path / "Tabletale"
    populate(old)
    before = tree_bytes(old)
    spy = RenameSpy()

    result = move_legacy_folder(old, new, rename=spy)

    assert spy.calls == [(old, new)]
    assert result == new
    assert tree_bytes(new) == before
    assert not old.exists()


@pytest.mark.parametrize("case", ["neither-exists", "old-is-a-file"])
def test_nothing_to_move_returns_the_new_path_without_renaming_or_creating_anything(tmp_path, case):
    from core.legacy_name import move_legacy_folder
    old, new = tmp_path / "DnD Transcriber", tmp_path / "Tabletale"
    if case == "old-is-a-file":
        old.write_bytes(b"not a folder")
    spy = RenameSpy()

    result = move_legacy_folder(old, new, rename=spy)

    assert result == new
    assert spy.calls == []
    assert not new.exists()
    if case == "old-is-a-file":
        assert old.read_bytes() == b"not a folder"
    else:
        assert not old.exists()


@pytest.mark.parametrize("new_kind", ["non-empty-folder", "file"])
def test_when_the_new_path_already_exists_the_old_folder_is_used_and_nothing_moves(tmp_path, new_kind):
    from core.legacy_name import move_legacy_folder
    old, new = tmp_path / "DnD Transcriber", tmp_path / "Tabletale"
    populate(old)
    if new_kind == "file":
        new.write_bytes(b"stray")
    else:
        populate(new, {"other.txt": b"N"})
    old_before = tree_bytes(old)
    new_before = new.read_bytes() if new.is_file() else tree_bytes(new)
    spy = RenameSpy()

    result = move_legacy_folder(old, new, rename=spy)

    assert result == old
    assert spy.calls == []
    assert tree_bytes(old) == old_before
    assert (new.read_bytes() if new.is_file() else tree_bytes(new)) == new_before


@pytest.mark.parametrize("error", [PermissionError("in use"), FileExistsError("raced")],
                         ids=["permission-error", "file-exists-error"])
def test_a_failed_rename_returns_the_old_folder_untouched_and_creates_no_new_one(tmp_path, error):
    from core.legacy_name import move_legacy_folder
    old, new = tmp_path / "DnD Transcriber", tmp_path / "Tabletale"
    populate(old)
    before = tree_bytes(old)
    spy = RenameSpy(fail=[old], error=error)

    result = move_legacy_folder(old, new, rename=spy)

    assert spy.calls == [(old, new)]
    assert result == old
    assert tree_bytes(old) == before
    assert not new.exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["DnD Transcriber"]


@pytest.mark.parametrize("saved", OLD_DEFAULT_SPELLINGS)
def test_a_saved_data_folder_naming_the_old_default_reads_as_the_current_default(saved):
    from core.wizard import effective_data_root
    assert effective_data_root({"data_root": saved}, DEFAULT) == DEFAULT


@pytest.mark.parametrize("saved", OLD_DEFAULT_SPELLINGS)
def test_is_legacy_default_accepts_the_old_default_in_any_case_separator_and_trailing_slash(saved):
    from core.legacy_name import is_legacy_default
    assert is_legacy_default(saved, DEFAULT) is True


@pytest.mark.parametrize("saved", NOT_THE_OLD_DEFAULT)
def test_a_saved_data_folder_that_is_not_the_old_default_is_returned_unchanged(saved):
    from core.wizard import effective_data_root
    assert effective_data_root({"data_root": saved}, DEFAULT) == Path(saved)


@pytest.mark.parametrize("saved", NOT_THE_OLD_DEFAULT)
def test_is_legacy_default_rejects_other_parents_deeper_paths_longer_names_and_the_new_default(saved):
    from core.legacy_name import is_legacy_default
    assert is_legacy_default(saved, DEFAULT) is False


def test_no_saved_data_folder_still_gives_the_default():
    from core.wizard import effective_data_root
    assert effective_data_root({"data_root": None}, DEFAULT) == DEFAULT
    assert effective_data_root({"data_root": None}, str(DEFAULT)) == DEFAULT
