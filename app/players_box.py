"""The rules of the Process tab's "Players this session" box: what it shows and takes; no Qt."""
from app.messages import MESSAGES
from app.session_clips import audio_deleted
from core.campaign import CAMPAIGN_FILE, overlay_campaign
from core.config import config_path, read_config
from core.session import MANIFEST
from core.session_players import (MAX_PLAYERS, PLAYERS_FILE, players_in_effect, save_session_players,
                                  unused_headcount)
from core.speaker_count import parse_voice_count


class NoPlayers:
    """Stands in without a box: empty, off, and never pending."""

    def view(self, listing, selected, idle):
        return {}

    def status(self, text):
        return text

    def take(self, listing, selected, idle, text):
        return True

    def when_pending(self, listing, selected, open_resplit):
        return None


def _stamp(path):
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


class PlayersBox:
    """`app_dir` holds the config file. `listing` and `selected` are the Process tab's sessions and selected index.

    Text that was refused or could not be saved stays on show, with its notice, until the box takes other text,
    is switched off, or another session is selected."""

    def __init__(self, app_dir):
        self._app_dir = app_dir
        self._session = None
        self._seen = None
        self._known = (0, False)
        self._drop()

    def _drop(self):
        self._draft, self._notice = None, ""

    def _select(self, listing, selected):
        session = listing[selected][0] if selected >= 0 else None
        if session != self._session:
            self._session = session
            self._drop()
        return session

    def _read(self, session):
        """(players in effect, recording deleted), read again only when one of the files behind them changed."""
        if session is None:
            return 0, False
        files = (session / PLAYERS_FILE, session / MANIFEST, session.parent.parent / CAMPAIGN_FILE,
                 config_path(self._app_dir))
        seen = (session, *map(_stamp, files))
        if seen != self._seen:
            self._seen, self._known = seen, (self._players(session), audio_deleted(session))
        return self._known

    def _players(self, session):
        try:
            final = overlay_campaign(read_config(self._app_dir), session.parent.parent).get("final", {})
        except (OSError, ValueError):
            final = {}
        try:
            return players_in_effect(session, final)[0]
        except (ValueError, TypeError):
            return 0

    def view(self, listing, selected, idle):
        """The box's ProcessState fields."""
        session = self._select(listing, selected)
        players, deleted = self._read(session)
        enabled = idle and session is not None and not deleted
        if not enabled:
            self._drop()
        return {"players": self._draft if self._draft is not None else str(players or ""),
                "players_enabled": enabled,
                "players_tip": MESSAGES["session_players_audio_removed" if deleted else "session_players_hint"]}

    def status(self, text):
        return self._notice or text

    def take(self, listing, selected, idle, text):
        """Save `text` for the selected session; False when it was refused or could not be saved."""
        session = self._select(listing, selected)
        players, deleted = self._read(session)
        if not idle or session is None or deleted:
            return True
        typed = text.strip()
        if typed in ("", str(players or "")):
            self._drop()
            return True
        count = parse_voice_count(typed)
        if count is None or count > MAX_PLAYERS:
            return self._keep(text, "session_players_bad")
        if count != players:
            try:
                save_session_players(session, count)
            except OSError:
                return self._keep(text, "session_players_not_saved")
            self._seen = None
        self._drop()
        return True

    def _keep(self, text, notice):
        self._draft, self._notice = text, MESSAGES[notice]
        return False

    def when_pending(self, listing, selected, open_resplit):
        """`open_resplit()` when the selected session's own number was not used by its last speaker run."""
        session = self._select(listing, selected)
        if session is None or unused_headcount(session) is None:
            return None
        return open_resplit()
