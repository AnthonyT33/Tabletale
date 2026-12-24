import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

BLOCKED = ["soundfile", "scipy", "torch", "torchaudio", "faster_whisper", "ctranslate2",
           "pyannote", "pyaudiowpatch", "PySide6", "process", "record", "live", "common",
           "huggingface_hub", "requests", "keyring", "av"]
MODULES = ["session", "recorder", "timeline", "safe_globals", "config", "fileio", "levels",
           "settings", "devices", "recording", "hardware", "hf_token", "wizard", "processing", "engines",
           "model_download", "install", "campaign", "handoff_files", "memory_store", "memory_paste",
           "memory_ingest", "voices", "memory_voice", "memory_select", "memory_search", "legacy_name",
           "session_storage", "share_bundle", "importer", "update_check", "update_install", "memory_graph",
           "memory_map", "run_history", "ai_chunks", "ai_prompt", "ai_engine", "ai_pass", "ai_recap", "memory_paths",
           "memory_audit", "memory_audit_files", "ai_runner",
           "session_players",
           "setup_job", "setup_window", "ai_files", "ai_download", "game_master", "memory_backup", "memory_merge",
           "memory_edit", "memory_order", "memory_deleted"]
APP_MODULES = ["add_entry_vm", "paths", "messages", "viewmodel", "wizard_state", "wizard_jobs", "wizard_render",
               "wizard_vm", "wizard_audio", "wizard_campaign", "setup_menu", "process_job",
               "process_runner", "process_vm", "naming_files", "naming_characters", "naming_vm", "viewer_vm", "handoff_vm",
               "encyclopedia_pages", "encyclopedia_tabs", "encyclopedia_vm", "home_vm", "import_job", "import_vm",
               "storage_sizes", "reclaim_vm", "share_vm", "update_vm", "run_estimate",
               "players_box", "local_ai_vm", "notes_job", "notes_vm", "memory_review_vm",
               "backgrounds_vm", "facts_vm", "details_vm", "entry_vm"]


def probe(package, modules, blocked=BLOCKED):
    return (
        f"import sys\n"
        f"for m in {blocked!r}:\n"
        f"    sys.modules[m] = None\n"
        f"import importlib\n"
        f"for name in {modules!r}:\n"
        f"    importlib.import_module({package + '.'!r} + name)\n"
        f"print('imported')\n"
    )


def run(code):
    return subprocess.run([sys.executable, "-c", code], cwd=REPO_ROOT, capture_output=True,
                          text=True, encoding="utf-8")


def test_core_modules_import_without_audio_ml_or_script_modules():
    result = run(probe("core", MODULES, [*BLOCKED, "app"]))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "imported"


def test_app_logic_modules_import_without_the_gui_toolkit_or_the_audio_and_ml_stack():
    result = run(probe("app", APP_MODULES))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "imported"
