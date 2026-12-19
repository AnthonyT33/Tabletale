import pytest
from legacy_fakes import Install, RenameSpy, tree_bytes
from wizard_fakes import SERVICE_USER, TOK, FakeStore

import core.settings
from core.wizard import STEPS


def startup(rig, **kwargs):
    from app.paths import startup_paths
    return startup_paths(rig.env, rig.home, **kwargs)


def chosen_data_root(rig, kind):
    return {"elsewhere": rig.home / "Games" / "Campaigns",
            "onedrive": rig.home / "OneDrive" / "Documents" / "DnD Transcriber",
            "inside-old-default": rig.old_data / "Campaigns"}[kind]


@pytest.mark.parametrize("saved", ["old-default", "unset"])
def test_an_old_install_moves_both_folders_keeps_settings_bytes_and_finds_its_campaigns(tmp_path, saved):
    from app.paths import list_campaigns
    from app.wizard_vm import data_root_for
    rig = Install(tmp_path)
    settings_bytes = rig.write_settings(rig.old_settings,
                                        data_root=str(rig.old_data) if saved == "old-default" else None)
    rig.write_campaign(rig.old_data)
    data_before = tree_bytes(rig.old_data)

    default_root, settings_dir = startup(rig)

    assert (default_root, settings_dir) == (rig.new_data, rig.new_settings)
    assert not rig.old_data.exists()
    assert not rig.old_settings.exists()
    assert (rig.new_settings / "settings.json").read_bytes() == settings_bytes
    assert data_root_for(settings_dir, default_root) == rig.new_data
    assert list_campaigns(rig.new_data) == ["Strahd"]
    assert tree_bytes(rig.new_data) == data_before


def test_a_machine_with_no_app_folders_gets_the_new_paths_with_no_rename_and_nothing_created(tmp_path):
    rig = Install(tmp_path)
    spy = RenameSpy()

    assert startup(rig, rename=spy) == (rig.new_data, rig.new_settings)
    assert spy.calls == []
    assert list(tmp_path.iterdir()) == []


def test_a_machine_with_only_the_new_folders_is_left_alone(tmp_path):
    rig = Install(tmp_path)
    settings_bytes = rig.write_settings(rig.new_settings, data_root=str(rig.new_data))
    rig.write_campaign(rig.new_data)
    before = tree_bytes(rig.tmp)
    spy = RenameSpy()

    assert startup(rig, rename=spy) == (rig.new_data, rig.new_settings)
    assert spy.calls == []
    assert tree_bytes(rig.tmp) == before
    assert (rig.new_settings / "settings.json").read_bytes() == settings_bytes


@pytest.mark.parametrize("kind", ["elsewhere", "onedrive", "inside-old-default"])
def test_a_data_folder_the_user_chose_is_honoured_and_the_old_default_folder_is_not_touched(tmp_path, kind):
    from app.wizard_vm import data_root_for
    rig = Install(tmp_path)
    chosen = chosen_data_root(rig, kind)
    rig.write_settings(rig.old_settings, data_root=str(chosen))
    rig.write_campaign(chosen)
    rig.old_data.mkdir(parents=True, exist_ok=True)
    (rig.old_data / "marker.txt").write_bytes(b"old default")
    old_data_before = tree_bytes(rig.old_data)

    default_root, settings_dir = startup(rig)

    assert settings_dir == rig.new_settings
    assert (rig.new_settings / "settings.json").is_file()
    assert not rig.old_settings.exists()
    assert tree_bytes(rig.old_data) == old_data_before
    assert not rig.new_data.exists()
    assert default_root == rig.new_data
    assert data_root_for(settings_dir, default_root) == chosen


