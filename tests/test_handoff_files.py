import pytest
from handoff_fakes import NOW, OLD_NOTES, STAMP
from processing_fakes import snapshot


def tree(root):
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))


@pytest.fixture
def folders(tmp_path):
    app = tmp_path / "app"
    campaign = tmp_path / "Camp"
    app.mkdir()
    campaign.mkdir()
    (app / "summary_prompt.md").write_bytes(b"DEFAULT\n")
    return app, campaign


def campaign_file(campaign):
    (campaign / "summary_prompt.md").write_bytes(b"CAMP\n")


def campaign_directory(campaign):
    (campaign / "summary_prompt.md").mkdir()


@pytest.mark.parametrize("prepare, expected", [
    pytest.param(lambda campaign: None, "app", id="no-campaign-file-uses-the-app-prompt"),
    pytest.param(campaign_file, "campaign", id="a-campaign-file-wins"),
    pytest.param(campaign_directory, "app", id="a-directory-named-like-the-file-is-ignored"),
])
def test_the_prompt_comes_from_the_campaign_file_else_the_app_default(folders, prepare, expected):
    from core.handoff_files import prompt_path
    app, campaign = folders
    prepare(campaign)
    assert prompt_path(campaign, app) == {"app": app, "campaign": campaign}[expected] / "summary_prompt.md"


def test_saving_a_prompt_writes_lf_utf8_atomically_and_reset_removes_only_the_campaign_file(folders):
    from core.handoff_files import reset_prompt, save_prompt
    app, campaign = folders
    save_prompt(campaign, "Mine\r\nZoë\r")
    assert (campaign / "summary_prompt.md").read_bytes() == "Mine\nZoë\n".encode("utf-8")
    assert list(campaign.glob("*.tmp")) == []

    reset_prompt(campaign)
    assert not (campaign / "summary_prompt.md").exists()
    reset_prompt(campaign)
    assert (app / "summary_prompt.md").read_bytes() == b"DEFAULT\n"


def test_saving_campaign_notes_first_backs_up_the_exact_old_bytes_then_replaces_with_lf_text(folders):
    from core.handoff_files import save_campaign_notes
    _, campaign = folders
    (campaign / "campaign_notes.md").write_bytes(OLD_NOTES)

    backup = save_campaign_notes(campaign, "NEW\r\n", NOW)

    assert backup == campaign / "notes_backups" / f"campaign_notes_{STAMP}.md"
    assert backup.read_bytes() == OLD_NOTES
    assert (campaign / "campaign_notes.md").read_bytes() == b"NEW\n"
    assert [p for p in campaign.rglob("*.tmp")] == []


def test_the_first_ever_campaign_notes_save_makes_no_backup_and_no_backup_folder(folders):
    from core.handoff_files import save_campaign_notes
    _, campaign = folders

    assert save_campaign_notes(campaign, "NEW\r\n", NOW) is None

    assert (campaign / "campaign_notes.md").read_bytes() == b"NEW\n"
    assert not (campaign / "notes_backups").exists()


def test_saves_in_the_same_second_get_numbered_backups_and_never_overwrite_one(folders):
    from core.handoff_files import save_campaign_notes
    _, campaign = folders
    (campaign / "campaign_notes.md").write_bytes(OLD_NOTES)
    folder = campaign / "notes_backups"

    paths = [save_campaign_notes(campaign, text, NOW) for text in ("ONE\n", "TWO\n", "THREE\n")]

    assert paths == [folder / f"campaign_notes_{STAMP}.md", folder / f"campaign_notes_{STAMP}_2.md",
                     folder / f"campaign_notes_{STAMP}_3.md"]
    assert [p.read_bytes() for p in paths] == [OLD_NOTES, b"ONE\n", b"TWO\n"]
    assert (campaign / "campaign_notes.md").read_bytes() == b"THREE\n"


def backups_is_a_file(campaign):
    (campaign / "campaign_notes.md").write_bytes(OLD_NOTES)
    (campaign / "notes_backups").write_bytes(b"in the way")


def notes_is_a_directory(campaign):
    (campaign / "campaign_notes.md").mkdir()


@pytest.mark.parametrize("prepare", [
    pytest.param(backups_is_a_file, id="backup-folder-is-a-file"),
    pytest.param(notes_is_a_directory, id="notes-file-is-a-directory"),
])
def test_a_save_that_cannot_make_its_backup_raises_and_changes_nothing(folders, prepare):
    from core.handoff_files import save_campaign_notes
    _, campaign = folders
    prepare(campaign)
    before_bytes, before_tree = snapshot(campaign), tree(campaign)

    with pytest.raises(OSError):
        save_campaign_notes(campaign, "NEW\n", NOW)

    assert snapshot(campaign) == before_bytes
    assert tree(campaign) == before_tree


