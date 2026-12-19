from pathlib import Path

import pytest
from handoff_fakes import KEY, HandoffRig, message
from processing_fakes import snapshot

SHIPPED = Path(__file__).resolve().parent.parent / "app" / "paste_guides.toml"


def other_name():
    return message("handoff_other_name")


def test_the_shipped_guides_offer_the_three_named_assistants_then_other_with_the_first_as_default(
        tmp_path):
    from app.handoff_vm import load_guides
    guides = load_guides(SHIPPED)
    assert [g[:2] for g in guides] == [("claude", "Claude"), ("chatgpt", "ChatGPT"),
                                       ("gemini", "Gemini")]

    state = HandoffRig(tmp_path, guides=guides).vm().state()

    assert state.assistants == ("Claude", "ChatGPT", "Gemini", other_name())
    assert state.assistant == 0


def entry(**fields):
    fields = {"id": "a", "name": "Alpha", "guide": "GA", **fields}
    return "[[assistant]]\n" + "".join(f'{k} = {v!r}\n'.replace("'", '"') for k, v in fields.items())


VALID_FIRST = entry(id="first", name="First", guide="G1")
BAD_GUIDE_FILES = [
    pytest.param(None, id="missing-file"),
    pytest.param(b"[[assistant]\n", id="syntax-error"),
    pytest.param((VALID_FIRST + "[[assistant]]\nid = 'b'\nname = 'B'\n").encode(), id="entry-without-guide"),
    pytest.param((VALID_FIRST + entry(id="b", name=3)).encode(), id="name-is-a-number"),
    pytest.param((VALID_FIRST + entry(id="")).encode(), id="empty-id"),
    pytest.param((entry(id="a") + entry(id="a", name="Again")).encode(), id="duplicate-id"),
    pytest.param((VALID_FIRST + entry(id="other")).encode(), id="id-other"),
    pytest.param(b"\xff", id="not-utf8"),
]


@pytest.mark.parametrize("content", BAD_GUIDE_FILES)
def test_a_guide_file_with_anything_wrong_is_refused_whole_and_other_is_still_offered(
        tmp_path, content):
    from app.handoff_vm import load_guides
    path = tmp_path / "guides.toml"
    if content is not None:
        path.write_bytes(content)

    guides = load_guides(path)

    assert guides == ()
    state = HandoffRig(tmp_path / "rig", guides=guides).vm().state()
    assert state.assistants == (other_name(),)
    assert state.guide == message("handoff_other_guide")


def test_every_paste_guide_says_to_attach_for_ai_md_and_copy_the_updated_campaign_notes():
    from app.handoff_vm import load_guides
    guides = [g[2] for g in load_guides(SHIPPED)] + [message("handoff_other_guide")]
    assert len(guides) == 4
    for text in guides:
        assert "for_ai.md" in text
        assert "updated campaign notes" in text.casefold()


def test_opening_loads_the_files_and_settings_into_state_and_writes_nothing(tmp_path):
    rig = HandoffRig(tmp_path)
    before = snapshot(tmp_path)

    state = rig.vm().state()

    assert state.title == message("handoff_title", session=KEY)
    assert (state.notes, state.notes_enabled) == ("Straße\n", True)
    assert (state.assistants, state.assistant, state.guide) == (
        ("Alpha", "Beta", other_name()), 0, "GA")
    assert (state.prompt, state.prompt_enabled) == ("DEFAULT\n", True)
    assert (state.prompt_custom, state.reset_enabled) == (False, False)
    assert state.paste == ""
    assert state.notice == ""
    assert not state.modal
    assert snapshot(tmp_path) == before


def campaign_prompt(rig):
    rig.campaign_prompt.write_bytes(b"CAMP\n")


def assistant_setting(value):
    def apply(rig):
        from core.settings import update_settings
        update_settings(rig.settings_dir, assistant=value)
    return apply


def no_notes_file(rig):
    rig.notes_file.unlink()


def bad_notes_bytes(rig):
    rig.notes_file.write_bytes(b"\xff")


def notes_directory(rig):
    rig.notes_file.unlink()
    rig.notes_file.mkdir()


def no_app_prompt(rig):
    rig.app_prompt.unlink()


UNREADABLE_NOTES = {"notes_enabled": False,
                    "notice": lambda rig: message("handoff_notes_unreadable", session=KEY)}


