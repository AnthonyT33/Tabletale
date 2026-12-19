import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
GOLDEN = Path(__file__).resolve().parent / "fixtures" / "cli_parity"
SESSION_NAME = "2026-03-14_1900"
MIC = "__mic__"

CONFIG = """\
[session]
my_name = "Quinn"

[final]
hf_token = ""

[party]
"Quinn" = "Dungeon Master"
"Dave" = "Thorin Ironfoot, dwarf fighter"
"""
PROMPT = "You are the scribe – summarise the session.\n\nBe brief.\n\n"
NOTES = "  The party reached Zo\u00eb's bridge.\n"
SESSION_NOTES = "Thorin's axe is Grudgebearer.\nNPC: Zo\u00eb\n"

LABELS = ["SPEAKER_00", "SPEAKER_01", "SPEAKER_02"]
CENTROIDS = np.array([[3, 4, 0], [1, 2, 2], [0, 3, 4]], np.float32)
TURNS = [
    [5.0, 35.0, "SPEAKER_01"], [43.2, 44.2, "SPEAKER_01"], [200.0, 290.0, "SPEAKER_01"],
    [40.0, 43.0, "SPEAKER_00"], [44.3, 50.0, "SPEAKER_00"], [64.0, 84.0, "SPEAKER_00"],
    [120.0, 140.0, "SPEAKER_00"],
    [90.0, 120.0, "SPEAKER_02"], [150.0, 190.0, "SPEAKER_02"],
]
MIC_SEGMENTS = [
    {"start": 0.2, "end": 3.5, "speaker": MIC, "text": "Welcome back, everyone."},
    {"start": 36.0, "end": 39.0, "speaker": MIC, "text": "Dave, what do you do?"},
    {"start": 66.0, "end": 68.0, "speaker": MIC, "text": "Roll for initiative – quickly."},
]
WORDS = [
    (1.0, 1.3, " Hey"),
    (6.0, 6.3, " Okay"), (6.4, 7.0, " everyone."),
    (41.0, 41.1, " I"), (41.2, 41.6, " draw"), (42.2, 42.6, " my"),
    (43.4, 43.8, " cough"),
    (44.5, 45.0, " axe,"),
    (65.0, 65.2, " and"), (65.3, 65.9, " charge!"),
    (91.0, 91.4, " Wait,"), (91.5, 91.9, " what's"), (92.0, 92.3, " that"),
    (92.4, 93.0, " noise?"), (93.2, 93.8, " Zoë's"),
    (121.0, 121.3, " Hold"), (121.4, 121.5, " the"), (121.6, 122.0, " door."),
    (151.0, 151.1, " I"), (151.2, 151.6, " cast"), (151.7, 152.3, " light."),
    (201.0, 201.4, " Moving"), (201.5, 201.9, " on."),
]
SEED_VOICEPRINTS = {"Dave": {"embedding": [1, 0, 0], "count": 1}}
CHOSEN_SPEAKERS = {
    "SPEAKER_00": {"name": "Dave", "placeholder": "Speaker 3", "talk_minutes": 0.8,
                   "sample_clip": "speakers/SPEAKER_00.flac", "matched_voiceprint": None,
                   "saved_voiceprint": False},
    "SPEAKER_01": {"name": "-", "placeholder": "Speaker 1", "talk_minutes": 2.0,
                   "sample_clip": "speakers/SPEAKER_01.flac", "matched_voiceprint": None,
                   "saved_voiceprint": False},
    "SPEAKER_02": {"name": "", "placeholder": "Speaker 2", "talk_minutes": 1.2,
                   "sample_clip": "speakers/SPEAKER_02.flac", "matched_voiceprint": None,
                   "saved_voiceprint": False},
}


def _write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


DEFAULT_STUBS = ("soundfile", "torch", "faster_whisper", "pyannote")


def make_app(app_dir, stubs=DEFAULT_STUBS):
    app_dir.mkdir(parents=True, exist_ok=True)
    for name in ("process.py", "common.py", "record.py", "live.py"):
        shutil.copy(REPO_ROOT / name, app_dir / name)
    if (REPO_ROOT / "core").is_dir():
        shutil.copytree(REPO_ROOT / "core", app_dir / "core",
                        ignore=shutil.ignore_patterns("__pycache__"))
    for module in stubs:
        (app_dir / f"{module}.py").write_text(
            f"raise ImportError('{module} is not available in this test')\n", encoding="utf-8")
    (app_dir / "config.toml").write_text(CONFIG, encoding="utf-8")
    (app_dir / "summary_prompt.md").write_text(PROMPT, encoding="utf-8")
    (app_dir / "campaign_notes.md").write_text(NOTES, encoding="utf-8")
    return app_dir


def make_session(app_dir):
    session = app_dir / "sessions" / SESSION_NAME
    work = session / "work"
    work.mkdir(parents=True)
    _write_json(session / "manifest.json", {"chunks": {"mic": [], "table": []}})
    _write_json(work / "mic_segments.json", MIC_SEGMENTS)
    _write_json(work / "table_words.json",
                [{"start": s, "end": e, "word": w} for s, e, w in WORDS])
    _write_json(work / "diarization.json", {"turns": TURNS, "labels": LABELS})
    np.save(work / "embeddings.npy", CENTROIDS)
    _write_json(app_dir / "voiceprints.json", SEED_VOICEPRINTS)
    return session


