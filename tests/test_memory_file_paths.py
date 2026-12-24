"""The checked write and removal for files in a subfolder of the campaign memory."""
import pytest
from storage_fakes import directory_link_or_skip, snapshot, symlink_or_skip

SPACED = "Session 4 - the mill.toml"


def make(tmp_path):
    campaign = tmp_path / "camp"
    (campaign / "memory" / "log").mkdir(parents=True)
    (campaign / "memory" / "entities").mkdir()
    (campaign / "memory" / "log" / SPACED).write_bytes(b"OLD")
    (tmp_path / "outside").mkdir()
    return campaign


def call(action, campaign, parts):
    from core.memory_paths import remove_memory_file, write_memory_file
    if action == "write":
        write_memory_file(campaign, parts, "new")
    else:
        remove_memory_file(campaign, parts)


@pytest.mark.parametrize("parts", [
    pytest.param(("entities", "person-zoe.toml"), id="an-ordinary-name"),
    pytest.param(("log", SPACED), id="an-existing-name-with-spaces"),
])
def test_a_file_in_a_subfolder_can_be_written_and_then_removed(tmp_path, parts):
    from core.memory_paths import remove_memory_file, write_memory_file
    campaign = make(tmp_path)
    folder = campaign / "memory" / parts[0]
    others = sorted(p.name for p in folder.iterdir() if p.name != parts[1])

    write_memory_file(campaign, parts, "é = 1")

    assert (folder / parts[1]).read_text(encoding="utf-8") == "é = 1"
    assert sorted(p.name for p in folder.iterdir()) == sorted([*others, parts[1]])

    remove_memory_file(campaign, parts)

    assert sorted(p.name for p in folder.iterdir()) == others


@pytest.mark.parametrize("action", ["write", "remove"])
@pytest.mark.parametrize("parts", [
    pytest.param(("entities", ".."), id="parent-as-file"),
    pytest.param(("..", "campaign_notes.md"), id="parent-as-folder"),
    pytest.param(("log", "a new name.toml"), id="a-new-name-with-spaces"),
    pytest.param(("log", SPACED.upper()), id="an-existing-name-in-another-case"),
    pytest.param(("entities", SPACED), id="a-name-that-exists-only-in-another-folder"),
])
def test_a_name_that_is_neither_plain_nor_already_there_is_refused(tmp_path, action, parts):
    from core.memory_paths import MemoryPathError
    campaign = make(tmp_path)
    (campaign / "campaign_notes.md").write_bytes(b"NOTES")
    before = snapshot(tmp_path)

    with pytest.raises(MemoryPathError):
        call(action, campaign, parts)

    assert snapshot(tmp_path) == before


def test_writing_never_creates_a_folder(tmp_path):
    from core.memory_paths import MemoryPathError
    campaign = make(tmp_path)
    before = snapshot(tmp_path)

    with pytest.raises(MemoryPathError):
        call("write", campaign, ("pastes", "x.md"))

    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("action", ["write", "remove"])
def test_a_subfolder_that_is_a_link_is_never_written_or_removed_through(tmp_path, action):
    from core.memory_paths import MemoryPathError
    campaign = make(tmp_path)
    outside = tmp_path / "outside"
    (outside / "a.toml").write_bytes(b"PRECIOUS")
    (campaign / "memory" / "entities").rmdir()
    directory_link_or_skip(campaign / "memory" / "entities", outside)

    with pytest.raises(MemoryPathError):
        call(action, campaign, ("entities", "a.toml"))

    assert snapshot(outside) == {"a.toml": b"PRECIOUS"}


def test_a_link_at_the_temporary_path_refuses_the_write(tmp_path):
    from core.memory_paths import MemoryPathError
    campaign = make(tmp_path)
    target = campaign / "memory" / "entities" / "a.toml"
    target.write_bytes(b"OLD")
    directory_link_or_skip(target.with_name("a.toml.tmp"), tmp_path / "outside")

    with pytest.raises(MemoryPathError):
        call("write", campaign, ("entities", "a.toml"))

    assert target.read_bytes() == b"OLD"
    assert snapshot(tmp_path / "outside") == {}


@pytest.mark.parametrize("action", ["write", "remove"])
def test_a_file_that_is_a_link_is_never_written_or_removed_through(tmp_path, action):
    from core.memory_paths import MemoryPathError
    campaign = make(tmp_path)
    victim = tmp_path / "outside" / "victim.txt"
    victim.write_bytes(b"PRECIOUS")
    link = campaign / "memory" / "entities" / "a.toml"
    symlink_or_skip(link, victim)

    with pytest.raises(MemoryPathError):
        call(action, campaign, ("entities", "a.toml"))

    assert victim.read_bytes() == b"PRECIOUS"
    assert link.is_symlink()
