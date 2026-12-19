import pytest
from voice_sample_fakes import FLAC_NAME, INFO_NAME, SampleRig, message, read_info, sha_of, write_sample

pytest.importorskip("soundfile")

def state_of(vm):
    return vm.state()


@pytest.mark.parametrize("sample, party, person, status", [
    pytest.param(None, ("Jordan", "Anthony"), "Jordan", ("voice_sample_none", {}),
                 id="a-no-sample-preselects-the-first-party-row"),
    pytest.param("Anthony", ("Jordan", "Anthony"), "Anthony", ("voice_sample_saved", {"person": "Anthony"}),
                 id="b-a-sample-preselects-its-person-not-the-first-row"),
    pytest.param("unreadable", ("Jordan", "Anthony"), "Jordan", ("voice_sample_unreadable", {}),
                 id="c-an-unreadable-sample-preselects-the-first-party-row"),
    pytest.param(None, (), "", ("voice_sample_none", {}), id="d-no-party-and-no-sample-leaves-it-empty"),
])
def test_the_dialog_opens_with_the_party_the_preselected_person_the_status_and_the_help(
        tmp_path, sample, party, person, status):
    rig = SampleRig(tmp_path / "Camp", party=party)
    if sample == "unreadable":
        write_sample(rig.campaign, 12, person="Anthony", sha="0" * 64)
    elif sample:
        write_sample(rig.campaign, 12, person=sample)

    state = state_of(rig.vm())

    assert state.title == message("voice_sample_title")
    assert state.people == list(party)
    assert state.person == person
    assert state.status == message(status[0], **status[1])
    assert state.help == message("voice_sample_help", seconds=10)
    assert state.file_name == "" and state.notice == "" and state.finished is False


def test_choosing_a_file_with_an_uppercase_extension_shows_its_name_and_no_notice(tmp_path):
    rig = SampleRig(tmp_path / "Camp")
    vm = rig.vm()

    vm.choose_file(rig.good)

    assert state_of(vm).file_name == "memo 12-10.M4A"
    assert state_of(vm).notice == ""


def test_choosing_a_file_of_the_wrong_type_shows_the_notice_and_keeps_the_earlier_choice(tmp_path):
    rig = SampleRig(tmp_path / "Camp")
    vm = rig.vm()
    vm.choose_file(rig.good)

    vm.choose_file(str(rig.dir / "note.txt"))

    assert state_of(vm).file_name == "memo 12-10.M4A"
    assert state_of(vm).notice == message("voice_sample_wrong_type")


@pytest.mark.parametrize("name, notice", [("take.MKV", ""), ("note.txt", "voice_sample_wrong_type")],
                         ids=["a-an-obs-recording-is-kept", "b-a-text-file-is-still-refused"])
def test_the_voice_sample_takes_every_import_type_whatever_its_case_and_refuses_the_rest(tmp_path, name, notice):
    rig = SampleRig(tmp_path / "Camp")
    vm = rig.vm()

    vm.choose_file(str(rig.dir / name))

    assert state_of(vm).file_name == ("" if notice else name)
    assert state_of(vm).notice == (message(notice) if notice else "")


def test_a_file_or_a_person_that_is_not_text_is_a_programming_error(tmp_path):
    vm = SampleRig(tmp_path / "Camp").vm()

    with pytest.raises(ValueError):
        vm.choose_file(5)
    with pytest.raises(ValueError):
        vm.set_person(5)


@pytest.mark.parametrize("typed, saved", [(" jordan ", "Jordan"), (" Nolan", "Nolan"), ("anthony", "Anthony")],
                         ids=["a-the-listed-casing-wins", "b-a-new-name-is-kept", "c-another-listed-name"])
def test_saving_stores_the_sample_once_for_the_listed_or_typed_person_and_finishes(tmp_path, typed, saved):
    rig = SampleRig(tmp_path / "Camp")
    vm = rig.vm()
    vm.set_person(typed)
    vm.choose_file(rig.good)

    vm.save()

    state = state_of(vm)
    assert state.finished is True and state.notice == ""
    assert rig.decoder.opened == [rig.good]
    assert read_info(rig.campaign) == {"person": saved, "sha256": sha_of(rig.campaign / FLAC_NAME)}


def refuse_no_file(rig, vm):
    return ("voice_sample_no_file", {})


def refuse_empty_person(rig, vm):
    vm.set_person("")
    vm.choose_file(rig.good)
    return ("voice_sample_no_person", {})


def refuse_dash_person(rig, vm):
    vm.set_person("-")
    vm.choose_file(rig.good)
    return ("voice_sample_no_person", {})


def refuse_blank_person(rig, vm):
    vm.set_person("   ")
    vm.choose_file(rig.good)
    return ("voice_sample_no_person", {})


def refuse_broken(rig, vm):
    vm.choose_file(rig.broken)
    return ("voice_sample_decode_failed", {})


def refuse_empty(rig, vm):
    vm.choose_file(rig.empty)
    return ("voice_sample_no_audio", {})


def refuse_short(rig, vm):
    vm.choose_file(rig.short)
    return ("voice_sample_too_short", {"seconds": 10})


def refuse_disk(rig, vm):
    vm.choose_file(rig.good)
    return ("voice_sample_save_failed", {})


@pytest.mark.parametrize("refuse, encoder_fails", [
    pytest.param(refuse_no_file, 0, id="a-no-file"),
    pytest.param(refuse_empty_person, 0, id="b-an-empty-person"),
    pytest.param(refuse_dash_person, 0, id="c-a-dash-person"),
    pytest.param(refuse_blank_person, 0, id="d-a-blank-person"),
    pytest.param(refuse_broken, 0, id="e-a-recording-that-cannot-be-decoded"),
    pytest.param(refuse_empty, 0, id="f-a-recording-with-no-sound"),
    pytest.param(refuse_short, 0, id="g-a-recording-under-ten-seconds"),
    pytest.param(refuse_disk, 1, id="h-a-disk-error"),
])
def test_a_save_that_cannot_go_ahead_shows_its_own_notice_stays_open_and_a_later_good_save_works(
        tmp_path, refuse, encoder_fails):
    rig = SampleRig(tmp_path / "Camp", encoder_fails=encoder_fails)
    vm = rig.vm()
    key, fields = refuse(rig, vm)

    vm.save()

    state = state_of(vm)
    assert state.notice == message(key, **fields)
    assert state.finished is False
    assert not (rig.campaign / INFO_NAME).exists()

    vm.set_person("Jordan")
    vm.choose_file(rig.good)
    vm.save()

    state = state_of(vm)
    assert state.finished is True and state.notice == ""
    assert read_info(rig.campaign)["person"] == "Jordan"


def test_an_encoder_library_error_while_saving_shows_the_save_failed_notice_instead_of_escaping(tmp_path):
    import soundfile
    rig = SampleRig(tmp_path / "Camp", encoder_fails=1, encoder_error=soundfile.LibsndfileError(1, "write failed"))
    vm = rig.vm()
    vm.set_person("Jordan")
    vm.choose_file(rig.good)

    vm.save()

    state = state_of(vm)
    assert state.notice == message("voice_sample_save_failed")
    assert state.finished is False
    assert not (rig.campaign / INFO_NAME).exists()
    assert not (rig.campaign / FLAC_NAME).exists()