def test_a_settings_folder_that_cannot_be_moved_is_used_in_place_and_the_data_still_moves(tmp_path):
    from app.wizard_state import needs_wizard
    from app.wizard_vm import data_root_for
    rig = Install(tmp_path)
    rig.write_settings(rig.old_settings, data_root=str(rig.old_data))
    rig.write_campaign(rig.old_data)
    spy = RenameSpy(fail=[rig.old_settings])

    default_root, settings_dir = startup(rig, rename=spy)

    assert settings_dir == rig.old_settings
    assert not rig.new_settings.exists()
    saved = core.settings.load_settings(settings_dir)
    assert saved["wizard_done"] == list(STEPS)
    assert saved["data_root"] == str(rig.old_data)
    assert needs_wizard(settings_dir, FakeStore({SERVICE_USER: TOK})) is False
    assert default_root == rig.new_data
    assert data_root_for(settings_dir, default_root) == rig.new_data
    assert (rig.new_data / "Strahd" / "campaign.toml").is_file()
    assert not rig.old_data.exists()


def test_a_data_folder_that_cannot_be_moved_stays_in_use_and_moves_on_the_next_start(tmp_path):
    from app.paths import list_campaigns
    from app.wizard_vm import data_root_for
    rig = Install(tmp_path)
    rig.write_settings(rig.old_settings, data_root=str(rig.old_data))
    rig.write_campaign(rig.old_data)
    data_before = tree_bytes(rig.old_data)
    spy = RenameSpy(fail=[rig.old_data])

    default_root, settings_dir = startup(rig, rename=spy)

    assert settings_dir == rig.new_settings
    assert default_root == rig.old_data
    assert data_root_for(settings_dir, default_root) == rig.old_data
    assert list_campaigns(rig.old_data) == ["Strahd"]
    assert tree_bytes(rig.old_data) == data_before
    assert not rig.new_data.exists()

    default_root, settings_dir = startup(rig)

    assert (default_root, settings_dir) == (rig.new_data, rig.new_settings)
    assert data_root_for(settings_dir, default_root) == rig.new_data
    assert list_campaigns(rig.new_data) == ["Strahd"]
    assert tree_bytes(rig.new_data) == data_before
    assert not rig.old_data.exists()


@pytest.mark.parametrize("appdata", ["missing", "empty"])
def test_the_old_settings_folder_is_found_under_the_roaming_fallback_when_appdata_is_not_set(tmp_path, appdata):
    rig = Install(tmp_path, appdata=appdata)
    assert rig.old_settings == rig.home / "AppData" / "Roaming" / "DnD Transcriber"
    settings_bytes = rig.write_settings(rig.old_settings)

    default_root, settings_dir = startup(rig)

    assert settings_dir == rig.home / "AppData" / "Roaming" / "Tabletale"
    assert not rig.old_settings.exists()
    assert (settings_dir / "settings.json").read_bytes() == settings_bytes
    assert default_root == rig.home / "Documents" / "Tabletale"


def test_when_both_settings_folders_exist_the_old_one_is_used_and_neither_changes(tmp_path):
    rig = Install(tmp_path)
    rig.write_settings(rig.old_settings, extra={"assistant": "old-one"})
    rig.write_settings(rig.new_settings, wizard_done=[], extra={"assistant": "new-one"})
    old_before, new_before = tree_bytes(rig.old_settings), tree_bytes(rig.new_settings)
    assert old_before != new_before
    spy = RenameSpy()

    _, settings_dir = startup(rig, rename=spy)

    assert settings_dir == rig.old_settings
    assert spy.calls == []
    assert tree_bytes(rig.old_settings) == old_before
    assert tree_bytes(rig.new_settings) == new_before


def test_a_saved_old_default_data_folder_gives_the_new_default_through_data_root_for(tmp_path):
    from app.wizard_vm import data_root_for
    default = tmp_path / "Documents" / "Tabletale"
    settings_dir = tmp_path / "settings"
    core.settings.update_settings(settings_dir, data_root=str(tmp_path / "Documents" / "DnD Transcriber"))

    assert data_root_for(settings_dir, default) == default
