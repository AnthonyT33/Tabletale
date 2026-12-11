# D&D Session Transcriber: Plan for v1 (shareable Windows app)

## Where things stand

A working set of Python scripts, tested end to end on Windows 10 + GTX 1060 + Roll20 voice in Chrome:

| File | Role |
|---|---|
| `record.py` | Records mic + system audio (WASAPI loopback via PyAudioWPatch) as two tracks, 60 s 16 kHz FLAC chunks, fsync'd, atomic renames, wall-clock silence padding, `--resume` after crashes |
| `live.py` | Rough live transcript (faster-whisper `small`, int8) appended + fsync'd per chunk |
| `process.py` | Overnight pass: faster-whisper `large-v3-turbo` int8 → pyannote 3.3.2 diarization on the game track → word-level speaker assignment → voiceprint matching → `transcript.md/json`, speaker clips, `speakers.json`, `for_claude.md`. Each step is cached in `work/`, so it resumes after an interruption |
| `common.py` | Config, atomic writes, HF env setup, Whisper loader |
| `claude_prompt.md` | Summary instructions (recap, events, characters, places/loot, quests, quotes, updated campaign notes) |
| `config.toml`, `setup.bat`, `record.bat`, `process_latest.bat`, `README.md` | Current config, install script, launchers, docs |

Still to do: a full real-session test (next week). Record processing time, speaker accuracy, live-transcript backlog, and RAM use for a 3–4 h session, and feed the results into milestone 3.

## Goal

A Windows app a non-technical DM can install and use without a terminal, config files or Python knowledge:
**install → guided setup (with links) → Record → Stop → name the voices once → copy for Claude → paste notes back.**
Everything stays local except the one-time model downloads. Hugging Face/pyannote stays, with a wizard that walks the user through it.

## Hard-won gotchas (keep these pinned)

1. **PyTorch must be the cu126 build** for GTX 10-series (Pascal, sm_61). The cu128+ builds dropped Pascal. Newer cards can use newer builds. Tested: `torch==2.7.1` / `torchaudio==2.7.1` cu126.
2. **`huggingface_hub<1.0`.** 1.x removed `use_auth_token`, which pyannote 3.3.2 passes internally.
3. **PyTorch ≥ 2.6 `weights_only` loading.** pyannote checkpoints need `TorchVersion`, `pyannote.audio.core.task.{Specifications, Problem, Resolution}` allowlisted via `torch.serialization.add_safe_globals`. Implemented in `process._load_pipeline` (allowlists only `torch.*` / `pyannote.*`, retries on further unsupported globals). **Never** fall back to `weights_only=False`.
4. **`numpy<2`** for pyannote 3.3.x.
5. **Python 3.11 or 3.12 only.** numpy 1.26 has no 3.13 wheels.
6. **Hugging Face gating:** the user must accept terms on BOTH `pyannote/speaker-diarization-3.1` and `pyannote/segmentation-3.0` (the second is the one people miss). The form asks for company/website; "Personal" / "N/A" is fine. A **Read** token is needed: fine-grained tokens fail on gated repos unless the gated-repo option is ticked.
7. **WASAPI loopback delivers no callbacks during silence**, so the recorder pads with silence by wall clock to keep the tracks aligned. Keep this.
8. **Windows symlink warning** from `huggingface_hub`: set `HF_HUB_DISABLE_SYMLINKS_WARNING=1`.
9. **CTranslate2 needs cuBLAS 12 / cuDNN 9 DLLs**: importing torch first puts them on the DLL path. If torch is ever removed, ship `nvidia-cublas-cu12` + `nvidia-cudnn-cu12==9.*`.
10. Harmless warnings to suppress or ignore: pyannote TF32 `ReproducibilityWarning`, `std(): degrees of freedom <= 0`.
11. **Headphones required**, or the other players bleed into the mic track under the DM's name.
12. **Diarization over-splits** (music, one person → 2–4 "speakers") unless the speaker count is given. The wizard must ask how many players.

