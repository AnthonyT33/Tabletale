"""The texts the Process tab shows while a run goes and when it ends; no Qt."""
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
    if run.mode == "resplit":
        return MESSAGES["resplit_running"].format(session=run.session.name)
    return MESSAGES["process_running"].format(session=run.session.name)


def step_text(run):
    return MESSAGES["process_step_" + run.tracker.step]


def relabel_outcome(run, terminal):
    if terminal is not None and terminal["type"] == "done":
        return MESSAGES["naming_saved"].format(folder=str(run.session))
    kind = terminal["kind"] if terminal is not None and terminal["type"] == "error" else None
    return MESSAGES[RELABEL_ERRORS.get(kind, "naming_save_stopped")]


def resplit_outcome(run, terminal):
    if terminal is None:
        return MESSAGES["resplit_failed"]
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


def plain_outcome(run, terminal):
    if terminal is None:
        return MESSAGES["process_cancelled" if run.cancel_at is not None else "process_failed"]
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
        outcome += " " + _voices_outcome(run.voices)
    return outcome


OUTCOMES = {"process": plain_outcome, "relabel": relabel_outcome, "resplit": resplit_outcome}
