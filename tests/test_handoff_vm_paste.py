import tomllib
from types import SimpleNamespace

import pytest
from handoff_fakes import BEGIN, BLOCK, END, KEY, MEMORY_OBJ, OLD_NOTES, STAMP, HandoffRig, fenced, message, reply
from memory_fakes import memory_dir, read_entity
from processing_fakes import snapshot

NOTES = "NEW NOTES"
UNREADABLE_BLOCK = "```\n" + BEGIN + "\n{\n" + END + "\n```\n"
SAVED_AT = "2026-12-02T10:30:05"


def stored(**counts):
    fields = {"created": 2, "updated": 0, "facts": 1, "hooks": 0, **counts}
    return message("handoff_memory_saved", session=KEY, **fields)


def notes_saved(rig, stamp=STAMP):
    return message("handoff_paste_saved", backup=rig.backup(stamp))


def save(rig, text):
    vm = rig.vm()
    vm.edit_paste(text)
    vm.save_paste()
    return vm


def camp_of(rig):
    return SimpleNamespace(dir=rig.campaign)


def memory_files(rig):
    return {k: v for k, v in snapshot(rig.campaign).items() if k.startswith("memory/")}


def no_begin_line(rig):
    lines = rig.campaign_notes.read_text(encoding="utf-8").splitlines()
    return not [line for line in lines if line.strip().casefold().startswith("begin campaign memory")]


def test_saving_a_reply_stores_the_notes_part_and_the_memory_block_and_clears_the_box(tmp_path):
    rig = HandoffRig(tmp_path)
    text = reply(NOTES)

    vm = save(rig, text.replace("\n", "\r\n"))

    notes = rig.campaign_notes.read_text(encoding="utf-8")
    assert notes == "NEW NOTES\n"
    assert rig.backup().read_bytes() == OLD_NOTES
    logs = sorted(p.name for p in (memory_dir(camp_of(rig)) / "log").iterdir())
    assert logs == [f"{KEY}.toml"]
    log = tomllib.loads((memory_dir(camp_of(rig)) / "log" / f"{KEY}.toml").read_text(encoding="utf-8"))
    assert log["saved_at"] == SAVED_AT
    assert (memory_dir(camp_of(rig)) / "pastes" / f"{KEY}.md").read_bytes() == text.encode("utf-8")
    zoe = read_entity(camp_of(rig), "person-zoe-the-bard")
    assert (zoe["role"], zoe["player"]) == ("pc", "Ann")
    state = vm.state()
    assert state.notice == notes_saved(rig) + " " + stored()
    assert state.paste == ""
    assert "begin campaign memory" not in notes.casefold()
    assert "secretword" not in notes.casefold()


BAD_BLOCKS = [
    pytest.param(UNREADABLE_BLOCK, id="a-markers-around-text-that-is-not-json"),
    pytest.param("```\n" + BEGIN + "\n{", id="b-begin-without-end"),
    pytest.param(BEGIN + "\n{}\n" + BEGIN + "\n{}\n" + END + "\n", id="c-two-begin-lines"),
    pytest.param(BEGIN.replace("1", "2") + "\n{}\n" + END + "\n", id="d-another-format-version"),
]


@pytest.mark.parametrize("block", BAD_BLOCKS)
def test_a_block_that_cannot_be_used_never_reaches_the_campaign_notes_and_the_notes_still_save(
        tmp_path, block):
    rig = HandoffRig(tmp_path)
    text = reply(NOTES, block)

    vm = save(rig, text)

    assert rig.campaign_notes.read_text(encoding="utf-8") == "NEW NOTES\n"
    assert no_begin_line(rig)
    state = vm.state()
    assert state.notice == notes_saved(rig) + " " + message("handoff_memory_unreadable")
    assert not (rig.campaign / "memory").exists()
    assert state.paste == text


def test_a_paste_that_is_only_an_unusable_block_changes_nothing_and_says_both_things(tmp_path):
    rig = HandoffRig(tmp_path)
    before = snapshot(tmp_path)

    vm = save(rig, UNREADABLE_BLOCK)

    assert vm.state().notice == (message("handoff_paste_notes_none") + " "
                                 + message("handoff_memory_unreadable"))
    assert vm.state().paste == UNREADABLE_BLOCK
    assert snapshot(tmp_path) == before


def block_only(rig):
    return BLOCK


