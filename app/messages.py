"""Every message the app shows, in plain language with a next step."""

TRACK_NAMES = {"mic": "your microphone", "table": "the game audio"}

ENCYCLOPEDIA_GROUPS = {"person": "People", "place": "Places", "faction": "Factions", "item": "Items",
                       "thread": "Plot threads", "hook": "Quests", "session": "Sessions"}
ALIGNMENT_NAMES = {"ally": "ally", "neutral": "neutral", "enemy": "enemy"}
HOOK_STATUS_NAMES = {"open": "afoot", "paid_off": "fulfilled", "dropped": "abandoned"}

TIER_NAMES = {"fastest": "the fastest", "balanced": "balanced", "most_accurate": "the most accurate"}

AI_MODELS_TESTED = "AI models have been tested and selected depending on your computer hardware."

WIZARD_PAGES = {
    "welcome": (
        "Welcome",
        "This app records your tabletop RPG sessions on Roll20, writes a transcript that shows who said what, "
        "and makes a recap file you can paste into the AI chat assistant you use. Your recordings, "
        "transcripts and voice data stay on this PC. The only downloads are the speech models, once, "
        "during setup."),
    "data_folder": (
        "Where to keep your recordings",
        "Your recordings, transcripts and campaign files go in this folder. Keep it on this PC: a "
        "folder that syncs to OneDrive or another cloud service would upload your session audio."),
    "hardware": (
        "Your PC",
        "The app checks this PC's graphics card, processor and memory and picks speech models that "
        "fit."),
    "install": (
        "Install the speech software",
        "The app now installs the software it uses to turn speech into text. The first time this "
        "downloads up to about 3 GB, so it needs an internet connection and can take a while. Press "
        "Install."),
    "hf_account": (
        "Make a Hugging Face account",
        "The models that tell speakers apart come from Hugging Face, a free website for AI models. "
        "Make a free account there (or sign in if you have one), then press Next."),
    "model_terms": (
        "Accept the speaker model terms",
        "Both speaker models ask you to accept their terms before you can download them. While signed "
        "in, open each page below, fill in the short form (\"Personal\" and \"N/A\" are fine) and "
        "agree. Do this for both, then press Next."),
    "create_token": (
        "Create a Read token",
        "Open your token page and press Create new token. Choose the Read tab (not Fine-grained), "
        "type any name, and create it. Copy the token (it starts with hf_) and keep it for the next "
        "step."),
    "verify_download": (
        "Paste your token",
        "Paste your Read token (it starts with hf_) and press Check. It is saved in Windows Credential "
        "Manager, not in a file. The speech models (about 2 GB) then download once: Whisper for speech "
        f"to text, pyannote to tell speakers apart. {AI_MODELS_TESTED} This can take a while."),
    "audio": (
        "Check your microphone and headphones",
        "Choose your microphone and the speakers or headphones you hear Roll20 through, then press "
        "Test. Say something and play a sound, a video will do: both bars should move. Wear "
        "headphones while you play. With speakers, your microphone also picks up the other players, "
        "and the app treats everything on your microphone as you, the DM."),
    "campaign": (
        "Your campaign",
        "Name your campaign and list who plays which character. Leave a character blank if you don't "
        "know it yet. The first row is you, the Dungeon Master. Then check how many other people are "
        "on the voice call, not counting you, so the app can tell voices apart."),
}

SETUP_MENU = {
    "all": "Run all setup steps again",
    "welcome": "What this app does",
    "data_folder": "Change where recordings are kept",
    "hardware": "Check this PC again",
    "install": "Install the speech software again",
    "hf_account": "Hugging Face account",
    "model_terms": "Accept the speaker model terms",
    "create_token": "Create a new Read token",
    "verify_download": "Paste a new token or download the models again",
    "audio": "Change microphone or headphones",
    "campaign": "Add a campaign",
}