@pytest.mark.parametrize("prepare, expected", [
    pytest.param(campaign_prompt, {"prompt": "CAMP\n", "prompt_custom": True, "reset_enabled": True},
                 id="campaign-prompt-overrides-the-default"),
    pytest.param(assistant_setting("b"), {"assistant": 1, "guide": "GB"}, id="saved-assistant"),
    pytest.param(assistant_setting("zzz"), {"assistant": 0, "guide": "GA"}, id="unknown-assistant"),
    pytest.param(assistant_setting("other"),
                 {"assistant": 2, "guide": lambda rig: message("handoff_other_guide")},
                 id="saved-other-assistant"),
    pytest.param(no_notes_file, {"notes": "", "notes_enabled": True}, id="no-notes-file"),
    pytest.param(bad_notes_bytes, UNREADABLE_NOTES, id="notes-not-utf8"),
    pytest.param(notes_directory, UNREADABLE_NOTES, id="notes-is-a-directory"),
    pytest.param(no_app_prompt,
                 {"prompt_enabled": False,
                  "notice": lambda rig: message("handoff_prompt_unreadable", path=rig.app_prompt)},
                 id="default-prompt-missing"),
])
def test_loading_reflects_overrides_saved_choices_and_unreadable_files(tmp_path, prepare, expected):
    rig = HandoffRig(tmp_path)
    prepare(rig)

    state = rig.vm().state()

    for field, value in expected.items():
        want = value(rig) if callable(value) else value
        assert getattr(state, field) == want, field


def test_a_session_outside_the_campaigns_sessions_folder_is_refused_before_anything_is_read(tmp_path):
    rig = HandoffRig(tmp_path)
    other = tmp_path / "data" / "Other" / "sessions" / "x"
    other.mkdir(parents=True)
    nested = rig.campaign / "sessions" / "deeper" / KEY
    nested.mkdir(parents=True)
    before = snapshot(tmp_path)

    for wrong in (other, nested, rig.campaign):
        with pytest.raises(ValueError):
            rig.vm(session=wrong)
    assert snapshot(tmp_path) == before

    roundabout = rig.campaign / "sessions" / ".." / "sessions" / KEY
    assert rig.vm(session=roundabout).state().notes == "Straße\n"


def settings_is_a_file(rig):
    rig.settings_dir.write_text("not a folder")


@pytest.mark.parametrize("index, expected_guide, saved", [
    pytest.param(1, "GB", "b", id="second-assistant"),
    pytest.param(2, None, "other", id="other"),
])
def test_choosing_an_assistant_shows_its_guide_and_remembers_the_choice_for_next_time(
        tmp_path, index, expected_guide, saved):
    from core.settings import load_settings
    rig = HandoffRig(tmp_path)
    vm = rig.vm()

    vm.choose_assistant(index)

    state = vm.state()
    assert (state.assistant, state.guide) == (index, expected_guide or message("handoff_other_guide"))
    assert load_settings(rig.settings_dir)["assistant"] == saved
    assert rig.vm().state().assistant == index


@pytest.mark.parametrize("bad", [3, -1, True, False], ids=["too-high", "negative", "true", "false"])
def test_choosing_an_invalid_assistant_index_raises_and_changes_nothing(tmp_path, bad):
    rig = HandoffRig(tmp_path)
    vm = rig.vm()
    before = snapshot(tmp_path)

    with pytest.raises(ValueError):
        vm.choose_assistant(bad)

    assert vm.state().assistant == 0
    assert snapshot(tmp_path) == before


def test_a_choice_that_cannot_be_remembered_still_applies_and_says_so(tmp_path):
    rig = HandoffRig(tmp_path)
    settings_is_a_file(rig)
    vm = rig.vm()

    vm.choose_assistant(1)

    state = vm.state()
    assert (state.assistant, state.guide) == (1, "GB")
    assert state.notice == message("handoff_setting_failed")


def notes_tmp_is_a_directory(rig):
    (rig.session / "session_notes.md.tmp").mkdir()


@pytest.mark.parametrize("prepare, typed, saves, expected_bytes, notice", [
    pytest.param(None, "Zoë\r\nDoor", True, "Zoë\nDoor".encode("utf-8"), "handoff_notes_saved",
                 id="edit-then-save"),
    pytest.param(None, None, False, "Straße\n".encode("utf-8"), "", id="save-without-an-edit"),
    pytest.param(None, "Straße\n", False, "Straße\n".encode("utf-8"), "",
                 id="edit-back-to-the-loaded-text"),
    pytest.param(notes_tmp_is_a_directory, "Zoë", False, "Straße\n".encode("utf-8"),
                 "handoff_notes_failed", id="write-fails"),
    pytest.param(bad_notes_bytes, "Zoë", False, b"\xff", "", id="notes-disabled-by-unreadable-file"),
])
def test_saving_session_notes_writes_changed_text_once_and_reports_each_outcome(
        tmp_path, prepare, typed, saves, expected_bytes, notice):
    rig = HandoffRig(tmp_path)
    if prepare is not None:
        prepare(rig)
    vm = rig.vm()
    if typed is not None:
        vm.edit_notes(typed)

    result = vm.save_notes()

    state = vm.state()
    assert rig.notes_file.read_bytes() == expected_bytes
    assert rig.saved == ([rig.session] if saves else [])
    assert state.notice == (message(notice, **{"folder": rig.session}) if notice else "")
    if notice == "handoff_notes_failed":
        assert result is False
        assert state.notes == typed
    if prepare is bad_notes_bytes:
        assert state.notes_enabled is False
