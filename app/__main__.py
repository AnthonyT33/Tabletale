"""Starts the recording window: python -m app."""
import os
import subprocess
import sys
import tempfile
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import partial
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox

from app.add_entry_vm import AddEntryViewModel
from app.backgrounds_vm import BackgroundsViewModel
from app.details_vm import DetailsViewModel
from app.diagnostics import LastErrorStore, install_excepthook
from app.diagnostics_vm import DiagnosticsViewModel
from app.encyclopedia_vm import EncyclopediaViewModel
from app.entry_vm import EntryViewModel
from app.facts_vm import FactsViewModel
from app.handoff_dialog import copy_to_clipboard
from app.handoff_vm import load_guides, make_handoff_vm
from app.home_vm import HomeViewModel
from app.import_vm import ImportViewModel
from app.local_ai_vm import LocalAiViewModel
from app.memory_review_vm import MemoryReviewViewModel
from app.messages import MESSAGES
from app.naming_mic import open_mic_track
from app.naming_vm import NamingViewModel
from app.notes_vm import NotesViewModel
from app.paths import APP_NAME, project_root, startup_paths
from app.players_box import PlayersBox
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
from core.ai_files import free_space, local_ai_dir
from core.devices import PyAudioSource, enumerate_devices
from core.engines import Engines
from core.hardware import probe_gpu, probe_ram_mb
from core.hf_token import HubClient, KeyringStore
from core.importer import AvDecoder
from core.install import CREATE_NO_WINDOW, UvInstaller
from core.model_download import ModelFetcher
from core.playback import ClipPlayer
from core.recorder import FlacEncoder
from core.recording import RecordingSession
from core.settings import load_settings
from core.update_check import UrllibClient, current_version
from core.update_install import DOWNLOAD_DIR_NAME, hold_app_mutex, launch_detached


def _wizard_wiring(default_root, settings_dir, store, on_error):
    """The one launcher for first run and the Setup menu; it returns the campaign the wizard saved, or None."""
    def launch(mode="first_run", step=None):
        executor = ThreadPoolExecutor(max_workers=1)
        deps = WizardDeps(open_url=webbrowser.open, submit=executor.submit, env=os.environ,
                          probe_gpu=probe_gpu, cpu_count=os.cpu_count, probe_ram_mb=lambda: None,
                          store=store, hub=HubClient(), fetcher=ModelFetcher(), installer=UvInstaller(),
                          list_devices=enumerate_devices, make_source=PyAudioSource)
        vm = WizardViewModel(settings_dir, default_root, deps, mode, step, on_error=on_error)
        try:
            WizardDialog(vm).exec()
            return vm.saved_campaign
        finally:
            vm.close()
            executor.shutdown(wait=False, cancel_futures=True)

    return launch


def _make_naming(session_dir, campaign_dir, on_saved, on_split):
    engines = Engines()
    mic = open_mic_track(session_dir, campaign_dir, project_root(), read_range=engines.read_audio_range,
                         write_clip=engines.write_clip)
    return NamingViewModel(session_dir, campaign_dir, on_saved=on_saved, player=ClipPlayer(), on_split=on_split,
                           mic=mic)


def _make_players():
    return PlayersBox(project_root())


def _storage_wiring(worker, home):
    """The size cache and the Free up space and Share factories; all three run their jobs on `worker`."""
    return {"sizes": SessionSizes(worker.submit),
            "make_reclaim": lambda session_dir, on_done: ReclaimViewModel(
                session_dir, submit=worker.submit, on_done=on_done),
            "make_share": lambda session_dir: ShareViewModel(
                session_dir, submit=worker.submit, default_dir=home / "Documents")}


def _notes_wiring():
    """The Build notes dialog's view-model factory."""
    def make_notes(session_dir, on_start):
        return NotesViewModel(session_dir, on_start, app_dir=project_root(),
                              ai_root=local_ai_dir(os.environ, Path.home()))

    return make_notes


def _encyclopedia_wiring(process):
    """The Campaign tab's view-model and its dialogs' factories; `process` is as in `_recording_wiring`."""
    def busy():
        return process().running()

    def make_review(campaign_dir):
        return MemoryReviewViewModel(campaign_dir, app_dir=project_root(), busy=busy, now=datetime.now)

    def make_backgrounds(campaign_dir):
        return BackgroundsViewModel(campaign_dir, app_dir=project_root(), busy=busy, now=datetime.now)

    def make_add_entry(campaign_dir):
        return AddEntryViewModel(campaign_dir, app_dir=project_root(), busy=busy, now=datetime.now)

    def make_facts(campaign_dir, entity_id):
        return FactsViewModel(campaign_dir, entity_id, busy=busy, now=datetime.now)

    def make_details(campaign_dir, entity_id):
        return DetailsViewModel(campaign_dir, entity_id, busy=busy, now=datetime.now)

    def make_rename(campaign_dir, entity_id):
        return EntryViewModel(campaign_dir, entity_id, app_dir=project_root(), busy=busy, now=datetime.now)

    return EncyclopediaViewModel(make_review=make_review, make_backgrounds=make_backgrounds, make_facts=make_facts,
                                 make_details=make_details, make_add_entry=make_add_entry, make_rename=make_rename)


