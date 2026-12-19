import string

import pytest
from conftest import SEEDED_NAME
from test_app_viewmodel import FakeSession
from wizard_fakes import (SERVICE_USER, TOK, FakeAudioDeps, FakeStore, build_wizard, settle)

import core.settings
from core.wizard import STEPS, save_data_root

NEW_TOKEN = "hf_freshtoken7777"
ENTRIES = [("all", None)] + [("one", step) for step in STEPS]
BAD_ARGUMENTS = [("first_run", None), ("bogus", None), ("one", None), ("one", "nope"),
                 ("all", "audio")]
NOTES_DEBOUNCE = 2.0


def msg(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


class Rig:
    """The recording view-model over `tmp/Data`, with the wizard's settings in `tmp/settings`."""

    def __init__(self, tmp_path, campaigns=("A",), seed=None, start_errors=()):
        from app.viewmodel import RecordingViewModel
        from app.wizard_vm import data_root_for
        self.tmp = tmp_path
        self.S = tmp_path / "settings"
        self.D = tmp_path / "Data"
        self.D.mkdir(parents=True)
        for name in campaigns:
            (self.D / name).mkdir()
        if seed is not None:
            seed(self.D)
        core.settings.update_settings(self.S, wizard_done=list(STEPS))
        self.store = FakeStore({SERVICE_USER: TOK})
        self.start_errors = list(start_errors)
        self.sessions = []
        self.fresh = 0
        self.vm = RecordingViewModel(data_root_for(self.S, self.D), self.S, self.make)

    def make(self, campaign_dir):
        session = FakeSession(self, campaign_dir,
                              self.start_errors.pop(0) if self.start_errors else None)
        self.sessions.append(session)
        return session

    def next_fresh_dir(self, campaign_dir):
        self.fresh += 1
        return campaign_dir / "sessions" / f"s{self.fresh}"

    @property
    def s1(self):
        return self.D / "A" / "sessions" / "s1"

    def go(self, launch, mode="one", step="audio"):
        from app.setup_menu import run_setup
        return run_setup(self.vm, launch, self.S, self.D, mode, step)


class Spy:
    def __init__(self, fn=None):
        self.fn = fn
        self.calls = []

    def __call__(self, mode, step):
        self.calls.append((mode, step))
        return self.fn(mode, step) if self.fn else None


def view(vm, now=61.0):
    state = vm.tick(now)
    return (state.notes_epoch, state.notes, state.notes_title, state.notes_enabled)


def with_late_note(tmp_path, campaigns=("A", "B"), seed=None):
    """Campaign A selected, a stopped recording whose notes are bound, and the unsaved note "late"."""
    rig = Rig(tmp_path, campaigns, seed=seed)
    rig.vm.select_campaign("A")
    rig.vm.request_start(0.0)
    epoch = rig.vm.tick(1.0).notes_epoch
    rig.vm.request_stop(50.0)
    rig.vm.edit_notes(epoch, "late", 60.0)
    assert not (rig.s1 / "session_notes.md").exists()
    return rig, epoch


def notes_text(folder):
    path = folder / "session_notes.md"
    return path.read_text(encoding="utf-8") if path.exists() else None


def drive_wizard(rig, mode, step, act):
    """A launch that builds the real wizard view-model, lets `act` drive it, and hands back its result."""
    def launch(_mode, _step):
        wiz = build_wizard(rig.tmp, mode, step, store=rig.store, audio=FakeAudioDeps())
        act(wiz.vm)
        return wiz.vm.saved_campaign
    return launch


def fill_campaign(name):
    def act(vm):
        vm.set_campaign_name(name)
        vm.set_player(0, "Quinn", "Dungeon Master")
        vm.go_next()
        assert vm.tick().finished is True
    return act


def test_the_menu_is_all_steps_again_then_one_entry_per_step_in_order_with_distinct_labels():
    from app.messages import SETUP_MENU
    from app.setup_menu import MENU_ENTRIES

    assert [(mode, step) for _, mode, step in MENU_ENTRIES] == ENTRIES
    assert [label for label, _, _ in MENU_ENTRIES] == [
        SETUP_MENU["all" if mode == "all" else step] for mode, step in ENTRIES]
    assert len({label for label, _, _ in MENU_ENTRIES}) == len(STEPS) + 1


@pytest.mark.parametrize("mode, step", ENTRIES,
                         ids=[f"{m}-{s or 'all'}" for m, s in ENTRIES])
def test_each_menu_entry_opens_the_wizard_in_its_mode_on_the_first_page_of_that_run(
        tmp_path, mode, step):
    rig = Rig(tmp_path)
    seen = []

    def launch(m, s):
        wiz = build_wizard(tmp_path, m, s, store=rig.store)
        seen.append(wiz.vm.tick())
        return None

    spy = Spy(launch)

    assert rig.go(spy, mode, step) is True
    assert spy.calls == [(mode, step)]
    (state,) = seen
    assert state.finished is False
    if mode == "all":
        assert state.step == "welcome"
        assert state.position == msg("wizard_position", n=1, total=len(STEPS))
    else:
        assert state.step == step
        assert state.position == msg("wizard_position", n=1, total=1)
        assert state.next_label == "Finish"
        assert state.back_enabled is False


@pytest.mark.parametrize("mode, step", BAD_ARGUMENTS)
def test_a_mode_and_step_that_do_not_match_a_menu_entry_raise_before_the_launch_and_change_nothing(
        tmp_path, mode, step):
    rig = Rig(tmp_path, ("A", "B"))
    rig.vm.select_campaign("A")
    before = (rig.vm.data_root, rig.vm.selected, view(rig.vm, 0.0))
    spy = Spy()

    with pytest.raises(ValueError):
        rig.go(spy, mode, step)

    assert spy.calls == []
    assert (rig.vm.data_root, rig.vm.selected, view(rig.vm, 0.0)) == before


def test_setup_is_refused_while_recording_with_a_note_and_works_again_after_stop(tmp_path):
    rig = Rig(tmp_path)
    rig.vm.request_start(0.0)
    spy = Spy()

    state = rig.vm.tick(1.0)
    assert state.mode == "recording"
    assert state.setup_enabled is False
    assert state.setup_note == msg("setup_while_recording")
    assert rig.vm.setup_allowed() is False
    assert rig.go(spy, "one", "audio") is False
    assert spy.calls == []
    assert (rig.vm.data_root, rig.vm.selected) == (rig.D, "A")
    assert rig.vm.tick(2.0).mode == "recording"

    rig.vm.request_stop(5.0)
    state = rig.vm.tick(6.0)
    assert state.setup_enabled is True
    assert state.setup_note == ""
    assert rig.vm.setup_allowed() is True
    assert rig.go(spy, "one", "audio") is True
    assert spy.calls == [("one", "audio")]


def test_setup_is_refused_without_a_note_while_one_of_the_windows_own_dialogs_is_open(
        tmp_path, seeded_session):
    rig = Rig(tmp_path, seed=lambda root: seeded_session(root / "A"))
    spy = Spy()

    state = rig.vm.tick(1.0)
    assert state.modal == "resume"
    assert state.setup_enabled is False
    assert state.setup_note == ""
    assert rig.vm.setup_allowed() is False
    assert rig.go(spy, "one", "audio") is False
    assert spy.calls == []


def test_a_run_that_only_replaces_the_token_keeps_the_selection_and_the_notes_binding(tmp_path):
    rig, epoch = with_late_note(tmp_path)
    before = view(rig.vm)
    assert before[0] == epoch

    def paste_new_token(vm):
        vm.verify(NEW_TOKEN)
        settle(vm)
        vm.go_next()
        assert vm.tick().finished is True

    launch = drive_wizard(rig, "one", "verify_download", paste_new_token)

    assert rig.go(launch, "one", "verify_download") is True

    assert rig.store.stored() == NEW_TOKEN
    assert (rig.vm.selected, rig.vm.data_root) == ("A", rig.D)
    assert view(rig.vm, 61.5) == before
    rig.vm.edit_notes(epoch, "later", 62.0)
    rig.vm.tick(62.0 + NOTES_DEBOUNCE)
    assert notes_text(rig.s1) == "later"


def test_a_run_that_changes_nothing_keeps_an_armed_resume_target(tmp_path, seeded_session):
    from core.devices import DeviceError
    rig = Rig(tmp_path, seed=lambda root: seeded_session(root / "A"),
              start_errors=[DeviceError("no_mic", "x")])
    rig.vm.answer_resume("resume", 5.0)
    state = rig.vm.tick(5.0)
    assert (state.modal, state.start_label) == (None, "Resume recording")
    spy = Spy()

    assert rig.go(spy, "one", "audio") is True

    assert spy.calls == [("one", "audio")]
    assert rig.vm.tick(6.0).start_label == "Resume recording"
    rig.vm.request_start(7.0)
    assert rig.vm.tick(7.0).mode == "recording"
    resumed = rig.D / "A" / "sessions" / SEEDED_NAME
    assert [s.start_kwargs for s in rig.sessions] == [[{"resume_dir": resumed}],
                                                      [{"resume_dir": resumed}]]


def test_a_campaign_saved_by_the_run_is_selected_after_the_old_notes_are_saved(tmp_path):
    rig, _ = with_late_note(tmp_path)
    launch = drive_wizard(rig, "one", "campaign", fill_campaign("Strahd"))

    assert rig.go(launch, "one", "campaign") is True

    assert "Strahd" in rig.vm.campaigns()
    assert rig.vm.selected == "Strahd"
    assert notes_text(rig.s1) == "late"
    assert view(rig.vm, 70.0)[3] is False


def type_existing_name_in_another_case(vm):
    fill_campaign("a")(vm)


def type_a_name_and_close(vm):
    vm.set_campaign_name("Strahd")
    vm.close()


@pytest.mark.parametrize("act", [
    pytest.param(type_existing_name_in_another_case, id="b-existing-name-in-other-case"),
    pytest.param(type_a_name_and_close, id="c-closed-without-saving"),
])
def test_a_run_that_saves_no_new_campaign_keeps_the_selection_and_the_notes_binding(
        tmp_path, act):
    rig, epoch = with_late_note(tmp_path)
    before = view(rig.vm)

    assert rig.go(drive_wizard(rig, "one", "campaign", act), "one", "campaign") is True

    assert rig.vm.selected == "A"
    assert view(rig.vm, 61.5) == before
    assert before[0] == epoch
    assert rig.vm.campaigns() == ["A", "B"]
    assert not (rig.D / "Strahd").exists()


def populate_only_c(new_root, seeded_session):
    (new_root / "C").mkdir(parents=True)


def populate_empty(new_root, seeded_session):
    new_root.mkdir(parents=True)


def populate_a_and_z(new_root, seeded_session):
    (new_root / "A").mkdir(parents=True)
    (new_root / "Z").mkdir()


def populate_c_with_unended_session(new_root, seeded_session):
    seeded_session(new_root / "C")


DATA_FOLDER_CASES = [
    pytest.param(populate_only_c, ["C"], "C", None, id="a-only-campaign-is-selected"),
    pytest.param(populate_empty, [], None, None, id="b-empty-folder-selects-nothing"),
    pytest.param(populate_a_and_z, ["A", "Z"], None, None,
                 id="c-old-selection-is-not-carried-to-a-new-folder"),
    pytest.param(populate_c_with_unended_session, ["C"], "C", "resume",
                 id="d-the-new-folders-unended-session-is-offered"),
]


@pytest.mark.parametrize("populate, campaigns, selected, modal", DATA_FOLDER_CASES)
def test_choosing_a_new_data_folder_saves_the_old_notes_and_selects_by_the_new_folders_content(
        tmp_path, seeded_session, populate, campaigns, selected, modal):
    rig, _ = with_late_note(tmp_path)
    new_root = tmp_path / "New"
    populate(new_root, seeded_session)

    def choose(vm):
        vm.choose_folder(str(new_root))
        vm.go_next()
        assert vm.tick().finished is True

    assert rig.go(drive_wizard(rig, "one", "data_folder", choose), "one", "data_folder") is True

    state = rig.vm.tick(70.0)
    assert rig.vm.data_root == new_root
    assert rig.vm.campaigns() == campaigns
    assert rig.vm.selected == selected
    assert state.modal == modal
    assert notes_text(rig.s1) == "late"
    if selected is None:
        assert state.notes_enabled is False
        assert state.start_enabled is False
    if modal == "resume":
        assert state.modal_text == msg("resume", session=SEEDED_NAME)


def test_reload_while_recording_changes_nothing(tmp_path):
    rig = Rig(tmp_path)
    rig.vm.request_start(0.0)
    before = (rig.vm.data_root, rig.vm.selected, rig.vm.tick(1.0).notes_epoch)
    assert before[1] == "A"

    rig.vm.reload(tmp_path / "Other", "X")

    assert (rig.vm.data_root, rig.vm.selected, rig.vm.tick(2.0).notes_epoch) == before
    assert rig.vm.tick(2.0).mode == "recording"


def test_a_run_that_crashes_after_changing_the_data_folder_still_reloads_and_then_raises(tmp_path):
    rig = Rig(tmp_path)
    new_root = tmp_path / "New"
    (new_root / "C").mkdir(parents=True)

    def crash(mode, step):
        save_data_root(rig.S, str(new_root), {})
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        rig.go(crash, "one", "data_folder")

    assert rig.vm.data_root == new_root
    assert rig.vm.selected == "C"


def drive_first_run(tmp_path):
    wiz = build_wizard(tmp_path, "first_run", None)
    return [wiz.vm.saved_campaign]


def drive_all(tmp_path):
    wiz = build_wizard(tmp_path, "all", None)
    return [wiz.vm.saved_campaign]


def drive_one_campaign_untouched(tmp_path):
    wiz = build_wizard(tmp_path, "one", "campaign")
    return [wiz.vm.saved_campaign]


def drive_one_audio(tmp_path):
    wiz = build_wizard(tmp_path, "one", "audio", audio=FakeAudioDeps())
    before = wiz.vm.saved_campaign
    settle(wiz.vm)
    wiz.vm.go_next()
    assert wiz.vm.tick().finished is True
    return [before, wiz.vm.saved_campaign]


def drive_campaign_through_refusal_and_failed_progress_save(tmp_path):
    blocker = tmp_path / "settings_is_a_file"
    blocker.write_text("not a folder", encoding="utf-8")
    vm = build_wizard(tmp_path, "one", "campaign", settings_dir=blocker).vm
    seen = []
    vm.go_next()
    assert vm.tick().campaign_notice == msg("campaign_empty")
    seen.append(vm.saved_campaign)
    vm.set_campaign_name("Strahd")
    vm.set_player(0, "Quinn", "Dungeon Master")
    vm.go_next()
    state = vm.tick()
    assert state.finished is False
    assert state.notice == msg("setup_save_failed", path=blocker)
    assert (tmp_path / "Data" / "Strahd" / "campaign.toml").exists()
    seen.append(vm.saved_campaign)
    blocker.unlink()
    blocker.mkdir()
    vm.go_next()
    assert vm.tick().finished is True
    seen.append(vm.saved_campaign)
    return seen


def drive_campaign_reusing_a_folder_in_another_case(tmp_path):
    (tmp_path / "Data" / "Curse of Strahd").mkdir(parents=True)
    vm = build_wizard(tmp_path, "one", "campaign").vm
    vm.set_campaign_name("curse of strahd")
    vm.set_player(0, "Quinn", "Dungeon Master")
    vm.go_next()
    assert vm.tick().finished is True
    return [vm.saved_campaign]


@pytest.mark.parametrize("drive, expected", [
    pytest.param(drive_first_run, [None], id="a-first-run-starts-with-nothing"),
    pytest.param(drive_all, [None], id="a-all-starts-with-nothing"),
    pytest.param(drive_one_campaign_untouched, [None], id="a-campaign-page-starts-with-nothing"),
    pytest.param(drive_one_audio, [None, None], id="b-another-page-never-saves-a-campaign"),
    pytest.param(drive_campaign_through_refusal_and_failed_progress_save,
                 [None, None, "Strahd"], id="c-set-only-once-the-page-is-marked-done"),
    pytest.param(drive_campaign_reusing_a_folder_in_another_case, ["Curse of Strahd"],
                 id="d-the-folders-own-spelling-not-the-typed-one"),
])
def test_saved_campaign_names_the_folder_only_once_the_campaign_page_is_fully_saved(
        tmp_path, drive, expected):
    assert drive(tmp_path) == expected


def test_closing_an_all_run_after_the_first_page_leaves_the_saved_progress_untouched(tmp_path):
    from app.wizard_vm import needs_wizard
    store = FakeStore({SERVICE_USER: TOK})
    wiz = build_wizard(tmp_path, "all", None, store=store, seed={"wizard_done": list(STEPS)})
    assert wiz.vm.tick().step == "welcome"

    wiz.vm.go_next()
    assert wiz.vm.tick().step == "data_folder"
    wiz.vm.close()

    assert core.settings.load_settings(wiz.settings_dir)["wizard_done"] == list(STEPS)
    assert needs_wizard(wiz.settings_dir, store) is False


def test_the_menu_wording_has_exactly_the_step_keys_no_placeholders_and_names_no_assistant():
    from app.messages import MESSAGES, SETUP_MENU

    assert set(SETUP_MENU) == {"all"} | set(STEPS)
    for label in SETUP_MENU.values():
        assert label.strip() != ""
        assert "{" not in label
        assert "Claude" not in label
    assert SETUP_MENU["all"] == "Run all setup steps again"
    assert SETUP_MENU["campaign"] == "Add a campaign"
    assert MESSAGES["setup_menu"] == "Setup"
    assert MESSAGES["setup_while_recording"] == "Stop recording to change the setup."
    for key in ("setup_menu", "setup_while_recording"):
        assert [f for _, f, _, _ in string.Formatter().parse(MESSAGES[key]) if f is not None] == []
        assert "Claude" not in MESSAGES[key]

