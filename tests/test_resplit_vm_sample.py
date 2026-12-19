import pytest
from resplit_fakes import make_resplit_session
from voice_sample_fakes import SampleRig, message, write_sample

pytest.importorskip("soundfile")


def build(session, make_sample=None):
    from app.resplit_vm import ResplitViewModel
    kwargs = {} if make_sample is None else {"make_sample": make_sample}
    return ResplitViewModel(session, lambda folder, count: None, **kwargs)


def campaign_of(session):
    return session.parent.parent


@pytest.mark.parametrize("sample, status", [
    pytest.param(None, ("voice_sample_none", {}), id="a-none-saved"),
    pytest.param("Jordan", ("voice_sample_saved", {"person": "Jordan"}), id="b-saved-for-a-person"),
    pytest.param("unreadable", ("voice_sample_unreadable", {}), id="c-unreadable"),
])
def test_an_import_shows_the_sample_row_with_the_status_of_the_campaigns_sample(tmp_path, sample, status):
    session = make_resplit_session(tmp_path, source="import")
    if sample == "unreadable":
        write_sample(campaign_of(session), 12, person="Jordan", sha="0" * 64)
    elif sample:
        write_sample(campaign_of(session), 12, person=sample)

    state = build(session).state()

    assert state.sample_shown is True
    assert state.sample_status == message(status[0], **status[1])


@pytest.mark.parametrize("kwargs", [{}, {"manifest": "bad"}], ids=["a-a-live-session", "b-an-unreadable-manifest"])
def test_a_live_session_or_an_unreadable_manifest_hides_the_sample_row_and_opens_no_dialog(tmp_path, kwargs):
    session = make_resplit_session(tmp_path, **kwargs)
    write_sample(campaign_of(session), 12)
    vm = build(session)

    assert vm.state().sample_shown is False
    assert vm.open_sample() is None


def test_after_a_save_through_the_opened_sample_vm_the_status_follows_once_refreshed(tmp_path):
    session = make_resplit_session(tmp_path, source="import")
    rig = SampleRig(campaign_of(session), party=("Jordan",))
    factory = rig.factory()
    vm = build(session, factory)
    assert vm.state().sample_status == message("voice_sample_none")

    opened = vm.open_sample()
    opened.set_person("Jordan")
    opened.choose_file(rig.good)
    opened.save()
    assert opened.state().finished is True
    vm.refresh_sample()

    assert factory.made == [opened]
    assert factory.folders == [campaign_of(session)] and factory.folders != [session]
    assert vm.state().sample_status == message("voice_sample_saved", person="Jordan")


def test_the_default_sample_view_model_saves_into_the_campaign_folder_through_the_apps_decoder_and_encoder(
        tmp_path, monkeypatch):
    import sys
    import types

    from core import importer
    session = make_resplit_session(tmp_path, source="import")
    rig = SampleRig(campaign_of(session), party=("Jordan",))
    recorder = types.ModuleType("core.recorder")
    recorder.FlacEncoder = lambda: rig.encoder
    monkeypatch.setitem(sys.modules, "core.recorder", recorder)
    monkeypatch.setattr(importer, "AvDecoder", lambda: rig.decoder)

    opened = build(session).open_sample()
    opened.set_person("Jordan")
    opened.choose_file(rig.good)
    opened.save()

    assert opened.state().finished is True
    from core.voice_sample import sample_status
    assert sample_status(campaign_of(session)) == "Jordan"
    assert not (session / "voice_sample.flac").exists()
