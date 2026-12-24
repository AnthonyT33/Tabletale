"""Campaigns for the review dialog tests, and the view-model over them."""
from datetime import datetime
from pathlib import Path

from encyclopedia_fakes import write_log
from memory_audit_helpers import ids, pair_id, pc, person
from memory_map_fakes import lnk
from memory_select_fakes import S1, S2, S3, ent, fct, hk, write_store

from core.memory_store import LogEntry

NOW = datetime(2026, 12, 24, 10, 11, 12)
BACKUP_NAME = "2026-12-24_101112-merge"
TABLE_TALK_NOTE = "The party ordered pizza and rolled dice at the mill."
RANDY_LABEL = "Randy (person, PC played by Nolan; facts: 13)"
MOONSHADE_LABEL = "Moonshade Man (person, NPC; facts: 6)"
ROWS_EMPTY = ("No suggestions right now. If something is stored twice under different names, "
              "open Merge two entries.")
BUSY = ("Tabletale is working on a session. You can look around, but nothing can be changed here "
        "until it finishes.")
ENTRY_GONE = "One of these entries isn't there any more. The list has been updated."
UNFINISHED_START = ("The merge stopped partway. Nothing was lost: merge the same two entries again to "
                    "finish it. A copy from before is in ")
NOT_STARTED_START = "Couldn't make a safety copy of the campaign memory, so nothing was changed. "
NOT_SAVED_START = "Couldn't save your answer. Check that you can save files in "
PLAYERS_UNREADABLE = ("Couldn't read who plays whom, so suggestions about players are missing. Open Setup "
                      'and choose "Add a campaign" with the same name to save them again.')


def preview(drop_label, keep_label, drop_name):
    return (f"{drop_label} becomes part of {keep_label}. Its facts, connections and quests move over, "
            f'and "{drop_name}" stays as another name, so later sessions find the right entry.')


def notes(prefix, count, session):
    """`count` facts too short and too different to be taken for repeats of each other."""
    return tuple(fct(f"{session}-{prefix}{i}", f"{prefix} deed {i}.", session) for i in range(count))


def n_entities():
    """The owner's case: two names for one character that share no spelling, and others that refer to both."""
    return [
        pc("randy", "Randy", "Nolan", first_seen=S2, facts=notes("Randy", 13, S2)),
        person("moonshade-man", "Moonshade Man", first_seen=S1, facts=notes("Stranger", 6, S1)),
        person("mother-vell", "Mother Vell", first_seen=S1, facts=notes("Vell", 2, S1),
               links=(lnk("person-randy", "trusts", S1), lnk("person-moonshade-man", "fears", S1))),
        person("wren", "Wren", first_seen=S1, facts=notes("Wren", 2, S1)),
        ent("place-wren", "Wren", first_seen=S1, facts=notes("Brook", 2, S1)),
        ent("item-amber-lamp", "amber lamp", first_seen=S1, facts=notes("Lamp", 2, S1)),
    ]


def n_hooks():
    return (hk("hook-lantern", "The lantern is missing.", about=("person-randy", "person-moonshade-man")),
            hk("hook-cloak", "The cloak was found.", about=("person-moonshade-man",)))


def n_log():
    def entry(session, created, updated):
        return LogEntry(session=session, saved_at="2026-12-02T10:30:05", in_world_date="", summary="Deeds.",
                        created=created, updated=updated, facts=(), hooks=(), rejected=())

    return (entry(S1, ("person-moonshade-man",), ()),
            entry(S2, ("person-randy",), ("person-moonshade-man",)),
            entry(S3, (), ("person-randy", "person-moonshade-man")))


def write_campaign(campaign, entities, hooks=(), log=(), party=None):
    campaign = write_store(campaign, entities, hooks)
    for entry in log:
        write_log(campaign, entry)
    if party is not None:
        rows = "".join(f'"{player}" = "{character}"\n' for player, character in party.items())
        (campaign / "campaign.toml").write_text("[party]\n" + rows, encoding="utf-8")
    return campaign


