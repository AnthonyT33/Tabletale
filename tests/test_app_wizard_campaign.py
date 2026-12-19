import string
import tomllib

import pytest
from wizard_fakes import SERVICE_USER, TOK, FakeStore, build_wizard

import core.settings
from core.wizard import STEPS

DM = ("", "Dungeon Master")
ROWS = [(" Quinn ", "Dungeon Master"), ("", ""), ("Dave", " Thorin Ironfoot ")]
SETTINGS_FILE = "settings.json"
NINE_DONE = [step for step in STEPS if step != "campaign"]
NEW_KEYS = {"players_blank_name": set(), "players_duplicate": {"name"},
            "players_save_failed": {"path"}}


def final_tail(count):
    from core.campaign import DEFAULT_GLOSSARY
    return f'\n[final]\nnum_table_speakers = {count}\ninitial_prompt = "{DEFAULT_GLOSSARY}"\n'


def msg(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def campaign_rig(tmp_path, **kwargs):
    return build_wizard(tmp_path, "one", "campaign", **kwargs)


def two_rig(tmp_path):
    done = [step for step in STEPS if step not in ("create_token", "campaign")]
    return build_wizard(tmp_path, "first_run", store=FakeStore({SERVICE_USER: TOK}),
                        seed={"wizard_done": done})


def fill(vm, rows, name=None):
    """Type `rows` into the page: the starting row is overwritten and more rows are added."""
    if name is not None:
        vm.set_campaign_name(name)
    while len(vm.tick().players) < len(rows):
        vm.add_player()
    while len(vm.tick().players) > len(rows):
        vm.remove_player(len(vm.tick().players) - 1)
    for i, (player, character) in enumerate(rows):
        vm.set_player(i, player, character)


def toml_at(path):
    return tomllib.loads(path.read_text(encoding="utf-8"))


def done(settings_dir):
    return core.settings.load_settings(settings_dir)["wizard_done"]


def raw_settings(settings_dir):
    path = settings_dir / SETTINGS_FILE
    return path.read_bytes() if path.exists() else None


def names_in(folder):
    return sorted(p.name for p in folder.iterdir())


def test_entering_the_page_shows_an_empty_name_the_dungeon_master_row_and_writes_nothing(tmp_path):
    rig = campaign_rig(tmp_path)
    state = rig.vm.tick()
    assert state.step == "campaign"
    assert (state.campaign_name, state.players) == ("", (DM,))
    assert state.campaign_enabled is True
    assert (state.notice, state.campaign_notice) == ("", "")
    assert (state.next_enabled, state.next_label) == (True, "Finish")
    assert state.position == msg("wizard_position", n=1, total=1)
    from app.messages import WIZARD_PAGES
    assert (state.title, state.body) == WIZARD_PAGES["campaign"]
    assert not rig.settings_dir.exists()
    assert not (tmp_path / "Data").exists()

    elsewhere = build_wizard(tmp_path / "other", "all", "welcome").vm.tick()
    assert elsewhere.step == "welcome"
    assert (elsewhere.players, elsewhere.campaign_name) == ((), "")


def test_editing_the_name_and_rows_shows_them_exactly_as_typed_and_writes_nothing(tmp_path):
    vm = campaign_rig(tmp_path).vm
    vm.set_campaign_name(" Curse of Strahd ")
    assert vm.tick().campaign_name == " Curse of Strahd "
    vm.add_player()
    vm.add_player()
    assert vm.tick().players == (DM, ("", ""), ("", ""))
    vm.set_player(1, "Dave", "Thorin")
    assert vm.tick().players == (DM, ("Dave", "Thorin"), ("", ""))
    vm.remove_player(0)
    assert vm.tick().players == (("Dave", "Thorin"), ("", ""))
    vm.set_player(0, " Dave ", "Thorin ")
    assert vm.tick().players[0] == (" Dave ", "Thorin ")
    vm.remove_player(1)
    vm.remove_player(0)
    assert vm.tick().players == ()
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


def test_edits_that_name_a_missing_row_or_pass_something_other_than_text_raise_and_change_nothing(
        tmp_path):
    vm = campaign_rig(tmp_path).vm
    for call in (lambda: vm.set_player(-1, "x", "y"), lambda: vm.set_player(1, "x", "y"),
                 lambda: vm.remove_player(-1), lambda: vm.remove_player(1),
                 lambda: vm.set_campaign_name(5), lambda: vm.set_player(0, None, "x"),
                 lambda: vm.set_player(0, "x", None)):
        with pytest.raises(ValueError):
            call()
    state = vm.tick()
    assert (state.campaign_name, state.players) == ("", (DM,))

    fill(vm, [("Quinn", "Dungeon Master")], name="Strahd")
    vm.go_next()
    assert vm.tick().finished is True
    vm.set_player(5, "x", "y")
    vm.remove_player(5)
    vm.set_campaign_name(5)


@pytest.mark.parametrize("name, rows, expected_text", [
    pytest.param(" Curse of Strahd ", ROWS,
                 '[party]\n"Quinn" = "Dungeon Master"\n"Dave" = "Thorin Ironfoot"\n',
                 id="a-the-trimmed-rows-in-order"),
    pytest.param("Strahd", [], "[party]\n", id="b-no-players-gives-an-empty-party-table"),
])
def test_next_makes_the_campaign_folder_writes_the_players_and_only_then_marks_the_step_done(
        tmp_path, name, rows, expected_text):
    games = tmp_path / "Games"
    rig = campaign_rig(tmp_path, seed={"data_root": str(games),
                                       "wizard_done": ["welcome", "data_folder"]})
    fill(rig.vm, rows, name=name)
    rig.vm.go_next()

    state = rig.vm.tick()
    assert state.finished is True
    folder = games / name.strip()
    assert names_in(games) == [name.strip()]
    assert (folder / "campaign.toml").read_text(encoding="utf-8") == expected_text + final_tail(1)
    assert done(rig.settings_dir) == ["welcome", "data_folder", "campaign"]
    settings_text = raw_settings(rig.settings_dir).decode("utf-8")
    assert not any(word in settings_text for word in ("Quinn", "Dave", "Thorin"))


def test_the_data_root_is_read_when_next_is_pressed_not_when_the_wizard_was_built(tmp_path):
    plain = campaign_rig(tmp_path / "a")
    fill(plain.vm, [("Quinn", "Dungeon Master")], name="Strahd")
    plain.vm.go_next()
    assert toml_at(tmp_path / "a" / "Data" / "Strahd" / "campaign.toml")["party"] == {
        "Quinn": "Dungeon Master"}

    earlier = [step for step in STEPS if step not in ("data_folder", "campaign")]
    rig = build_wizard(tmp_path / "b", "first_run", store=FakeStore({SERVICE_USER: TOK}),
                       seed={"wizard_done": earlier})
    assert rig.vm.tick().step == "data_folder"
    chosen = tmp_path / "Chosen"
    rig.vm.choose_folder(str(chosen))
    rig.vm.go_next()
    assert rig.vm.tick().step == "campaign"
    fill(rig.vm, [("Quinn", "Dungeon Master")], name="Strahd")
    rig.vm.go_next()
    assert rig.vm.tick().finished is True
    assert toml_at(chosen / "Strahd" / "campaign.toml")["party"] == {"Quinn": "Dungeon Master"}
    assert not (tmp_path / "b" / "Data").exists()


def test_a_name_matching_an_existing_folder_in_any_case_reuses_it_and_replaces_only_campaign_toml(
        tmp_path):
    existing = tmp_path / "Data" / "Curse of Strahd"
    existing.mkdir(parents=True)
    (existing / "campaign_notes.md").write_bytes(b"notes")
    (existing / "campaign.toml").write_text("old", encoding="utf-8")
    rig = campaign_rig(tmp_path)
    fill(rig.vm, ROWS, name="curse of strahd")
    rig.vm.go_next()

    assert rig.vm.tick().finished is True
    assert names_in(tmp_path / "Data") == ["Curse of Strahd"]
    assert toml_at(existing / "campaign.toml")["party"] == {
        "Quinn": "Dungeon Master", "Dave": "Thorin Ironfoot"}
    assert (existing / "campaign_notes.md").read_bytes() == b"notes"
    assert "campaign" in done(rig.settings_dir)


@pytest.mark.parametrize("name, rows, expected", [
    pytest.param("", [("Quinn", "DM")], ("campaign_empty", {}), id="a-empty-name"),
    pytest.param("   ", [("Quinn", "DM")], ("campaign_empty", {}), id="b-whitespace-name"),
    pytest.param("a" * 61, [("Quinn", "DM")], ("campaign_long", {}), id="c-name-too-long"),
    pytest.param("Strahd?", [("Quinn", "DM")], ("campaign_invalid", {}), id="d-name-not-a-folder"),
    pytest.param("Strahd", None, ("players_blank_name", {}), id="e-untouched-starting-row"),
    pytest.param("Strahd", [("Dave", "Thorin"), (" dave ", "Aurora")],
                 ("players_duplicate", {"name": "Dave"}), id="f-repeated-player-name"),
    pytest.param("", [("", "Thorin")], ("campaign_empty", {}), id="g-name-error-before-player-error"),
])
def test_input_that_is_refused_creates_nothing_keeps_the_page_and_names_the_problem_under_the_form(
        tmp_path, name, rows, expected):
    data = tmp_path / "Data"
    data.mkdir()
    rig = campaign_rig(tmp_path, seed={"wizard_done": ["welcome"]})
    vm = rig.vm
    before = raw_settings(rig.settings_dir)
    if rows is None:
        vm.set_campaign_name(name)
        shown_rows = (DM,)
    else:
        fill(vm, rows, name=name)
        shown_rows = tuple(rows)
    vm.go_next()

    state = vm.tick()
    key, fields = expected
    assert state.finished is False
    assert state.notice == ""
    assert state.campaign_notice == msg(key, **fields)
    assert state.next_enabled is True
    assert (state.campaign_name, state.players) == (name, shown_rows)
    assert "campaign" not in done(rig.settings_dir)
    assert raw_settings(rig.settings_dir) == before
    assert list(data.iterdir()) == []

    fill(vm, [("Quinn", "DM")], name="")
    vm.go_next()
    assert vm.tick().campaign_notice == msg("campaign_empty")
    assert list(data.iterdir()) == []


def test_a_data_folder_that_is_a_file_refuses_with_the_folder_message_and_marks_nothing_done(
        tmp_path):
    games = tmp_path / "Games"
    games.write_text("a file, not a folder", encoding="utf-8")
    rig = campaign_rig(tmp_path, seed={"data_root": str(games)})
    fill(rig.vm, [("Quinn", "DM")], name="Strahd")
    rig.vm.go_next()
    state = rig.vm.tick()
    assert state.finished is False
    assert state.campaign_notice == msg("campaign_failed", path=games)
    assert state.notice == ""
    assert "campaign" not in done(rig.settings_dir)


def test_a_players_file_that_cannot_be_written_names_the_campaign_folder_and_marks_nothing_done(
        tmp_path):
    folder = tmp_path / "Data" / "Strahd"
    (folder / "campaign.toml").mkdir(parents=True)
    rig = campaign_rig(tmp_path)
    fill(rig.vm, [("Quinn", "DM")], name="Strahd")
    rig.vm.go_next()
    state = rig.vm.tick()
    assert state.finished is False
    assert state.campaign_notice == msg("players_save_failed", path=folder)
    assert state.notice == ""
    assert "campaign" not in done(rig.settings_dir)


def test_a_progress_save_failure_shows_the_setup_notice_clears_the_page_notice_and_a_retry_finishes(
        tmp_path):
    blocker = tmp_path / "settings_is_a_file"
    blocker.write_text("not a folder", encoding="utf-8")
    rig = campaign_rig(tmp_path, settings_dir=blocker)
    vm = rig.vm
    vm.go_next()
    assert vm.tick().campaign_notice == msg("campaign_empty")

    fill(vm, [("Quinn", "DM")], name="Strahd")
    vm.go_next()
    state = vm.tick()
    assert state.finished is False
    assert state.campaign_notice == ""
    assert state.notice == msg("setup_save_failed", path=blocker)
    assert (tmp_path / "Data" / "Strahd" / "campaign.toml").exists()

    blocker.unlink()
    blocker.mkdir()
    vm.go_next()
    assert vm.tick().finished is True
    assert names_in(tmp_path / "Data") == ["Strahd"]
    assert "campaign" in done(blocker)


def test_edits_off_the_page_change_nothing_and_going_back_keeps_what_was_typed(tmp_path):
    rig = two_rig(tmp_path)
    vm = rig.vm
    assert vm.tick().step == "create_token"
    vm.set_campaign_name("X")
    vm.add_player()
    vm.set_player(0, "A", "B")
    vm.remove_player(5)
    off = vm.tick()
    assert (off.step, off.campaign_name, off.players) == ("create_token", "", ())

    vm.go_next()
    state = vm.tick()
    assert state.step == "campaign"
    assert (state.campaign_name, state.players) == ("", (DM,))

    fill(vm, [("Quinn", "Dungeon Master")], name="Strahd")
    vm.go_back()
    assert vm.tick().step == "create_token"
    vm.go_next()
    state = vm.tick()
    assert (state.step, state.campaign_name) == ("campaign", "Strahd")
    assert state.players == (("Quinn", "Dungeon Master"),)

    vm.go_next()
    assert vm.tick().finished is True
    assert toml_at(tmp_path / "Data" / "Strahd" / "campaign.toml")["party"] == {
        "Quinn": "Dungeon Master"}


@pytest.mark.parametrize("other_folder, selected", [
    pytest.param(False, "Strahd", id="a-the-only-campaign-is-selected"),
    pytest.param(True, None, id="b-with-another-campaign-none-is-selected"),
])
def test_finishing_the_wizard_hands_over_to_the_recording_window_with_the_existing_selection_rule(
        tmp_path, other_folder, selected):
    from app.viewmodel import RecordingViewModel
    from app.wizard_vm import data_root_for, needs_wizard
    store = FakeStore({SERVICE_USER: TOK})
    rig = campaign_rig(tmp_path, store=store, seed={"wizard_done": NINE_DONE})
    if other_folder:
        (tmp_path / "Data" / "Other").mkdir(parents=True)
    assert needs_wizard(rig.settings_dir, store) is True
    fill(rig.vm, [("Quinn", "Dungeon Master")], name="Strahd")
    rig.vm.go_next()

    assert needs_wizard(rig.settings_dir, store) is False
    recording = RecordingViewModel(data_root_for(rig.settings_dir, tmp_path / "Data"),
                                   rig.settings_dir, lambda campaign_dir: None)
    assert recording.selected == selected


def test_the_campaign_messages_format_with_exactly_their_placeholders_and_the_page_text_is_pinned():
    from app.messages import MESSAGES, WIZARD_PAGES
    from app.wizard_vm import PAGES
    assert PAGES == STEPS
    assert len(PAGES) == 10
    for key, fields in NEW_KEYS.items():
        text = MESSAGES[key]
        found = {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}
        assert found == fields, key
        rendered = text.format(**{name: "x" for name in fields})
        assert rendered.strip() and "{" not in rendered and "}" not in rendered, key
    assert set(PAGES) <= set(WIZARD_PAGES)
    assert WIZARD_PAGES["campaign"][0] == "Your campaign"
    assert "Dungeon Master" in WIZARD_PAGES["campaign"][1]
    texts = list(MESSAGES.values()) + [t for pair in WIZARD_PAGES.values() for t in pair]
    assert not [t for t in texts if "claude" in t.casefold()]
