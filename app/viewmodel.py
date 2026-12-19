"""All behaviour of the recording window, with no Qt: the view calls these methods and renders `tick`."""
import math
from dataclasses import dataclass, field
from pathlib import Path

from app.messages import MESSAGES, TRACK_NAMES
from app.paths import CampaignNameError, create_campaign, list_campaigns, pick_campaign
from core.devices import DeviceError
from core.session import TRACKS, find_unended_session, mark_ended, read_notes, save_notes

METER_FLOOR_DB = -60.0
METER_HOLD = 0.5  # seconds a level stays on the meter before it falls to 0
NOTES_DEBOUNCE = 2.0  # seconds after the last edit before the notes are saved


def meter_level(peak):
    """A block's peak on a 0..1 meter scale spanning METER_FLOOR_DB to 0 dBFS."""
    if peak <= 0:
        return 0.0
    return min(1.0, max(0.0, (20 * math.log10(peak) - METER_FLOOR_DB) / -METER_FLOOR_DB))


def format_elapsed(seconds):
    whole = max(0, math.floor(seconds))
    return f"{whole // 3600}:{whole % 3600 // 60:02d}:{whole % 60:02d}"


@dataclass(frozen=True)
class ViewState:
    mode: str = "idle"
    start_label: str = "Start recording"
    start_enabled: bool = False
    campaign_enabled: bool = True
    elapsed: str = ""
    meters: dict = field(default_factory=lambda: {track: 0.0 for track in TRACKS})
    checks: dict = field(default_factory=lambda: {track: None for track in TRACKS})
    banners: list = field(default_factory=list)
    play_alarm: bool = False
    modal: str = None
    modal_text: str = ""
    devices: str = ""
    notes_enabled: bool = False
    notes_title: str = ""
    notes: str = ""
    notes_epoch: int = 0
    setup_enabled: bool = True
    setup_note: str = ""
    resume_pending: bool = False
    paused: bool = False
    pause_label: str = ""
    pause_enabled: bool = False
    pause_note: str = ""