def write_n(campaign):
    return write_campaign(campaign, n_entities(), n_hooks(), n_log(),
                          party={"Jordan": "Dungeon Master", "Nolan": "Randy"})


def review_entities():
    """One suggestion of each sort the dialog treats differently, plus a second unsure one to dismiss earlier.

    The entry to merge into sorts after the other by id and name, so a first-in-the-list preselection is wrong.
    """
    return [
        person("moonshade-man", "Moonshade Man", first_seen=S2, facts=notes("Stranger", 2, S2)),
        person("moonshade-men", "Moonshade Men", first_seen=S1, facts=notes("Visitor", 3, S1)),
        person("thorn", "Thorn", first_seen=S1, facts=notes("Thorn", 2, S1),
               links=(lnk("person-gone", "fears", S1),)),
        ent("place-old-mill", "Old Mill", first_seen=S2,
            facts=(fct(f"{S2}-mill1", TABLE_TALK_NOTE, S2), fct(f"{S2}-mill2", "The wheel is broken.", S2))),
        ent("item-brass-key", "Brass Key", first_seen=S1, facts=notes("Key", 1, S1)),
        ent("item-red-cloak", "Red Cloak", first_seen=S1, facts=notes("Cloak", 1, S1)),
    ]


DUPLICATE_ROW = ('"Moonshade Man" may be the same person as "Moonshade Men": '
                 '"Moonshade Man" is spelled like "Moonshade Men".')
DANGLING_ROW = "Thorn links to person-gone, which is not in the campaign memory."
TABLE_TALK_ROW = ('This note about Old Mill mentions "dice", "pizza", so it may be table talk rather than '
                  "something that happened in the game.")
KEY_ROW = "Brass Key appears in one note from one session and nothing links to it, so it may be a misheard name."
CLOAK_ROW = "Red Cloak appears in one note from one session and nothing links to it, so it may be a misheard name."
DUPLICATE_ID = pair_id("person-moonshade-man", "person-moonshade-men")
CLOAK_ID = ids("singleton", "item-red-cloak")


def write_review(campaign, rejected=()):
    hooks = (hk("hook-wheel", "Fix the wheel.", about=("place-old-mill",)),)
    log = (LogEntry(session=S1, saved_at="2026-12-02T10:30:05", in_world_date="", summary="Arrived.",
                    created=("person-thorn",), updated=(), facts=(), hooks=(), rejected=()),)
    campaign = write_campaign(campaign, review_entities(), hooks, log)
    if rejected:
        listed = ", ".join(f'"{i}"' for i in rejected)
        (campaign / "memory" / "audit_rejected.json").write_text(f'{{"rejected": [{listed}]}}', encoding="utf-8")
    return campaign


def snapshot(campaign, *, answers=True):
    """Every file under `memory/` as bytes; `answers=False` leaves out the dismissed list."""
    memory = Path(campaign) / "memory"
    return {p.relative_to(memory).as_posix(): p.read_bytes() for p in sorted(memory.rglob("*"))
            if p.is_file() and (answers or p.name != "audit_rejected.json")}


class ReviewRig:
    """A campaign folder under `<tmp>/data/Camp`, an app folder with no players, and a job that can be switched on."""

    def __init__(self, tmp_path):
        self.campaign = Path(tmp_path) / "data" / "Camp"
        self.app_dir = Path(tmp_path) / "app"
        self.app_dir.mkdir()
        (self.app_dir / "config.toml").write_text("", encoding="utf-8")
        self.running = False

    def open(self):
        from app.memory_review_vm import MemoryReviewViewModel
        return MemoryReviewViewModel(self.campaign, app_dir=self.app_dir, busy=lambda: self.running,
                                     now=lambda: NOW)

    def backups(self):
        folder = self.campaign / "memory_backups"
        return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


def index_of(labels, start):
    (found,) = [i for i, label in enumerate(labels) if label.startswith(start)]
    return found


def pick_two(vm, first, second):
    """Pick two entries by how their labels start, then ask."""
    vm.pick_first(index_of(vm.state().first, first))
    vm.pick_second(index_of(vm.state().second, second))
    vm.ask_manual()
