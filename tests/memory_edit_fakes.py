"""The campaign used by the background and fact editing tests: Randy has an entry and three facts, Ra has none."""
import os
from datetime import datetime
from pathlib import Path

from encyclopedia_fakes import write_log
from memory_fakes import S, make_camp
from memory_map_fakes import lg
from memory_select_fakes import ent, fct, write_store

NOW = datetime(2026, 12, 23, 10, 0, 0)
PARTY = {"Nolan": "Randy", "Anthony": "Ra", "Quinn": "Dungeon Master"}
RANDY = "person-randy"
MILL = "place-mill"
A, B, C = "Randy owes Vael gold.", "Randy grew up by the sea.", "Randy keeps a red cloak."

BUSY = ("Tabletale is working on a session, so nothing can be saved here until it ends. "
        "What you typed stays.")
NOT_SAVED_START = "Couldn't save. Check the drive has free space and that you can save files in "
NOT_SAVED_END = ", then try again."


def unreadable(path):
    return f"Couldn't read the campaign memory file {path}. Fix or move that file, then open this again."


def too_long_background(count):
    return f"That is {count} characters and the limit is 2000. Shorten it, then press Save again."


def randy(**over):
    fields = {"role": "pc", "player": "Nolan", "first_seen": S,
              "facts": (fct(f"{S}-f1", A, S), fct(f"{S}-f2", B, S), fct(f"{S}-f3", C, S))}
    return ent(RANDY, "Randy", **{**fields, **over})


def write_party(campaign, party):
    rows = "".join(f'"{player}" = "{character}"\n' for player, character in party.items())
    (campaign / "campaign.toml").write_text("[party]\n" + rows, encoding="utf-8")


def fixture_h(root, extra=(), party=PARTY, randy_entry=None):
    camp = make_camp(Path(root))
    write_store(camp.dir, [randy_entry or randy(), ent(MILL, "The Mill", first_seen=S), *extra])
    write_log(camp.dir, lg(S, "Arrived.", created=(RANDY, MILL)))
    if party is not None:
        write_party(camp.dir, party)
    return camp


def fixture_n(root):
    """Fixture H plus a faction that is also called by another name."""
    return fixture_h(root, extra=[ent("faction-black-hand", "Black Hand", aliases=("The Hand",), first_seen=S)])


def app_dir(root):
    path = Path(root) / "app"
    path.mkdir(exist_ok=True)
    (path / "config.toml").write_text("", encoding="utf-8")
    return path


def store_of(campaign):
    from core.memory_store import load_store
    return load_store(campaign)


def entry(campaign, entity_id=RANDY):
    return store_of(campaign).entities[entity_id]


def fact_of(campaign, text, entity_id=RANDY):
    (found,) = [f for f in entry(campaign, entity_id).facts if f.text == text]
    return found


def fact_texts(campaign, entity_id=RANDY):
    return [f.text for f in entry(campaign, entity_id).facts]


def files_under(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(Path(folder).rglob("*"))
            if p.is_file()}


def fail_replacing(patch, matches):
    """The disk refuses to put in place any file for which `matches(path)` is true."""
    real = os.replace

    def replace(source, target, *args, **kwargs):
        if matches(Path(target)):
            raise OSError(28, "No space left on device")
        return real(source, target, *args, **kwargs)

    patch.setattr(os, "replace", replace)


class JobSwitch:
    """Stands in for the Process tab's child: flip `running` to start or end a job."""

    running = False

    def __call__(self):
        return self.running