class RecordingViewModel:
    """`make_session(campaign_dir)` returns an unstarted RecordingSession-like object.

    While `blocked()` is true (processing runs) nothing can start, no campaign can be picked or made, and setup is off.
    """

    def __init__(self, data_root, settings_dir, make_session, blocked=None):
        self.data_root = data_root
        self.settings_dir = settings_dir
        self.make_session = make_session
        self._blocked = blocked or (lambda: False)
        self.selected = None
        self._session = None
        self._modal = None
        self._messages = []
        self._silent = set()
        self._offered = None
        self._target = None
        self._notes_folder = None
        self._notes_text = ""
        self._notes_dirty = False
        self._notes_edited = 0.0
        self._notes_epoch = 0
        self._notes_failed = None
        found = list_campaigns(data_root)
        if len(found) == 1:
            self._select(found[0])

    def campaigns(self):
        return list_campaigns(self.data_root)

    def campaign_dir(self):
        """The selected campaign's folder, or None."""
        return None if self.selected is None else self.data_root / self.selected

    def is_recording(self):
        return self._session is not None

    def select_campaign(self, name):
        if name not in self.campaigns():
            raise ValueError(f"unknown campaign {name!r}")
        if self._session is None and self._modal is None and not self._blocked():
            self._select(name)

    def setup_allowed(self):
        return self._session is None and self._modal is None and not self._blocked()

    def reload(self, data_root, created=None):
        """Pick up a changed data folder and a newly saved campaign after a setup run; never while recording."""
        if self._session is not None:
            return
        same_root = Path(data_root) == self.data_root
        target = pick_campaign(list_campaigns(data_root), self.selected, created, same_root)
        if same_root and target == self.selected:
            return
        self.data_root = Path(data_root)
        if target is not None:
            self._select(target)
            return
        self._save_notes(None)
        self._bind_notes(None, "")
        self._target = None
        self.selected = None

    def create_campaign(self, name):
        """Create (or find) the campaign and select it; returns a message if that failed."""
        if self._modal is not None or self._blocked():
            return None
        try:
            folder = create_campaign(self.data_root, name)
        except CampaignNameError as exc:
            return MESSAGES[str(exc)]
        except OSError:
            return MESSAGES["campaign_failed"].format(path=self.data_root)
        if self._session is None:
            self._select(folder.name)
        return None

    def request_start(self, now):
        if (self._session is not None or self._modal is not None or self.selected is None
                or self._blocked()):
            return
        self._start(now)

    def answer_resume(self, choice, now):
        """Answer the resume offer with "resume", "finish" or "later"; the offered folder is never caller-supplied."""
        if choice not in ("resume", "finish", "later"):
            raise ValueError(f"unknown resume answer {choice!r}")
        if self._modal != "resume":
            return
        offered, self._offered = self._offered, None
        self._modal = None
        if choice == "resume":
            self._target = offered
            self.request_start(now)
        elif choice == "finish":
            try:
                mark_ended(offered)
            except (OSError, ValueError):
                self._messages.append(MESSAGES["finish_failed"].format(session=offered.name))

    def session_finished(self, folder):
        """A session was closed elsewhere: forget it as a resume target or an open resume offer."""
        folder = Path(folder).resolve()
        if self._target is not None and self._target.resolve() == folder:
            self._target = None
        if self._modal == "resume" and self._offered.resolve() == folder:
            self._offered = None
            self._modal = None

    def edit_notes(self, epoch, text, now):
        """Record an edit of the bound session's notes; edits from an older binding are dropped."""
        if self._notes_folder is None or epoch != self._notes_epoch or text == self._notes_text:
            return
        self._notes_text = text
        self._notes_dirty = True
        self._notes_edited = now

    def sync_notes(self, folder):
        """Reload the notes after another editor saved them; only for the session they are bound to."""
        if self._notes_folder is None or Path(folder).resolve() != self._notes_folder.resolve():
            return
        self._save_notes(self._notes_edited)
        if self._notes_dirty:
            return
        session = self._notes_folder
        try:
            text = read_notes(session)
        except (OSError, ValueError):
            self._bind_notes(None, "")
            self._messages.append(MESSAGES["notes_unreadable"].format(session=session.name))
        else:
            self._bind_notes(session, text)

    def request_stop(self, now):
        self._save_notes(now)
        session, self._session = self._session, None
        if session is None:
            return
        self._silent.clear()
        try:
            failures = session.stop()
        except OSError:
            self._messages.append(MESSAGES["not_finished"])
            return
        self._add_failures(failures)

    def request_pause(self, now):
        """Pause the bound recording; only acts while it is recording."""
        session = self._session
        if session is None or session.state != "recording":
            return
        self._silent.clear()
        try:
            self._add_failures(session.pause())
        except OSError:
            self._messages.append(MESSAGES["pause_not_saved"])

    def request_unpause(self, now):
        """Continue the bound recording; only acts while it is paused, and a failure leaves it paused."""
        session = self._session
        if session is None or session.state != "paused":
            return
        self._messages = []
        try:
            session.unpause()
        except Exception:
            self._messages.append(MESSAGES["unpause_failed"])

    def request_close(self, now):
        """True when the window can close now; otherwise a confirmation is asked first."""
        if self._session is None:
            self._save_notes(now)
            return True
        self._modal = "close_confirm"
        return False

    def answer_close(self, stop, now):
        if self._modal == "close_confirm":
            self._modal = None
        if not stop:
            return False
        self.request_stop(now)
        return True

    def tick(self, now):
        if self._notes_dirty and now - self._notes_edited >= NOTES_DEBOUNCE:
            self._save_notes(now)
        recording = self._session is not None
        paused = recording and self._session.state == "paused"
        blocked = self._blocked()
        play_alarm = False
        checks = {track: None for track in TRACKS}
        meters = {track: 0.0 for track in TRACKS}
        if recording:
            polled = self._session.poll(now)
            for kind, track in polled.alarms:
                if kind == "silent":
                    self._silent.add(track)
                    play_alarm = True
                else:
                    self._silent.discard(track)
            self._add_failures(polled.errors)
            for track in TRACKS:
                level = polled.levels[track]
                if level is not None and now - level[1] <= METER_HOLD:
                    meters[track] = meter_level(level[0])
                status = (polled.preflight or {}).get(track)
                if status in ("waiting", "fail"):
                    checks[track] = MESSAGES[f"check_{status}_{track}"]
        return ViewState(
            mode="recording" if recording else "idle",
            start_label=("Stop recording" if recording else
                         "Resume recording" if self._target is not None else "Start recording"),
            start_enabled=recording or (self.selected is not None and self._modal is None and not blocked),
            campaign_enabled=not recording and not blocked,
            elapsed=format_elapsed(self._session.elapsed(now)) if recording else "",
            meters=meters,
            checks=checks,
            banners=self._messages + self._notes_banner() + [
                MESSAGES[f"silent_{track}"] for track in TRACKS if track in self._silent],
            play_alarm=play_alarm,
            modal=self._modal,
            modal_text=self._modal_text(),
            devices=MESSAGES["devices"].format(**self._session.devices) if recording else "",
            notes_enabled=self._notes_folder is not None,
            notes_title=(MESSAGES["notes_for"].format(session=self._notes_folder.name)
                         if self._notes_folder is not None else ""),
            notes=self._notes_text,
            notes_epoch=self._notes_epoch,
            setup_enabled=self.setup_allowed(),
            setup_note=(MESSAGES["setup_while_recording"] if recording else
                        MESSAGES["setup_while_processing"] if blocked else ""),
            resume_pending=self._target is not None,
            paused=paused,
            pause_label=(MESSAGES["unpause" if paused else "pause"] if recording else ""),
            pause_enabled=recording,
            pause_note=MESSAGES["paused_note"] if paused else "")

    def _select(self, name):
        """Make `name` the campaign: leave the bound notes, drop any resume target and offer the crashed session."""
        self._save_notes(None)
        self._bind_notes(None, "")
        self._target = None
        self.selected = name
        self._offered = find_unended_session(self.data_root / name)
        if self._offered is not None:
            self._modal = "resume"

    def _modal_text(self):
        if self._modal == "resume":
            return MESSAGES["resume"].format(session=self._offered.name)
        return MESSAGES[self._modal] if self._modal else ""

    def _bind_notes(self, folder, text):
        self._notes_epoch += 1
        self._notes_folder = folder
        self._notes_text = text
        self._notes_dirty = False

    def _save_notes(self, now):
        if self._notes_folder is None or not self._notes_dirty:
            return
        try:
            save_notes(self._notes_folder, self._notes_text)
        except OSError:
            self._notes_edited = now
            self._notes_failed = self._notes_folder.name
        else:
            self._notes_dirty = False
            self._notes_failed = None

    def _notes_banner(self):
        if self._notes_failed is None:
            return []
        return [MESSAGES["notes_failed"].format(session=self._notes_failed)]

    def _start(self, now):
        campaign_dir = self.data_root / self.selected
        target = self._target
        self._messages = []
        session = None
        try:
            session = self.make_session(campaign_dir)
            if target is None:
                session.start()
            else:
                session.start(resume_dir=target)
        except DeviceError as exc:
            key = "open_failed_any" if exc.kind == "open_failed" and exc.device is None else exc.kind
            self._messages.append(MESSAGES[key].format(device=exc.device))
        except OSError:
            self._messages.append(MESSAGES["folder_failed"].format(path=campaign_dir))
        except Exception:
            self._messages.append(MESSAGES["start_failed"])
        else:
            self._session = session
            self._target = None
            self._save_notes(now)
            self._bind_session_notes(session, target)

    def _bind_session_notes(self, session, target):
        if target is None:
            self._bind_notes(session.session_dir, "")
            return
        try:
            text = read_notes(target)
        except (OSError, ValueError):
            self._bind_notes(None, "")
            self._messages.append(MESSAGES["notes_unreadable"].format(session=target.name))
        else:
            self._bind_notes(target, text)

    def _add_failures(self, failures):
        for kind, track in failures:
            self._messages.append(MESSAGES[kind].format(track=TRACK_NAMES[track]))
