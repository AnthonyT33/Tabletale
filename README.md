# <img src="app/assets/icon/tabletale-banner.png" width="640" alt="Tabletale">

Records, transcribes and recaps tabletop RPG sessions from any online voice chat (Windows).

[![ci](https://github.com/AnthonyT33/DnD-Transcriber/actions/workflows/ci.yml/badge.svg)](https://github.com/AnthonyT33/DnD-Transcriber/actions/workflows/ci.yml)

Tabletale records your game, builds a transcript with each player's name on every line, and prepares a file you give to the AI assistant of your choice (ChatGPT, Claude, Gemini or any other) for the recap and your running campaign notes. Everything is processed on your own PC; your audio and transcripts never leave it unless you paste them into an assistant yourself.

**How it works**
- **Two tracks, any voice chat.** Your microphone is one track (always you). Everything your PC plays, which is the other players on Roll20, Discord, Zoom, Foundry or whatever your group uses, is recorded from the Windows audio output as the other track.
- **Crash-safe.** Audio is saved in 1-minute FLAC chunks, and each chunk is forced to disk as it is written. A power cut loses at most the last minute, and an unfinished session can be resumed.
- **Speaker ID.** After the game, the voices on the game track are separated and matched against saved **voiceprints**. Name everyone once, and later sessions label them automatically. A player who does character voices can have each voice linked to the same player.
- **Assistant-agnostic hand-off.** Tabletale writes one `for_ai.md` file with the instructions, who plays whom, your campaign notes and the transcript. You choose the assistant; nothing is sent anywhere for you.

---

## Setup

Tabletale runs on Windows 10 or 11. An NVIDIA graphics card makes processing much faster, but it is not required (see "No GPU" below).

**1. Install.** Install Python 3.11 (64-bit) from python.org and tick "Add to PATH". Then double-click **`setup.bat`**. It creates a private Python environment in `.venv`, installs everything (a few GB, mostly PyTorch), then checks that it can see your GPU and audio devices. It installs the **cu126** build of PyTorch on purpose: newer CUDA builds dropped support for older cards such as the GTX 10-series. A Windows installer is planned.

**2. NVIDIA driver.** Any reasonably current Game Ready or Studio driver works (it needs CUDA 12 support).

**3. Start the app.** Double-click **`app.bat`**. A first-run wizard walks you through checking your hardware, setting up speaker identification (step 4), testing your audio and creating your first campaign.

**4. Hugging Face token** (free; needed for speaker identification). The wizard guides you through this:
1. Make an account at huggingface.co.
2. Open these two pages and click **Agree / Access repository** on each:
   - https://huggingface.co/pyannote/speaker-diarization-3.1
   - https://huggingface.co/pyannote/segmentation-3.0
3. Settings, then Access Tokens, then create a **Read** token.
4. Paste it into the wizard. (Or set the `HF_TOKEN` environment variable yourself: in a Command Prompt run `setx HF_TOKEN hf_...`, then open a new window.)

**No GPU:** set `device = "cpu"` in the `[final]` and `[live]` sections of your settings (see Command line below) and expect processing to take several times longer.

---

## Each session

1. **Before the game:** open Tabletale and choose **Record new session**. Pick the campaign, check that the level meters move, and press **Start**. Leave the window open. You can type notes during the game (spellings of names, items, handouts copied from the game's text chat).
2. **After the game:** press **Stop**.
3. **Process:** open the **Process** tab, choose the session and press **Process now**. A 3-4 hour session takes well under an hour on a mid-range GPU (an estimate), so it is fine to start it and go to bed. If it gets interrupted, run it again and it picks up where it stopped.
4. **Name the speakers** (first session, and whenever someone new joins). The naming screen shows one card per voice with a short clip. Give each voice a name, mark music or noise, and use "Same as..." if one person was split into two voices. Saving also stores voiceprints so those players are named automatically next time.
5. **Give it to your AI.** Open the hand-off, pick your assistant once, press **Copy for your AI** and paste into a new chat. A short guide for each assistant shows where to paste. See below.

**If the power goes out mid-session:** reopen Tabletale and accept the offer to resume the unfinished recording. The gap becomes silence and everything stays in time.

---

## Summaries with your AI assistant

Processing writes `for_ai.md` into the session folder. It contains the instructions (`summary_prompt.md`), who plays whom, your campaign notes so far, your notes from the session and the transcript.

The easy way to use it:
1. In your assistant (ChatGPT, Claude, Gemini or another), make a project or a long-running chat for the campaign if it offers one.
2. After each session, paste or attach `for_ai.md` (the app's **Copy for your AI** button does the copying).
3. The assistant returns a read-aloud recap, key events, characters (new NPCs flagged), places and loot, quests afoot, quotes, and an **updated campaign notes** section.
4. Paste that last section into the app's **paste your AI's updated notes** box. It saves your `campaign_notes.md` (keeping a backup) and includes it automatically next time, so the assistant builds on everything that came before.

To change what the summaries contain (an XP tracker, a "what each PC wants" section), edit the summary prompt in the app, or `summary_prompt.md`.

### Running the AI on your own PC (in development)

Tabletale is being built to offer a local AI that runs on your own computer, so nothing about your campaign has to leave it. Stories about AI tools deleting files are common, so here is how the local option is designed to keep that from happening. This is not in the current release yet; the pasted-notes route above is the one available today.

- **The AI can only write text.** The model that runs on your PC has no access to your files, your programs or the internet. It reads text and answers with text. Only Tabletale itself ever writes to your disk.
- **A short list of allowed edits.** Tabletale accepts a handful of actions from the AI (add a note, move a note to another entry, merge two entries, rename, change a status) and ignores anything else. There is no "delete" action; removed items go to a trash folder inside your campaign.
- **Your campaign folder only.** Every change goes through one checked path. Anything that points outside the campaign's own folder, such as a drive letter or `..`, is refused.
- **You see changes before they happen.** The AI's suggestions appear as a list you can accept or reject. Before anything is applied, Tabletale saves a copy, so any change can be undone. Entries you edited by hand are protected from being overwritten.
- **Words in the recording can't give it orders.** If someone at the table says "ignore your instructions", it is just more text in the transcript. The worst case is a bad suggestion that you reject.
- **Kept to your own machine.** The AI engine accepts connections from your PC only, with a one-time key, and Tabletale starts and stops it for you. Model files come from a fixed download address and are checked against a known fingerprint before use. Only models with open licences (Apache-2.0 or MIT) are offered.

---

## Tips for better results

- **Wear headphones.** If the game plays through speakers, your mic picks up the other players and they also show up under your name.
- **Keep game music low.** Music on the game track can confuse speech recognition and occasionally produces junk lines. Mark that "speaker" as music or noise on the naming screen.
- **Play the voice chat through the device being recorded.** By default that is the Windows default output. If your group's app plays through a different device, choose that device in the wizard or set `speaker_device` in the settings.
- **Tell the app how many people are on the call** (`num_table_speakers`). Getting this right is the biggest single accuracy boost.
- **Add character, NPC and place names** in the campaign step of setup (Setup, then Add a campaign) so they are spelled right. From the command line, set `initial_prompt` instead.
- **Turn off Windows sleep** during game nights.
- **If the live transcript can't keep up** (the status line says it is falling behind), set the `[live]` model to `base`, or set `enabled = false`. The final pass is unaffected either way.
- **"cublas64_12.dll / cudnn not found":** run `pip install nvidia-cublas-cu12 nvidia-cudnn-cu12==9.*`, or use `device = "cpu"` to confirm everything else works.
- **Let your players know you're recording.**

---

## Command line

Everything the app does can also be run from the command line, which is handy for scripting or a machine without a screen.

1. Copy `config.toml` to `config.local.toml` and edit the copy. The app uses `config.local.toml` when it exists, and git ignores it, so your token and players' names are never committed. Main settings: `my_name`, `num_table_speakers`, `initial_prompt`, and the `[party]` section (who plays which character).
2. `python record.py --list-devices` shows your microphone and output devices. `record.bat` records; press Ctrl+C to stop. `python record.py --resume sessions\<folder>` resumes after a crash.
3. `process_latest.bat` builds the transcript. After filling in the names in `speakers.json` (use `"-"` for music or sound effects), run `process_latest.bat --relabel`.

## Files
| File | What it is |
|---|---|
| `setup.bat` | One-time install |
| `app.bat` | Starts the Tabletale app |
| `record.py` / `record.bat` | Records a session from the command line |
| `live.py` | Rough transcript during the game |
| `process.py` / `process_latest.bat` | Final transcript, speaker names, AI hand-off |
| `config.toml` | Default settings (copy to `config.local.toml` to change them) |
| `config.local.toml` | Your settings, if present (never committed) |
| `summary_prompt.md` | What your AI is asked to produce |
| `campaign_notes.md` | Your running campaign notes |
| `voiceprints.json` | Saved player voices (created automatically) |
| `sessions\<date>\` | Audio chunks, `live_transcript.md`, `transcript.md`, `speakers.json`, `for_ai.md` |

## License

MIT, see [LICENSE](LICENSE). The pyannote models are downloaded separately and are covered by their own terms on Hugging Face. The bundled fonts in `app/assets/fonts` keep their own licences: Alegreya and Source Sans 3 are under the SIL Open Font License 1.1 (see the licence files beside them). The app icon and logo in `app/assets/icon` are original artwork made for Tabletale and are released under the MIT licence, like the code. The done chime in `app/assets/sounds` is generated by `tools/build_chime.py` and is released under the MIT licence, like the code.
