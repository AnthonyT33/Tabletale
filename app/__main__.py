"""Starts the recording window: python -m app."""
import os
import sys
import tempfile
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox

from app.encyclopedia_vm import EncyclopediaViewModel
from app.handoff_dialog import copy_to_clipboard
from app.handoff_vm import HandoffViewModel, load_guides
from app.home_vm import HomeViewModel
from app.import_vm import ImportViewModel
from app.messages import MESSAGES
from app.naming_vm import NamingViewModel
from app.paths import APP_NAME, project_root, startup_paths
from app.process_runner import IMPORT_CHILD, ProcessRunner, parse_import_event
from app.process_vm import ProcessViewModel
from app.reclaim_vm import ReclaimViewModel
from app.resplit_vm import ResplitViewModel
from app.share_vm import ShareViewModel
from app.setup_menu import run_setup
from app.storage_sizes import SessionSizes
from app.theme_qt import apply_app_icon, apply_theme
from app.update_vm import UpdateViewModel
from app.viewer_dialog import play_clip
from app.viewer_vm import TranscriptViewModel
from app.viewmodel import RecordingViewModel
from app.window import RecordingWindow
from app.wizard_vm import WizardDeps, WizardViewModel, data_root_for, needs_wizard
from app.wizard_window import WizardDialog
from core.devices import PyAudioSource, enumerate_devices
from core.engines import Engines
from core.hardware import probe_gpu
from core.hf_token import HubClient, KeyringStore
from core.importer import AvDecoder
from core.install import UvInstaller
from core.model_download import ModelFetcher
from core.playback import ClipPlayer
from core.recorder import FlacEncoder
from core.recording import RecordingSession
from core.settings import load_settings
from core.update_check import UrllibClient
from core.update_install import DOWNLOAD_DIR_NAME, hold_app_mutex, launch_detached


def _run_wizard(default_root, settings_dir, store, mode="first_run", step=None):
    executor = ThreadPoolExecutor(max_workers=1)
    deps = WizardDeps(open_url=webbrowser.open, submit=executor.submit, env=os.environ,
                      probe_gpu=probe_gpu, cpu_count=os.cpu_count, probe_ram_mb=lambda: None,
                      store=store, hub=HubClient(), fetcher=ModelFetcher(), installer=UvInstaller(),
                      list_devices=enumerate_devices, make_source=PyAudioSource)
    vm = WizardViewModel(settings_dir, default_root, deps, mode, step)
    try:
        WizardDialog(vm).exec()
        return vm.saved_campaign
    finally:
        vm.close()
        executor.shutdown(wait=False, cancel_futures=True)


def _make_naming(session_dir, campaign_dir, on_saved, on_split):
    return NamingViewModel(session_dir, campaign_dir, on_saved=on_saved, player=ClipPlayer(), on_split=on_split)


def _storage_wiring(worker, home):
    """The size cache and the Free up space and Share factories; all three run their jobs on `worker`."""
    return {"sizes": SessionSizes(worker.submit),
            "make_reclaim": lambda session_dir, on_done: ReclaimViewModel(
                session_dir, submit=worker.submit, on_done=on_done),
            "make_share": lambda session_dir: ShareViewModel(
                session_dir, submit=worker.submit, default_dir=home / "Documents")}


def _update_wiring(settings_dir):
    """The startup update prompt's view-model; its check and download run on their own worker."""
    return UpdateViewModel(settings_dir, project_root(), UrllibClient(), ThreadPoolExecutor(max_workers=1).submit,
                           Path(tempfile.gettempdir()) / DOWNLOAD_DIR_NAME, launch_detached, sys.platform)


def main():
    hold_app_mutex()
    qt = QApplication(sys.argv)
    apply_theme(qt)
    apply_app_icon(qt)
    try:
        encoder = FlacEncoder()
    except (ImportError, OSError):
        QMessageBox.critical(None, APP_NAME, MESSAGES["encoder_missing"])
        return 1
    default_root, settings_dir = startup_paths(os.environ, Path.home())
    store = KeyringStore()
    if needs_wizard(settings_dir, store):
        _run_wizard(default_root, settings_dir, store)
    data_root = data_root_for(settings_dir, default_root)

    def make_session(campaign_dir):
        saved = load_settings(settings_dir)
        source = PyAudioSource(saved["mic_device"], saved["speaker_device"])
        return RecordingSession(campaign_dir, source=source, encoder=encoder)

    vm = RecordingViewModel(data_root, settings_dir, make_session, blocked=lambda: process_vm.running())

    engines = Engines()

    def make_viewer(session_dir):
        return TranscriptViewModel(session_dir, play_clip=play_clip, read_range=engines.read_audio_range,
                                   write_clip=engines.write_clip)

    guides = load_guides(Path(__file__).with_name("paste_guides.toml"))

    def make_handoff(session_dir, campaign_dir):
        vm.sync_notes(session_dir)
        return HandoffViewModel(session_dir, campaign_dir, app_dir=project_root(), settings_dir=settings_dir,
                                guides=guides, copy_text=copy_to_clipboard, now=datetime.now,
                                on_notes_saved=vm.sync_notes)

    import_worker = ThreadPoolExecutor(max_workers=1)
    decoder = []

    def import_duration(path):
        if not decoder:
            decoder.append(AvDecoder())
        return decoder[0].duration(path)

    def make_import(campaign_dir, on_imported):
        return ImportViewModel(campaign_dir, lambda: ProcessRunner(IMPORT_CHILD, parse=parse_import_event),
                               on_imported, duration=import_duration, submit=import_worker.submit)

    storage_worker = ThreadPoolExecutor(max_workers=1)
    process_vm = ProcessViewModel(settings_dir, ProcessRunner, vm.campaign_dir, vm.is_recording, _make_naming,
                                  make_viewer, make_handoff, on_finished=vm.session_finished,
                                  make_import=make_import, make_resplit=ResplitViewModel, chime=ClipPlayer(),
                                  **_storage_wiring(storage_worker, Path.home()))

    def launch(mode, step):
        return _run_wizard(default_root, settings_dir, store, mode, step)

    window = RecordingWindow(vm, run_setup=lambda mode, step: run_setup(
        vm, launch, settings_dir, default_root, mode, step), process_vm=process_vm,
        encyclopedia_vm=EncyclopediaViewModel(), home_vm=HomeViewModel(),
        update_vm=_update_wiring(settings_dir))
    window.show()
    window.update_vm.start()
    try:
        return qt.exec()
    finally:
        import_worker.shutdown(wait=False, cancel_futures=True)
        storage_worker.shutdown(wait=False, cancel_futures=True)


if __name__ == "__main__":
    sys.exit(main())
