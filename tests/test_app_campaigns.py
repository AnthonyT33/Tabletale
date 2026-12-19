from pathlib import Path

import pytest


def view_model(root, settings_dir):
    from app.viewmodel import RecordingViewModel

    def never(campaign_dir):
        raise AssertionError("no session is built while managing campaigns")

    return RecordingViewModel(root, settings_dir, never)


def test_app_paths_put_data_under_documents_and_settings_under_appdata_and_create_nothing(tmp_path):
    from app.paths import app_paths
    home = tmp_path / "home"

    assert app_paths({"APPDATA": "/r/Roaming"}, Path("/h")) == (
        Path("/h/Documents/Tabletale"), Path("/r/Roaming/Tabletale"))
    fallback = Path("/h/AppData/Roaming/Tabletale")
    assert app_paths({}, Path("/h"))[1] == fallback
    assert app_paths({"APPDATA": ""}, Path("/h"))[1] == fallback
    assert app_paths({}, home) == (home / "Documents" / "Tabletale",
                                   home / "AppData" / "Roaming" / "Tabletale")
    assert not home.exists()


def test_campaign_list_shows_visible_folders_by_casefold_and_preselects_only_a_single_one(tmp_path):
    from app.paths import list_campaigns
    root = tmp_path / "root"
    for name in ("b", "A", "C", ".hidden"):
        (root / name).mkdir(parents=True)
    (root / "notes.txt").write_text("not a campaign")

    assert list_campaigns(root) == ["A", "b", "C"]
    vm = view_model(root, tmp_path / "settings")
    assert vm.campaigns() == ["A", "b", "C"]
    assert vm.selected is None
    assert vm.tick(0.0).start_enabled is False
    with pytest.raises(ValueError):
        vm.select_campaign("nope")

    single = tmp_path / "single"
    (single / "A").mkdir(parents=True)
    only = view_model(single, tmp_path / "settings")
    assert only.selected == "A"
    assert only.tick(0.0).start_enabled is True

    missing = tmp_path / "missing"
    assert list_campaigns(missing) == []
    assert not missing.exists()


REJECTED = [
    ("a/b", "campaign_invalid"), ("a\\b", "campaign_invalid"), ("..", "campaign_invalid"),
    (".hidden", "campaign_invalid"), ("x.", "campaign_invalid"), ("a:b", "campaign_invalid"),
    ("a?b", "campaign_invalid"), ("tab\tname", "campaign_invalid"), ("CON", "campaign_invalid"),
    ("con.txt", "campaign_invalid"), ("Lpt9", "campaign_invalid"),
    ("", "campaign_empty"), ("   ", "campaign_empty"), ("a" * 61, "campaign_long"),
]
ACCEPTED = [("Curse of Strahd's", "Curse of Strahd's"), (" Zoë's Game ", "Zoë's Game"),
            ("COM10", "COM10"), ("Console", "Console"), ("a" * 60, "a" * 60)]


@pytest.mark.parametrize("name, outcome", [(n, ("refused", k)) for n, k in REJECTED]
                         + [(n, ("created", f)) for n, f in ACCEPTED])
def test_a_campaign_name_is_either_refused_with_its_message_or_stripped_created_and_selected(
        tmp_path, name, outcome):
    from app.messages import MESSAGES
    root = tmp_path / "root"
    root.mkdir()
    vm = view_model(root, tmp_path / "settings")
    result = vm.create_campaign(name)
    verdict, detail = outcome

    if verdict == "refused":
        assert result == MESSAGES[detail]
        assert list(root.iterdir()) == []
        assert vm.selected is None
    else:
        assert result is None
        assert [p.name for p in root.iterdir()] == [detail]
        assert (root / detail).is_dir()
        assert vm.selected == detail


def test_creating_a_campaign_that_matches_an_existing_one_by_case_selects_it_and_a_file_root_fails(
        tmp_path):
    from app.messages import MESSAGES
    root = tmp_path / "root"
    (root / "Curse").mkdir(parents=True)
    (root / "Other").mkdir()
    vm = view_model(root, tmp_path / "settings")

    assert vm.create_campaign("curse") is None
    assert vm.selected == "Curse"
    assert sorted(p.name for p in root.iterdir()) == ["Curse", "Other"]

    file_root = tmp_path / "file_root"
    file_root.write_text("a file, not a folder")
    blocked = view_model(file_root, tmp_path / "settings")
    assert blocked.create_campaign("A") == MESSAGES["campaign_failed"].format(path=file_root)


def test_check_campaign_name_returns_the_stripped_name_or_raises_the_refusal_and_creates_nothing(
        tmp_path):
    from app.paths import CampaignNameError, check_campaign_name
    before = sorted(tmp_path.iterdir())
    assert check_campaign_name(" Strahd ") == "Strahd"
    for name, kind in [("", "campaign_empty"), ("a" * 61, "campaign_long"),
                       ("a/b", "campaign_invalid"), (".x", "campaign_invalid"),
                       ("CON", "campaign_invalid")]:
        with pytest.raises(CampaignNameError) as caught:
            check_campaign_name(name)
        assert str(caught.value) == kind
    assert sorted(tmp_path.iterdir()) == before


A, B = "A", "B"
PICKS = [
    ([A, B], A, None, True, A),
    ([A, B], A, B, True, B),
    ([A, B], A, None, False, None),
    ([A], None, None, False, A),
    ([A], A, None, False, A),
    ([A, B], None, "Z", True, None),
    ([A, B], "Gone", None, True, None),
    ([], None, None, True, None),
]


@pytest.mark.parametrize("names, selected, created, same_root, expected", PICKS,
                         ids=["keeps-the-selection", "prefers-the-saved-campaign",
                              "drops-the-selection-on-a-new-root", "single-folder-is-selected",
                              "single-folder-same-as-selection", "created-not-on-disk-is-ignored",
                              "selection-not-on-disk-is-dropped", "no-folders-no-selection"])
def test_pick_campaign_chooses_the_saved_then_the_kept_then_the_only_folder_and_never_a_missing_one(
        names, selected, created, same_root, expected):
    from app.paths import pick_campaign
    assert pick_campaign(names, selected, created, same_root) == expected
