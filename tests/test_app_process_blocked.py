import string
from pathlib import Path

import pytest

from core.processing import STEPS
from core.recording import Poll

MESSAGE_PLACEHOLDERS = {
    "session_new": {"session"}, "session_partial": {"session"}, "session_done": {"session"},
    "session_unended": {"session"}, "process_now": set(), "process_carry_on": set(),
    "process_again": set(), "process_no_sessions": set(), "process_while_recording": set(),
    "process_unended": set(), "process_running": {"session"},
    "process_stopping": set(), "process_done": {"folder"}, "process_skipped": {"count"},
    "process_cancelled": set(), "process_failed": set(), "process_no_token": set(),
    "process_model_unavailable": set(), "process_notes_unreadable": set(),
    "process_campaign_file": set(), "process_start_failed": set(), "process_close_confirm": set(),
    "process_finish_failed": set(),
    "process_step_starting": set(), "process_step_load_speech_model": set(),
    "process_step_read_mic_audio": set(), "process_step_transcribe_mic": set(),
    "process_step_read_game_audio": set(), "process_step_transcribe_game": set(),
    "process_step_find_speakers": set(), "process_step_write_transcript": set(),
    "process_step_speakers_segmentation": set(), "process_step_speakers_counting": set(),
    "process_step_speakers_embeddings": set(), "process_step_speakers_grouping": set(),
    "process_step_speakers_combining": set(), "process_step_percent": {"percent"},
    "process_step_percent_left": {"percent", "left"}, "process_run_estimating": set(),
    "process_run_left": {"left"}, "time_left_under_minute": set(),
    "time_left_minute": set(), "time_left_minutes": {"minutes"}, "time_left_hour": set(),
    "time_left_hours": {"hours"}, "process_stalled": {"minutes"},
    "process_unprocessed_only": {"count"}, "process_all_processed": set(),
    "setup_while_processing": set(),
    "import_button": set(), "import_title": set(), "import_choose": set(), "import_name_label": set(),
    "import_start": set(), "import_filter": set(), "import_no_files": set(), "import_running": set(),
    "import_stopping": set(), "import_cancelled": set(), "import_failed": set(),
    "import_start_failed": set(), "import_decoder_missing": set(), "import_disk_full": set(),
    "import_disk": set(), "import_name_empty": set(), "import_name_long": set(),
    "import_name_invalid": set(), "import_intro": {"campaign"}, "import_done": {"session"},
    "import_wrong_type": {"file", "type"}, "import_file_missing": {"file"}, "import_unreadable": {"file"},
    "import_no_audio": {"file"}, "import_no_type": {"file"}, "import_folder": {"file"}, "import_drop_hint": set(),
    "import_start_label": set(), "import_start_format": set(), "import_start_working": set(),
    "import_start_from_file_time": {"file"}, "import_start_invalid": set(), "import_start_future": set(),
    "import_start_too_early": set(),
    "pause": set(), "unpause": set(), "paused_note": set(), "unpause_failed": set(),
    "pause_not_saved": set(),
    "campaign_glossary_label": set(), "campaign_glossary_hint": set(), "glossary_too_long": set(),
}
CARRY_ON_ERRORS = ("process_failed", "process_no_token", "process_model_unavailable",
                   "process_notes_unreadable", "process_campaign_file")


class FakeSession:
    def __init__(self, campaign_dir):
        self.campaign_dir = campaign_dir
        self.run_start = 0.0
        self.state = "recording"
        self.devices = {"mic": "Mic", "table": "Speakers"}
        self.session_dir = None

    def start(self, resume_dir=None):
        self.session_dir = self.campaign_dir / "sessions" / "s1"
        self.session_dir.mkdir(parents=True)

    def stop(self):
        return []

    def poll(self, now):
        return Poll({"mic": None, "table": None}, {"mic": "pass", "table": "pass"}, [], [])

    def elapsed(self, now):
        return now - self.run_start


def build(tmp_path):
    from app.viewmodel import RecordingViewModel
    root, settings = tmp_path / "root", tmp_path / "settings"
    for name in ("A", "B"):
        (root / name).mkdir(parents=True)
    flag, made = {"blocked": True}, []

    def make_session(campaign_dir):
        made.append(campaign_dir)
        return FakeSession(campaign_dir)
    vm = RecordingViewModel(root, settings, make_session, blocked=lambda: flag["blocked"])
    return vm, flag, made, root, settings