def reply_to_old_notes(rig):
    rig.campaign_notes.write_bytes(b"OLD NOTES\n\n")
    return reply("OLD NOTES")


@pytest.mark.parametrize("prepare, lead", [
    pytest.param(block_only, lambda rig: message("handoff_paste_notes_none"),
                 id="a-no-notes-besides-the-block"),
    pytest.param(reply_to_old_notes, lambda rig: message("handoff_paste_unchanged"),
                 id="b-notes-equal-to-the-file-after-stripping"),
])
def test_notes_that_add_nothing_are_not_written_but_the_memory_is_still_saved(tmp_path, prepare, lead):
    rig = HandoffRig(tmp_path)
    text = prepare(rig)
    notes_before = rig.campaign_notes.read_bytes()

    vm = save(rig, text)

    assert rig.campaign_notes.read_bytes() == notes_before
    assert not rig.backups.exists()
    assert vm.state().notice == lead(rig) + " " + stored()
    assert vm.state().paste == ""
    assert (memory_dir(camp_of(rig)) / "log" / f"{KEY}.toml").is_file()


def test_a_notes_save_that_fails_stops_before_the_memory_and_keeps_the_paste(tmp_path):
    rig = HandoffRig(tmp_path)
    rig.backups.write_bytes(b"in the way")
    text = reply(NOTES)

    vm = save(rig, text)

    assert vm.state().notice == message("handoff_paste_failed", folder=rig.campaign)
    assert rig.campaign_notes.read_bytes() == OLD_NOTES
    assert not (rig.campaign / "memory").exists()
    assert vm.state().paste == text


def save_twice_the_same(rig, tmp_path, monkeypatch):
    text = reply(NOTES)
    save(rig, text)
    after = snapshot(rig.campaign)

    vm = save(rig, text)

    assert vm.state().notice == (message("handoff_paste_unchanged") + " "
                                 + message("handoff_memory_unchanged", session=KEY))
    assert snapshot(rig.campaign) == after
    assert vm.state().paste == ""


def save_a_different_reply_for_the_same_session(rig, tmp_path, monkeypatch):
    save(rig, reply(NOTES))
    memory_before = memory_files(rig)
    newer = reply("NEWER")

    vm = save(rig, newer)

    assert rig.campaign_notes.read_text(encoding="utf-8") == "NEWER\n"
    assert vm.state().notice == (notes_saved(rig, STAMP + "_2") + " "
                                 + message("handoff_memory_session_saved", session=KEY))
    assert memory_files(rig) == memory_before
    assert vm.state().paste == newer


def save_with_an_unusable_memory_file_then_again_after_removing_it(rig, tmp_path, monkeypatch):
    bad = rig.campaign / "memory" / "entities" / "x.toml"
    bad.parent.mkdir(parents=True)
    bad.write_text("[", encoding="utf-8")
    text = reply(NOTES)
    vm = save(rig, text)

    assert rig.campaign_notes.read_text(encoding="utf-8") == "NEW NOTES\n"
    assert vm.state().notice == (notes_saved(rig) + " "
                                 + message("handoff_memory_file_unusable", path=bad))
    assert vm.state().paste == text

    bad.unlink()
    vm.save_paste()

    assert vm.state().notice == message("handoff_paste_unchanged") + " " + stored()
    assert vm.state().paste == ""


def save_with_an_unreadable_campaign_file(rig, tmp_path, monkeypatch):
    (rig.campaign / "campaign.toml").write_text("[party", encoding="utf-8")
    text = reply(NOTES)

    vm = save(rig, text)

    assert rig.campaign_notes.read_text(encoding="utf-8") == "NEW NOTES\n"
    assert vm.state().notice == notes_saved(rig) + " " + message("handoff_memory_party_failed")
    assert not (rig.campaign / "memory").exists()
    assert vm.state().paste == text


def save_notes_without_a_block_when_the_campaign_file_is_unreadable(rig, tmp_path, monkeypatch):
    (rig.campaign / "campaign.toml").write_text("[party", encoding="utf-8")

    vm = save(rig, reply(NOTES, ""))

    assert rig.campaign_notes.read_text(encoding="utf-8") == "NEW NOTES\n"
    assert vm.state().notice == notes_saved(rig) + " " + message("handoff_memory_none")
    assert not (rig.campaign / "memory").exists()
    assert vm.state().paste == ""