def run_python(argv, cwd, drop_env=(), **extra_env):
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH" and k not in drop_env}
    env.update(PYTHONIOENCODING="utf-8", COLUMNS="80", PYTHONUTF8="0", LC_ALL="C",
               PYTHONCOERCECLOCALE="0", PYTHONDONTWRITEBYTECODE="1", **extra_env)
    return subprocess.run([sys.executable, *argv], cwd=cwd, env=env,
                          capture_output=True, text=True, encoding="utf-8")


def run_script(app_dir, script, *args):
    return run_python([script, *args], app_dir)


def run_process(app_dir, *args):
    return run_script(app_dir, "process.py", *args)


def normalise_stdout(stdout, session):
    return stdout.replace(str(session.resolve()), "<SESSION>").replace("<SESSION>\\", "<SESSION>/")


def read(path):
    return path.read_text(encoding="utf-8")


def assert_outputs_match(golden_dir, session, app_dir, result, files):
    assert result.returncode == 0, result.stderr
    assert normalise_stdout(result.stdout, session) == read(golden_dir / "stdout.txt")
    for name, location in files:
        assert read(location) == read(golden_dir / name), name


def test_relabel_run_reproduces_recorded_outputs_and_updates_voiceprints(tmp_path):
    app = make_app(tmp_path / "app")
    session = make_session(app)
    _write_json(session / "speakers.json", CHOSEN_SPEAKERS)
    (session / "session_notes.md").write_text(SESSION_NOTES, encoding="utf-8")
    result = run_process(app, str(session), "--relabel")
    assert_outputs_match(GOLDEN / "relabel", session, app, result, [
        ("transcript.md", session / "transcript.md"),
        ("transcript.json", session / "transcript.json"),
        ("for_ai.md", session / "for_ai.md"),
        ("speakers.json", session / "speakers.json"),
        ("voiceprints.golden.json", app / "voiceprints.json"),
    ])


def test_cached_plain_run_auto_names_with_default_threshold_and_leaves_voiceprints_alone(tmp_path):
    app = make_app(tmp_path / "app")
    session = make_session(app)
    seed_bytes = (app / "voiceprints.json").read_bytes()
    result = run_process(app, str(session))
    assert_outputs_match(GOLDEN / "cached", session, app, result, [
        ("transcript.md", session / "transcript.md"),
        ("transcript.json", session / "transcript.json"),
        ("for_ai.md", session / "for_ai.md"),
        ("speakers.json", session / "speakers.json"),
    ])
    assert (app / "voiceprints.json").read_bytes() == seed_bytes


def test_help_text_is_unchanged(tmp_path):
    app = make_app(tmp_path / "app")
    result = run_process(app, "--help")
    assert result.returncode == 0, result.stderr
    assert result.stdout == read(GOLDEN / "help.txt")


RECORD_STUBS = ("soundfile", "scipy", "pyaudiowpatch")
RECORD_CONFIG = """\
[session]
output_dir = "sessions"
chunk_seconds = 60
my_name = "Quinn"
table_label = "Table"

[live]
enabled = false
"""


def test_record_help_text_is_unchanged_and_needs_no_audio_libraries(tmp_path):
    app = make_app(tmp_path / "app", stubs=RECORD_STUBS)
    result = run_script(app, "record.py", "--help")
    assert result.returncode == 0, result.stderr
    assert result.stdout == read(GOLDEN / "record" / "help.txt")


def test_record_with_broken_audio_install_fails_before_any_session_folder_exists(tmp_path):
    app = make_app(tmp_path / "app", stubs=("soundfile", "scipy"))
    (app / "pyaudiowpatch.py").write_text("", encoding="utf-8")
    (app / "config.toml").write_text(RECORD_CONFIG, encoding="utf-8")
    result = run_script(app, "record.py")
    assert result.returncode != 0
    assert "is not available in this test" in result.stderr
    assert "Recording to" not in result.stdout
    assert not (app / "sessions").exists()


CONFIG_PROBE = (
    "import json, os, sys\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "import common\n"
    "cfg = common.load_config()\n"
    "print(json.dumps([cfg['session']['my_name'], os.environ.get('HF_TOKEN')]))\n"
)


def test_local_config_wins_over_default_whatever_the_working_directory_and_exports_token(tmp_path):
    app = make_app(tmp_path / "app")
    (app / "config.local.toml").write_text(
        '[session]\nmy_name = "Rowan"\n\n[final]\nhf_token = "not-a-real-token"\n',
        encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    fresh = run_python(["-c", CONFIG_PROBE, str(app)], elsewhere, drop_env=("HF_TOKEN",))
    preset = run_python(["-c", CONFIG_PROBE, str(app)], elsewhere, HF_TOKEN="from-env")
    assert fresh.returncode == 0, fresh.stderr
    assert json.loads(fresh.stdout) == ["Rowan", "not-a-real-token"]
    assert preset.returncode == 0, preset.stderr
    assert json.loads(preset.stdout) == ["Rowan", "from-env"]