def _update_wiring(settings_dir):
    """The startup update prompt's view-model; its check and download run on their own worker."""
    return UpdateViewModel(settings_dir, project_root(), UrllibClient(), ThreadPoolExecutor(max_workers=1).submit,
                           Path(tempfile.gettempdir()) / DOWNLOAD_DIR_NAME, launch_detached, sys.platform)


def _local_ai_wiring(on_error):
    """The Local AI dialog's view-model; its check and download run on their own worker."""
    return LocalAiViewModel(
        local_ai_dir(os.environ, Path.home()), client=UrllibClient(),
        submit=ThreadPoolExecutor(max_workers=1).submit,
        probe_gpu=partial(probe_gpu, run=partial(subprocess.run, creationflags=CREATE_NO_WINDOW)),
        cpu_count=os.cpu_count, probe_ram_mb=probe_ram_mb, free_bytes=free_space, platform=sys.platform,
        on_error=on_error)


def _diagnostics_wiring(settings_dir):
    """Installs the crash hook; returns the view-models' `on_error` and the Copy diagnostics view-model."""
    store = LastErrorStore(settings_dir, version=current_version(project_root()))
    install_excepthook(store.record)
    return store.record, DiagnosticsViewModel(store, copy_to_clipboard)


def _recording_wiring(process):
    """The recording view-model's links to processing; `process()` returns the process view-model, made after it."""
    return {"blocked": lambda: process().running(),
            "on_stopped": lambda folder, failed: process().recording_stopped(folder, failed)}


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
    on_error, diagnostics_vm = _diagnostics_wiring(settings_dir)
    store = KeyringStore()
    launch = _wizard_wiring(default_root, settings_dir, store, on_error)
    if needs_wizard(settings_dir, store):
        launch()
    data_root = data_root_for(settings_dir, default_root)

    def make_session(campaign_dir):
        saved = load_settings(settings_dir)
        source = PyAudioSource(saved["mic_device"], saved["speaker_device"])
        return RecordingSession(campaign_dir, source=source, encoder=encoder)

    vm = RecordingViewModel(data_root, settings_dir, make_session, on_error=on_error,
                            **_recording_wiring(lambda: process_vm))

    engines = Engines()

    def make_viewer(session_dir):
        return TranscriptViewModel(session_dir, play_clip=play_clip, read_range=engines.read_audio_range,
                                   write_clip=engines.write_clip)

    guides = load_guides(Path(__file__).with_name("paste_guides.toml"))

    def make_handoff(session_dir, campaign_dir):
        return make_handoff_vm(vm, session_dir, campaign_dir, app_dir=project_root(), settings_dir=settings_dir,
                               guides=guides, copy_text=copy_to_clipboard, now=datetime.now)

    import_worker = ThreadPoolExecutor(max_workers=1)
    decoder = []

    def import_duration(path):
        if not decoder:
            decoder.append(AvDecoder())
        return decoder[0].duration(path)

    def make_import(campaign_dir, on_imported):
        return ImportViewModel(campaign_dir, lambda: ProcessRunner(IMPORT_CHILD, parse=parse_import_event),
                               on_imported, duration=import_duration, submit=import_worker.submit,
                               on_error=on_error)

    storage_worker = ThreadPoolExecutor(max_workers=1)
    process_vm = ProcessViewModel(settings_dir, ProcessRunner, vm.campaign_dir, vm.is_recording, _make_naming,
                                  make_viewer, make_handoff, on_finished=vm.session_finished,
                                  make_import=make_import, make_resplit=ResplitViewModel, chime=ClipPlayer(),
                                  open_file=play_clip, players=_make_players(), on_error=on_error,
                                  make_notes=_notes_wiring(),
                                  **_storage_wiring(storage_worker, Path.home()))

    window = RecordingWindow(vm, run_setup=lambda mode, step: run_setup(
        vm, launch, settings_dir, default_root, mode, step), process_vm=process_vm,
        encyclopedia_vm=_encyclopedia_wiring(lambda: process_vm), home_vm=HomeViewModel(),
        update_vm=_update_wiring(settings_dir), diagnostics_vm=diagnostics_vm,
        local_ai_vm=_local_ai_wiring(on_error))
    window.show()
    window.update_vm.start()
    try:
        return qt.exec()
    finally:
        import_worker.shutdown(wait=False, cancel_futures=True)
        storage_worker.shutdown(wait=False, cancel_futures=True)


if __name__ == "__main__":
    sys.exit(main())
