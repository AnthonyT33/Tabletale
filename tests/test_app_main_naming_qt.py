import pytest
from naming_fakes import FakePlayer, NamingRig
from split_fakes import C1_TALK, Splits, split_rig

pytest.importorskip("PySide6")


def test_the_entry_points_naming_factory_builds_a_model_that_offers_the_split_and_confirms_through_the_seam(
        tmp_path, monkeypatch):
    import app.__main__ as entry
    monkeypatch.setattr(entry, "ClipPlayer", FakePlayer)
    rig = split_rig(tmp_path, C1_TALK)
    splits = Splits()

    vm = entry._make_naming(rig.session, rig.campaign, rig.saved.append, splits)

    assert vm.state().split_offered is True
    opened = vm.open_split()
    opened.request_start()
    opened.answer_start(True)
    assert splits.calls == [(rig.session, 5)]


def test_the_entry_points_naming_factory_gives_the_screen_the_mic_card(tmp_path, monkeypatch):
    import app.__main__ as entry
    monkeypatch.setattr(entry, "ClipPlayer", FakePlayer)
    rig = NamingRig(tmp_path)

    vm = entry._make_naming(rig.session, rig.campaign, rig.saved.append, Splits())

    mic = vm.state().mic
    assert mic is not None
    assert mic.options[mic.selected] == "Quinn"
