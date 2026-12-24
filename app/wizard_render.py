"""Wizard display text for the token, download and install lines, as pure functions of the page's state."""
from app.messages import MESSAGES
from app.wizard_state import MB
from core.model_download import WHISPER_REPOS


def token_line(verifying, token_ok, mask):
    if verifying:
        return MESSAGES["token_checking"]
    if token_ok:
        return MESSAGES["token_ok"].format(masked=mask)
    if mask is not None:
        return MESSAGES["token_saved"].format(masked=mask)
    return ""


def model_names(items):
    """The models in a download list, as the progress line names them."""
    names = {repo: name for name, repo in WHISPER_REPOS.items()}
    whisper = ", ".join(f"Whisper {names[item.repo]}" for item in items if item.repo in names)
    return f"{whisper} and pyannote"


def download_status(downloading, progress, downloaded):
    """(line, progress) for the download: running, finished or neither."""
    if downloading:
        if progress is None:
            return MESSAGES["download_preparing"], 0
        done, total, models = progress
        return (MESSAGES["download_progress"].format(models=models, done_mb=round(done / MB),
                                                     total_mb=round(total / MB)),
                done * 100 // total if total else 0)
    if downloaded:
        return MESSAGES["download_done"], 100
    return "", None


def install_plan(checking, plan):
    if checking:
        return MESSAGES["install_checking"]
    if plan is not None:
        return MESSAGES[plan.text_key].format(**plan.text_params)
    return ""


def install_line(installing, installed):
    if installing:
        return MESSAGES["install_running"]
    return MESSAGES["install_done"] if installed else ""