def test_while_processing_blocks_start_campaign_changes_and_setup_and_all_work_again_afterwards(tmp_path):
    from app.messages import MESSAGES
    from app.setup_menu import run_setup
    vm, flag, made, root, settings = build(tmp_path)
    launched = []

    def launch(mode, step):
        launched.append((mode, step))

    flag["blocked"] = False
    vm.select_campaign("A")
    flag["blocked"] = True

    vm.request_start(0.0)
    state = vm.tick(0.0)
    assert made == []
    assert state.mode == "idle"
    assert state.start_enabled is False
    assert state.campaign_enabled is False
    vm.select_campaign("B")
    assert vm.selected == "A"
    assert vm.create_campaign("New") is None
    assert not (root / "New").exists()
    assert vm.setup_allowed() is False
    assert state.setup_enabled is False
    assert state.setup_note == MESSAGES["setup_while_processing"]
    assert run_setup(vm, launch, settings, root, "all") is False
    assert launched == []

    flag["blocked"] = False
    state = vm.tick(0.0)
    assert state.start_enabled is True
    assert state.campaign_enabled is True
    assert state.setup_enabled is True
    assert state.setup_note == ""
    vm.select_campaign("B")
    assert vm.selected == "B"
    assert vm.create_campaign("New") is None
    assert (root / "New").is_dir()
    assert run_setup(vm, launch, settings, root, "all") is True
    assert launched == [("all", None)]
    vm.request_start(0.0)
    assert made == [Path(root) / "New"]


def test_every_new_message_exists_fills_exactly_its_placeholders_names_no_assistant_and_points_to_a_next_step():
    from app.messages import MESSAGES
    for key, expected in MESSAGE_PLACEHOLDERS.items():
        text = MESSAGES[key]
        found = {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}
        assert found == expected, key
        filled = text.format(**{name: "X" for name in expected})
        assert filled.strip(), key
        assert "claude" not in filled.casefold(), key
    assert MESSAGES["process_now"] == "Process now"
    assert MESSAGES["process_carry_on"] == "Carry on processing"
    assert MESSAGES["process_again"] == "Process again"
    for key in CARRY_ON_ERRORS:
        assert "press Carry on processing" in MESSAGES[key], key
    for key in ("process_no_token", "process_model_unavailable"):
        assert "Paste a new token or download the models again" in MESSAGES[key], key
    assert "Add a campaign" in MESSAGES["process_campaign_file"]
    assert "press Cancel" in MESSAGES["process_stalled"]
    assert MESSAGES["process_now"] in MESSAGES["process_unended"]
    assert "press Process now" in MESSAGES["process_finish_failed"]
    assert "CON" in MESSAGES["import_name_invalid"]
    for key in ("paused_note", "unpause_failed"):
        assert MESSAGES["unpause"] in MESSAGES[key], key


@pytest.mark.parametrize("key, fields", [
    pytest.param("process_run_estimating", {}, id="estimating"),
    pytest.param("process_run_left", {"left": "about 12 hours left"}, id="with-the-widest-time-left"),
])
def test_the_whole_run_texts_are_short_one_line_and_free_of_braces_assistant_names_and_dm_wording(key, fields):
    from app.messages import MESSAGES
    text = MESSAGES[key].format(**fields)
    assert 0 < len(text) <= 60
    assert "\n" not in text
    folded = text.casefold()
    for banned in ("claude", "chatgpt", "gemini", "you, the dm", "{", "}"):
        assert banned not in folded, banned


@pytest.mark.parametrize("minutes", [10, 99])
def test_the_stall_warning_names_cancel_within_its_first_sixty_three_characters(minutes):
    from app.messages import MESSAGES
    text = MESSAGES["process_stalled"].format(minutes=minutes)
    assert text.index("press Cancel") + len("press Cancel") <= 63


STEP_IDS = ("starting",) + STEPS


def test_every_step_id_the_core_defines_has_its_own_message_text():
    from app.messages import MESSAGES
    missing = [step_id for step_id in STEPS if f"process_step_{step_id}" not in MESSAGES]
    assert missing == []


def test_the_retired_render_message_is_gone_and_the_eight_step_texts_are_all_different():
    from app.messages import MESSAGES
    assert "process_render" not in MESSAGES
    texts = [MESSAGES[f"process_step_{step_id}"] for step_id in STEP_IDS]
    assert len(set(texts)) == len(STEP_IDS)


@pytest.mark.parametrize("step_id", STEP_IDS)
def test_a_step_text_is_one_short_line_ending_in_an_ellipsis_with_no_placeholder_or_assistant_or_dm_wording(
        step_id):
    from app.messages import MESSAGES
    text = MESSAGES[f"process_step_{step_id}"]
    assert text.format() == text
    assert len(text) <= 60
    assert text.endswith("\u2026")
    assert "\n" not in text
    folded = text.casefold()
    for banned in ("claude", "chatgpt", "gemini", "you, the dm", "my voice", "your voice", "{", "}"):
        assert banned not in folded, banned