def save_an_undelimitable_block_when_the_campaign_file_is_unreadable(rig, tmp_path, monkeypatch):
    (rig.campaign / "campaign.toml").write_text("[party", encoding="utf-8")
    text = reply(NOTES, "```\n" + BEGIN + "\n{")

    vm = save(rig, text)

    assert rig.campaign_notes.read_text(encoding="utf-8") == "NEW NOTES\n"
    assert vm.state().notice == notes_saved(rig) + " " + message("handoff_memory_unreadable")
    assert not (rig.campaign / "memory").exists()
    assert vm.state().paste == text


def save_when_the_memory_cannot_be_written(rig, tmp_path, monkeypatch):
    import core.memory_ingest as module

    def disk_full(path, text):
        raise OSError("disk full")
    monkeypatch.setattr(module, "atomic_write_text", disk_full)
    text = reply(NOTES)

    vm = save(rig, text)

    assert vm.state().notice == (notes_saved(rig) + " "
                                 + message("handoff_memory_failed", folder=rig.campaign / "memory"))
    assert not (rig.campaign / "memory" / "log").exists()
    assert vm.state().paste == text


def save_with_a_fact_about_nobody(rig, tmp_path, monkeypatch):
    obj = {**MEMORY_OBJ, "facts": [*MEMORY_OBJ["facts"], {"about": "Nobody", "text": "t"}]}

    vm = save(rig, reply(NOTES, fenced(obj)))

    log_path = rig.campaign / "memory" / "log" / f"{KEY}.toml"
    assert vm.state().notice == (notes_saved(rig) + " " + stored() + " "
                                 + message("handoff_memory_skipped", count=1, path=log_path))
    assert vm.state().paste == ""


@pytest.mark.parametrize("scenario", [
    pytest.param(save_twice_the_same, id="a-the-same-reply-twice"),
    pytest.param(save_a_different_reply_for_the_same_session, id="b-a-different-reply-for-a-saved-session"),
    pytest.param(save_with_an_unusable_memory_file_then_again_after_removing_it,
                 id="c-an-unusable-memory-file-then-saving-again"),
    pytest.param(save_with_an_unreadable_campaign_file, id="d-the-party-cannot-be-read"),
    pytest.param(save_notes_without_a_block_when_the_campaign_file_is_unreadable,
                 id="d2-no-block-and-the-party-cannot-be-read"),
    pytest.param(save_an_undelimitable_block_when_the_campaign_file_is_unreadable,
                 id="d3-an-unusable-block-and-the-party-cannot-be-read"),
    pytest.param(save_when_the_memory_cannot_be_written, id="e-the-memory-write-fails"),
    pytest.param(save_with_a_fact_about_nobody, id="f-a-record-is-skipped-and-reported"),
])
def test_each_memory_outcome_gets_its_own_sentence_and_keeps_or_clears_the_paste(
        tmp_path, monkeypatch, scenario):
    scenario(HandoffRig(tmp_path), tmp_path, monkeypatch)


def secret_in_a_saved_reply(rig):
    return save(rig, reply("NEW SECRETWORD"))


def secret_in_a_reply_with_an_unusable_block(rig):
    return save(rig, reply("NEW SECRETWORD", "```\n" + BEGIN + "\n{SECRETWORD\n" + END + "\n```\n"))


def secret_in_a_different_reply_for_a_saved_session(rig):
    save(rig, reply(NOTES))
    return save(rig, reply("NEWER SECRETWORD"))


def secret_with_an_unusable_memory_file(rig):
    bad = rig.campaign / "memory" / "entities" / "x.toml"
    bad.parent.mkdir(parents=True)
    bad.write_text("[", encoding="utf-8")
    return save(rig, reply("NEW SECRETWORD"))


@pytest.mark.parametrize("act", [
    pytest.param(secret_in_a_saved_reply, id="saved"),
    pytest.param(secret_in_a_reply_with_an_unusable_block, id="unusable-block"),
    pytest.param(secret_in_a_different_reply_for_a_saved_session, id="session-already-saved"),
    pytest.param(secret_with_an_unusable_memory_file, id="unusable-memory-file"),
])
def test_no_notice_ever_contains_text_from_the_paste(tmp_path, act):
    rig = HandoffRig(tmp_path)

    notice = act(rig).state().notice

    assert notice
    assert "secretword" not in notice.casefold()
