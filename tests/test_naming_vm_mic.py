import json

import pytest
from mic_fakes import NO_PARTY, MicRig, mic_name, mic_pick
from naming_fakes import NAMES, NamingRig, message, pick
from processing_fakes import PROMPT, FakeEngines

TITLES = ["Speaker 1", "Speaker 2", "Speaker 3", "Speaker 4"]


def mic_lines_file(text):
    def apply(rig):
        (rig.work / "mic_segments.json").write_text(text, encoding="utf-8")
    return apply


@pytest.mark.parametrize("break_it", [
    pytest.param(mic_lines_file("[]"), id="an-import-with-no-mic-lines"),
    pytest.param(lambda rig: (rig.work / "mic_segments.json").unlink(), id="no-mic-file"),
    pytest.param(mic_lines_file("{not json"), id="not-json"),
    pytest.param(mic_lines_file('{"start": 1, "end": 2}'), id="not-a-list"),
    pytest.param(mic_lines_file('[{"start": 1, "end": "x"}]'), id="end-is-text"),
    pytest.param(mic_lines_file('[{"start": 3, "end": 2}]'), id="ends-before-it-starts"),
    pytest.param(mic_lines_file('[{"start": 1, "end": Infinity}]'), id="end-is-not-finite"),
    pytest.param(lambda rig: (rig.campaign / "campaign.toml").write_text("[party", encoding="utf-8"),
                 id="unreadable-campaign-file"),
    pytest.param(lambda rig: (rig.app_dir / "config.toml").unlink(), id="no-config-file"),
])
def test_there_is_no_mic_card_without_mic_lines_or_readable_settings(tmp_path, break_it):
    rig = MicRig(tmp_path)
    break_it(rig)

    assert rig.open_mic() is None
    state = rig.vm().state()

    assert state.mic is None
    assert [c.title for c in state.cards] == TITLES


def test_the_mic_card_shows_the_configured_person_apart_from_the_table_cards(tmp_path):
    vm = MicRig(tmp_path).vm()

    state = vm.state()

    mic = state.mic
    assert mic.title == message("naming_mic_title")
    assert mic.talk == message("naming_talk", minutes="0.1")
    assert mic.match == message("naming_mic_from_settings")
    assert mic.hint == message("naming_mic_note")
    assert state.names == NAMES
    assert mic.options == NAMES
    assert mic_name(vm) == "Quinn"
    assert mic.character_enabled is False
    assert [c.title for c in state.cards] == TITLES


@pytest.mark.parametrize("setup, name, source", [
    pytest.param({"stored": "Ann"}, "Ann", "naming_mic_set", id="a-stored-name-wins-over-the-party"),
    pytest.param({"party": NO_PARTY}, "Rowan", "naming_mic_from_settings", id="no-party-so-the-config-name"),
    pytest.param({"stored": "Nia"}, "Nia", "naming_mic_set", id="a-stored-name-the-campaign-does-not-know"),
])
def test_the_mic_card_shows_the_name_the_transcript_will_use(tmp_path, setup, name, source):
    vm = MicRig(tmp_path, **setup).vm()

    state = vm.state()

    assert mic_name(vm) == name
    assert state.mic.match == message(source)
    assert state.mic.options == state.names
    if name != "Ann":
        assert state.names[-1] == name
        assert all(name in card.options for card in state.cards)
    assert [c.title for c in state.cards] == TITLES


def test_the_source_line_follows_the_name_in_the_box_before_anything_is_saved(tmp_path):
    vm = MicRig(tmp_path / "unstored").vm()

    mic_pick(vm, "Zed")
    assert vm.state().mic.match == message("naming_mic_set")
    mic_pick(vm, "Quinn")
    assert vm.state().mic.match == message("naming_mic_from_settings")

    stored = MicRig(tmp_path / "stored", stored="Ann").vm()
    mic_pick(stored, "Zed")
    assert stored.state().mic.match == message("naming_mic_set")
    mic_pick(stored, "Ann")
    assert stored.state().mic.match == message("naming_mic_set")


