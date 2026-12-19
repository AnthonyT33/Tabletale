"""All behaviour of the process panel, with no Qt: the view calls these methods and renders `tick`."""
from dataclasses import dataclass, field
from pathlib import Path

from app.done_chime import DoneChime
from app.messages import MESSAGES
from app.naming_vm import NamingUnavailable
from app.process_outcomes import OUTCOMES, resplit_tip, running_text, step_text
from app.process_rows import (count_unprocessed, selection_after_filter, selection_after_refresh,
                              shown_indices)
from app.process_run import (BAR_FULL, CANCEL_GRACE, Run as _Run, run_left_text, settle_bars,  # noqa: F401
                             zero_bars as _zero_bars)
from app.storage_sizes import format_size
from app.viewer_vm import ViewerUnavailable
from core.session import SESSIONS_DIR, list_sessions, mark_ended

PROCESS_LABELS = {"new": "process_now", "partial": "process_carry_on", "done": "process_again"}


@dataclass(frozen=True)
class ProcessState:
    sessions: list = field(default_factory=list)
    selected: int = -1
    sessions_enabled: bool = True
    process_label: str = ""
    process_enabled: bool = False
    name_enabled: bool = False
    view_enabled: bool = False
    handoff_enabled: bool = False
    cancel_enabled: bool = False
    bars: dict = field(default_factory=_zero_bars)
    status: str = ""
    modal: str = None
    modal_text: str = ""
    marks: list = field(default_factory=list)
    unprocessed_only: bool = False
    unprocessed_label: str = ""
    import_enabled: bool = False
    campaign_size: str = ""
    reclaim_enabled: bool = False
    share_enabled: bool = False
    resplit_enabled: bool = False
    resplit_tip: str = ""
    busy: bool = False
    step: str = ""
    step_detail: str = ""
    stalled: bool = False
    run_left: str = ""
    done_chime: bool = False


