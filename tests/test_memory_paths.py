import pytest
from storage_fakes import directory_link_or_skip, snapshot, symlink_or_skip

BAD_NAMES = [
    pytest.param(("",), id="empty"),
    pytest.param((".",), id="dot"),
    pytest.param(("..",), id="dotdot"),
    pytest.param(("../x.json",), id="parent-prefix"),
    pytest.param(("a/b.json",), id="slash"),
    pytest.param(("a\\b.json",), id="backslash"),
    pytest.param(("C:x.json",), id="drive-colon"),
    pytest.param(("/etc/passwd",), id="absolute"),
    pytest.param(("x.json.",), id="trailing-dot"),
    pytest.param(("x.json ",), id="trailing-space"),
    pytest.param((" x.json",), id="leading-space"),
    pytest.param(("CON",), id="device-con"),
    pytest.param(("nul.json",), id="device-nul-with-extension"),
    pytest.param(("Com1.txt",), id="device-com1-mixed-case"),
    pytest.param(("Aux",), id="device-aux"),
    pytest.param(("LPT9.log",), id="device-lpt9"),
    pytest.param(("x\x00.json",), id="nul-character"),
    pytest.param((None,), id="not-a-string"),
    pytest.param(("a" * 101,), id="101-characters"),
    pytest.param(("ok", ".."), id="second-part-parent"),
    pytest.param((), id="no-parts"),
]


def test_a_valid_name_resolves_under_the_campaign_memory_folder_and_creates_nothing(tmp_path):
    from core.memory_paths import memory_path
    campaign = tmp_path / "camp"
    campaign.mkdir()
    before = snapshot(tmp_path)

    assert memory_path(campaign, "audit.json") == campaign.resolve() / "memory" / "audit.json"
    assert memory_path(campaign, "audit.json.tmp") == campaign.resolve() / "memory" / "audit.json.tmp"
    assert memory_path(campaign, "a" * 100) == campaign.resolve() / "memory" / ("a" * 100)
    assert snapshot(tmp_path) == before

    (campaign / "memory").mkdir()
    before = snapshot(tmp_path)
    assert memory_path(campaign, "audit.json") == campaign.resolve() / "memory" / "audit.json"
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("parts", BAD_NAMES)
def test_a_name_that_could_leave_the_memory_folder_is_refused_without_creating_anything(tmp_path, parts):
    from core.memory_paths import MemoryPathError, memory_path
    campaign = tmp_path / "camp"
    campaign.mkdir()
    before = snapshot(tmp_path)

    with pytest.raises(MemoryPathError) as caught:
        memory_path(campaign, *parts)

    assert isinstance(caught.value, ValueError)
    for part in parts:
        if isinstance(part, str) and len(part) > 2:
            assert part not in str(caught.value)
    assert snapshot(tmp_path) == before


def link_memory_folder(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / "camp").mkdir()
    directory_link_or_skip(tmp_path / "camp" / "memory", outside)
    return tmp_path / "camp", outside


def link_audit_file(tmp_path, name):
    campaign = tmp_path / "camp"
    (campaign / "memory").mkdir(parents=True)
    victim = tmp_path / "victim.txt"
    victim.write_bytes(b"PRECIOUS")
    symlink_or_skip(campaign / "memory" / name, victim)
    return campaign, victim


def test_a_memory_folder_that_is_a_link_is_refused_and_never_written_through(tmp_path):
    from core.memory_paths import MemoryPathError, memory_path, write_memory_text
    campaign, outside = link_memory_folder(tmp_path)
    before = snapshot(outside)

    with pytest.raises(MemoryPathError):
        memory_path(campaign, "audit.json")
    with pytest.raises(MemoryPathError):
        write_memory_text(campaign, "audit.json", "x")

    assert snapshot(outside) == before


def test_an_output_file_that_is_a_link_is_refused_and_never_written_through(tmp_path):
    from core.memory_paths import MemoryPathError, memory_path, write_memory_text
    campaign, victim = link_audit_file(tmp_path, "audit.json")

    with pytest.raises(MemoryPathError):
        memory_path(campaign, "audit.json")
    with pytest.raises(MemoryPathError):
        write_memory_text(campaign, "audit.json", "x")

    assert victim.read_bytes() == b"PRECIOUS"


def test_a_link_left_at_the_temp_file_path_refuses_the_write(tmp_path):
    from core.memory_paths import MemoryPathError, memory_path, write_memory_text
    campaign, victim = link_audit_file(tmp_path, "audit.json.tmp")

    assert memory_path(campaign, "audit.json") == campaign.resolve() / "memory" / "audit.json"
    with pytest.raises(MemoryPathError):
        write_memory_text(campaign, "audit.json", "x")

    assert victim.read_bytes() == b"PRECIOUS"


def test_a_campaign_folder_reached_through_a_link_is_allowed(tmp_path):
    from core.memory_paths import memory_path, write_memory_text
    real = tmp_path / "real" / "camp"
    (real / "memory").mkdir(parents=True)
    linked = tmp_path / "linked"
    directory_link_or_skip(linked, real)

    path = memory_path(linked, "audit.json")

    assert path == real.resolve() / "memory" / "audit.json"
    assert write_memory_text(linked, "audit.json", "x") == path
    assert (real / "memory" / "audit.json").read_text(encoding="utf-8") == "x"


def test_writing_a_memory_file_gives_exactly_that_text_and_leaves_no_temp_file(tmp_path):
    from core.memory_paths import memory_path, write_memory_text
    campaign = tmp_path / "camp"
    (campaign / "memory").mkdir(parents=True)

    written = write_memory_text(campaign, "audit.md", "é\n")

    assert written == memory_path(campaign, "audit.md")
    assert written.read_text(encoding="utf-8") == "é\n"
    assert sorted(p.name for p in (campaign / "memory").iterdir()) == ["audit.md"]


def test_writing_without_a_memory_folder_is_refused_and_creates_nothing(tmp_path):
    from core.memory_paths import MemoryPathError, write_memory_text
    campaign = tmp_path / "camp"
    campaign.mkdir()
    before = snapshot(tmp_path)

    with pytest.raises(MemoryPathError):
        write_memory_text(campaign, "audit.md", "é\n")

    assert snapshot(tmp_path) == before


def test_writing_when_the_memory_path_is_a_regular_file_is_refused(tmp_path):
    from core.memory_paths import MemoryPathError, write_memory_text
    campaign = tmp_path / "camp"
    campaign.mkdir()
    (campaign / "memory").write_bytes(b"NOT A FOLDER")
    before = snapshot(tmp_path)

    with pytest.raises(MemoryPathError):
        write_memory_text(campaign, "audit.md", "é\n")

    assert snapshot(tmp_path) == before