@pytest.mark.parametrize("my_name", [
    pytest.param('""', id="empty"),
    pytest.param('"  "', id="blank"),
    pytest.param('"-"', id="the-noise-mark"),
    pytest.param(None, id="missing"),
    pytest.param("5", id="not-text"),
])
def test_with_no_usable_name_the_mic_card_is_unnamed_until_one_is_given(tmp_path, my_name):
    rig = MicRig(tmp_path, party=NO_PARTY, my_name=my_name)
    vm = rig.vm()
    state = vm.state()

    assert state.mic.selected == -1
    assert state.mic.match == message("naming_unnamed")
    offered = [*state.names, *state.mic.options, *(o for card in state.cards for o in card.options)]
    assert [o for o in offered if not o.strip() or o.strip() == "-"] == []

    vm.request_save()
    vm.answer_save(True)
    assert rig.saved == [rig.session]
    assert not rig.person_path.exists()

    vm = rig.vm()
    vm.type_mic("Nia")
    assert mic_name(vm) == "Nia"
    assert vm.state().mic.match == message("naming_mic_set")
    vm.request_save()
    vm.answer_save(True)
    assert rig.stored() == {"person": "Nia"}


@pytest.mark.parametrize("act, name", [
    pytest.param(lambda vm: mic_pick(vm, "Zed"), "Zed", id="picked"),
    pytest.param(lambda vm: vm.type_mic("zed"), "Zed", id="typed-in-another-case"),
    pytest.param(lambda vm: vm.type_mic(" Nia  B "), "Nia B", id="a-new-name-is-tidied"),
])
def test_a_picked_or_typed_name_is_selected_in_its_listed_spelling(tmp_path, act, name):
    vm = MicRig(tmp_path).vm()

    act(vm)

    state = vm.state()
    assert mic_name(vm) == name
    assert state.names == (NAMES if name in NAMES else [*NAMES, name])
    assert all(name in card.options for card in state.cards)


def test_typing_the_noise_mark_keeps_the_name_and_says_why_and_typing_blank_changes_nothing(tmp_path):
    vm = MicRig(tmp_path).vm()

    before = vm.state()
    vm.type_mic("  ")
    assert vm.state() == before

    vm.type_mic("-")
    assert mic_name(vm) == "Quinn"
    assert vm.state().notice == message("naming_bad_name")


def test_saving_a_mic_change_writes_only_the_mic_file_and_asks_the_same_question(tmp_path):
    rig = MicRig(tmp_path)
    original = rig.speakers()
    voiceprints = rig.voiceprints.read_bytes()
    campaign = (rig.campaign / "campaign.toml").read_bytes()
    vm = rig.vm()
    vm.request_save()
    unchanged_question = vm.state().modal_text
    vm.answer_save(False)

    mic_pick(vm, "Zed")
    vm.request_save()
    assert vm.state().modal == "save_confirm"
    assert vm.state().modal_text == unchanged_question
    vm.answer_save(True)

    assert rig.stored() == {"person": "Zed"}
    assert rig.speakers() == original
    assert rig.voiceprints.read_bytes() == voiceprints
    assert (rig.campaign / "campaign.toml").read_bytes() == campaign
    assert rig.saved == [rig.session]


@pytest.mark.parametrize("stored, picks", [
    pytest.param(None, [], id="untouched"),
    pytest.param(None, ["Zed", "Quinn"], id="changed-and-changed-back"),
    pytest.param("Ann", [], id="stored-and-untouched"),
])
def test_saving_an_unchanged_mic_name_leaves_the_mic_file_alone(tmp_path, stored, picks):
    rig = MicRig(tmp_path, stored=stored)
    before = rig.person_path.read_bytes() if stored else None
    vm = rig.vm()
    for name in picks:
        mic_pick(vm, name)

    vm.request_save()
    vm.answer_save(True)

    assert rig.saved == [rig.session]
    assert (rig.person_path.read_bytes() if rig.person_path.exists() else None) == before


def block(rig, name):
    """The atomic writer cannot create its temporary file over a folder."""
    path = rig.session / f"{name}.tmp"
    path.mkdir()
    return path


def save(vm):
    vm.request_save()
    vm.answer_save(True)


@pytest.mark.parametrize("blocked", ["mic_person.json", "speakers.json"])
def test_a_failed_write_keeps_the_screen_open_and_a_second_save_writes_both(tmp_path, blocked):
    rig = MicRig(tmp_path)
    vm = rig.vm()
    original = rig.bytes()
    mic_pick(vm, "Zed")
    pick(vm, 1, "Zed")
    obstacle = block(rig, blocked)

    save(vm)

    state = vm.state()
    assert state.notice == message("naming_save_write_failed", folder=rig.session)
    assert rig.saved == []
    assert state.finished is False
    assert rig.bytes() == original

    obstacle.rmdir()
    save(vm)

    assert rig.stored() == {"person": "Zed"}
    assert rig.speakers()["SPEAKER_00"]["name"] == "Zed"
    assert rig.saved == [rig.session]


