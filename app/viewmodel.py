"""All behaviour of the recording window, with no Qt: the view calls these methods and renders `tick`."""
import math
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from app.child_log import failure_trace, ignore_error
from app.messages import MESSAGES, TRACK_NAMES
from app.notes_draft import NOTES_DEBOUNCE as NOTES_DEBOUNCE, CardNotes
from app.paths import CampaignNameError, create_campaign, list_campaigns, pick_campaign
from core.devices import DeviceError
from core.session import TRACKS, find_unended_session, mark_ended, save_notes

METER_FLOOR_DB = -60.0
METER_HOLD = 0.5  # seconds a level stays on the meter before it falls to 0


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
    notes_status: str = ""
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
    `clock` is the wall clock shown as the notes' saved time.
    `on_stopped(folder, failed)` is told when a Stop finished a session; `failed` means a track stopped recording
    early at some point since it started or resumed.
    `on_error(area, kind, exit_code=None, trace=())` is told of each recording failure.
    """

    def __init__(self, data_root, settings_dir, make_session, blocked=None, clock=datetime.now,
                 on_stopped=None, on_error=ignore_error):
        self._on_error = on_error
        self.data_root = data_root
        self.settings_dir = settings_dir
        self.make_session = make_session
        self._blocked = blocked or (lambda: False)
        self._on_stopped = on_stopped or (lambda folder, failed: None)
        self._track_failed = False
        self.selected = None
        self._session = None
        self._modal = None
        self._messages = []
        self._silent = set()
        self._offered = None
        self._target = None
        self._notes = CardNotes(lambda folder, text: save_notes(folder, text), clock)
        self._unsaved_sessions = []
        self._discard_notes = False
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
        self._leave_notes()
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
        if self._notes.bound is not None and epoch == self._notes.epoch:
            self._notes.bound.edit(text, now)

    def flush_notes(self, now):
        """Save the bound notes at once if they are unsaved."""
        self._notes.save(now)

    def unsaved_notes(self, folder):
        """The bound or held text for `folder` that is not on disk yet, else None."""
        return self._notes.unsaved_text(folder)

    def notes_saved(self, folder):
        """Another editor saved this session's notes: its text replaces any this window had not saved."""
        session = self._notes.forget(folder)
        if session is not None:
            self._open_notes(session)

    def sync_notes(self, folder):
        """Save, then reload the notes before another editor opens them; only for the session they are bound to."""
        if not self._notes.shows(folder):
            return
        self._notes.save()
        if not self._notes.bound.unsaved:
            self._open_notes(self._notes.bound.folder)

    def request_stop(self, now):
        folder = self._stop(now)
        if folder is not None:
            self._on_stopped(folder, self._track_failed)

    def _stop(self, now):
        """Stop the bound recording; its folder when it was marked finished, else None."""
        self._notes.save(now)
        session, self._session = self._session, None
        if session is None:
            return
        self._silent.clear()
        try:
            failures = session.stop()
        except OSError as exc:
            self._fail("not_finished", exc)
            return
        self._add_failures(failures)
        return session.session_dir

    def request_pause(self, now):
        """Pause the bound recording; only acts while it is recording."""
        session = self._session
        if session is None or session.state != "recording":
            return
        self._silent.clear()
        try:
            self._add_failures(session.pause())
        except OSError as exc:
            self._fail("pause_not_saved", exc)

    def request_unpause(self, now):
        """Continue the bound recording; only acts while it is paused, and a failure leaves it paused."""
        session = self._session
        if session is None or session.state != "paused":
            return
        self._messages = []
        try:
            session.unpause()
        except Exception as exc:
            self._fail("unpause_failed", exc)

    def request_close(self, now):
        """True when the window can close now; otherwise a confirmation is asked first."""
        if self._session is not None:
            self._modal = "close_confirm"
            return False
        if self._discard_notes:
            self._discard_notes = False
            return True
        self._unsaved_sessions = self._notes.save_all(now)
        if not self._unsaved_sessions:
            return True
        self._modal = "notes_close_confirm"
        return False

    def answer_close(self, stop, now):
        """Answer the close question being asked; True when the window can now be closed."""
        if self._modal == "notes_close_confirm":
            self._modal = None
            self._discard_notes = stop
            return stop
        if self._modal == "close_confirm":
            self._modal = None
        if not stop:
            return False
        self._stop(now)
        return True

    def tick(self, now):
        self._notes.tick(now)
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
            banners=self._messages + self._notes.banners() + [
                MESSAGES[f"silent_{track}"] for track in TRACKS if track in self._silent],
            play_alarm=play_alarm,
            modal=self._modal,
            modal_text=self._modal_text(),
            devices=MESSAGES["devices"].format(**self._session.devices) if recording else "",
            **self._notes.view(),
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
        self._leave_notes()
        self._target = None
        self.selected = name
        self._offered = find_unended_session(self.data_root / name)
        if self._offered is not None:
            self._modal = "resume"

    def _modal_text(self):
        if self._modal == "resume":
            return MESSAGES["resume"].format(session=self._offered.name)
        if self._modal == "notes_close_confirm":
            return MESSAGES[self._modal].format(sessions=", ".join(self._unsaved_sessions))
        return MESSAGES[self._modal] if self._modal else ""

    def _leave_notes(self):
        self._notes.save()
        self._notes.leave()

    def _open_notes(self, folder, text=None):
        try:
            self._notes.open(folder, text)
        except (OSError, ValueError):
            self._messages.append(MESSAGES["notes_unreadable"].format(session=folder.name))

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
            self._report(exc.kind, exc)
        except OSError as exc:
            self._messages.append(MESSAGES["folder_failed"].format(path=campaign_dir))
            self._report("folder_failed", exc)
        except Exception as exc:
            self._fail("start_failed", exc)
        else:
            self._session = session
            self._target = None
            self._track_failed = False
            self._notes.save(now)
            self._open_notes(target or session.session_dir, "" if target is None else None)

    def _report(self, kind, exc):
        self._on_error("recording", kind, trace=failure_trace(exc))

    def _fail(self, key, exc):
        """Show the banner `key` and report the failure under the same name."""
        self._messages.append(MESSAGES[key])
        self._report(key, exc)

    def _add_failures(self, failures):
        for kind, track in failures:
            self._track_failed = True
            self._messages.append(MESSAGES[kind].format(track=TRACK_NAMES[track]))
            self._on_error("recording", f"{kind}_{track}")
