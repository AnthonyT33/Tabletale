"""The texts the Process tab shows while a run goes and when it ends; no Qt."""
from app.auto_process import is_not_saved_notice
from app.child_log import exit_code_text
from app.messages import MESSAGES
from app.voice_count import range_text

ERROR_MESSAGES = {
    "no_token": "process_no_token", "diarization_model_unavailable": "process_model_unavailable",
    "session_notes_unreadable": "process_notes_unreadable", "campaign_file_unusable": "process_campaign_file",
    "audio_removed": "process_audio_removed",
}
RELABEL_ERRORS = {"session_notes_unreadable": "naming_notes_unreadable",
                  "campaign_file_unusable": "naming_campaign_file",
                  "voice_link_failed": "naming_voice_link_failed"}
RESPLIT_ERRORS = {"no_token": "resplit_no_token", "diarization_model_unavailable": "resplit_model_unavailable",
                  "campaign_file_unusable": "resplit_campaign_file", "audio_removed": "process_audio_removed"}
NOTES_ERRORS = {kind: "build_notes_" + key for key, kinds in (
    ("not_ready", ("binary_missing", "model_missing", "no_usable_model")),
    ("start_failed", ("start_failed", "exited", "not_ready")),
    ("key_not_enforced", ("key_not_enforced",)),
    ("stopped_partway", ("offline", "server")),
    ("too_slow", ("stalled", "deadline")),
    ("transcript_unreadable", ("transcript_unreadable",)),
    ("no_speech", ("no_speech",)),
    ("nothing_usable", ("nothing_usable",)),
    ("game_master_unknown", ("game_master_unknown",)),
    ("campaign_file_unusable", ("campaign_file_unusable",)),
    ("memory_unusable", ("memory_file_unusable", "memory_block_missing", "memory_block_unreadable")),
    ("already_saved", ("memory_session_saved",)),
    ("backup_failed", ("backup_failed",)),
    ("disk_failed", ("disk_failed",)),
) for kind in kinds}
TRANSCRIPTION_STAGES = ("mic", "game", "speakers")
NOT_READY = ("new", "partial", "unended")


def resplit_tip(status, busy):
    """Why Re-split speakers is greyed: only for a session that is not processed yet, and not while busy."""
    return MESSAGES["resplit_not_ready"] if status in NOT_READY and not busy else ""


def running_text(run):
    """The status line while a child runs: what it is doing, or that it is stopping."""
    if run.cancel_at is not None:
        return MESSAGES["resplit_stopping" if run.mode == "resplit" else "process_stopping"]
    if run.mode == "relabel":
        return MESSAGES["naming_saving"]
    if run.mode == "notes":
        return MESSAGES["build_notes_running"].format(session=run.session.name)
    if run.mode == "resplit":
        return MESSAGES["resplit_running"].format(session=run.session.name)
    return MESSAGES["auto_process_running" if run.automatic else "process_running"].format(session=run.session.name)


def waiting_text(recording, outcome, has_sessions, all_processed, status):
    """The status line with no run going; `status` is the selected session's."""
    if recording and not is_not_saved_notice(outcome):
        return MESSAGES["process_while_recording"]
    if outcome is not None:
        return outcome
    if not has_sessions:
        return MESSAGES["process_no_sessions"]
    if all_processed:
        return MESSAGES["process_all_processed"]
    return MESSAGES["process_unended"] if status == "unended" else ""


def step_text(run):
    return MESSAGES["process_step_" + run.tracker.step]


def log_offered(run, terminal):
    """True when the run ended in an error, or ended with no closing line and was not cancelled."""
    if terminal is None:
        return run.cancel_at is None
    return terminal["type"] == "error"


def report_failure(on_error, area, run, terminal):
    """Hand a run that failed to `on_error`; one that finished or was cancelled is not a failure."""
    if not log_offered(run, terminal):
        return
    if terminal is not None:
        on_error(area, terminal["kind"], trace=terminal.get("trace", ()))
    elif not getattr(run, "stopped", False):  # import runs have no `stopped`
        on_error(area, "stopped", exit_code=run.runner.exit_code())


def _with_exit_code(text, run):
    """`text` plus the child's error code, for a run that ended with no closing line and was not cancelled."""
    code = exit_code_text(run.exit_code) if run.cancel_at is None else None
    return text if code is None else text + " " + MESSAGES["process_exit_code"].format(code=code)