class ProcessViewModel:
    """`make_runner()` returns a runner; `campaign_dir()` and `recording()` read the recording view-model.

    `make_naming(session_dir, campaign_dir, on_saved, on_split)` returns a NamingViewModel or raises NamingUnavailable;
    `make_viewer(session_dir)` returns a TranscriptViewModel or raises ViewerUnavailable;
    `make_handoff(session_dir, campaign_dir)` returns a HandoffViewModel;
    `on_finished(session_dir)` is told when a never-finished session has been closed so it can be processed;
    `make_import(campaign_dir, on_imported)` returns an ImportViewModel;
    `make_reclaim(session_dir, on_done)` returns a ReclaimViewModel and `make_share(session_dir)` a ShareViewModel;
    `make_resplit(session_dir, on_start)` returns a ResplitViewModel;
    `sizes` measures disk use (`request`, `poll`, `size_of`, `campaign_text`);
    `chime` plays the done sound (`play`, `playing`, `close`).
    """

    def __init__(self, settings_dir, make_runner, campaign_dir, recording, make_naming=None, make_viewer=None,
                 make_handoff=None, on_finished=None, make_import=None, sizes=None, make_reclaim=None,
                 make_share=None, make_resplit=None, chime=None):
        self.settings_dir = settings_dir
        self._make_naming = make_naming
        self._make_viewer = make_viewer
        self._make_handoff = make_handoff
        self._on_finished = on_finished
        self._make_import = make_import
        self._sizes = sizes
        self._make_reclaim = make_reclaim
        self._make_share = make_share
        self._make_resplit = make_resplit
        self._chime = DoneChime(chime, settings_dir)
        self._make_runner = make_runner
        self._campaign_dir = campaign_dir
        self._recording = recording
        self._listing = []
        self._selected = -1
        self._only = False
        self._campaign = None
        self._first = True
        self._was_recording = False
        self._run = None
        self._modal = None
        self._outcome = None
        self._bars = _zero_bars()

    def running(self):
        return self._run is not None

    def _shown(self):
        return shown_indices(self._listing, self._selected, self._only)

    def select_session(self, index):
        """`index` counts the rows on show, as the picker does."""
        shown = self._shown()
        if not 0 <= index < len(shown):
            raise ValueError(f"no session {index!r} in the list")
        if not self.running():
            self._selected = shown[index]
            if self._outcome == MESSAGES["process_finish_failed"]:
                self._outcome = None

    def set_unprocessed_only(self, on):
        """Show only the sessions that still need work; ignored while a run is going."""
        if self.running():
            return
        self._only = bool(on)
        self._selected = selection_after_filter(self._listing, self._selected, self._only)

    def _selected_status(self):
        return self._listing[self._selected][1] if self._selected >= 0 else None

    def _can_process(self):
        return (not self.running() and not self._recording() and self._campaign is not None
                and self._selected_status() in (*PROCESS_LABELS, "unended") and self._modal is None)

    def _can_name(self):
        return (not self.running() and not self._recording() and self._campaign is not None
                and self._selected_status() == "done" and self._modal is None)

    def _can_import(self):
        return (not self.running() and not self._recording() and self._campaign is not None
                and self._modal is None)

    def open_import(self):
        """The import view-model for this campaign, or None when importing is not offered right now."""
        if self._make_import is None or not self._can_import():
            return None
        return self._make_import(self._campaign, on_imported=self.imported)

    def imported(self, folder):
        """Select the session an import just made and say so; a folder outside this campaign's sessions is ignored."""
        if self._campaign is None:
            return
        folder = Path(folder).resolve()
        if folder.parent != (Path(self._campaign) / SESSIONS_DIR).resolve():
            return
        self._refresh()
        for index, (path, _) in enumerate(self._listing):
            if Path(path).resolve() == folder:
                self._selected = index
                self._outcome = MESSAGES["import_done"].format(session=folder.name)
                return

    def start(self):
        if not self._can_process():
            return
        session = self._listing[self._selected][0]
        if self._selected_status() == "unended":
            try:
                mark_ended(session)
            except (OSError, ValueError):
                self._outcome = MESSAGES["process_finish_failed"]
                return
            if self._on_finished is not None:
                self._on_finished(session)
            self._refresh()
        self._launch(session, "process")

    def _launch(self, session, mode, resplit=None):
        runner = self._make_runner()
        self._outcome = None
        self._bars = _zero_bars()
        extra = {"relabel": {"relabel": True}, "resplit": {"resplit": resplit}}.get(mode, {})
        try:
            runner.start(session, self.settings_dir, **extra)
        except OSError:
            self._outcome = MESSAGES["process_start_failed"]
            return
        self._run = _Run(runner, session, mode)

    def open_naming(self):
        """The naming view-model for the selected session, or None (with the reason in the status)."""
        return self._open(self._make_naming, NamingUnavailable, self._campaign, self._start_relabel, self._start_resplit)

    def open_viewer(self):
        """The transcript view-model for the selected session, or None (with the reason in the status)."""
        return self._open(self._make_viewer, ViewerUnavailable)

    def open_handoff(self):
        """The AI hand-off view-model for the selected session, or None."""
        return self._open(self._make_handoff, (), self._campaign)

    def _open(self, make, unavailable, *args):
        if make is None or not self._can_name():
            return None
        try:
            return make(self._listing[self._selected][0], *args)
        except unavailable as e:
            self._outcome = MESSAGES[e.kind]
            return None

    def open_reclaim(self):
        """The Free up space view-model for the selected session, or None."""
        return self._open(self._make_reclaim, (), self._reclaimed)

    def open_share(self):
        """The Share view-model for the selected session, or None."""
        return self._open(self._make_share, ())

    def open_resplit(self):
        """The Re-split speakers view-model for the selected session, or None."""
        return self._open(self._make_resplit, (), self._start_resplit)

    def _start_resplit(self, session_dir, count):
        if self.running() or self._recording():
            self._outcome = MESSAGES["resplit_not_started"]
            return
        self._launch(session_dir, "resplit", count)

    def _reclaimed(self, session_dir):
        self._refresh()

    def _start_relabel(self, session_dir):
        if self.running() or self._recording():
            self._outcome = MESSAGES["naming_save_stopped"]
            return
        self._launch(session_dir, "relabel")

    def cancel(self, now):
        if self._run is not None:
            self._run.cancel(now)

    def set_done_chime(self, on):
        """Save the done-chime switch; a failed save keeps the old value and, while idle, says so in the status."""
        saved = self._chime.save(on)
        self._outcome = self._chime.outcome_after_save(saved, self._outcome, self.running())

    def request_close(self):
        """True when the window can close now; otherwise a confirmation is asked first."""
        if not self.running():
            return True
        self._modal = "process_close_confirm"
        return False

    def answer_close(self, stop):
        self._modal = None
        if not stop:
            return False
        if self._run is not None:
            self._run.stopped = True
            self._run.runner.kill()
        return True

    def tick(self, now):
        self._chime.release()
        finished = False
        if self._run is not None:
            events, finished = self._run.runner.poll()
            for event in events:
                self._run.apply(event, now, self._bars)
            if finished:
                self._finish()
            else:
                self._run.kill_if_stuck(now)
        self._refresh_if_needed(finished)
        if self._sizes is not None:
            self._sizes.poll()
        return self._state(now)

    def _finish(self):
        run, self._run = self._run, None
        terminal = run.terminal
        self._bars = settle_bars(self._bars, terminal is not None and terminal["type"] == "done")
        self._outcome = OUTCOMES[run.mode](run, terminal)
        self._chime.run_ended(run)

    def _refresh_if_needed(self, run_finished):
        campaign = self._campaign_dir()
        recording = self._recording()
        changed = self._first or campaign != self._campaign
        stopped = self._was_recording and not recording
        self._was_recording = recording
        if changed:
            self._first = False
            self._campaign = campaign
            self._outcome = None
            self._bars = _zero_bars()
        if changed or stopped or run_finished:
            self._refresh()

    def _refresh(self):
        before = [path for path, _ in self._listing]
        kept = before[self._selected] if self._selected >= 0 else None
        self._listing = list_sessions(self._campaign) if self._campaign is not None else []
        self._selected = selection_after_refresh(self._listing, before, kept, self._only)
        if self._sizes is not None:
            self._sizes.request(self._campaign, [path for path, _ in self._listing])

    def _row_text(self, index):
        path, status = self._listing[index]
        row = MESSAGES[f"session_{status}"].format(session=path.name)
        size = self._sizes.size_of(path) if self._sizes is not None else None
        if size is None:
            return row
        return MESSAGES["session_row_size"].format(row=row, size=format_size(size.total))

    def _status(self, stalled_minutes):
        if self._run is not None:
            if stalled_minutes is not None:
                return MESSAGES["process_stalled"].format(minutes=stalled_minutes)
            return running_text(self._run)
        if self._recording():
            return MESSAGES["process_while_recording"]
        if self._outcome is not None:
            return self._outcome
        if not self._listing:
            return MESSAGES["process_no_sessions"]
        if self._only and not self._shown():
            return MESSAGES["process_all_processed"]
        return MESSAGES["process_unended"] if self._selected_status() == "unended" else ""

    def _state(self, now):
        run = self._run
        stopping = run is not None and run.cancel_at is not None
        minutes = None if run is None or stopping else run.tracker.stall_minutes(now)
        status = self._selected_status()
        shown = self._shown()
        return ProcessState(
            sessions=[self._row_text(i) for i in shown],
            selected=shown.index(self._selected) if self._selected >= 0 else -1,
            sessions_enabled=not self.running(),
            process_label=MESSAGES[PROCESS_LABELS.get(status, "process_now")],
            process_enabled=self._can_process(),
            name_enabled=self._can_name(),
            view_enabled=self._can_name(),
            handoff_enabled=self._can_name(),
            cancel_enabled=self._run is not None and self._run.cancel_at is None,
            bars=dict(self._bars),
            status=self._status(minutes),
            modal=self._modal,
            modal_text=MESSAGES[self._modal] if self._modal else "",
            marks=[self._listing[i][1] for i in shown],
            unprocessed_only=self._only,
            unprocessed_label=MESSAGES["process_unprocessed_only"].format(count=count_unprocessed(self._listing)),
            import_enabled=self._can_import(),
            campaign_size=self._sizes.campaign_text() if self._sizes is not None else "",
            reclaim_enabled=self._make_reclaim is not None and self._can_name(),
            share_enabled=self._make_share is not None and self._can_name(),
            resplit_enabled=self._make_resplit is not None and self._can_name(),
            resplit_tip=resplit_tip(status, self.running() or self._recording()),
            busy=self.running(), step=step_text(run) if run is not None else "",
            step_detail=run.tracker.detail(now, with_left=minutes is None and not stopping) if run is not None else "",
            stalled=minutes is not None,
            run_left=run_left_text(run, now), done_chime=self._chime.on)
