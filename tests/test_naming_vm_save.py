import json

import pytest
from naming_fakes import (KEY, NamingRig, card_options, default_speakers, message, option, pick, row,
                          same_as, selected_text)
from processing_fakes import snapshot


def new_name(vm, i, text):
    vm.choose(i, option(vm, i, message("naming_new")))
    vm.answer_new_name(text)


def test_same_as_is_a_live_link_one_level_deep_that_moves_followers_and_follows_the_target_name(tmp_path):
    vm = NamingRig(tmp_path).vm()

    pick(vm, 3, same_as("Speaker 2"))
    assert all(same_as("Speaker 4") not in card_options(vm, i) for i in range(4))

    pick(vm, 1, same_as("Speaker 1"))
    assert selected_text(vm, 3) == same_as("Speaker 1")
    assert all(same_as("Speaker 2") not in card_options(vm, i) for i in range(4))

    pick(vm, 0, "Ann")
    vm.request_save()
    state = vm.state()
    assert state.modal == "save_confirm"
    assert state.modal_text == message("naming_save_confirm", names="Ann")


def test_a_link_to_an_unnamed_card_is_refused_at_save_with_a_notice_and_nothing_is_written(tmp_path):
    rig = NamingRig(tmp_path)
    vm = rig.vm()
    before = snapshot(tmp_path)
    pick(vm, 3, same_as("Speaker 2"))

    vm.request_save()

    state = vm.state()
    assert state.notice == message("naming_same_as_unnamed", title="Speaker 4", target="Speaker 2")
    assert not state.modal
    assert snapshot(tmp_path) == before
    assert rig.saved == []


def test_yes_writes_the_resolved_names_once_keeps_every_other_field_and_asks_the_screen_to_relabel(tmp_path):
    rig = NamingRig(tmp_path)
    vm = rig.vm()
    original = rig.speakers()
    before = snapshot(tmp_path)
    pick(vm, 0, "Ann")
    pick(vm, 1, "Zed")
    pick(vm, 3, same_as("Speaker 2"))

    vm.request_save()
    assert vm.state().modal_text == message("naming_save_confirm", names="Ann, Zed")
    vm.answer_save(True)

    written = rig.speakers()
    expected = json.loads(json.dumps(original))
    for key, name, matched in (("SPEAKER_01", "Ann", None), ("SPEAKER_00", "Zed", None),
                               ("SPEAKER_02", "-", 0.7), ("SPEAKER_03", "Zed", None)):
        expected[key]["name"] = name
        expected[key]["matched_voiceprint"] = matched
    assert written == expected
    assert list(written) == list(original)
    assert list(written["SPEAKER_01"]) == list(original["SPEAKER_01"])
    assert rig.saved == [rig.session]
    state = vm.state()
    assert state.finished is True
    assert not state.modal

    after_save = snapshot(tmp_path)
    changed = {k for k in before.keys() | after_save.keys() if before.get(k) != after_save.get(k)}
    assert changed == {f"Camp/sessions/{KEY}/speakers.json"}

    vm.answer_save(True)
    vm.request_save()
    vm.choose(0, 0)
    assert rig.saved == [rig.session]
    assert snapshot(tmp_path) == after_save
    assert vm.state().finished is True


def test_no_to_the_confirmation_writes_nothing_and_calls_nobody(tmp_path):
    rig = NamingRig(tmp_path)
    vm = rig.vm()
    before = snapshot(tmp_path)
    pick(vm, 1, "Zed")
    vm.request_save()
    vm.answer_save(False)
    state = vm.state()
    assert not state.modal
    assert state.finished is False
    assert rig.saved == []
    assert snapshot(tmp_path) == before
    vm.answer_save(True)
    assert rig.saved == [] and snapshot(tmp_path) == before


@pytest.mark.parametrize("sources, expected", [
    pytest.param([f"{KEY}/SPEAKER_01"], None, id="b-already-recorded-for-this-session"),
    pytest.param(["Camp/SPEAKER_01"], "Dave", id="c-another-session-key-is-not-this-session"),
])
def test_the_confirmation_lists_only_voices_the_save_would_really_add(tmp_path, sources, expected):
    rig = NamingRig(tmp_path, dave_sources=sources)
    vm = rig.vm()
    vm.request_save()
    state = vm.state()
    assert state.modal == "save_confirm"
    if expected is None:
        assert state.modal_text == message("naming_save_confirm_none")
    else:
        assert state.modal_text == message("naming_save_confirm", names=expected)


def test_a_failed_write_keeps_the_dialog_open_says_so_and_never_starts_the_relabel(tmp_path):
    rig = NamingRig(tmp_path)
    vm = rig.vm()
    (rig.session / "speakers.json.tmp").mkdir()
    original = rig.bytes()
    pick(vm, 1, "Zed")
    vm.request_save()

    vm.answer_save(True)

    state = vm.state()
    assert state.notice == message("naming_save_write_failed", folder=rig.session)
    assert rig.saved == []
    assert state.finished is False
    assert rig.bytes() == original


def test_closing_asks_only_when_a_resolved_name_differs_from_the_loaded_one(tmp_path):
    rig = NamingRig(tmp_path)
    vm = rig.vm()
    before = snapshot(tmp_path)
    assert vm.request_close() is True
    pick(vm, 0, "Dave")
    pick(vm, 1, "Zed")
    pick(vm, 1, message("naming_unnamed"))
    assert vm.request_close() is True

    pick(vm, 1, "Zed")
    assert vm.request_close() is False
    state = vm.state()
    assert state.modal == "discard_confirm"
    assert state.modal_text == message("naming_discard_confirm")
    assert vm.answer_discard(False) is False
    assert not vm.state().modal

    assert vm.request_close() is False
    assert vm.answer_discard(True) is True
    assert not vm.state().modal
    assert snapshot(tmp_path) == before
    assert rig.saved == []


def test_a_row_that_is_not_a_diarization_label_is_written_but_never_planned(tmp_path):
    speakers = default_speakers()
    speakers["SPEAKER_09"] = row("", "Speaker 5", 0.1, None, "speakers/SPEAKER_09.flac")
    rig = NamingRig(tmp_path, speakers=speakers)
    vm = rig.vm()
    new_name(vm, 4, "Finn")

    vm.request_save()
    assert vm.state().modal_text == message("naming_save_confirm", names="Dave")
    vm.answer_save(True)

    assert rig.speakers()["SPEAKER_09"]["name"] == "Finn"
