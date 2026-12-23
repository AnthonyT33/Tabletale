"""The wizard's campaign page, with no Qt: the name, players, call size and glossary being typed, and saving them."""
from app.messages import MESSAGES
from app.paths import CampaignNameError, check_campaign_name, create_campaign
from core.campaign import PartyError, clean_on_call, clean_party, default_on_call, glossary_prompt, save_campaign
from core.settings import load_settings
from core.wizard import effective_data_root, mark_done

STARTING_ROW = ("", "Dungeon Master")


class CampaignPage:
    def __init__(self, settings_dir, default_data_root):
        self._settings_dir = settings_dir
        self._default_data_root = default_data_root
        self._name = ""
        self._rows = [STARTING_ROW]
        self._on_call = None
        self._glossary = ""
        self._notice = ""
        self.saved = None

    @staticmethod
    def _text(*values):
        if not all(isinstance(v, str) for v in values):
            raise ValueError("expected text")

    def _index(self, i):
        if not 0 <= i < len(self._rows):
            raise ValueError(f"no player row {i}")

    def set_name(self, text, active):
        if not active:
            return
        self._text(text)
        self._name = text

    def add_player(self, active):
        if active:
            self._rows.append(("", ""))

    def set_player(self, i, name, character, active):
        if not active:
            return
        self._text(name, character)
        self._index(i)
        self._rows[i] = (name, character)

    def remove_player(self, i, active):
        if not active:
            return
        self._index(i)
        del self._rows[i]

    def set_on_call(self, text, active):
        if not active:
            return
        self._text(text)
        self._on_call = text

    def set_glossary(self, text, active):
        if not active:
            return
        self._text(text)
        self._glossary = text

    def _shown_on_call(self):
        return self._on_call if self._on_call is not None else str(default_on_call(self._rows))

    def save(self, attempt):
        """Create or reuse the folder, write its campaign file, mark the step done: "ok", "failed" or "refused"."""
        self._notice = ""
        try:
            name = check_campaign_name(self._name)
            party = clean_party(self._rows)
            on_call = clean_on_call(self._shown_on_call())
            glossary = glossary_prompt(self._glossary)
        except CampaignNameError as exc:
            return self._refuse(str(exc))
        except PartyError as exc:
            return self._refuse(exc.kind, name=exc.name)
        root = effective_data_root(load_settings(self._settings_dir), self._default_data_root)
        try:
            folder = create_campaign(root, name)
        except OSError as exc:
            attempt.note(exc)
            attempt.report("campaign_failed")
            return self._refuse("campaign_failed", path=root)
        try:
            save_campaign(folder, party, on_call, glossary)
        except OSError as exc:
            attempt.note(exc)
            attempt.report("players_save_failed")
            return self._refuse("players_save_failed", path=folder)
        result = mark_done(self._settings_dir, "campaign", on_failure=attempt.note)
        if result == "ok":
            self.saved = folder.name
        return result

    def _refuse(self, kind, **fields):
        self._notice = MESSAGES[kind].format(**fields)
        return "refused"

    def fields(self, page, locked):
        if page != "campaign":
            return {}
        return dict(campaign_name=self._name, players=tuple(self._rows),
                    on_call=self._shown_on_call(), glossary=self._glossary,
                    campaign_enabled=not locked, campaign_notice=self._notice)