def test_a_mic_name_changed_back_after_a_half_finished_save_is_asked_about_and_written(tmp_path):
    rig = MicRig(tmp_path)
    vm = rig.vm()
    mic_pick(vm, "Zed")
    pick(vm, 1, "Zed")
    obstacle = block(rig, "speakers.json")
    save(vm)
    assert rig.stored() == {"person": "Zed"}

    mic_pick(vm, "Quinn")
    assert vm.state().mic.match == message("naming_mic_set")
    pick(vm, 1, message("naming_unnamed"))
    assert vm.request_close() is False
    assert vm.state().modal == "discard_confirm"
    vm.answer_discard(False)
    pick(vm, 1, "Zed")
    obstacle.rmdir()
    save(vm)

    assert rig.stored() == {"person": "Quinn"}
    assert rig.speakers()["SPEAKER_00"]["name"] == "Zed"
    assert rig.saved == [rig.session]


def test_closing_asks_about_a_changed_mic_name_and_not_about_one_changed_back(tmp_path):
    rig = MicRig(tmp_path)
    vm = rig.vm()
    mic_pick(vm, "Zed")

    assert vm.request_close() is False
    assert vm.state().modal == "discard_confirm"
    assert vm.answer_discard(True) is True
    assert not rig.person_path.exists()
    assert rig.saved == []

    vm = rig.vm()
    mic_pick(vm, "Zed")
    mic_pick(vm, "Quinn")
    assert vm.request_close() is True
    assert not vm.state().modal


def save_question_open(vm):
    vm.request_save()
    assert vm.state().modal == "save_confirm"


def discard_question_open(vm):
    pick(vm, 1, "Zed")
    vm.request_close()
    assert vm.state().modal == "discard_confirm"


def finished(vm):
    save(vm)
    assert vm.state().finished is True


@pytest.mark.parametrize("arrange", [save_question_open, discard_question_open, finished])
def test_the_mic_card_ignores_input_while_a_question_is_open_or_after_saving(tmp_path, arrange):
    rig = MicRig(tmp_path, spans=[(5.0, 8.0)])
    vm = rig.vm()
    arrange(vm)

    mic_pick(vm, "Zed")
    vm.type_mic("Nia")
    vm.play_mic()

    assert mic_name(vm) == "Quinn"
    assert "Nia" not in vm.state().names
    assert rig.player.played == []
    assert rig.writes == []


@pytest.mark.parametrize("act", [
    pytest.param(lambda vm: vm.choose_mic(-1), id="below-the-list"),
    pytest.param(lambda vm: vm.choose_mic(len(vm.state().mic.options)), id="past-the-list"),
    pytest.param(lambda vm: vm.type_mic(5), id="typed-value-is-not-text"),
])
def test_a_mic_choice_outside_the_list_or_a_typed_non_text_is_refused(tmp_path, act):
    vm = MicRig(tmp_path).vm()

    with pytest.raises(ValueError):
        act(vm)

    assert mic_name(vm) == "Quinn"


def test_mic_actions_are_refused_on_a_screen_without_a_mic_card(tmp_path):
    vm = NamingRig(tmp_path).vm()

    for act in (lambda: vm.choose_mic(0), lambda: vm.type_mic("Zed"), vm.play_mic):
        with pytest.raises(ValueError):
            act()


def test_a_saved_mic_name_survives_later_runs_and_is_shown_when_the_screen_reopens(tmp_path):
    from core.campaign import overlay_campaign
    from core.config import read_config
    from core.processing import Processor
    rig = MicRig(tmp_path)
    vm = rig.vm()
    mic_pick(vm, "Zed")
    save(vm)
    prompt = tmp_path / "summary_prompt.md"
    prompt.write_text(PROMPT, encoding="utf-8")
    notes = tmp_path / "campaign_notes.md"
    notes.write_text("notes", encoding="utf-8")

    for options in ({"relabel": True}, {}):
        (rig.session / "transcript.json").unlink(missing_ok=True)
        cfg = overlay_campaign(read_config(rig.app_dir), rig.campaign)
        Processor(rig.session, cfg, engines=FakeEngines([]), voiceprints_path=rig.voiceprints,
                  prompt_path=prompt, notes_path=notes, environ={}).run(**options)

        rows = json.loads((rig.session / "transcript.json").read_text(encoding="utf-8"))
        assert [r["speaker"] for r in rows if r["text"] == "Roll for initiative."] == ["Zed"], options

    vm = rig.vm()
    assert mic_name(vm) == "Zed"
    assert vm.state().mic.match == message("naming_mic_set")
