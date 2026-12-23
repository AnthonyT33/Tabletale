"""The update prompt's view-model: what to offer, the download and hand-over, and the notes shown after a restart."""
import shutil
import threading
from dataclasses import dataclass

from app.messages import MESSAGES
from core.settings import load_settings, update_settings
from core.update_check import (UpdateError, check_for_update, current_version, is_installed,
                               newer_release)
from core.update_install import (UpdateCancelled, download_installer, finish_pending, hand_over,
                                 pending_outcome)

BYTES_PER_MB = 1048576
FAILURE_KEYS = {"offline": "update_offline", "server": "update_server", "mismatch": "update_mismatch",
                "disk": "update_disk", "launch": "update_launch_failed"}


@dataclass(frozen=True)
class UpdateState:
    """`kind` is offer, downloading, failed, handover, changelog, unfinished, checking, up_to_date or check_failed.

    `progress` is 0..1 or None."""
    kind: str
    version: str
    current: str
    notes: str
    progress: float = None
    message: str = ""
    close_app: bool = False


def _megabytes(count):
    return f"{count / BYTES_PER_MB:.1f}"


class UpdateViewModel:
    def __init__(self, settings_dir, app_dir, client, submit, download_dir, launch, platform):
        self._settings_dir = settings_dir
        self._app_dir = app_dir
        self._client = client
        self._submit = submit
        self._download_dir = download_dir
        self._launch = launch
        self._platform = platform
        self._running = None
        self._check = None
        self._release = None
        self._waiting = []
        self._current = None
        self._idle = False
        self._cancelled = False
        self._committed = False
        self._lock = threading.Lock()

    def available(self):
        """True for an installed app with a known version, the only kind that can update itself."""
        return is_installed(self._app_dir, self._platform) and current_version(self._app_dir) is not None

    def startup_check_on(self):
        return load_settings(self._settings_dir)["startup_update_check"] is not False

    def set_startup_check(self, on):
        """Save the startup switch; returns None, or the message to show when it could not be saved."""
        try:
            update_settings(self._settings_dir, startup_update_check=on)
        except OSError:
            return MESSAGES["update_startup_not_saved"]
        return None

    def start(self):
        """Read what the last update attempt left behind and begin the background check; does nothing outside an installed app."""
        if not is_installed(self._app_dir, self._platform):
            return
        self._running = current_version(self._app_dir)
        if self._running is None:
            return
        pending = pending_outcome(self._settings_dir, self._running)
        if pending is None:
            shutil.rmtree(self._download_dir, ignore_errors=True)
        else:
            kind = "changelog" if pending.kind == "updated" else "unfinished"
            self._waiting.append(UpdateState(kind, pending.version, self._running, self._notes(pending.notes)))
        if not self.startup_check_on():
            return
        skipped = load_settings(self._settings_dir)["update_skipped"]
        self._check = self._submit(
            lambda: check_for_update(self._client, self._app_dir, skipped, self._platform))

    def tick(self, idle):
        """The item now due to open (a changelog or unfinished notice first, then the offer), or None."""
        self._idle = idle
        if not idle or self._current is not None:
            return None
        if self._waiting:
            self._current = self._waiting.pop(0)
            return self._current
        if self._check is None or not self._check.done():
            return None
        check, self._check = self._check, None
        try:
            self._release = check.result()
        except Exception:  # a check that died is the same as no update: nothing is shown
            return None
        if self._release is None:
            return None
        self._current = UpdateState("offer", self._release.version, self._running, self._notes(self._release.notes))
        return self._current

    def check_now(self, idle):
        """Start a check the user asked for; True when one started and the state is now `checking`."""
        replaceable = self._current is None or self._current.kind == "failed"
        if not (idle and replaceable and self.available()):
            return False
        self._idle = idle
        self._running = current_version(self._app_dir)
        self._check = None  # a startup check still pending must not offer the same release again
        checking = UpdateState("checking", "", self._running, "")
        self._current = checking
        self._submit(lambda: self._manual_check(checking))
        return True

    def state(self):
        return self._current

    def answer(self, choice):
        if self._current is None or self._current.kind != "offer":
            return
        if choice == "skip":
            self._skip()
        elif choice == "update":
            self._update()
        else:
            self._current = None

    def cancel(self):
        """True only when the cancel took effect; once the download has been committed to the hand-over it is refused."""
        with self._lock:
            kind = None if self._current is None else self._current.kind
            if kind != "checking":
                if self._committed or kind != "downloading":
                    return False
                self._cancelled = True
            self._current = None
            return True

    def dismiss(self):
        kind = None if self._current is None else self._current.kind
        if kind in ("changelog", "unfinished"):
            finish_pending(self._settings_dir, self._download_dir)
        elif kind not in ("up_to_date", "check_failed"):
            return
        self._current = None

    @staticmethod
    def _notes(text):
        return text if text.strip() else MESSAGES["update_no_notes"]

    def _skip(self):
        try:
            update_settings(self._settings_dir, update_skipped=self._release.version)
        except OSError:  # not remembered: the next start asks again, which is harmless
            pass
        self._current = None

    def _show(self, kind, **fields):
        offer = self._release
        self._current = UpdateState(kind, offer.version, self._running, self._notes(offer.notes), **fields)

    def _manual_check(self, checking):
        release, problem = None, None
        try:
            release = newer_release(self._client, checking.current)
        except UpdateError as error:
            problem = "update_check_offline" if error.kind == "offline" else "update_check_server"
        except Exception:  # an unexpected failure must end in a message, never a bar that runs for ever
            problem = "update_check_server"
        with self._lock:
            if self._current is not checking:  # cancelled, perhaps with a newer check already running
                return
            if problem is not None:
                self._current = UpdateState("check_failed", "", checking.current, "", message=MESSAGES[problem])
            elif release is None:
                self._current = UpdateState("up_to_date", "", checking.current, "")
            else:
                self._release = release
                self._show("offer")

    def _update(self):
        if not self._idle:
            self._show("failed", message=MESSAGES["update_busy"])
            return
        with self._lock:
            self._cancelled = False
            self._committed = False
            self._show("downloading", message=MESSAGES["update_starting"])
        self._submit(self._download)

    def _download(self):
        release = self._release
        try:
            path = download_installer(release, self._download_dir, self._client, self._on_progress,
                                      lambda: self._cancelled)
            with self._lock:
                if self._cancelled:
                    self._discard_download()
                    return
                self._committed = True
            hand_over(path, release, self._running, self._settings_dir, self._launch)
        except UpdateCancelled:
            return
        except UpdateError as error:
            self._discard_download()
            self._fail(error.kind)
        except Exception:  # an unexpected failure must end in a message with a next step, never a stuck bar
            self._discard_download()
            self._fail("server")
        else:
            self._show("handover", progress=1.0, message=MESSAGES["update_closing"], close_app=True)

    def _discard_download(self):
        shutil.rmtree(self._download_dir, ignore_errors=True)

    def _fail(self, kind):
        with self._lock:
            if not self._cancelled:
                self._show("failed", message=MESSAGES[FAILURE_KEYS[kind]])

    def _on_progress(self, received, _total):
        size = self._release.size
        with self._lock:
            if self._cancelled:
                return
            self._show("downloading", progress=min(received / size, 1.0),
                       message=MESSAGES["update_progress"].format(received=_megabytes(received),
                                                                  total=_megabytes(size)))
