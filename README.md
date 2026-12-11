# D&D Session Transcriber (Roll20 + Windows)

[![ci](https://github.com/AnthonyT33/DnD-Transcriber/actions/workflows/ci.yml/badge.svg)](https://github.com/AnthonyT33/DnD-Transcriber/actions/workflows/ci.yml)

Records your Roll20 sessions, writes a rough transcript while you play, then builds a proper transcript with each player's name, plus a file you hand to Claude for the recap and campaign notes.

**How it works**
- **Two tracks.** Your mic is recorded on one track (always you). Everything Chrome plays (the other players on Roll20 voice) is recorded from the Windows audio output on the other track.
- **Crash-safe.** Audio is saved in 1-minute FLAC chunks, and each chunk is forced to disk as it's written. A power cut loses at most the last minute. The live transcript is also flushed to disk line by line.
- **Speaker ID.** After the game, pyannote separates the voices on the game track, and each voice is matched against saved **voiceprints**. Name everyone once, and later sessions label them automatically.

---

## One-time setup

**1. Python 3.11 (64-bit)**
Install it from python.org and tick "Add to PATH".

**2. Install.** Double-click **`setup.bat`**. It creates a private Python environment in `.venv`, installs everything (a few GB, mostly PyTorch), then checks that it can see your GPU and audio devices.
It installs the **cu126** build of PyTorch on purpose: newer CUDA builds dropped support for 10-series cards like the 1060.

**3. NVIDIA driver.** Any reasonably current Game Ready or Studio driver works (it needs CUDA 12 support).

**4. Hugging Face token** (free; needed for speaker identification):
1. Make an account at huggingface.co.
2. Open these two pages and click **Agree / Access repository** on each:
   - https://huggingface.co/pyannote/speaker-diarization-3.1
   - https://huggingface.co/pyannote/segmentation-3.0
3. Settings → Access Tokens → create a **Read** token.
4. Set it as the `HF_TOKEN` environment variable (in a Command Prompt: `setx HF_TOKEN hf_...`, then open a new window), or paste it under `hf_token` in `config.local.toml` (step 5).

**5. Make your own settings file.** Copy `config.toml` to `config.local.toml` and edit the copy. The app uses `config.local.toml` when it exists, and git ignores it, so your token and your players' names are never committed.
- `my_name`: your name.
- `num_table_speakers`: how many *other* people are on the call. Getting this right is the biggest single accuracy boost.
- `initial_prompt`: add character, NPC and place names so Whisper spells them right.
- `[party]`: who plays which character.

**6. Test run.** Run `python record.py --list-devices` and check that your mic and headphones show up. Then do a 2-minute test: join a Roll20 game (or play a YouTube video of people talking), run `record.bat`, talk, press Ctrl+C, and run `process_latest.bat`.

---

## Each session

1. **Before the game:** double-click `record.bat`. Leave the window open; `live_transcript.md` in the session folder fills in as you play.
2. **After the game:** press **Ctrl+C** in that window.
3. **Build the transcript:** run `process_latest.bat`. On a 1060, a 3–4 hour session should take well under an hour (an estimate), so it's fine to start it and go to bed. If it gets interrupted, run it again and it picks up where it stopped.
4. **Name the speakers (first session, and whenever someone new joins).** Listen to the clips in `sessions\<date>\speakers\`, then open `speakers.json` and fill in each `"name"`:
   - Use `"-"` for a "speaker" that's really music or sound effects; its lines are dropped.
   - If one person got split into two speakers, give both the same name.
   - Then run `process_latest.bat --relabel`. This takes seconds, and it also saves voiceprints so next time those players are named automatically.
5. **Give it to Claude.** See below.

**If the power goes out mid-session:** run `python record.py --resume sessions\<that folder>`. The gap becomes silence and everything stays in time.

---

## Summaries with Claude

`process.py` writes `for_claude.md` into the session folder. It contains the instructions (`claude_prompt.md`), who plays whom, your campaign notes so far, and the transcript.

The easy way to use it:
1. In Claude, make a **Project** for the campaign.
2. Each week, start a chat in that project and attach `for_claude.md`.
3. Claude returns a read-aloud recap, key events, characters (NPCs flagged as new), places and loot, quests and hooks, quotes, and an **updated campaign notes** section.
4. Copy that last section into `campaign_notes.md` in this folder. Next week it gets included automatically, so Claude builds on everything that came before.

To change what the summaries contain (for example, an XP tracker or a "what each PC wants" section), edit `claude_prompt.md`.

---

## Tips for better results

- **Wear headphones.** If Roll20 plays through speakers, your mic picks up the other players and they also show up under your name.
- **Keep the Roll20 jukebox low.** Music on the game track can confuse speech recognition and occasionally produces junk lines. Mark that "speaker" as `"-"`.
- **Chrome must play through the device being recorded.** By default that's the Windows default output. If you route Chrome to a different device, set `speaker_device` in the config.
- **Turn off Windows sleep** during game nights.
- **If the live transcript can't keep up** (the status line says it's falling behind), set the `[live]` model to `base`, or set `enabled = false`. The final pass is unaffected either way.
- **"cublas64_12.dll / cudnn not found":** run `pip install nvidia-cublas-cu12 nvidia-cudnn-cu12==9.*`, or set `device = "cpu"` to confirm everything else works.
- **Let your players know you're recording.**

## Files
| File | What it is |
|---|---|
| `setup.bat` | One-time install |
| `record.py` / `record.bat` | Records a session |
| `live.py` | Rough transcript during the game |
| `process.py` / `process_latest.bat` | Final transcript, speaker names, Claude hand-off |
| `config.toml` | Default settings (copy to `config.local.toml` to change them) |
| `config.local.toml` | Your settings, if present (never committed) |
| `claude_prompt.md` | What Claude is asked to produce |
| `campaign_notes.md` | Your running campaign notes (paste Claude's update here) |
| `voiceprints.json` | Saved player voices (created automatically) |
| `sessions\<date>\` | Audio chunks, `live_transcript.md`, `transcript.md`, `speakers.json`, `for_claude.md` |

## License

MIT, see [LICENSE](LICENSE). The pyannote models are downloaded separately and are covered by their own terms on Hugging Face.
