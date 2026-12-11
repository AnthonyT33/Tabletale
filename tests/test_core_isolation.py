import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

BLOCKED = ["soundfile", "scipy", "torch", "torchaudio", "faster_whisper", "ctranslate2",
           "pyannote", "pyaudiowpatch", "process", "record", "live", "common"]
MODULES = ["session", "recorder", "timeline", "safe_globals", "config", "fileio"]

PROBE = (
    f"import sys\n"
    f"for m in {BLOCKED!r}:\n"
    f"    sys.modules[m] = None\n"
    f"import importlib\n"
    f"for name in {MODULES!r}:\n"
    f"    importlib.import_module('core.' + name)\n"
    f"print('imported')\n"
)


def test_core_modules_import_without_audio_ml_or_script_modules():
    result = subprocess.run([sys.executable, "-c", PROBE], cwd=REPO_ROOT, capture_output=True,
                            text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "imported"
