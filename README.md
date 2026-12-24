# <img src="app/assets/icon/tabletale-banner.png" width="640" alt="Tabletale">

Records, transcribes and recaps tabletop RPG sessions from any online voice chat (Windows).

[![ci](https://github.com/AnthonyT33/Tabletale/actions/workflows/ci.yml/badge.svg)](https://github.com/AnthonyT33/Tabletale/actions/workflows/ci.yml)

Tabletale records your game, builds a transcript with each player's name on every line, and prepares a file you give to the AI assistant of your choice (ChatGPT, Claude, Gemini or any other) for the recap and your running campaign notes. Everything is processed on your own PC; your audio and transcripts never leave it unless you paste them into an assistant yourself.

![The Tabletale home screen with a campaign open](docs/screenshots/home.png)

## Install

Tabletale runs on Windows 10 or 11. An NVIDIA graphics card makes processing much faster, but it is not required.

**Option 1: the installer (recommended).**
1. Download `Tabletale-Setup-<version>.exe` from the [latest release](https://github.com/AnthonyT33/Tabletale/releases/latest).
2. Run it. Windows may say it does not recognise the publisher, because the installer is not code-signed yet: choose **More info**, then **Run anyway**. It offers a desktop shortcut, ticked by default.
3. Start Tabletale. On first start a setup window installs the rest (a few GB, mostly the speech models' runtime) and shows its progress; it does not need Python or anything else installed first.

![The first-run setup window](docs/screenshots/setup-window.png)

**Option 2: install from source.** Install Python 3.11 (64-bit) from python.org and tick "Add to PATH", download or clone this repository, then double-click **`setup.bat`**. It creates a private Python environment in `.venv` and installs everything. Start the app with **`app.bat`**.

**Updates.** The installed app asks GitHub for the latest release when it starts and offers to install a newer one. The request sends nothing about you or your games. To turn it off, untick **Check for updates when Tabletale starts** in the Setup menu; **Check for updates** in the same menu checks whenever you like. A copy installed from source does not update itself.

Either way, a first-run wizard then checks your hardware, sets up speaker identification, tests your audio and creates your first campaign.

**Speaker identification needs a free Hugging Face token.** The wizard guides you:
1. Make an account at huggingface.co.
2. Open these two pages and click **Agree / Access repository** on each:
   - https://huggingface.co/pyannote/speaker-diarization-3.1
   - https://huggingface.co/pyannote/segmentation-3.0
3. Settings, then Access Tokens, then create a **Read** token.
4. Paste it into the wizard.

No NVIDIA GPU? Processing runs on the CPU and takes several times longer (see Technical notes).

## How it works

- **Two tracks, any voice chat.** Your microphone is one track (always you). Everything your PC plays, which is the other players on Roll20, Discord, Zoom, Foundry or whatever your group uses, is recorded from the Windows audio output as the other track.
- **Crash-safe.** Audio is saved in 1-minute chunks, each forced to disk as it is written. A power cut loses at most the last minute, and an unfinished session can be resumed.
- **Speaker ID.** After the game, the voices on the game track are separated and matched against saved voiceprints. Name everyone once, and later sessions label them automatically. A player who does character voices can have each voice linked to the same player.
- **Assistant-agnostic hand-off.** Tabletale writes one `for_ai.md` file with the instructions, who plays whom, your campaign notes and the transcript. You choose the assistant; nothing is sent anywhere for you.

## Each session

**1. Record.** Choose **Record new session**, pick the campaign, check that the level meters move, and press **Start**. Leave the window open. You can type notes during the game (spellings of names, items, handouts). Press **Stop** when you finish.

![The recording window](docs/screenshots/recording.png)

**2. Process.** Open the **Process** tab, choose the session and press **Process now**. A 3-4 hour session takes well under an hour on a mid-range GPU (an estimate), so it is fine to start it and go to bed. If it is interrupted, run it again and it picks up where it stopped.

![The Process tab](docs/screenshots/process.png)

**3. Name the speakers** (first session, and whenever someone new joins). The naming screen shows one card per voice with a short clip. Give each voice a name, mark music or noise, and use "Same as..." if one person was split into two voices. Saving also stores voiceprints so those players are named automatically next time.

![Naming the speakers](docs/screenshots/naming.png)

**4. Give it to your AI.** Open the hand-off, pick your assistant once, press **Copy for your AI** and paste into a new chat. A short guide for each assistant shows where to paste.

![The hand-off dialog](docs/screenshots/handoff.png)

The assistant returns a read-aloud recap, key events, characters (new NPCs flagged), places and loot, quests afoot, quotes, and an **updated campaign notes** section. Paste that last section into the app's **paste your AI's updated notes** box: it saves your campaign notes (keeping a backup) and includes them automatically next time, so the assistant builds on everything before. To change what the summaries contain (an XP tracker, a "what each PC wants" section), edit the summary prompt in the app.

Your campaign grows into a browsable encyclopedia of people, places, items and quests:

![The Campaign tab](docs/screenshots/campaign.png)

**If the power goes out mid-session:** reopen Tabletale and accept the offer to resume the unfinished recording. The gap becomes silence and everything stays in time.

## Tips for better results

- **Wear headphones.** If the game plays through speakers, your mic picks up the other players and they also show up under your name.
- **Keep game music low.** Music on the game track can confuse speech recognition and occasionally produces junk lines. Mark that "speaker" as music or noise on the naming screen.
- **Play the voice chat through the device being recorded.** By default that is the Windows default output. If your group's app plays through a different device, choose it in the wizard.
- **Tell the app how many people are on the call.** Getting this right is the biggest single accuracy boost.
- **Add character, NPC and place names** in the campaign step of setup so they are spelled right.
- **Turn off Windows sleep** during game nights.
- **Let your players know you're recording.**

---

## Technical notes

### Settings, GPU and CPU

Copy `config.toml` to `config.local.toml` and edit the copy; the app uses it when it exists, and git ignores it, so your token and players' names are never committed. Main settings: `my_name`, `num_table_speakers`, `initial_prompt`, the `[party]` section (who plays which character), and `speaker_device`. Without a GPU, set `device = "cpu"` in the `[final]` and `[live]` sections. If the live transcript cannot keep up, set the `[live]` model to `base` or `enabled = false`; the final pass is unaffected. Torch is installed as the **cu126** build on purpose: newer CUDA builds dropped support for older cards such as the GTX 10-series. For "cublas64_12.dll / cudnn not found", run `pip install nvidia-cublas-cu12 nvidia-cudnn-cu12==9.*`, or use `device = "cpu"` to confirm everything else works. The Hugging Face token can also be set with the `HF_TOKEN` environment variable (`setx HF_TOKEN hf_...`, then open a new window).

### Command line

Everything the app does can also be run from the command line. `python record.py --list-devices` shows your devices; `record.bat` records (Ctrl+C stops; `python record.py --resume sessions\<folder>` resumes after a crash). `process_latest.bat` builds the transcript; after filling in the names in `speakers.json` (use `"-"` for music or sound effects), run `process_latest.bat --relabel`.

| File | What it is |
|---|---|
| `setup.bat` / `app.bat` | One-time install from source / start the app |
| `record.py`, `live.py`, `process.py` | Record, rough live transcript, final transcript and hand-off |
| `config.toml`, `config.local.toml` | Default settings, and yours (never committed) |
| `summary_prompt.md`, `campaign_notes.md` | What your AI is asked to produce, and your running notes |
| `voiceprints.json` | Saved player voices (created automatically) |
| `sessions\<date>\` | Audio chunks, transcripts, `speakers.json`, `for_ai.md` |

### Running the AI on your own PC

Tabletale can build a session's campaign notes with an AI that runs on your own computer, so nothing about your campaign has to leave it. The pasted-notes route above still works.

**Download it first.** On Windows, open **Setup** and choose **Local AI**. It checks your PC and, if it can run the AI, downloads the engine and a model:

- An NVIDIA graphics card with 8 GB or more of memory: Qwen3-8B (4.7 GB, recommended) or Qwen3-4B (2.3 GB), plus a 750 MB engine. Allow about 7.4 GB or 5.1 GB of free space.
- A smaller NVIDIA graphics card (about 4 GB or more): Qwen3-4B plus the same engine.
- No suitable graphics card, but a processor with 4 cores and about 8 GB of memory: Qwen3-4B plus a much smaller engine, about 3.1 GB of free space in all.

The files are stored in `%LOCALAPPDATA%\Tabletale\local-ai`, and uninstalling Tabletale removes them. An interrupted download carries on where it stopped.

**Build the notes.** After processing a session and naming the speakers, press **AI notes** on the Process tab, say who the game master was and press **Start**. The session's summary, people, places, factions, items, facts and quests appear on the Campaign tab. It takes from about ten minutes on a graphics card to several hours without one, and you can't record while it runs. If you cancel or it fails, press **AI notes** again to carry on from the finished parts. A session's notes can be built once.

**Any order.** You can process sessions in any order, including one you skipped weeks ago. Saving an older session's notes, built on your PC or pasted back, adds what is new in it but leaves alone what a later session already said: the status, summary and current alignment of an entry, and where a quest stands. A session's date is the one its folder name starts with, or its recorded start time if the name has no date. One exception: the campaign notes text in a reply from your own AI still replaces the previous text, so for an older session **AI notes** is the safer route.

**Going back.** Just before the notes are saved, Tabletale copies the campaign's `memory` folder into `memory_backups` in the campaign folder, in a folder named after the date, time and session. To undo, close Tabletale and replace `memory` with that copy. If one session has several copies, use the oldest one from that attempt. (The first notes of a new campaign have nothing to copy: delete `memory` instead.)

- **The AI can only write text.** The model that runs on your PC has no access to your files, your programs or the internet. It reads text and answers with text. Only Tabletale itself ever writes to your disk.
- **No deleting by the AI.** Its answers can add entries and facts and update existing ones. It has no "delete" action.
- **Your campaign folder only.** The AI never chooses a file or folder. Tabletale makes every file name itself, inside the campaign's `memory` folder.
- **Words in the recording can't give it orders.** If someone at the table says "ignore your instructions", it is just more text in the transcript. The worst case is a wrong note.
- **Kept to your own machine.** The AI engine accepts connections from your PC only, with a one-time key, and Tabletale starts and stops it for you. Model files come from a fixed download address and are checked against a known fingerprint before use. Only models with open licences (Apache-2.0 or MIT) are offered.

**Review suggestions.** On the Campaign tab, **Review suggestions…** lists what looks wrong in the notes, such as two entries that may be the same person. Select one to see what is behind it. For a likely duplicate you can merge the two, or say they are not the same; anything else can only be dismissed. Dismissed suggestions stay hidden.

**Merge two entries.** If one person, place or thing is stored twice under names that look nothing alike, open the **Merge two entries** tab there, pick both and choose which name stays. The facts, connections and quests move to that entry, and the other name is kept as another name, so later sessions find the right one. The second entry's file is removed.

Before each merge, Tabletale copies the `memory` folder into `memory_backups` in the campaign folder, in a folder whose name ends in `-merge`. There is no undo button: to go back, close Tabletale and replace `memory` with that copy. If a merge stops partway, merge the same two entries again to finish it.

**Character backgrounds.** On the Campaign tab, **Backgrounds…** holds a short text for each player character: who they are and what happened before the recordings. You can type or paste it before any session has been processed. The AI reads every background each time it writes notes, whether it runs on your PC or you copy the session to your own AI, even when nobody says the character's name that session. It is told to use it for understanding the session and to keep it out of anything meant for the players unless the session revealed it. If the backgrounds are very long, the AI is shown the longest ones shortened.

**Add an entry.** On the Campaign tab, **Add an entry…** adds a person, place or faction by hand, such as someone from before the first recording. You can do this before any session has been processed. Choose the kind and type a name; other names and a short summary are optional. The AI is shown an entry when a session mentions one of its names, so put in other names what people call it at the table ("Voss" for "Baron Aldric Voss"). A name that is already taken, by another entry or a player character, is refused: open that entry instead (for a player character, use **Backgrounds…**), or use a name that tells them apart. A summary you type counts as written by hand.

**Rename or delete.** Open an entry and press **Rename or delete…** to correct a name or a kind, or to remove the entry. Items and plot threads can be changed this way too; quests and sessions can't.

- **Renaming.** The old name stays as another name, so notes and older sessions that use it still find the entry. Untick **Keep the old name as another name** if it means something else. A name another entry already has is refused. Text that is already written (facts, summaries, quests) keeps the old name.
- **Changing the kind.** The entry keeps its facts, links and quests, and later AI notes can't change the kind back. What the new kind can't have is removed, and the window says what before you save.
- **Deleting.** **Delete…** asks first. The entry disappears everywhere, and AI notes and pasted replies, from any session, can't add it again under any of its names. A fact that only it knew about becomes known to the Dungeon Master only. To use one of those names again, add it with **Add an entry…** (or rename another entry to it). The entry's file stays in `memory/entities`; to bring the entry back, close Tabletale and remove the line `deleted = true` from that file. If the entry is a duplicate of another, merge the two instead (give them the same kind first).
- **Player characters.** Their entry can be renamed, but it has to stay a person and can't be deleted. The name in your settings stays as another name. If a character has left the campaign, change who plays whom in Setup first.

**Edit facts.** Open an entry and press **Edit facts…** to add, change or delete its facts and say who knows each one. Facts you write or change are marked "written by hand", and later AI notes can't change them back. A sentence you delete or reword won't be added to that entry again, but the AI can still note the same thing in other words, which you can delete too. The AI is shown at most the latest five you wrote for each entry that comes up in a session, and fewer if there are many.

**Edit the summary.** Open an entry and press **Edit summary…** to change its status and summary. What you write is marked "written by hand" and stays until you change it: neither AI notes nor a pasted reply overwrites it. Empty a box and save to let the AI write it again, the next time a session says something about it.

Before the first change you make each day with **Add an entry…**, **Backgrounds…**, **Rename or delete…**, **Edit facts…** or **Edit summary…**, Tabletale copies the `memory` folder into `memory_backups` in the campaign folder, in a folder whose name ends in `-edit`. To go back, close Tabletale and replace `memory` with that copy. This also removes anything saved after the copy was made, including notes from later sessions.

## License

MIT, see [LICENSE](LICENSE). The pyannote models are downloaded separately and are covered by their own terms on Hugging Face. The bundled fonts in `app/assets/fonts` keep their own licences: Alegreya and Source Sans 3 are under the SIL Open Font License 1.1 (see the licence files beside them). The app icon and logo in `app/assets/icon` are original artwork made for Tabletale and are released under the MIT licence, like the code. The done chime in `app/assets/sounds` is generated by `tools/build_chime.py` and is released under the MIT licence, like the code.
