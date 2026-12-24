"""The exact wording of the Build notes strings."""
import pytest

TEXTS = {
    "build_notes_button": "AI notes…",
    "build_notes_title": "AI notes: {session}",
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
                                  "and you can press AI notes later to carry on."),
    "process_step_start_ai": "Starting the AI…",
    "process_step_write_notes": "Writing notes…",
    "process_step_write_recap": "Writing the session summary…",
    "process_step_save_notes": "Saving the notes…",
    "local_ai_build_notes": "It writes a session's notes when you press AI notes on the Process tab.",
    "build_notes_cancelled": "Stopped. The finished parts are kept: press AI notes to carry on.",
    "build_notes_failed": ("Something went wrong while building the notes. Finished parts are kept: press AI "
                           "notes to carry on."),
    "build_notes_not_ready": ("The AI files for this PC aren't ready. Open Setup, choose Local AI and download "
                              "them, then press AI notes again."),
    "build_notes_start_failed": ("The AI couldn't start. Close games and other heavy programs, then press AI "
                                 "notes again. If it keeps failing, use the smaller model (download it in Setup, "
                                 "Local AI, then choose it in AI notes) or use AI hand-off."),
    "build_notes_key_not_enforced": ("The AI didn't accept its safety key, so it wasn't used. Restart the PC and "
                                     "try again. If it keeps failing, use the AI hand-off."),
    "build_notes_stopped_partway": ("The AI stopped working partway. Finished parts are kept: press AI notes "
                                    "to carry on. If it stops at the same place again, use the AI hand-off."),
    "build_notes_too_slow": ("The AI is too slow on this PC for part of this session. Finished parts are kept: "
                             "close other programs and press AI notes to carry on, or use the AI hand-off."),
    "build_notes_transcript_unreadable": ("Couldn't read this session's transcript. Press Process again, then "
                                          "AI notes."),
    "build_notes_no_speech": ("There is no speech in this transcript to make notes from. Check it with Open "
                              "transcript."),
    "build_notes_nothing_usable": ("The AI's answers couldn't be used for this session, and trying again won't "
                                   "change that. Use the AI hand-off instead."),
    "build_notes_game_master_unknown": "Couldn't read who the game master is. Press AI notes and choose again.",
    "build_notes_campaign_file_unusable": ("Couldn't read this campaign's settings. Open Setup and choose \"Add a "
                                           "campaign\" with the same name to save them again."),
    "build_notes_memory_unusable": ("Couldn't read or update the campaign memory. Open the Campaign tab: it names "
                                    "the file to fix. Then press AI notes again."),
    "build_notes_backup_failed": ("Couldn't make a safety copy of the campaign memory, so nothing was changed. "
                                  "Free some disk space and press AI notes again; the finished parts are kept."),
    "build_notes_disk_failed": ("Couldn't save a file. Free some disk space, check that you can save in the "
                                "campaign folder, then press AI notes to carry on."),
    "home_story_empty": ("The story so far shows here after you press AI notes on the Process tab, or save "
                         "your AI's reply for a session in the AI hand-off window."),
    "encyclopedia_empty": ("This campaign's encyclopedia is empty so far. To fill it in, press AI notes on "
                           "the Process tab, or save your AI's reply in the AI hand-off window."),
}


@pytest.mark.parametrize("key", sorted(TEXTS))
def test_each_build_notes_string_reads_as_designed(key):
    from app.messages import MESSAGES

    assert MESSAGES[key] == TEXTS[key]


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from strings(item)


def test_no_user_facing_message_still_says_build_notes():
    from app import messages

    texts = [text for name, value in vars(messages).items() if name.isupper() for text in strings(value)]

    assert [text for text in texts if "build notes" in text.casefold()] == []
