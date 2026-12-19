import core.settings
from wizard_fakes import build_wizard


def old_default_rig(tmp_path, step):
    saved = tmp_path / "DnD Transcriber"
    rig = build_wizard(tmp_path, "one", step, seed={"data_root": str(saved)})
    return rig, saved, tmp_path / "Data"


def test_the_data_folder_page_shows_the_new_default_for_a_saved_old_default_and_next_saves_it(tmp_path):
    rig, saved, default = old_default_rig(tmp_path, "data_folder")

    assert rig.vm.tick().folder == str(default)
    rig.vm.go_next()
    state = rig.vm.tick()

    assert state.finished is True
    assert core.settings.load_settings(rig.settings_dir)["data_root"] == str(default)
    assert default.is_dir()
    assert not saved.exists()


def test_the_campaign_page_saves_under_the_new_default_when_the_saved_folder_is_the_old_default(tmp_path):
    rig, saved, default = old_default_rig(tmp_path, "campaign")

    rig.vm.set_campaign_name("Strahd")
    rig.vm.set_player(0, "Quinn", "Dungeon Master")
    rig.vm.go_next()

    assert rig.vm.tick().finished is True
    assert (default / "Strahd" / "campaign.toml").is_file()
    assert not saved.exists()