def test_a_failed_replace_leaves_the_old_notes_and_a_complete_backup(folders, monkeypatch):
    import core.handoff_files as handoff_files
    _, campaign = folders
    (campaign / "campaign_notes.md").write_bytes(OLD_NOTES)

    def disk_full(path, text):
        raise OSError("disk full")
    monkeypatch.setattr(handoff_files, "atomic_write_text", disk_full)

    with pytest.raises(OSError):
        handoff_files.save_campaign_notes(campaign, "NEW\n", NOW)

    assert (campaign / "campaign_notes.md").read_bytes() == OLD_NOTES
    assert (campaign / "notes_backups" / f"campaign_notes_{STAMP}.md").read_bytes() == OLD_NOTES


def campaign_prompt_without_the_instructions(rig):
    rig.campaign_prompt.write_bytes(b"CAMP\n")


@pytest.mark.parametrize("prepare, prompt", [
    pytest.param(lambda rig: None, "DEFAULT", id="a-the-app-prompt"),
    pytest.param(campaign_prompt_without_the_instructions, "CAMP", id="b-a-campaign-prompt-saved-earlier"),
])
def test_the_hand_off_text_carries_the_memory_instructions_once_straight_after_the_prompt(
        tmp_path, prepare, prompt):
    from handoff_fakes import PARTY, HandoffRig

    from core.handoff_files import handoff_text
    from core.memory_paste import MEMORY_INSTRUCTIONS
    rig = HandoffRig(tmp_path)
    prepare(rig)

    text = handoff_text(rig.session, rig.campaign, rig.app, PARTY)

    assert text.count(MEMORY_INSTRUCTIONS) == 1
    assert text.startswith(prompt + "\n\n" + MEMORY_INSTRUCTIONS + "\n\n# 1. Who plays whom")


def no_transcript(rig):
    rig.session.joinpath("transcript.md").unlink()


def bad_session_notes(rig):
    rig.notes_file.write_bytes(b"\xff")


def bad_prompt(rig):
    rig.app_prompt.write_bytes(b"\xff")


@pytest.mark.parametrize("prepare, error", [
    pytest.param(no_transcript, OSError, id="no-transcript"),
    pytest.param(bad_session_notes, ValueError, id="session-notes-not-utf8"),
    pytest.param(bad_prompt, ValueError, id="prompt-not-utf8"),
])
def test_building_the_hand_off_text_raises_on_unreadable_inputs_and_writes_nothing(
        tmp_path, prepare, error):
    from handoff_fakes import PARTY, HandoffRig

    from core.handoff_files import handoff_text
    rig = HandoffRig(tmp_path)
    prepare(rig)
    before = snapshot(tmp_path)

    with pytest.raises(error):
        handoff_text(rig.session, rig.campaign, rig.app, PARTY)

    assert snapshot(tmp_path) == before


def vael_in_notes(rig):
    rig.notes_file.write_text("Lord Vael arrives.\n", encoding="utf-8")


def vael_in_transcript(rig):
    rig.session.joinpath("transcript.md").write_text("# T\n[00:00:01] **Ann:** Lord Vael!\n",
                                                     encoding="utf-8")


def vael_nowhere(rig):
    pass


@pytest.mark.parametrize("prepare, mentioned", [
    pytest.param(vael_in_notes, True, id="a-name-only-in-the-session-notes"),
    pytest.param(vael_in_transcript, True, id="a-name-only-in-the-transcript"),
    pytest.param(vael_nowhere, False, id="no-name-and-no-hook-leaves-the-text-as-it-was"),
])
def test_the_hand_off_text_carries_the_selected_memory_at_the_end_of_the_campaign_notes_section(
        tmp_path, prepare, mentioned):
    from handoff_fakes import PARTY, HandoffRig
    from memory_select_fakes import HEADING, lord_vael, write_store

    from core.handoff import MEMORY_SO_FAR_INTRO, build_handoff
    from core.handoff_files import handoff_text
    from core.memory_paste import MEMORY_INSTRUCTIONS
    from core.memory_select import select_memory
    from core.memory_store import load_store
    rig = HandoffRig(tmp_path)
    write_store(rig.campaign, [lord_vael()])
    prepare(rig)
    transcript = rig.session.joinpath("transcript.md").read_text(encoding="utf-8")
    notes = rig.notes_file.read_text(encoding="utf-8")

    text = handoff_text(rig.session, rig.campaign, rig.app, PARTY)

    if not mentioned:
        assert text == build_handoff(rig.app_prompt.read_text(encoding="utf-8"), PARTY,
                                     rig.campaign_notes.read_text(encoding="utf-8"), notes,
                                     transcript, memory_text=MEMORY_INSTRUCTIONS)
        return
    body = select_memory(load_store(rig.campaign), transcript, notes)
    assert "- **Lord Vael** (person, NPC)" in body.splitlines()
    part = "\n\n" + HEADING + "\n\n" + MEMORY_SO_FAR_INTRO + "\n\n" + body + "\n\n# 3. Session notes\n\n"
    assert text.count(part) == 1
    assert text.index("# 2. Campaign notes so far") < text.index(part)