## Architecture decisions (proposed; confirm in the first session)

- **GUI: PySide6 (Qt).** Native-looking, solid threading and audio-meter widgets, and it plays clips with QtMultimedia. LGPL, so fine for a dynamically linked app. The alternative is pywebview + HTML if we want a web look; Tkinter is too limited for the naming screen.
- **Install: Inno Setup installer + bootstrapper**, not one frozen binary. The installer ships the app code and a pinned standalone Python 3.11 (python-build-standalone). On first run it uses **uv** with a lock file to install dependencies, choosing the torch build after GPU detection. This keeps the installer small (~100 MB), avoids PyInstaller + CUDA pain, and makes updates easy.
- **GPU detection:** run `nvidia-smi --query-gpu=name,compute_cap,memory.total`.
  - Pascal → cu126 torch, int8.
  - Turing+ → cu126 or cu128, `int8_float16`.
  - No NVIDIA → CPU torch; Whisper `medium` (or `small`) int8 on CPU for the overnight pass, live transcript off by default.
  - Under 4 GB VRAM → smaller final model.
- **Token storage: Windows Credential Manager via `keyring`**, never plaintext in config. Show the token as `hf_…last4`, with Remove and Replace options.
- **Data layout:**
  - `Documents\DnD Transcriber\<Campaign>\` containing `campaign.toml` (players, characters, speaker count, glossary), `campaign_notes.md`, `voiceprints.json`, `sessions\<date>\…`
  - Voiceprints, glossary and notes are **per campaign** (DMs run several).
  - App settings (devices, model choice) go in `%APPDATA%`.
- **Keep the pipeline code UI-free.** Refactor `record.py` / `process.py` into a `core/` package with callbacks for progress and levels. The GUI and a CLI both call it. Run processing in a subprocess so a CUDA crash can't take the UI down.

## Milestones

### M0: Repo foundation
- GitHub repo, MIT license (check: faster-whisper MIT, pyannote MIT, PyAudioWPatch MIT, PySide6 LGPL).
- Move scripts into `core/` (recorder, live, processor, naming, handoff) plus a thin CLI that matches today's behaviour.
- `pyproject.toml` + `uv.lock` with the pins above. A CPU-only lock for CI.
- Unit tests, ported from the ad-hoc checks already done:
  - TrackWriter gap padding and chunk offsets
  - assembling the timeline across a resume gap
  - `assign_words` (overlaps, gaps, nearest turn)
  - `group_words`
  - `match_voiceprints` (greedy unique assignment, threshold)
  - render / relabel / `"-"` speaker dropping
  - `for_claude.md` assembly
  - `_load_pipeline` allowlist regex
- GitHub Actions: lint, tests, and on tags, build the installer.

### M1: Recording window
- Campaign picker, then a big Start/Stop button, elapsed time, and **live level meters for mic and game**.
- Pre-flight check before recording starts: both tracks must show signal within ~10 s ("say something", "make sure Roll20 is playing").
- **Silence alarm:** a non-blocking banner plus a sound if a track is flat for 5 minutes while the other is active.
- Live transcript pane (optional, off on CPU-only machines). The status shows "N chunks behind".
- **Crash recovery:** write `ended: true` to the manifest on a clean stop. On launch, if the last session lacks it, offer to "Resume last session?"
- One-line consent reminder on Start ("Let your players know you're recording"), with "don't show again".

### M2: First-run setup wizard (the Hugging Face walkthrough)
Each step has an explanation, a button that opens the exact page, and a **Check** button with a specific error message:
1. **Welcome:** what the app does and that everything stays on this PC.
2. **Hardware:** GPU detection result in plain words ("NVIDIA GTX 1060 found: fast mode" / "No NVIDIA GPU: processing will run overnight on CPU"), then the dependency install with a progress bar.
3. **Hugging Face account:** [huggingface.co/join](https://huggingface.co/join).
4. **Accept the two model terms:** buttons for [speaker-diarization-3.1](https://huggingface.co/pyannote/speaker-diarization-3.1) and [segmentation-3.0](https://huggingface.co/pyannote/segmentation-3.0), with a screenshot of the form and the "Personal / N/A is fine" tip.
5. **Create a Read token:** [huggingface.co/settings/tokens](https://huggingface.co/settings/tokens), with a screenshot showing the **Read** tab (not Fine-grained). Check whether a pre-filled new-token URL works and use it if so.
6. **Paste the token → Verify.** Run `whoami()`, then `hf_hub_download(<repo>, "config.yaml")` for both repos, and map failures to plain messages:
   - "Token not recognised"
   - "Token OK, but you haven't accepted the terms on <model> (button)"
   - "This looks like a fine-grained token, make a Read one"
   - "No internet"

   Then download all models (Whisper live + final, pyannote) with a progress bar, so the first game night needs no downloads.
7. **Audio:** pick the mic and output from dropdowns (defaults preselected), test with meters, headphones tip.
8. **Campaign:** name, players (+ characters), number of players on the call, glossary of names for Whisper.

The wizard can be rerun from Settings, and each step can be done on its own (for example, replacing the token).

### M3: Processing + naming + Claude hand-off
- "Process now" button, with an "auto-process when I stop recording" setting. Progress bar per stage (mic, game, speakers). Resumes if interrupted. Optional "shut down PC when done".
- **Naming screen** (replaces editing `speakers.json`):
  - a card per detected voice with ▶ clip, talk time, and the auto-matched name with confidence
  - name dropdown from campaign players, plus "New…", "Music / noise", and "Same as…" (merge)
  - Save → re-render + update voiceprints, after a confirmation that lists which voiceprints will be saved
- **Transcript viewer** with search. Clicking a line plays the audio from that point; this is useful for fixing names.
- **Claude hand-off:**
  - "Copy for Claude" puts `for_claude.md` on the clipboard and shows a 3-step "paste into your Claude Project" guide.
  - A "Paste Claude's updated notes here" box saves `campaign_notes.md` and keeps the previous version as a backup.
  - Editable `claude_prompt.md` per campaign, with a "Reset to default" option.
  - The optional Claude API mode (user's own key, in keyring) comes after v1.
- Use the real-session test results to tune:
  - default chunk size
  - word-gap grouping
  - the `match_threshold` default
  - whether 4 h sessions need chunked or streamed diarization to keep RAM down (today the whole track loads into memory, ~1 GB float32 for 4 h)

### M4: Installer + release
- An Inno Setup script that installs per-user (no admin), with Start-menu and desktop shortcuts and a clean uninstall. Uninstall keeps the campaign data unless the user ticks a box.
- A GitHub Actions release workflow builds the installer and attaches it to a GitHub Release.
- Code signing: unsigned installers trigger SmartScreen. Document the "More info → Run anyway" step for now, and evaluate Azure Trusted Signing later.
- In-app "check for updates" (GitHub Releases API), notify only.

### M5: Beta with another DM
- Hand the installer to one non-technical DM and watch them install it, with no help beyond the wizard.
- Log every point where they got stuck, then fix and repeat.
- Add a "Copy diagnostics" button: versions, GPU, the last error, and no transcripts or audio.

## Privacy and safety
- Everything is processed locally. Only model downloads touch the network, plus Claude if the user chooses to paste or upload.
- Voiceprints are biometric-ish data: keep them per campaign, local only, with a "Delete voiceprints" button and an option to delete a single player's voiceprint.
- Keep the consent reminder and a short README section on telling players.
- Don't log transcript text to diagnostics.

## Open questions for Anthony
1. **GUI:** PySide6 (native look), or pywebview + HTML (web look, easier styling)?
2. **Live transcript:** core feature, or optional and off by default?
3. **Name/branding** for the repo and installer?
4. **Repo:** public open source now, or private until beta?
5. **Discord support** later? Per-user tracks would make speaker ID trivial for groups that use it.
