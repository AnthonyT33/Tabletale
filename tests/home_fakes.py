"""The Home fixtures: the party file, the rows Home must show for the briefing fixture, and a main-window rig."""
from pathlib import Path

from encyclopedia_fakes import BF_BRIEFING, write_bf
from memory_select_fakes import ent, hk, write_store

from core.campaign import save_campaign

PARTY = {"Dee": "Narrator", "Ann": "Pip", "Bo": "  ", "Cal": "Rook\n  the  Bold"}

NO_CAMPAIGN = "Choose or create a campaign at the top to see it here."
STORY_EMPTY = ("The story so far shows here after you press Build notes on the Process tab, "
               "or save your AI's reply for a session in the AI hand-off window.")
PARTY_UNREADABLE = ("Couldn't read who plays whom from this campaign's settings. "
                    "Open Setup and choose \"Add a campaign\" with the same name to save them again.")
BRIEFING_HEADINGS = ("Last sessions", "People and factions to remember", "Quests afoot")
TRIGGER_PREFIX = "Brings it back"

PARTY_ROWS = [
    ("The party", "", "heading"),
    ("Dee, Dungeon Master", "", ""),
    ("Ann plays Pip", "", ""),
    ("Bo", "", ""),
    ("Cal plays Rook the Bold", "", ""),
]
STORY_ROWS = [(text, alignment, "heading" if text in BRIEFING_HEADINGS else "")
              for text, _target, alignment in BF_BRIEFING if not text.startswith(TRIGGER_PREFIX)]
HOME_BF = [*PARTY_ROWS, *STORY_ROWS]

JF_ROWS = [("The party", "", "heading"), ("Dee, Dungeon Master", "", ""), (STORY_EMPTY, "", "note")]


def memory_unreadable(path):
    return (f"Couldn't read the campaign memory file {path}, so the story so far can't be shown. "
            "Fix or move that file, then open Home again.")


def home_state(rows, title="Camp", message=""):
    """The exact HomeState for `(text, alignment, kind)` rows."""
    from app.home_vm import HomeState
    return HomeState(message=message, title=title, lines=tuple(r[0] for r in rows),
                     line_alignments=tuple(r[1] for r in rows), line_kinds=tuple(r[2] for r in rows))


def texts_of(rows):
    return [r[0] for r in rows]


def write_pf(campaign, party=None):
    Path(campaign).mkdir(parents=True, exist_ok=True)
    save_campaign(campaign, PARTY if party is None else party, 3, "x")
    return Path(campaign)


def write_home_bf(root, name="Camp"):
    """The briefing fixture plus the party file under `<root>/data/<name>`; returns that folder."""
    return write_pf(write_bf(root, name))


def write_jf(root, name="Camp"):
    campaign = write_store(Path(root) / "data" / name, (ent("person-x", "X"),),
                           (hk("hook-x", "Seed.", status="open", about=("person-x",)),))
    return write_pf(campaign, {"Dee": ""})


class SessionFake:
    """A recording session that only counts its start and stop calls."""

    def __init__(self, rig, campaign_dir):
        from core.recording import Poll
        self.rig = rig
        self.campaign_dir = campaign_dir
        self.run_start = 100.0
        self.state = "recording"
        self.devices = {"mic": "Headset Mic", "table": "Speakers [Loopback]"}
        self.session_dir = None
        self.start_calls = 0
        self.stop_calls = 0
        self.poll_result = Poll({"mic": None, "table": None}, {"mic": "pass", "table": "pass"}, [], [])

    def start(self, **kwargs):
        self.start_calls += 1
        resume_dir = kwargs.get("resume_dir")
        if resume_dir is None:
            self.rig.fresh += 1
            self.session_dir = self.campaign_dir / "sessions" / f"s{self.rig.fresh}"
            self.session_dir.mkdir(parents=True)
        else:
            self.session_dir = resume_dir

    def stop(self):
        self.stop_calls += 1
        return []

    def poll(self, now):
        return self.poll_result

    def elapsed(self, now):
        return now - self.run_start


class HomeRig:
    """A recording view-model over fake sessions, with the Home and Campaign view-models on one campaign."""

    def __init__(self, root, *, fixture="bf", others=(), select="Camp"):
        from app.encyclopedia_vm import EncyclopediaViewModel
        from app.home_vm import HomeViewModel
        from app.viewmodel import RecordingViewModel
        self.root = Path(root)
        self.campaign = write_home_bf(root) if fixture == "bf" else write_jf(root)
        for name in others:
            (self.root / "data" / name).mkdir()
        self.sessions = []
        self.fresh = 0
        self.vm = RecordingViewModel(self.root / "data", self.root / "settings", self.make)
        if select is not None:
            self.vm.select_campaign(select)
        self.home_vm = HomeViewModel()
        self.encyclopedia_vm = EncyclopediaViewModel()

    def make(self, campaign_dir):
        session = SessionFake(self, campaign_dir)
        self.sessions.append(session)
        return session

    @property
    def starts(self):
        return sum(s.start_calls for s in self.sessions)

    @property
    def stops(self):
        return sum(s.stop_calls for s in self.sessions)

    def window(self, *, home=True):
        from app.window import RecordingWindow
        return RecordingWindow(self.vm, encyclopedia_vm=self.encyclopedia_vm,
                               home_vm=self.home_vm if home else None)
