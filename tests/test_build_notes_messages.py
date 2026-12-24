"""The exact wording of the Build notes strings."""
import pytest

TEXTS = {
    "build_notes_button": "Build notes…",
    "build_notes_title": "Build notes: {session}",
    "build_notes_intro": ("The AI on this PC reads the transcript and adds this session's summary, people, places, "
                          "items, facts and quests to the Campaign tab. Nothing leaves your PC."),
    "build_notes_before": ("Name the voices first, because the notes use those names. A session's notes can be "
                           "built only once."),
    "build_notes_how_long": ("This takes from about ten minutes on a graphics card to several hours without one. "
                             "You can't record while it runs. You can press Cancel on the Process tab at any time: "
                             "finished parts are kept."),
    "build_notes_gm_label": "Who was the game master?",
    "build_notes_gm_other": "Someone not in this list",
    "build_notes_gm_choose": "Choose a name",
    "build_notes_model_label": "Which AI model should write the notes?",
    "build_notes_no_players": ("This campaign has no players listed, so the notes will be less accurate. To add "
                               "them first, close this, open Setup and choose \"Add a campaign\" with the same "
                               "name."),
    "build_notes_no_model": ("The AI isn't on this PC yet. Open Setup, choose Local AI and download it, then come "
                             "back here."),
    "build_notes_already_saved": ("This session's notes are already in the Campaign tab. Open it to read them."),
    "build_notes_choice_not_saved": ("Couldn't save who the game master is. Check that you can save files in the "
                                     "campaign folder, then press Start again."),
    "build_notes_not_started": ("Notes weren't started because a recording or another job is running. Try again "
                                "when it ends."),
    "build_notes_start": "Start",
    "build_notes_running": ("Building notes for {session}. It can take a while before the first percentage shows. "
                            "You can keep using your PC."),
    "build_notes_close_confirm": ("Notes are still being built. Stop and close the app? Finished parts are kept, "
                                  "and you can press Build notes later to carry on."),
    "process_step_start_ai": "Starting the AI…",
    "process_step_write_notes": "Writing notes…",
    "process_step_save_notes": "Saving the notes…",
    "local_ai_build_notes": "It writes a session's notes when you press Build notes on the Process tab.",
}


@pytest.mark.parametrize("key", sorted(TEXTS))
def test_each_build_notes_string_reads_as_designed(key):
    from app.messages import MESSAGES

    assert MESSAGES[key] == TEXTS[key]