def relabel_outcome(run, terminal):
    if terminal is not None and terminal["type"] == "done":
        return MESSAGES["naming_saved"].format(folder=str(run.session))
    if terminal is None:
        return _with_exit_code(MESSAGES["naming_save_stopped"], run)
    kind = terminal["kind"] if terminal["type"] == "error" else None
    return MESSAGES[RELABEL_ERRORS.get(kind, "naming_save_stopped")]


def resplit_outcome(run, terminal):
    if terminal is None:
        return _with_exit_code(MESSAGES["resplit_failed"], run)
    if terminal["type"] == "cancelled":
        return MESSAGES["resplit_cancelled"]
    if terminal["type"] == "error":
        return MESSAGES[RESPLIT_ERRORS.get(terminal["kind"], "resplit_failed")]
    voices = run.voices
    if voices is None:
        return MESSAGES["resplit_done_plain"].format(session=run.session.name)
    return MESSAGES["resplit_done"].format(
        session=run.session.name, found=voices["found"], low=voices["min"], high=voices["max"])


def _voices_outcome(voices):
    text, off = range_text(voices["found"], voices["min"], voices["max"])
    return text + (" " + MESSAGES["voices_check"] if off or voices["notes"] else "")


def _players_outcome(voices):
    """The players a plain run used; a range starting above them means the DM was added for an import."""
    players = voices["players"]
    if not players:
        return ""
    key = "session_players_result_dm" if voices["min"] > players else "session_players_result"
    return " " + MESSAGES[key].format(players=players)


def plain_outcome(run, terminal):
    if terminal is None:
        return _with_exit_code(MESSAGES["process_cancelled" if run.cancel_at is not None else "process_failed"], run)
    if terminal["type"] == "cancelled":
        return MESSAGES["process_cancelled"]
    if terminal["type"] == "error":
        return MESSAGES[ERROR_MESSAGES.get(terminal["kind"], "process_failed")]
    if all(run.stages.get(stage) == "cached" for stage in TRANSCRIPTION_STAGES):
        return MESSAGES["process_nothing_new"].format(folder=str(run.session))
    outcome = MESSAGES["process_done"].format(folder=str(run.session))
    if run.skipped:
        outcome += " " + MESSAGES["process_skipped"].format(count=run.skipped)
    if run.voices is not None:
        outcome += _players_outcome(run.voices) + " " + _voices_outcome(run.voices)
    return outcome


def notes_outcome(run, terminal):
    if terminal is None:
        if run.cancel_at is not None:
            return MESSAGES["build_notes_cancelled"]
        return _with_exit_code(MESSAGES["build_notes_failed"], run)
    if terminal["type"] == "cancelled":
        return MESSAGES["build_notes_cancelled"]
    if terminal["type"] == "error":
        return MESSAGES[NOTES_ERRORS.get(terminal["kind"], "build_notes_failed")]
    text = MESSAGES["build_notes_done"].format(session=run.session.name, **{
        key: terminal[key] for key in ("created", "updated", "facts", "hooks")})
    if terminal["unusable"]:
        text += " " + MESSAGES["build_notes_done_unusable"].format(unusable=terminal["unusable"])
    return text


OUTCOMES = {"process": plain_outcome, "relabel": relabel_outcome, "resplit": resplit_outcome,
            "notes": notes_outcome}


class LogAction:
    """The "See the log" button: which log it opens right now, and whether the last attempt to open it failed.

    `open_file(path)` returns success; with no opener, or a runner with no log, the button never shows.
    """

    def __init__(self, open_file):
        self._open_file = open_file
        self._after = None
        self._path = None
        self._failed = False
        self.tip = ""

    @property
    def shown(self):
        return self._path is not None

    def ended(self, run, terminal, outcome):
        """A run just ended with `outcome`; the log stays on offer for as long as that outcome is the status."""
        path = run.runner.log_path
        self._after = (path, outcome) if path is not None and log_offered(run, terminal) else None

    def update(self, run, stalled, outcome, recording):
        """Work out the log on offer for this tick: a stalled run's, or the latest failed run's while its outcome shows."""
        self._path = None
        if self._open_file is not None:
            if run is not None:
                self._path = run.runner.log_path if stalled else None
            elif self._after is not None and not recording and outcome == self._after[1]:
                self._path = self._after[0]
        self._failed = self._failed and self._path is not None
        self.tip = MESSAGES["process_log_tip"].format(path=str(self._path)) if self._path is not None else ""

    def annotate(self, status):
        return status + " " + MESSAGES["process_log_open_failed"] if self._failed else status

    def open(self):
        if self._path is None:
            return
        try:
            opened = bool(self._open_file(self._path))
        except OSError:
            opened = False
        self._failed = not opened