MESSAGES = {
    "setup_menu": "Setup",
    "setup_while_recording": "Stop recording to change the setup.",
    "setup_while_processing": "Wait for processing to finish, or press Cancel, to change the setup.",
    "session_new": "{session}: not processed yet",
    "session_partial": "{session}: processing was started but not finished",
    "session_done": "{session}: processed",
    "session_unended": "{session}: recording wasn't finished",
    "process_now": "Process now",
    "process_carry_on": "Carry on processing",
    "process_again": "Process again",
    "process_no_sessions": "This campaign has no recorded sessions yet. Record one, then come back here.",
    "process_while_recording": "Stop recording before you process a session.",
    "process_unended": ("This recording wasn't finished. Press Process now to finish and process it. "
                        "You can't resume recording into it after that."),
    "process_finish_failed": ("Couldn't finish this session. Check the drive is connected and not full, then "
                              "press Process now. If it still fails, restart the app."),
    "process_unprocessed_only": "Not processed yet ({count})",
    "process_all_processed": "Every session in this campaign has been processed.",
    "process_done_chime": "Sound when done",
    "process_done_chime_tip": ("Plays a short sound when processing finishes or stops with a problem. It does not "
                               "play when you cancel."),
    "process_chime_not_saved": ("Couldn't change the sound setting. Check you can save files in the app's settings "
                                "folder, then try again."),
    "process_running": "Processing {session}. This can take a long time. You can keep using your PC.",
    "auto_process_label": "Process when I stop recording",
    "auto_process_tip": ("When you press Stop recording, the app starts processing that session straight away.\n"
                         "You can't record again until it finishes or you press Cancel.\n"
                         "Imported and older sessions still wait for Process now."),
    "auto_process_not_saved": ("Couldn't change the setting for processing after a recording. Check you can save "
                               "files in the app's settings folder, then try again."),
    "auto_process_running": ("Processing {session}. To record again, press Cancel. It started by itself when you "
                             "stopped recording, and can take a long time."),
    "auto_process_problem": ("Still playing? Start a new recording. Done? Press Process now. {session} wasn't "
                             "processed: part of its recording stopped early."),
    "auto_process_empty": ("Nothing was recorded in {session}, so there is nothing to process. Press Start "
                           "recording to try again."),
    "process_step_starting": "Getting ready…",
    "process_step_load_speech_model": "Loading the speech model…",
    "process_step_read_mic_audio": "Reading your microphone recording…",
    "process_step_transcribe_mic": "Transcribing your mic…",
    "process_step_read_game_audio": "Reading the game audio recording…",
    "process_step_transcribe_game": "Transcribing game audio…",
    "process_step_find_speakers": "Finding who is speaking…",
    "process_step_write_transcript": "Writing the transcript and the recap file…",
    "process_step_speakers_segmentation": "Marking the speech…",
    "process_step_speakers_counting": "Counting the voices…",
    "process_step_speakers_embeddings": "Learning each voice…",
    "process_step_speakers_grouping": "Grouping the voices…",
    "process_step_speakers_combining": "Putting it all together…",
    "process_step_start_ai": "Starting the AI…",
    "process_step_write_notes": "Writing notes…",
    "process_step_write_recap": "Writing the session summary…",
    "process_step_save_notes": "Saving the notes…",
    "process_step_percent": "{percent}%",
    "process_step_percent_left": "{percent}%, {left}",
    "process_run_estimating": "Whole run: estimating…",
    "process_run_left": "Whole run: {left}",
    "time_left_under_minute": "under a minute left",
    "time_left_minute": "about a minute left",
    "time_left_minutes": "about {minutes} minutes left",
    "time_left_hour": "about an hour left",
    "time_left_hours": "about {hours} hours left",
    "process_stalled": "No progress for {minutes} minutes. It may be stuck: press Cancel, then try again.",
    "process_stopping": "Stopping… everything finished so far is kept.",
    "process_done": "Done. The transcript and the recap file are in {folder}.",
    "process_skipped": ("{count} piece(s) of audio couldn't be read and were left out of the "
                        "transcript."),
    "process_cancelled": "Processing stopped. Everything finished so far is kept. Press Carry on processing to continue.",
    "process_failed": ("Processing stopped unexpectedly. Everything finished so far is kept. Check the "
                       "drive has free space, then press Carry on processing."),
    "process_no_token": ("Identifying speakers needs your Hugging Face token, and the app can't find "
                         "it. Open Setup and choose \"Paste a new token or download the models "
                         "again\", then press Carry on processing."),
    "process_model_unavailable": ("The speaker model couldn't be loaded. Check your internet "
                                  "connection, then open Setup and choose \"Paste a new token or "
                                  "download the models again\". Then press Carry on processing."),
    "process_notes_unreadable": ("Couldn't read this session's notes (session_notes.md in the session "
                                 "folder). Fix or delete that file, then press Carry on processing."),
    "process_campaign_file": ("Couldn't use the settings saved for this campaign. Open Setup and choose "
                              "\"Add a campaign\" with the same name to save them again, then press "
                              "Carry on processing."),
    "process_start_failed": ("The app couldn't start processing. Restart the app and try again. If it "
                             "keeps failing, run \"Install the speech software again\" from Setup."),
    "process_close_confirm": ("Processing is still running. Stop it and close the app? Everything "
                              "finished so far is kept, and you can press Carry on processing "
                              "later."),
    "import_button": "Import recording",
    "import_title": "Import a recording",
    "import_intro": ("Add a recording made outside the app, like a phone memo or a video of an online "
                     "game. It becomes a new session in {campaign}. Several files become one, oldest "
                     "first."),
    "import_choose": "Choose files…",
    "import_filter": "Recordings",
    "import_drop_hint": "Or drag recordings from a folder onto this window.",
    "import_no_files": "No files chosen yet.",
    "import_name_label": "Session name",
    "import_start": "Import",
    "import_start_label": "Started at",
    "import_start_format": "Like 2026-12-16 19:30",
    "import_start_working": "Working out when it started…",
    "import_start_from_file_time": ("Couldn't tell how long {file} is, so this is when it was saved. Change it "
                                    "if it's wrong."),
    "import_start_invalid": "Type the start time as a date and time, like 2026-12-16 19:30.",
    "import_start_future": "That start time is in the future. Type when the recording started.",
    "import_start_too_early": "That start time is too early. Use a date from 1970 on.",
    "import_running": "Importing the recording. A long one can take a few minutes.",
    "import_stopping": "Stopping the import…",
    "import_cancelled": "Import stopped. Nothing was added. Press Import to start again.",
    "import_failed": ("The import stopped unexpectedly and nothing was added. Press Import to try again. "
                      "If it keeps failing, restart the app."),
    "import_start_failed": "The app couldn't start the import. Restart the app and try again.",
    "import_decoder_missing": ("The app can't read audio files right now. Run \"Install the speech "
                               "software again\" from Setup, then try again."),
    "import_disk_full": ("The drive is full, so nothing was added. Free up some space, then press Import "
                         "again."),
    "import_disk": ("Couldn't save the recording in the campaign folder. Check the drive is connected, "
                    "then press Import again."),
    "import_name_empty": "Type a name for the session.",
    "import_name_long": "Use a session name of 60 characters or fewer.",
    "import_name_invalid": ("That name can't be used for a folder. Leave out < > : \" / \\ | ? *, don't "
                            "start or end it with a dot, and avoid names like CON or NUL."),
    "import_done": "{session} was imported. Press Process now when you're ready.",
    "import_wrong_type": ("{file} can't be imported, because the app can't read {type} files. Choose an "
                          "audio or video recording, like .m4a, .mp3 or .mkv."),
    "import_no_type": ("The app can't tell what kind of file {file} is, so it can't be imported. Choose an "
                       "audio or video recording."),
    "import_folder": "{file} is a folder. Open it, then choose or drag in the recordings inside it.",
    "import_file_missing": ("Couldn't find {file}. Check it's still there, then choose the files "
                            "again."),
    "import_unreadable": ("Couldn't read {file}, so nothing was added. Check it plays on your PC, or "
                          "choose the files without it."),
    "import_no_audio": "{file} has no sound in it, so nothing was added. Choose the files again without it.",
    "close_confirm":"You're still recording. Stop recording and close the app?",
    "devices": "Mic: {mic} · Game: {table}",
    "check_waiting_mic": "Checking your microphone: say something.",
    "check_waiting_table": "Checking the game audio: make sure Roll20 is playing.",
    "check_fail_mic": "No sound from your microphone yet. Check it is plugged in and not muted.",
    "check_fail_table": ("No game audio yet. Check Roll20 plays through your headphones. Fine if nobody has "
                         "spoken."),
    "silent_mic": ("No sound from your microphone for 5 minutes while the game audio is active. "
                   "Check your mic isn't muted or unplugged."),
    "silent_table": ("No game audio for 5 minutes while your microphone is active. "
                     "Check Roll20 is still playing through your headphones."),
    "no_mic": ("No microphone found. Plug in your headset (or choose a default microphone in Windows "
               "sound settings), then press Start recording again."),
    "no_output": ("No speakers or headphones found to record the game from. Plug in your headphones, "
                  "then press Start recording again."),
    "no_loopback": ("Windows won't let the app record the sound playing on {device}. Choose another "
                    "playback device in Windows sound settings, then press Start recording again."),
    "open_failed": ("Windows wouldn't let the app use {device}. Close other apps that might be using it, "
                    "then press Start recording again."),
    "open_failed_any": ("Windows wouldn't let the app use your audio devices. Close other apps that "
                        "might be using them, then press Start recording again."),
    "audio_missing": ("Part of the app needed for recording is missing. Run setup again, then restart "
                      "the app."),
    "encoder_missing": ("Part of the app needed for saving audio is missing. Run setup again, then "
                        "restart the app."),
    "folder_failed": ("Couldn't create a session folder in {path}. Check the drive has free space and "
                      "that you can save files there, then press Start recording again."),
    "start_failed": "Something went wrong starting the recording. Press Start recording to try again.",
    "disk_full": ("Recording {track} stopped: the disk is full. Everything up to now is saved. Free up "
                  "disk space, then press Stop and start a new recording."),
    "disk": ("Recording {track} stopped: the app couldn't save to the disk. Everything up to now is "
             "saved. Press Stop, check the drive, then start a new recording."),
    "writer": ("Recording {track} stopped unexpectedly. Everything up to now is saved. Press Stop, then "
               "start a new recording."),
    "not_finished": ("Recording stopped and your audio is saved, but the app couldn't mark the session "
                     "as finished. Check the drive has free space."),
    "pause": "Pause recording",
    "unpause": "Continue recording",
    "paused_note": ("Paused. Nothing is being recorded. Press Continue recording when you're "
                    "ready."),
    "unpause_failed": ("Couldn't start recording again. Check your microphone and headphones are "
                       "plugged in and no other app is using them, then press Continue recording. "
                       "Everything recorded so far is kept."),
    "pause_not_saved": ("Paused, and your audio is saved, but the app couldn't mark the pause in the "
                        "session. Check the drive has free space."),
    "resume": ("The recording from {session} wasn't stopped properly. Resume recording into that "
               "session, or mark it as finished? Everything recorded so far is kept either way."),
    "finish_failed": ("Couldn't mark the session from {session} as finished. Check the drive, then "
                      "choose the campaign again."),
    "notes_for": "Notes for {session}",
    "notes_failed": ("Still trying to save your notes for {session}. Check the drive is connected and has "
                     "free space."),
    "notes_saving": "Saving…",
    "notes_saved_at": "Saved at {time}",
    "notes_saved": "Saved",
    "notes_not_saved": "Not saved. Retrying…",
    "notes_purpose": ("Optional notes help your AI spell names right. Share… adds them to the players' file. "
                      "Edit later in AI hand-off."),
    "notes_close_confirm": ("Your notes for {sessions} couldn't be saved. If you close now, the latest changes "
                            "are lost. Close anyway?"),
    "notes_unreadable": ("Couldn't open the saved notes for {session}, so the notes box is off for "
                         "that session to keep them safe. Check session_notes.md in that session's "
                         "folder."),
    "on_call_invalid": ("Type how many other people are on the voice call as a whole number, such as 4. "
                        "Don't count yourself."),
    "campaign_glossary_label": "Names and words the app should spell right (optional)",
    "campaign_glossary_hint": ("Characters, NPCs and places the app might mishear, separated by commas. "
                               "For example: Zyndra Vael, Hollowmere, Qorvath."),
    "glossary_too_long": ("That list of names is too long. Shorten it to 400 characters or fewer (about 30 "
                          "names) by keeping the unusual ones and leaving out ordinary words."),
    "campaign_empty": "Type a name for the campaign.",
    "campaign_long": "Use a campaign name of 60 characters or fewer.",
    "campaign_invalid": ("That name can't be used for a folder. Leave out < > : \" / \\ | ? * and don't "
                         "start or end it with a dot."),
    "campaign_failed": ("Couldn't create the campaign folder in {path}. Check you can save files "
                        "there."),
    "hw_gpu_fast": "{gpu} found: fast mode.",
    "hw_gpu_small": ("{gpu} found: fast mode, with smaller models because the graphics card has "
                     "little memory."),
    "hw_gpu_unusable": ("{gpu} found, but it can't speed up transcription (it is too old or has too "
                        "little memory). Processing will run overnight on the CPU."),
    "hw_gpu_too_new": ("{gpu} found, but it is newer than this version of the app supports, so it "
                       "can't speed up transcription yet. Processing will run overnight on the CPU."),
    "hw_cpu": "No NVIDIA GPU: processing will run overnight on CPU.",
    "hw_summary": "This PC has {cores} processor cores and {ram_gb} GB of memory.",
    "token_ok": "Token {masked} works. Both speaker models are unlocked.",
    "token_unknown": ("Token not recognised. Copy it again from your Hugging Face token page (it "
                      "starts with hf_), paste it here and press Check."),
    "token_terms": ("Token OK, but you haven't accepted the terms on {models}. Open the page, fill in "
                    "the form (\"Personal\" and \"N/A\" are fine), then press Check again."),
    "token_fine_grained": ("This looks like a fine-grained token. Make a Read token instead: on the "
                           "token page choose the Read tab, then paste the new token here."),
    "token_no_internet": "No internet. Check your connection, then press Check again.",
    "token_unexpected": ("Hugging Face didn't answer as expected. Wait a few minutes, then press "
                         "Check again."),
    "token_store_failed": ("Your token works, but Windows wouldn't let the app save it in Credential "
                           "Manager. Restart the app, then press Check again."),
    "token_remove_failed": ("Couldn't remove your token from Windows Credential Manager. Restart the "
                            "app, then try again."),
    "data_folder_onedrive": ("{path} is inside OneDrive, so your session audio would be uploaded to "
                             "the cloud. Choose a folder outside OneDrive to keep recordings on this "
                             "PC only, or keep this folder anyway."),
    "data_folder_failed": ("Couldn't create {path}. Choose another folder, or check you can save "
                           "files there."),
    "setup_save_failed": ("Couldn't save your setup progress in {path}. Check you can save files "
                          "there, then try again."),
    "wizard_position": "Step {n} of {total}",
    "link_join": "Open the Hugging Face sign-up page",
    "link_terms": "Open the {model} page",
    "link_tokens": "Open your Hugging Face token page",
    "link_failed": "Couldn't open your web browser. Go to {url} yourself.",
    "hw_checking": "Checking this PC…",
    "hw_probe_failed": "Couldn't check this PC's graphics card and memory. Press Next to carry on.",
    "hw_tier_live": "Live transcript during the game: {tier} speech models.",
    "hw_tier_final": "Overnight transcript: {tier} speech models.",
    "token_env_offer": ("A Hugging Face token is already set on this PC ({masked}). Press Use it to check "
                        "it, or paste a different token below and press Check."),
    "token_checking": "Checking your token…",
    "token_saved": ("A token is saved ({masked}). Press Download to get the speech models, or paste a "
                    "new token and press Check."),
    "download_preparing": "Getting ready to download the speech models…",
    "download_progress": "Downloading {models}: {done_mb} of {total_mb} MB. You can keep using your PC.",
    "download_done": "The speech models are downloaded.",
    "download_offline": ("The download stopped: no internet. Check your connection, then press Try "
                         "again. It carries on where it stopped."),
    "download_disk": ("The download stopped because the disk is full. Free up some space, then press "
                      "Try again. It carries on where it stopped."),
    "download_refused": "Hugging Face refused the download. Paste your token again and press Check.",
    "download_failed": ("The download stopped: Hugging Face didn't answer as expected. Wait a few "
                        "minutes, then press Try again. It carries on where it stopped."),
    "download_no_token": "No saved token. Paste your token and press Check.",
    "install_checking": "Checking which version this PC needs…",
    "install_gpu": "The app will install the version that uses your {gpu}.",
    "install_cpu": ("The app will install the standard version. Processing will run overnight on the "
                    "processor (CPU)."),
    "install_gpu_too_new": ("Your {gpu} is newer than this version of the app supports, so it can't "
                            "speed up transcription yet. The app will install the standard version and "
                            "run processing overnight on the processor (CPU). You can carry on."),
    "install_running": "Installing the speech software… This can take a while. You can keep using your PC.",
    "install_done": "The speech software is installed.",
    "install_offline": ("The install stopped: no internet. Check your connection, then press Try "
                        "again."),
    "install_disk": ("The install stopped because the disk is full. Free up a few GB, then press Try "
                     "again."),
    "install_failed": ("The install stopped unexpectedly. Restart the app and press Try again. If it "
                       "keeps failing, restart your PC first."),
    "audio_default": "Windows default: {device}",
    "audio_default_plain": "Windows default",
    "audio_list_failed": ("Couldn't list this PC's sound devices. Press Next to carry on: the app will "
                          "use the Windows default microphone and speakers."),
    "audio_no_mic": ("No microphone found. Plug in your headset (or choose a default microphone in "
                     "Windows sound settings), then press Test. You can also press Next and plug it "
                     "in before your game."),
    "audio_no_output": ("No speakers or headphones found. Plug in your headphones, then press Test. "
                        "You can also press Next and plug them in before your game."),
    "audio_no_loopback": ("Windows won't let the app record the sound playing on {device}. Choose "
                          "another output, then press Test."),
    "audio_open_failed": ("Windows wouldn't let the app use {device}. Close other apps that might be "
                          "using it, then press Test again."),
    "audio_open_failed_any": ("Windows wouldn't let the app use your sound devices. Close other apps "
                              "that might be using them, then press Test again."),
    "audio_test_failed": ("Couldn't start the sound test. Press Test to try again, or press Next to "
                          "carry on."),
    "players_blank_name": ("Each player needs a name. Type a name in every row that has a character, "
                           "or press Remove on that row."),
    "players_duplicate": ("{name} is in the list twice. Give each player a different name, or press "
                          "Remove on one of the rows."),
    "players_save_failed": ("Couldn't save the players in {path}. Check you can save files there, then "
                            "press Finish again."),
    "audio_lost": ("The sound test stopped: no sound is coming from {device} any more. Check it is "
                   "still plugged in, then press Test again."),
    "naming_button": "Name the voices",
    "naming_title": "Name the voices in {session}",
    "naming_intro": ("Press Play to hear each voice, then pick a name from the list or type a new one. "
                     "Voices you name are remembered on this PC, so the app can recognise them next time."),
    "naming_name_placeholder": "Type a player's name",
    "naming_talk": "Talks for {minutes} min",
    "naming_matched": "Recognised as {name} ({percent}% match)",
    "naming_not_matched": "Not recognised yet",
    "naming_unnamed": "Not named yet",
    "naming_new": "New name…",
    "naming_music": "Music / noise",
    "naming_same_as": "Same as {title}",
    "naming_new_prompt": "Type the name:",
    "naming_bad_name": "That name can't be used. Type a name, not a blank or a dash.",
    "naming_own_voice": "Own voice (not a character)",
    "naming_player_label": "Player",
    "naming_character_label": "Plays character",
    "naming_character_placeholder": "Type a character's name",
    "naming_character_without_player": ("{title} plays {character} but has no player yet. Pick the player, "
                                        "or set Plays character back to own voice, then press Save."),
    "naming_memory_unreadable": ("Couldn't read the campaign memory file {path}, so the characters it knows "
                                 "aren't listed. You can still type a character's name. To list them, fix or "
                                 "move that file, then open this screen again."),
    "naming_same_player_hint": ("Might be the same player as {titles}: they share a microphone and never "
                                "talk at the same time."),
    "naming_same_as_unnamed": ("{title} is set to \"Same as {target}\", but {target} has no name yet. "
                               "Name {target}, or choose something else for {title}, then press Save."),
    "naming_save_confirm": ("Save these names and remember the voices of {names}? The voices stay on "
                            "this PC. The transcript is rewritten with the new names."),
    "naming_save_confirm_none": ("Save these names? No new voices will be remembered. The voices stay "
                                 "on this PC. The transcript is rewritten with the new names."),
    "naming_character_voice": "{player} as {character}",
    "naming_save_confirm_voices": ("Save these names and remember these voices? Players' own voices: "
                                   "{names}. Character voices, kept apart from the player's own voice: "
                                   "{characters}. The voices stay on this PC. The transcript is "
                                   "rewritten with the new names."),
    "naming_none_listed": "none",
    "naming_voice_link_failed": ("The names and voices were saved, but the campaign memory couldn't be "
                                 "told which character each voice belongs to. Check the files in the "
                                 "campaign's memory folder, then press Name the voices and Save again."),
    "naming_save_write_failed": ("Couldn't save the names in {folder}. Check you can save files "
                                 "there, then press Save again."),
    "naming_split_line": ("{speaker} has {percent}% of the talk time. That may be several people joined into "
                          "one voice. To try to separate them, press Split further."),
    "naming_split_button": "Split further\u2026",
    "naming_discard_confirm": "You've changed some names but not saved them. Close without saving?",
    "naming_play": "Play",
    "naming_stop": "Stop",
    "naming_clip_failed": ("Couldn't play this clip. Check your speakers or headphones are plugged in and "
                           "turned on, then press Play again."),
    "naming_clip_position": "Clip {number} of {count}",
    "naming_mic_title": "This PC's microphone",
    "naming_mic_from_settings": "Name taken from the campaign's settings",
    "naming_mic_set": "Name set for this session",
    "naming_mic_note": ("In this session's transcript, everything from this microphone appears under this name. "
                        "Other sessions don't change, and this voice isn't remembered."),
    "naming_mic_clip_failed": ("Couldn't get this clip from the recording. Check that the session's audio files "
                               "are still there and the drive has free space, then press Play again."),
    "naming_unreadable": ("The voices for this session couldn't be read. Process the session again, "
                          "then press Name the voices."),
    "naming_voiceprints_unreadable": ("The saved voices for this campaign couldn't be read "
                                      "(voiceprints.json in the campaign folder). Fix or delete that "
                                      "file, then press Name the voices."),
    "naming_no_voices": "No voices were found in this session, so there is nothing to name.",
    "naming_saving": "Saving the names and rewriting the transcript…",
    "naming_saved": "Names saved. The new transcript and the recap file are in {folder}.",
    "naming_save_stopped": ("The names are saved, but the transcript wasn't rewritten. To try again, "
                            "press Name the voices, then Save again."),
    "naming_notes_unreadable": ("The names are saved, but this session's notes (session_notes.md in "
                                "the session folder) couldn't be read. Fix or delete that file, then "
                                "press Name the voices, then Save again."),
    "naming_campaign_file": ("The names are saved, but the settings saved for this campaign couldn't "
                             "be used. Open Setup and choose \"Add a campaign\" with the same name, "
                             "then press Name the voices, then Save again."),
    "viewer_button": "Open transcript",
    "viewer_title": "Transcript of {session}",
    "viewer_intro": ("Click a line to hear it. It plays in this PC's audio app, starting just before "
                     "the line."),
    "viewer_search": "Search the transcript",
    "viewer_previous": "Previous",
    "viewer_next": "Next",
    "viewer_match_count": "{current} of {total}",
    "viewer_no_matches": "No matches",
    "viewer_no_lines": "This transcript has no lines to show.",
    "viewer_line": "[{time}] {speaker}: {text}",
    "viewer_unreadable": ("The transcript for this session couldn't be read. Process the session again, "
                          "then open the transcript."),
    "viewer_audio_missing": ("The audio for this line isn't available, so it can't be played. Check the "
                             "session's recording files are still in its folder."),
    "viewer_clip_failed": ("Couldn't save the clip in {folder}. Check you can save files there, then "
                           "click the line again."),
    "viewer_play_failed": ("Couldn't play this clip. Check this PC has an app that plays audio files, "
                           "then click the line again."),
    "viewer_audio_deleted": ("This session's recording was deleted to save space, so lines can't be played. "
                             "The transcript is kept."),
    "viewer_intro_deleted": ("This session's recording was deleted to save space. You can still read and "
                             "search the transcript."),
    "session_row_size": "{row} · {size}",
    "storage_campaign_total": "Campaign size: {size}",
    "storage_campaign_working": "Campaign size: measuring…",
    "storage_campaign_unknown": "Campaign size: unknown",
    "process_audio_removed": ("This session's recording was deleted to save space, so it can't be processed "
                              "again. Its transcript, notes and names are kept."),
    "reclaim_button": "Free up space…",
    "reclaim_title": "Free up space: {session}",
    "reclaim_working": "Measuring this session…",
    "reclaim_summary": "This session takes up {total}. The recording is {audio} of that.",
    "reclaim_nothing": "There's no recording left to remove.",
    "reclaim_keep": "Keep everything",
    "reclaim_keep_note": "Change nothing.",
    "reclaim_merge": "Merge into one file per track",
    "reclaim_merge_note": "Keeps all the audio, so it saves little space.",
    "reclaim_delete": "Delete the recording",
    "reclaim_delete_note": ("Frees about {size}. The transcript, notes, names and speaker samples are kept, "
                            "but lines can't be played and the session can't be processed from scratch "
                            "again."),
    "reclaim_apply": "Apply",
    "reclaim_merging": "Merging the recording. This can take a few minutes.",
    "reclaim_deleting": "Deleting the recording…",
    "reclaim_freed": "Done. Freed {freed}. This session now takes up {left}.",
    "reclaim_merged_no_saving": ("Done. The recording is now one file per track. It didn't save any space "
                                 "this time."),
    "reclaim_delete_confirm_title": "Delete the recording?",
    "reclaim_delete_confirm": ("Delete the recording of {session}? This can't be undone. The transcript, "
                               "notes, names and speaker samples are kept."),
    "reclaim_delete_yes": "Delete the recording",
    "reclaim_delete_no": "Keep it",
    "reclaim_not_processed": ("Part of this session's processing is missing, so its recording was left "
                              "alone. Close this window, press Process again, then try once more."),
    "reclaim_manifest_unreadable": ("This session's index file (manifest.json) can't be read, so nothing "
                                    "was changed. Restore the session folder from a backup, then try "
                                    "again."),
    "reclaim_audio_unreadable": ("A piece of this session's recording is missing or damaged, so nothing "
                                 "was changed. You can still delete the recording instead."),
    "reclaim_no_audio": ("This session's recording was already deleted. There's nothing left to merge."),
    "reclaim_write_failed": ("Couldn't write the merged recording, so nothing was changed. Free up disk "
                             "space, then try again."),
    "reclaim_remove_failed": ("Some recording files couldn't be removed. Close any program that may be "
                              "using them, such as a media player, then choose the same option again to "
                              "finish."),
    "reclaim_failed": ("Something went wrong and the recording may be only partly changed. Choose the same "
                       "option again; if it keeps failing, restart the app."),
    "process_log_button": "See the log",
    "process_log_tip": "Opens this run's technical log, usually in Notepad. It is saved at:\n{path}",
    "process_exit_code": "Error code: {code}.",
    "process_log_open_failed": "Couldn't open the log. It is the file processing-log.txt in the session's work folder.",
    "share_button": "Share…",
    "share_title": "Share {session}",
    "share_intro": ("Saves one .zip file you can send to your players. It holds the transcript, the "
                    "session notes, the summary and the AI hand-off file. The hand-off file also contains "
                    "your campaign notes."),
    "share_include": "Include the recording ({size})",
    "share_include_off": "Include the recording",
    "share_include_deleted": "The recording was deleted to save space, so it can't be included.",
    "share_include_unknown": ("The recording can't be included because this session's index file "
                              "(manifest.json) can't be read."),
    "share_include_none": "There's no recording left in this session to include.",
    "share_save": "Save share file…",
    "share_pick_title": "Save the share file",
    "share_filter": "Zip files",
    "share_packing": "Making the share file. With the recording this can take a few minutes.",
    "share_saved": "Saved {file} ({size}) in:\n{folder}",
    "share_saved_no_size": "Saved {file} in:\n{folder}",
    "share_not_processed": "This session has no transcript yet. Process it first, then share it.",
    "share_manifest_unreadable": ("The recording couldn't be added because this session's index file "
                                  "(manifest.json) can't be read. Untick Include the recording and save "
                                  "again."),
    "share_bundle_failed": ("Couldn't write the share file. Free up disk space or pick another folder, "
                            "then try again."),
    "share_failed": "Couldn't make the share file. Try again; if it keeps failing, restart the app.",
    "handoff_button": "AI hand-off",
    "handoff_title": "AI hand-off for {session}",
    "handoff_session_tab": "This session",
    "handoff_campaign_tab": "Whole campaign",
    "handoff_notes_label": "Notes for this session (names, places and items as spelled in the game):",
    "handoff_notes_purpose": "Copy for your AI includes these notes. Share… adds them to the players' file.",
    "handoff_notes_unreadable": ("The notes for {session} couldn't be read, so they can't be edited here. "
                                 "Fix or delete session_notes.md in the session folder, then open this "
                                 "window again."),
    "handoff_notes_failed": ("Couldn't save the notes in {folder}. Check you can save files there. The app keeps "
                             "trying, and your text is still in the box."),
    "handoff_assistant_label": "Which AI assistant do you use?",
    "handoff_other_name": "Other",
    "handoff_other_guide": ("Start a new chat in your assistant, paste what you copied with Ctrl+V and send "
                            "it. If it is too long to paste, attach the file for_ai.md from the session "
                            "folder instead. When the reply comes back, copy its \"Updated campaign notes\" "
                            "section into the box on the Whole campaign tab and save it."),
    "handoff_copy": "Copy for your AI",
    "handoff_copied": "Copied. Paste it into a new chat with your AI assistant.",
    "handoff_copied_file_failed": ("Copied, but the file {path} couldn't be updated. Paste what you copied. "
                                   "Check you can save files in the session folder."),
    "handoff_copy_failed": ("Couldn't put the hand-off together from the files in {folder}. Process the "
                            "session again, then try again."),
    "handoff_clipboard_failed": ("Couldn't copy to the clipboard. Attach the file {path} to your chat "
                                 "instead."),
    "handoff_paste_label": ("Paste your AI's updated notes here, then save them as this campaign's "
                            "notes:"),
    "handoff_paste_save": "Save campaign notes",
    "handoff_paste_saved": "Campaign notes saved. The earlier version is kept as {backup}.",
    "handoff_paste_saved_first": "Campaign notes saved.",
    "handoff_paste_empty": "The box is empty. Paste your AI's updated notes first.",
    "handoff_paste_unchanged": ("The campaign notes are the same as the ones this campaign already has, "
                                "so they weren't saved again."),
    "handoff_paste_notes_none": ("The paste had no campaign notes besides the campaign memory part, so the "
                                 "campaign notes were left as they were."),
    "handoff_memory_none": ("There was no campaign memory part in the paste, so the campaign memory wasn't "
                            "updated. That part starts with the line BEGIN CAMPAIGN MEMORY 1 and ends with "
                            "END CAMPAIGN MEMORY: paste your AI's whole reply including it, then save "
                            "again."),
    "handoff_memory_saved": ("Campaign memory saved for {session} (new entries: {created}, changed entries: "
                             "{updated}, facts: {facts}, quests: {hooks})."),
    "handoff_memory_skipped": ("Some parts couldn't be used and were skipped ({count}). They are listed in "
                               "{path}, where you can add them by hand."),
    "handoff_memory_unchanged": ("The campaign memory for {session} was already saved from this paste, so "
                                 "it wasn't saved again."),
    "handoff_memory_unreadable": ("The campaign memory part couldn't be read, so the campaign memory wasn't "
                                  "updated. Ask your AI to write that part again in the requested format, "
                                  "paste its reply here and save again."),
    "handoff_memory_file_unusable": ("Couldn't read the campaign memory file {path}, so the campaign memory "
                                     "wasn't updated. Fix or move that file, then save again."),
    "handoff_memory_session_saved": ("The campaign memory for {session} was already saved from a different "
                                     "paste, so this one wasn't used. To change it, edit the files in the "
                                     "campaign's memory folder."),
    "handoff_memory_party_failed": ("Couldn't read who plays whom from this campaign's settings, so the "
                                    "campaign memory wasn't updated. Open Setup and choose \"Add a "
                                    "campaign\" with the same name to save them again, then save here "
                                    "again."),
    "handoff_memory_failed": ("Couldn't save the campaign memory in {folder}. Check you can save files "
                              "there, then save again. Your text is still in the box."),
    "handoff_paste_failed": ("Couldn't save the campaign notes in {folder}. Check you can save files "
                             "there, then try again. Your text is still in the box."),
    "handoff_prompt_label": "The instructions your AI gets with each session:",
    "handoff_prompt_save": "Save prompt",
    "handoff_prompt_reset": "Reset to default",
    "handoff_prompt_saved": "Prompt saved for this campaign.",
    "handoff_prompt_empty": "The prompt can't be empty. Type instructions, or press Reset to default.",
    "handoff_prompt_failed": ("Couldn't save the prompt in {folder}. Check you can save files there, then "
                              "try again."),
    "handoff_prompt_unreadable": ("The prompt file {path} couldn't be read, so it can't be edited here. "
                                  "Check the file is there and is plain text, then open this window "
                                  "again."),
    "handoff_reset_confirm": ("Go back to the app's own prompt? Your changes to this campaign's prompt "
                              "will be lost."),
    "handoff_reset_done": "The prompt is back to the default.",
    "handoff_discard_confirm": ("You've typed a prompt or pasted notes that aren't saved. Close without "
                                "saving them?"),
    "handoff_setting_failed": ("Your choice applies now, but couldn't be remembered for next time. Check "
                               "you can save files in the app's settings folder."),
    "shell_process_tab": "Process",
    "shell_campaign_tab": "Campaign",
    "shell_home_tab": "Home",
    "shell_record_new": "Record new session",
    "shell_record_resume": "Resume recording",
    "shell_record_show": "Go to recording",
    "shell_record_paused": "Paused: go to recording",
    "home_no_campaign": "Choose or create a campaign at the top to see it here.",
    "home_party": "The party",
    "home_dm": "{player}, Dungeon Master",
    "home_plays": "{player} plays {character}",
    "home_party_unreadable": ("Couldn't read who plays whom from this campaign's settings. "
                              "Open Setup and choose \"Add a campaign\" with the same name to save them again."),
    "home_memory_unreadable": ("Couldn't read the campaign memory file {path}, so the story so far can't be "
                               "shown. Fix or move that file, then open Home again."),
    "home_story_empty": ("The story so far shows here after you press AI notes on the Process tab, or save "
                         "your AI's reply for a session in the AI hand-off window."),
    "encyclopedia_search": "Search people, places, facts and quests",
    "encyclopedia_back": "Back",
    "encyclopedia_no_campaign": "Choose or create a campaign at the top to see its encyclopedia.",
    "encyclopedia_empty": ("This campaign's encyclopedia is empty so far. To fill it in, press AI notes on "
                           "the Process tab, or save your AI's reply in the AI hand-off window."),
    "encyclopedia_unreadable": ("Couldn't read the campaign memory file {path}, so the encyclopedia can't be "
                                "shown. Fix or move that file, then open Campaign again."),
    "encyclopedia_pick": "Pick an entry on the left to read it.",
    "encyclopedia_no_results": "Nothing matches your search. Try fewer or shorter words.",
    "encyclopedia_hook_entry": "{seed} ({status})",
    "encyclopedia_session_entry": "{session}: {summary}",
    "encyclopedia_kind": "Kind: {descriptor}",
    "encyclopedia_aliases": "Also called: {aliases}",
    "encyclopedia_status": "Status: {status}",
    "encyclopedia_summary": "Summary: {summary}",
    "encyclopedia_first_seen": "First seen: {session}",
    "encyclopedia_aligned_entry": "{entry} — {alignment}",
    "encyclopedia_alignment_now": "Toward the party: {alignment}",
    "encyclopedia_alignment_history": "Toward the party over time",
    "encyclopedia_alignment_change": "{alignment} since {session}",
    "encyclopedia_facts": "Facts",
    "encyclopedia_fact": "{text} ({parts})",
    "encyclopedia_contradicts": "Contradicts an earlier note: {text}",
    "encyclopedia_links": "Connections",
    "encyclopedia_link": "{source} {relation} {target}",
    "encyclopedia_trigger": "Brings it back: {trigger}",
    "encyclopedia_briefing_entry": "Previously on (briefing for the next session)",
    "encyclopedia_briefing_title": "Previously on",
    "encyclopedia_briefing_sessions": "Last sessions",
    "encyclopedia_briefing_dated_session": "{session}, {date}",
    "encyclopedia_briefing_cast": "People and factions to remember",
    "encyclopedia_briefing_hooks": "Quests afoot",
    "encyclopedia_first_noted": "First noted: {session}",
    "encyclopedia_last_changed": "Last changed: {session}",
    "encyclopedia_about": "About",
    "encyclopedia_in_world_date": "In-world date: {date}",
    "encyclopedia_created": "New entries",
    "encyclopedia_updated": "Changed entries",
    "encyclopedia_session_fact": "{name}: {text} ({parts})",
    "encyclopedia_result_entity": "{name} ({descriptor})",
    "encyclopedia_result_fact": "{name}: {text}",
    "encyclopedia_result_hook": "Quest: {seed}",
    "encyclopedia_tab_all": "All",
    "encyclopedia_tab": "{name} ({count})",
    "encyclopedia_pcs": "Player characters",
    "encyclopedia_npcs": "Non-player characters",
    "encyclopedia_new_button": "New since last session",
    "encyclopedia_new_title": "New since last session",
    "encyclopedia_new_last": "Last session: {session}",
    "encyclopedia_new_nothing": "Nothing new was saved from that session.",
    "encyclopedia_linked_from": "Linked from",
    "encyclopedia_tab_empty": "Nothing in this category yet.",
    "encyclopedia_no_results_tab": "None of the matches are in this category. Pick All to see them.",

    "resplit_button": "Re-split speakers…",
    "resplit_title": "Re-split speakers: {session}",
    "resplit_count_label": "Voices to look for",
    "resplit_help_live": ("Type how many people talk on the call, not counting you: your microphone is "
                          "recorded on its own. The app then looks for that many voices, or one more."),
    "resplit_help_import": ("Type how many people talk in this recording, you included. The app then looks "
                            "for that many voices, or one more."),
    "resplit_help_unknown": ("Type how many people talk in this session. The app then looks for that many "
                             "voices, or one more."),
    "resplit_help_split": ("Split further looks for more voices than there are people, so voices that were "
                           "joined can come apart. One person may then have two voices: give both the same "
                           "Player when you name them. You can change the number."),
    "resplit_start": "Re-split",
    "resplit_confirm": ("Split the speakers again, looking for {low} to {high} voices? The words in the "
                        "transcript stay as they are. The names picked for this session are cleared, then "
                        "filled in again where a voice matches one you saved. Your saved voices are not "
                        "changed. This can take several minutes."),
    "resplit_bad_count": "Type a whole number from 1 to 20, then press Re-split.",
    "resplit_running": ("Splitting the speakers in {session} again. This can take several minutes. You can "
                        "keep using your PC."),
    "resplit_stopping": "Stopping… If the new voices were already saved, they are kept.",
    "resplit_done": ("Done. Voices found in {session}: {found} (looked for {low} to {high}). Press Name the "
                     "voices to name them."),
    "resplit_done_plain": "Done. The speakers in {session} were split again. Press Name the voices to name them.",
    "resplit_cancelled": "Re-split stopped. Nothing was changed. Press Re-split speakers to try again.",
    "resplit_failed": ("Re-split stopped unexpectedly. Check the drive has free space, then press Re-split "
                       "speakers again. If it's greyed out, press Carry on processing first."),
    "resplit_not_started": ("Can't re-split while a session is being processed or recorded. Wait until it "
                            "finishes, then try again."),
    "resplit_not_ready": "Process this session first.",
    "resplit_no_token": ("Re-splitting needs your Hugging Face token, and the app can't find it. Nothing was "
                         "changed. Open Setup and choose \"Paste a new token or download the models again\", "
                         "then press Re-split speakers again."),
    "resplit_model_unavailable": ("The speaker model couldn't be loaded, so nothing was changed. Check your "
                                  "internet connection, then open Setup and choose \"Paste a new token or "
                                  "download the models again\". Then press Re-split speakers again."),
    "resplit_campaign_file": ("Couldn't use the settings saved for this campaign. Open Setup and choose "
                              "\"Add a campaign\" with the same name to save them again, then press Re-split "
                              "speakers again."),
    "process_nothing_new": ("Nothing new to do: this session was already fully processed. The transcript and "
                            "the recap file are in {folder}. To look for a different number of voices, press "
                            "Re-split speakers."),
    "voices_in_range": "Voices found: {found} (looked for {low} to {high}).",
    "voices_below": "Voices found: {found}, fewer than the {low} to {high} looked for.",
    "voices_above": "Voices found: {found}, more than the {high} looked for.",
    "voices_no_count": ("Voices found: {found}. No number of people was set for this campaign, so the app "
                        "looked for any number."),
    "voices_found": "Voices found: {found}.",
    "voices_unknown": "The number of voices found couldn't be read.",
    "voices_from_campaign": "The number to look for comes from this campaign's settings.",
    "voices_from_resplit": "The number to look for was typed in Re-split speakers.",
    "voices_from_session": "The number to look for comes from this session's number of players.",
    "session_players_label": "Players this session",
    "session_players_note": "not counting\nthe DM",
    "session_players_hint": ("How many players were at this session, not counting the Dungeon Master.\n"
                             "It starts at the campaign's number and is saved for this session only."),
    "session_players_not_set": "Not set",
    "session_players_bad": ("Type how many players were at this session as a whole number from 1 to 19. Don't "
                            "count the Dungeon Master."),
    "session_players_not_saved": ("Couldn't save the number of players. Check that the drive has free space and "
                                  "you can save files in the session's folder, then try again."),
    "session_players_audio_removed": ("This session's recording was deleted to save space, so the app can't look "
                                      "for voices again."),
    "session_players_result": "Players this session: {players}.",
    "session_players_result_dm": "Players this session: {players}, plus the Dungeon Master.",
    "voices_check": "To see why, or to try another number, press Re-split speakers.",
    "voices_naming_hint": ("If two people were joined into one voice, close this and press Re-split speakers "
                           "on the Process tab."),
    "engine_notes_heading": "Notes from the speaker finder:",

    "voice_sample_button": "DM's voice sample…",
    "voice_sample_title": "DM's voice sample",
    "voice_sample_person_label": "Whose voice",
    "voice_sample_file_label": "Recording",
    "voice_sample_choose": "Choose file…",
    "voice_sample_save": "Save",
    "voice_sample_help": ("Choose a recording of only this person talking, at least {seconds} seconds long. A "
                          "phone voice memo works. The app keeps the first minute and uses it to find and name "
                          "this voice in recordings imported into this campaign. Saving again replaces it."),
    "voice_sample_none": "None saved yet. With one, the app can find and name the DM in imported recordings.",
    "voice_sample_saved": "Saved for {person}.",
    "voice_sample_unreadable": "The saved sample can't be read. Save it again to use it.",
    "voice_sample_wrong_type": "That file can't be used. Choose an audio or video recording.",
    "voice_sample_no_file": "Choose a recording first, then press Save.",
    "voice_sample_no_person": "Pick or type whose voice this is, then press Save. A blank or a dash can't be used.",
    "voice_sample_decode_failed": ("Couldn't read that recording. Check it plays on your PC, or choose another "
                                   "one, then press Save."),
    "voice_sample_no_audio": "That recording has no sound in it. Choose another one, then press Save.",
    "voice_sample_too_short": ("That recording is shorter than {seconds} seconds. Choose a longer one, then "
                               "press Save."),
    "voice_sample_save_failed": ("Couldn't save the sample in the campaign folder. Check the drive is connected "
                                 "and has free space, then press Save again."),
    "voice_sample_matched": "{speaker} is named {person}: it matches the DM's voice sample.",
    "voice_sample_matched_renamed": "{speaker} matches the DM's voice sample.",
    "voice_sample_no_match": ("No voice matched the DM's voice sample for {person}. If they were joined with "
                              "someone else, close this and press Re-split speakers on the Process tab."),
    "voice_sample_no_match_split": ("No voice matched the DM's voice sample for {person}. If they were joined "
                                    "with someone else, press Split further."),
    "voice_sample_no_speech": ("No speech was found in the DM's voice sample for {person}, so no voice was named "
                               "from it. To save a clearer recording, press Re-split speakers on the Process "
                               "tab, then DM's voice sample…"),
    "voice_sample_unreadable_run": ("The DM's voice sample couldn't be read, so it wasn't used. To save it "
                                    "again, press Re-split speakers on the Process tab, then DM's voice "
                                    "sample…"),
    "voice_sample_failed": ("The DM's voice sample couldn't be checked this time, so no voice was named from it. "
                            "Name the voices here as usual, or press Re-split speakers on the Process tab to "
                            "try again."),
    "naming_matched_sample": "Named from the DM's voice sample",
    "update_window_title": "Tabletale update",
    "update_offer_title": "Tabletale {version} is ready",
    "update_offer_current": "You have {current}. Here's what's new in {version}:",
    "update_notes_name": "Release notes",
    "update_offer_explain": ("Update downloads it, closes Tabletale, installs it and opens it again. Your "
                             "campaigns and recordings stay as they are."),
    "update_button": "Update",
    "update_later": "Remind me later",
    "update_skip": "Don't remind me again for this release",
    "update_downloading_title": "Downloading Tabletale {version}",
    "update_starting": "Starting the download...",
    "update_progress": "{received} MB of {total} MB",
    "update_cancel": "Cancel",
    "update_closing": "Closing Tabletale to install the update...",
    "update_failed_title": "Tabletale wasn't updated",
    "update_offline": ("The update couldn't be downloaded. Check your internet connection, then open Setup and "
                       "choose Check for updates."),
    "update_server": ("The update site isn't answering right now, so nothing was downloaded. Try again later: "
                      "open Setup and choose Check for updates."),
    "update_mismatch": ("The download was damaged, so nothing was installed. To download it again, open Setup "
                        "and choose Check for updates."),
    "update_disk": ("The update couldn't be saved on this PC, so nothing was installed. Free up some disk "
                    "space, then open Setup and choose Check for updates."),
    "update_launch_failed": ("The installer couldn't be started, so nothing was installed. To try again, open "
                             "Setup and choose Check for updates."),
    "update_busy": ("Tabletale is busy recording or processing, so it can't update now. When that's done, "
                    "open Setup and choose Check for updates."),
    "update_close": "Close",
    "update_no_notes": "No notes came with this version.",
    "changelog_title": "What's new in Tabletale {version}",
    "changelog_done": "The update is installed and ready to use.",
    "update_unfinished_title": "The update didn't finish",
    "update_unfinished": ("Tabletale wasn't updated to {version}, so you still have {current}. Your campaigns "
                          "are safe. To try again, close any other Tabletale windows, then open Setup and choose "
                          "Check for updates."),
    "update_ok": "OK",
    "update_menu_check": "Check for updates",
    "update_menu_startup": "Check for updates when Tabletale starts",
    "update_checking_title": "Checking for updates...",
    "update_none_title": "Tabletale is up to date",
    "update_none": "You have {current}. There is no newer version.",
    "update_check_failed_title": "Couldn't check for updates",
    "update_check_offline": ("Tabletale couldn't reach the update site. Check your internet connection, then open "
                             "Setup and choose Check for updates."),
    "update_check_server": ("The update site didn't give a usable answer, so Tabletale can't tell if there's a "
                            "newer version. Try again later: open Setup and choose Check for updates."),
    "update_startup_not_saved": ("Couldn't change the update setting. Check you can save files in the app's "
                                 "settings folder, then try again."),
    "diagnostics_button": "Copy diagnostics",
    "diagnostics_tip": ("Copies details of the app, Windows, your graphics card and the last error, to paste "
                        "into a problem report.\nNothing is sent. It never includes transcripts, audio or names."),
    "diagnostics_working": "Collecting the details…",
    "diagnostics_copied": "Copied. Paste it into your message about the problem.",
    "diagnostics_failed": "Couldn't copy the diagnostics. Press Copy diagnostics to try again.",
    "local_ai_menu": "Local AI",
    "local_ai_title": "Local AI",
    "local_ai_checking": "Checking this PC...",
    "ai_plan_large_gpu": "This PC can run the local AI on its graphics card ({gpu}).",
    "ai_plan_small_gpu": "This PC can run the local AI on its graphics card ({gpu}).",
    "ai_plan_small_cpu": ("This PC can run the local AI on its processor. It will be slow, so plan to leave it "
                          "running overnight."),
    "ai_plan_too_weak": ("This PC can't run the local AI. It needs an NVIDIA graphics card with about 4 GB of "
                         "memory, or a processor with 4 cores and about 8 GB of memory. You can still use AI "
                         "hand-off on the Process tab with any assistant."),
    "ai_plan_ram_unknown": ("Tabletale couldn't read how much memory this PC has, so it can't tell if the local AI "
                            "would run. You can still use AI hand-off on the Process tab with any assistant."),
    "ai_opt_large_gpu": "Qwen3-8B (recommended): the larger model, slower",
    "ai_opt_small_gpu": "Qwen3-4B: smaller and faster",
    "ai_model_large": "Qwen3-8B",
    "ai_model_small": "Qwen3-4B",
    "local_ai_sizes": "Left to download: {download}. Free space needed: {needed}. Free on this PC: {free}.",
    "local_ai_sizes_unknown": "Left to download: {download}. Free space needed: {needed}.",
    "local_ai_about": ("The model is {model} (Apache-2.0 licence). It runs on this PC, and nothing about your "
                       "campaigns is sent."),
    "ai_models_tested": AI_MODELS_TESTED,
    "local_ai_downloading": "Downloading the AI model {model}.",
    "local_ai_build_notes": "It writes a session's notes when you press AI notes on the Process tab.",
    "local_ai_keep_open": ("You can't record while this runs. Cancel at any time: the download carries on from "
                           "here next time."),
    "local_ai_progress": "{received} of {total}",
    "local_ai_unpacking": "Unpacking...",
    "local_ai_ready": "The local AI ({models}) is downloaded and checked.",
    "local_ai_offline": ("The download stopped because the internet connection was lost. Check your connection, "
                         "then choose Try again to carry on."),
    "local_ai_server": "The download site isn't answering right now. Wait a few minutes, then choose Try again.",
    "local_ai_mismatch": ("A downloaded file was damaged, so it was deleted. Choose Try again to download it "
                          "again."),
    "local_ai_space": ("There isn't enough free space: {needed} is needed and {free} is free. Free up some space, "
                       "then choose Try again."),
    "local_ai_disk": ("The files couldn't be saved on this PC. Check your free space and that your antivirus "
                      "isn't blocking Tabletale, then choose Try again."),
    "local_ai_failed": ("Something went wrong. Choose Try again. If it keeps happening, use Copy diagnostics on "
                        "the Home tab."),
    "local_ai_download": "Download",
    "local_ai_try_again": "Try again",
    "local_ai_cancel": "Cancel",
    "local_ai_close": "Close",
    "local_ai_other": "Get the other model",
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
    "build_notes_already_saved": "This session's notes are already in the Campaign tab. Open it to read them.",
    "build_notes_choice_not_saved": ("Couldn't save who the game master is. Check that you can save files in the "
                                     "campaign folder, then press Start again."),
    "build_notes_not_started": ("Notes weren't started because a recording or another job is running. Try again "
                                "when it ends."),
    "build_notes_start": "Start",
    "build_notes_running": ("Building notes for {session}. It can take a while before the first percentage shows. "
                            "You can keep using your PC."),
    "build_notes_close_confirm": ("Notes are still being built. Stop and close the app? Finished parts are kept, "
                                  "and you can press AI notes later to carry on."),
    "build_notes_done": ("Notes saved for {session}. New entries: {created}. Changed entries: {updated}. "
                         "Facts: {facts}. Quests: {hooks}. Open the Campaign tab to read them."),
    "build_notes_done_unusable": ("Parts of the session that couldn't be used: {unusable}. Something may be "
                                  "missing."),
    "build_notes_cancelled": "Stopped. The finished parts are kept: press AI notes to carry on.",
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
    "build_notes_game_master_unknown": ("Couldn't read who the game master is. Press AI notes and choose "
                                        "again."),
    "build_notes_campaign_file_unusable": ("Couldn't read this campaign's settings. Open Setup and choose \"Add a "
                                           "campaign\" with the same name to save them again."),
    "build_notes_memory_unusable": ("Couldn't read or update the campaign memory. Open the Campaign tab: it names "
                                    "the file to fix. Then press AI notes again."),
    "build_notes_backup_failed": ("Couldn't make a safety copy of the campaign memory, so nothing was changed. "
                                  "Free some disk space and press AI notes again; the finished parts are kept."),
    "build_notes_disk_failed": ("Couldn't save a file. Free some disk space, check that you can save in the "
                                "campaign folder, then press AI notes to carry on."),
    "build_notes_failed": ("Something went wrong while building the notes. Finished parts are kept: press AI "
                           "notes to carry on."),
    "build_notes_launch_failed": "Couldn't start building notes. Restart Tabletale and try again.",
    "memory_review_button": "Review suggestions…",
    "memory_review_title": "Review suggestions: {campaign}",
    "memory_review_intro": ("Tabletale checked this campaign's notes for likely mistakes. Nothing changes until "
                            "you choose. Dismissed suggestions stay hidden."),
    "memory_review_tab": "Suggestions ({count})",
    "memory_review_merge_tab": "Merge two entries",
    "memory_review_high": "Likely",
    "memory_review_medium": "Possible",
    "memory_review_low": "Unsure",
    "memory_review_row": "{confidence}: {text}",
    "memory_review_merge_ask": "Merge…",
    "memory_review_not_same": "Not the same",
    "memory_review_dismiss": "Dismiss",
    "memory_review_details": "Details",
    "memory_review_info_only": ("Tabletale can't fix this kind for you. Dismiss it if the note is fine, or leave "
                                "it here."),
    "memory_review_note": '"{text}" ({session})',
    "memory_review_more": "and {count} more",
    "memory_review_entry": "{name} ({descriptor}; facts: {count})",
    "memory_review_rows_empty": ("No suggestions right now. If something is stored twice under different names, "
                                 "open Merge two entries."),
    "memory_review_hidden": "Dismissed suggestions: {count}.",
    "memory_review_manual_intro": ("Is one person, place or thing stored twice under different names? Pick "
                                   "both."),
    "memory_review_first": "First entry",
    "memory_review_second": "Second entry",
    "memory_review_filter": "Type part of a name",
    "memory_review_picked": "Picked: {entry}",
    "memory_review_pick_first": "Pick the first entry. The ones it can be merged with then show here.",
    "memory_review_no_second": "There is no other entry of this kind to merge with.",
    "memory_review_question": "Which name should stay?",
    "memory_review_preview": ("{drop} becomes part of {keep}. Its facts, connections and quests move over, and "
                              "\"{drop_name}\" stays as another name, so later sessions find the right entry."),
    "memory_review_players": ("One is marked as played by {first} and the other by {second}. The merged entry "
                              "will say {player}."),
    "memory_review_copy_first": "A copy of the campaign memory is made first. There is no undo button.",
    "memory_review_confirm": "Merge",
    "memory_review_cancel": "Cancel",
    "memory_review_merged": 'Merged: "{drop}" is now part of "{keep}". A copy from before is in {folder}.',
    "memory_review_busy": ("Tabletale is working on a session. You can look around, but nothing can be changed "
                           "here until it finishes."),
    "memory_review_not_started": ("Couldn't make a safety copy of the campaign memory, so nothing was changed. "
                                  "Free some disk space, check that you can save files in {folder}, then try "
                                  "again."),
    "memory_review_unfinished": ("The merge stopped partway. Nothing was lost: merge the same two entries again "
                                 "to finish it. A copy from before is in {folder}."),
    "memory_review_entry_gone": "One of these entries isn't there any more. The list has been updated.",
    "memory_review_not_saved": ("Couldn't save your answer. Check that you can save files in {folder}, then try "
                                "again."),
    "memory_review_answers_unreadable": ("Couldn't read your earlier answers in {path}, so dismissed suggestions "
                                         "show again and new answers can't be saved. Fix or move that file, then "
                                         "open this again."),
    "memory_review_unreadable": ("Couldn't read the campaign memory file {path}. Fix or move that file, then open "
                                 "this again."),
    "memory_review_players_unreadable": ("Couldn't read who plays whom, so suggestions about players are "
                                         "missing. Open Setup and choose \"Add a campaign\" with the same name "
                                         "to save them again."),
    "memory_edit_backgrounds_button": "Backgrounds…",
    "memory_edit_facts_button": "Edit facts…",
    "memory_edit_backgrounds_title": "Character backgrounds: {campaign}",
    "memory_edit_facts_title": "Facts about {name}",
    "memory_edit_backgrounds_intro": ("Who are the player characters, and what happened before the recordings? "
                                      "The AI reads this each time it writes notes. Put the most important things "
                                      "first."),
    "memory_edit_row": "{character} ({player})",
    "memory_edit_row_unsaved": "{row} — not saved yet",
    "memory_edit_unsaved": "Not saved yet",
    "memory_edit_length": "{count} of {limit} characters",
    "memory_edit_length_over": "{count} of {limit} characters: {over} too many",
    "memory_edit_no_characters": ("No player characters yet. Open Setup, choose \"Add a campaign\" with the same "
                                  "name, and fill in who plays whom."),
    "memory_edit_players_unreadable": ("Couldn't read who plays whom, so only characters already in the notes are "
                                       "listed. Open Setup and choose \"Add a campaign\" with the same name to "
                                       "save them again."),
    "memory_edit_saved_version": "Saved in the campaign now",
    "memory_edit_page_background": "Background",
    "memory_edit_facts_hint": ("Facts you write or change here stay as you wrote them. Later AI notes can't undo "
                               "them."),
    "memory_edit_facts_empty": "No facts about {name} yet. Press Add a fact to write one.",
    "memory_edit_add": "Add a fact",
    "memory_edit_change": "Change",
    "memory_edit_delete": "Delete",
    "memory_edit_save": "Save",
    "memory_edit_cancel": "Cancel",
    "memory_edit_form_add": "New fact",
    "memory_edit_form_change": "Change this fact",
    "memory_edit_locked": "Save or cancel to pick another fact.",
    "memory_edit_who": "Who knows this?",
    "memory_edit_who_dm": "Only the Dungeon Master",
    "memory_edit_who_party": "The party",
    "memory_edit_who_names": "Only {names}",
    "memory_edit_who_some": "Only some characters",
    "memory_edit_delete_question": ('Delete this fact?\n\n"{text}"\n\nThe AI can\'t add the same sentence to '
                                    "this entry again."),
    "memory_edit_delete_yes": "Delete the fact",
    "memory_edit_delete_no": "Keep it",
    "memory_edit_close_question": "You've typed something that isn't saved. Close without saving?",
    "memory_edit_saved": "Saved.",
    "memory_edit_busy": ("Tabletale is working on a session, so nothing can be saved here until it ends. What you "
                         "typed stays."),
    "memory_edit_blank": "Type the fact first, or press Cancel.",
    "memory_edit_too_long_background": ("That is {count} characters and the limit is {limit}. Shorten it, then "
                                        "press Save again."),
    "memory_edit_too_long_fact": ("That is {count} characters and the limit is {limit}. Shorten it, or split a "
                                  "fact in two."),
    "memory_edit_duplicate": "This entry already has that fact.",
    "memory_edit_changed_background": ("This background changed since you opened it, so nothing was saved. Yours "
                                       "is above and the saved one is below it. Press Save to keep yours."),
    "memory_edit_changed_fact": ("This fact changed since you opened it, so nothing was saved. The list shows the "
                                 "current version; what you typed is still here."),
    "memory_edit_changed_delete": ("This fact changed since you opened it, so it wasn't deleted. The list shows "
                                   "the current version."),
    "memory_edit_not_saved": ("Couldn't save. Check the drive has free space and that you can save files in "
                              "{folder}, then try again."),
    "memory_edit_unreadable": ("Couldn't read the campaign memory file {path}. Fix or move that file, then open "
                               "this again."),
    "memory_edit_details_button": "Edit summary…",
    "memory_edit_details_tip": "Edit the status and summary",
    "memory_edit_details_title": "Status and summary of {name}",
    "memory_edit_status": "Status",
    "memory_edit_summary": "Summary",
    "memory_edit_details_hint": ("What you write here stays: later AI notes won't change it. Clear a box to let "
                                 "the AI write it again."),
    "memory_edit_by_hand": "{text} (written by hand)",
    "memory_edit_by_hand_mark": "Written by hand",
    "memory_edit_too_long_details": ("The {field} is {count} characters and the limit is {limit}. Shorten it, "
                                     "then press Save again."),
    "memory_edit_changed_details": ("This changed since you opened it, so nothing was saved. The saved text is "
                                    "next to yours. Press Save to keep yours."),
    "memory_edit_details_gone": ("This entry is no longer in the campaign memory, so nothing was saved. Copy "
                                 "your text if you need it, then close this window."),
    "memory_edit_entry_button": "Add an entry…",
    "memory_edit_entry_title": "Add an entry: {campaign}",
    "memory_edit_entry_intro": ("Add someone or something from before the recordings. The AI reads it when a "
                                "session mentions one of its names."),
    "memory_edit_entry_kind": "Kind",
    "memory_edit_entry_person": "Person (not a player character)",
    "memory_edit_entry_place": "Place",
    "memory_edit_entry_faction": "Faction",
    "memory_edit_entry_name": "Name",
    "memory_edit_entry_names": "Other names (optional)",
    "memory_edit_entry_summary": "Summary (optional)",
    "memory_edit_entry_names_hint": "Names used at the table, separated by commas.",
    "memory_edit_entry_check": "Choose a kind and type a name. You can change both later, and add facts next.",
    "memory_edit_entry_add": "Add",
    "memory_edit_too_long_entry": ("{field}: {count} characters, and the limit is {limit}. Shorten it, then "
                                   "press Add again."),
    "memory_edit_entry_names_field": "Other names",
    "memory_edit_exists": ('"{typed}" already belongs to {entry}. To write more about it, close this and open '
                           "that entry. If you mean something else, use a name that tells them apart."),
    "memory_edit_player_character": ('"{typed}" is a player character. To write about them, close this and press '
                                     "Backgrounds…. If you mean something else, use a name that tells them "
                                     "apart."),
    "memory_edit_players_needed": ("Couldn't read who plays whom, so nothing was added. Copy your text if you "
                                   'need it and close this. Then open Setup and choose "Add a campaign" with the '
                                   "same name to save the players again."),
    "memory_edit_rename_button": "Rename or delete…",
    "memory_edit_rename_tip": "Change the name or kind, or delete this entry",
    "memory_edit_rename_title": "Rename or delete: {name}",
    "memory_edit_rename_hint": ("The entry keeps its facts, links and quests. Notes already written keep the old "
                                "name."),
    "memory_edit_kind_person": "Person",
    "memory_edit_kind_item": "Item",
    "memory_edit_kind_thread": "Plot thread",
    "memory_edit_keep_old": "Keep the old name as another name",
    "memory_edit_keep_old_note": ('So notes that say "{old}" still find this entry. Untick it only if that name '
                                  "means something else."),
    "memory_edit_old_always": '"{old}" stays as another name, because it is the character\'s name in Setup.',
    "memory_edit_old_never": '"{old}" won\'t stay as another name, because something else has that name.',
    "memory_edit_kind_loses": "A change to {kind} also removes: {lost}.",
    "memory_edit_loses_alignment": "ally or enemy history",
    "memory_edit_loses_voice": "link to a saved voice",
    "memory_edit_entry_delete": "Delete…",
    "memory_edit_entry_delete_question": ('Delete "{name}"?\n\nFacts that go with it: {count}. The AI can\'t add it '
                                          "again under any of its names, and you can't undo this here.\n\nIf it is "
                                          "the same as another entry, keep it and merge the two instead: Review "
                                          "suggestions…, Merge two entries."),
    "memory_edit_entry_delete_yes": "Delete the entry",
    "memory_edit_rename_exists": ('"{typed}" already belongs to {entry}. If both are the same, give them the same '
                                  "kind, then close this and merge them: Review suggestions…, Merge two entries. "
                                  "If not, use a name that tells them apart."),
    "memory_edit_name_is_player": '"{typed}" is a player character, so only a person can have that name.',
    "memory_edit_player_kind": "This is a player character's entry, so it has to stay a person.",
    "memory_edit_player_delete": ("This is a player character's entry, so it can't be deleted. If they have left "
                                  "the campaign, close this and change who plays whom in Setup first."),
    "memory_edit_has_background": ("This entry has a background, which only a person can have. Close this and "
                                   "clear it in Backgrounds… first, then change the kind."),
    "memory_edit_changed_entry": ("This entry changed since you opened it, so nothing was saved. Close this "
                                  "window and open it again."),
    "memory_edit_changed_entry_delete": ("This entry changed since you were asked, so it wasn't deleted. Close "
                                         "this window to see what changed, or press Delete… again."),
    "memory_edit_rename_players_needed": ("Couldn't read who plays whom, so nothing was changed. Close this, then "
                                          'open Setup and choose "Add a campaign" with the same name to save the '
                                          "players again."),
}
