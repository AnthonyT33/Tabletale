"""Write a small demo campaign (a 5e game, three sessions of notes) so the encyclopedia has something to show.

    python tools/seed_demo_campaign.py                       # into the app's default data folder
    python tools/seed_demo_campaign.py --data-root D:\\DnD   # into another data folder
    python tools/seed_demo_campaign.py --name "My Test"      # under another campaign name

It creates `<data root>/<name>/` with `campaign.toml`, `campaign_notes.md` and a `memory/` folder in the exact
format the app reads. Pick that campaign in the app and open the Campaign tab. Nothing existing is deleted; if
the campaign already has memory, the script stops unless you pass `--force`, which overwrites only the files
it writes.
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.paths import app_paths, create_campaign  # noqa: E402
from core.campaign import save_campaign  # noqa: E402
from core.memory_store import (  # noqa: E402
    AlignmentChange, Entity, Fact, Hook, Link, entity_toml, hooks_toml, log_toml,
)

S1, S2, S3 = "2026-12-01_1900", "2026-12-08_1900", "2026-12-15_1900"

PARTY = {"Maya": "Selwyn Thorne", "Dev": "Brakka Stonefist", "Priya": "Tilly Brambleford", "Sam": "Orin Vale"}

# People: the four player characters first.
SELWYN, BRAKKA, TILLY, ORIN = ("person-selwyn-thorne", "person-brakka-stonefist",
                               "person-tilly-brambleford", "person-orin-vale")
# People: non-player characters.
HESPER, RHOSWEN, MARL, VESPER = ("person-mayor-hesper-dunmore", "person-captain-rhoswen-ashe",
                                 "person-old-marl", "person-vesper-crowe")
ODALYS, GRIBBLE, ISOLDE, PERPETUA = ("person-sister-odalys", "person-gribble", "person-lady-isolde-varn",
                                     "person-magistrate-perpetua-valdemar-ashgrove")
KESH = "person-kesh"
# Places, factions, items, threads.
ASHENMERE, CHAPEL, BARROW, HERON = "place-ashenmere", "place-drowned-chapel", "place-hollow-barrow", "place-gilded-heron"
MERE_ROAD = "place-mere-road"
VIGIL, LANTERN, GUILD = "faction-ashen-vigil", "faction-order-of-the-pale-lantern", "faction-merchants-guild"
CROWN, LAMP, LEDGER, KEY = ("item-crown-of-hollow-stars", "item-lantern-of-pale-fire", "item-dunmores-ledger",
                            "item-silver-key")
HEIR, BELLS, POISON = "thread-the-missing-heir", "thread-the-drowned-bells", "thread-the-poisoned-mere"


def person(entity_id, name, **fields):
    fields.setdefault("role", "npc")
    return Entity(id=entity_id, kind="person", name=name, **fields)


def thing(entity_id, name, **fields):
    return Entity(id=entity_id, kind=entity_id.split("-", 1)[0], name=name, **fields)


def fact(fact_id, text, session, **fields):
    return Fact(id=fact_id, text=text, session=session, **fields)


def align(*pairs):
    return tuple(AlignmentChange(value, session) for value, session in pairs)


def entities():
    return (
        # Player characters: no alignment (it is only for NPCs and factions).
        person(SELWYN, "Selwyn Thorne", role="pc", player="Maya", first_seen=S1, status="alive",
               summary="Human cleric of the Dawn Father. Carries the party's healing and its conscience.",
               aliases=("Sel",),
               facts=(fact("f1", "Swore to find who is poisoning the mere.", S1, known_by="party"),
                      fact("f2", "Is secretly afraid of deep water.", S2, known_by="dm", in_game=False)),
               links=(Link(RHOSWEN, "trusts", S2), Link(ODALYS, "prays with", S2))),
        person(BRAKKA, "Brakka Stonefist", role="pc", player="Dev", first_seen=S1, status="alive",
               summary="Half-orc barbarian, raised by dwarves. Hits things.",
               facts=(fact("f1", "Wears a silver tooth taken from the Barrow's guardian.", S3, known_by="party"),),
               links=(Link(GRIBBLE, "bargains with", S2),)),
        person(TILLY, "Tilly Brambleford", role="pc", player="Priya", first_seen=S1, status="alive",
               summary="Halfling rogue with sticky fingers and a good heart.",
               facts=(fact("f1", "Pocketed the silver key from Dunmore's desk.", S2, known_by="characters",
                           characters=(TILLY, ORIN)),
                      fact("f2", "Dunmore never noticed the key was gone.", S2, known_by="dm", in_game=False,
                           contradicts="f1")),
               links=(Link(KEY, "carries", S2), Link(HESPER, "robbed", S2))),
        person(ORIN, "Orin Vale", role="pc", player="Sam", first_seen=S1, status="alive",
               summary="Elf wizard, scholar of drowned cities.",
               aliases=("the Quiet One",),
               facts=(fact("f1", "Can read the old script on the chapel bells.", S2, known_by="party"),),
               links=(Link(CROWN, "studies", S3), Link(CHAPEL, "mapped", S2))),
        # Allies, neutrals and enemies, some of whom change sides.
        person(HESPER, "Mayor Hesper Dunmore", first_seen=S1, status="alive",
               summary="Smiling mayor of Ashenmere. Pays the party well and explains little.",
               aliases=("the Mayor", "Hesper"),
               alignment=align(("neutral", S1), ("ally", S2), ("enemy", S3)),
               facts=(fact("f1", "Hired the party to find the missing heir.", S1, known_by="party"),
                      fact("f2", "Keeps a ledger of payments to the Pale Lantern.", S2, known_by="characters",
                           characters=(TILLY,)),
                      fact("f3", "Is the Pale Lantern's paymaster and wants the heir dead.", S3, known_by="dm",
                           in_game=False),
                      fact("f4", "Turned on the party at the Drowned Chapel.", S3, known_by="party")),
               links=(Link(ASHENMERE, "rules", S1), Link(LANTERN, "pays", S3), Link(VIGIL, "commands", S1),
                      Link(LEDGER, "owns", S2))),
        person(RHOSWEN, "Captain Rhoswen Ashe", first_seen=S1, status="alive",
               summary="Grim captain of the Ashen Vigil. Four rounds from a pension and every one a fight.",
               alignment=align(("ally", S1)),
               facts=(fact("f1", "Lost half her watch to the mere sickness.", S1, known_by="party"),
                      fact("f2", "Suspects the mayor but has no proof.", S2, known_by="characters",
                           characters=(SELWYN,))),
               links=(Link(VIGIL, "leads", S1), Link(HESPER, "suspects", S2))),
        person(MARL, "Old Marl", first_seen=S1, status="alive",
               summary="Ferryman of the Mere road. Speaks in riddles, keeps his own counsel.",
               alignment=align(("neutral", S1)),
               facts=(fact("f1", "Has ferried the same hooded passenger every new moon for ten years.", S1,
                           known_by="party"),),
               links=(Link(MERE_ROAD, "ferries on", S1),)),
        person(VESPER, "Vesper Crowe", aliases=("the Gravewarden", "Mother Crow"), first_seen=S2, status="alive",
               summary="Cloaked leader of the Pale Lantern, who rings the drowned bells at night.",
               alignment=align(("enemy", S2)),
               facts=(fact("f1", "Is not a cultist at all but the heir's own aunt.", S3, known_by="dm",
                           in_game=False),
                      fact("f2", "Rang the drowned bells to wake the Barrow.", S2, known_by="party")),
               links=(Link(LANTERN, "leads", S2), Link(BELLS, "rings", S2), Link(CHAPEL, "haunts", S2))),
        person(ODALYS, "Sister Odalys", first_seen=S1, status="alive",
               summary="Chapel keeper who heals the sick and knows more than she says.",
               alignment=align(("neutral", S1), ("ally", S2)),
               facts=(fact("f1", "Hid the heir in the cellar of the Gilded Heron.", S2, known_by="characters",
                           characters=(SELWYN,)),),
               links=(Link(HERON, "hides the heir in", S2), Link(SELWYN, "trusts", S2))),
        person(GRIBBLE, "Gribble the Honest", first_seen=S2, status="alive",
               summary="A goblin trader whose honesty is a matter of price.",
               aliases=("Gribble",),
               alignment=align(("neutral", S2), ("ally", S3)),
               facts=(fact("f1", "Sells maps of the Barrow, some true.", S2, known_by="party"),),
               links=(Link(GUILD, "pays dues to", S2), Link(BARROW, "mapped", S2))),
        person(ISOLDE, "Lady Isolde Varn", first_seen=S3, status="dead",
               summary="The drowned heir's mother, a restless ghost in the chapel.",
               facts=(fact("f1", "Was poisoned by someone close to the family.", S3, known_by="party"),),
               links=(Link(CHAPEL, "haunts", S3), Link(CROWN, "was buried with", S3))),
        person(PERPETUA, "Magistrate Perpetua Valdemar-Ashgrove of the Drowned Bells", first_seen=S3,
               status="alive",
               summary="Self-styled judge of the Pale Lantern, with a title longer than her patience.",
               alignment=align(("enemy", S3)),
               facts=(fact("f1", "Tried to have Tilly hanged for the theft of the key.", S3, known_by="party"),),
               links=(Link(LANTERN, "judges for", S3),)),
        person(KESH, "Kesh", first_seen=S2, status="dead",
               summary="Kobold trap-builder who guarded the Barrow's door.",
               alignment=align(("enemy", S2)),
               facts=(fact("f1", "Died laughing.", S2, known_by="party"),),
               links=(Link(BARROW, "guarded", S2),)),
        # Places.
        thing(ASHENMERE, "Ashenmere", first_seen=S1,
              summary="A fog-bound market town on the edge of the Mere, ringed by a leaning timber wall.",
              facts=(fact("f1", "The curfew bell has not rung since the sickness began.", S1, known_by="party"),),
              links=(Link(MERE_ROAD, "is reached by", S1),)),
        thing(MERE_ROAD, "The Mere Road", first_seen=S1,
              summary="A causeway of black planks over the fens, six miles long and never dry."),
        thing(CHAPEL, "The Drowned Chapel", first_seen=S2, status="flooded",
              summary="A chapel half-sunk in the Mere, its bells still ringing under the water.",
              facts=(fact("f1", "The bells ring in an old script that spells a name.", S2, known_by="characters",
                          characters=(ORIN,)),),
              links=(Link(BELLS, "holds", S2),)),
        thing(BARROW, "The Hollow Barrow", first_seen=S2,
              summary="An ancient burial mound, hollowed out and trapped by kobolds.",
              facts=(fact("f1", "Holds the Crown of Hollow Stars.", S3, known_by="party"),),
              links=(Link(CROWN, "holds", S3),)),
        thing(HERON, "The Gilded Heron", first_seen=S1,
              summary="Ashenmere's best inn and its worst-kept secret.",
              facts=(fact("f1", "Has a cellar with a false wall.", S2, known_by="characters",
                          characters=(SELWYN,)),)),
        # Factions.
        thing(VIGIL, "The Ashen Vigil", first_seen=S1, summary="Ashenmere's town watch, outmanned and underpaid.",
              alignment=align(("ally", S1))),
        thing(LANTERN, "The Order of the Pale Lantern", first_seen=S2,
              summary="A cult that worships drowned light and rings the bells at night.",
              alignment=align(("enemy", S2)),
              facts=(fact("f1", "Meets at the Drowned Chapel on every new moon.", S2, known_by="party"),),
              links=(Link(CHAPEL, "meets at", S2),)),
        thing(GUILD, "The Merchants' Guild of Ashenmere", first_seen=S1,
              summary="Pays for peace and does not care whose.",
              alignment=align(("neutral", S1))),
        # Items.
        thing(CROWN, "The Crown of Hollow Stars", first_seen=S3,
              summary="A cursed silver crown that shows its wearer drowned cities.",
              facts=(fact("f1", "Whoever wears it hears the bells.", S3, known_by="party"),),
              links=(Link(BARROW, "was hidden in", S3),)),
        thing(LAMP, "Lantern of Pale Fire", first_seen=S2,
              summary="A cold white lantern that reveals what is hidden in water."),
        thing(LEDGER, "Dunmore's Ledger", first_seen=S2,
              summary="Payments from the mayor's office to a name the party can't read.",
              facts=(fact("f1", "Every entry ends in a pale lantern drawn in ink.", S2, known_by="characters",
                          characters=(TILLY,)),),
              links=(Link(LANTERN, "pays", S2),)),
        thing(KEY, "The Silver Key", first_seen=S2,
              summary="A thin silver key stolen from the mayor's desk. It opens something small and old."),
        # Plot threads.
        thing(HEIR, "The Missing Heir", first_seen=S1,
              summary="The mayor wants the Varn child found. The child may not want to be."),
        thing(BELLS, "The Drowned Bells", first_seen=S2, summary="Bells that ring beneath the Mere at night."),
        thing(POISON, "The Poisoned Mere", first_seen=S1,
              summary="Something is fouling the fen water. Everyone who drinks it sickens."),
    )


def hooks():
    return (
        Hook("hook-find-the-varn-heir", "Find the missing Varn heir before the new moon.",
             "When the new moon rises over the Mere.", "paid_off", (HEIR, ODALYS, HESPER), S1, S3),
        Hook("hook-the-mayors-ledger", "Find out who the mayor pays and why.",
             "When someone reads the ledger aloud.", "open", (HESPER, LEDGER, TILLY), S2, S3),
        Hook("hook-ring-the-bells-silent", "Silence the drowned bells before the Barrow wakes.",
             "When the bells ring three times.", "open", (BELLS, CHAPEL, VESPER, ORIN), S2, S3),
        Hook("hook-the-silver-key", "Learn what the silver key opens.",
             "When the party reaches a small locked box.", "open", (KEY, TILLY), S2, S2),
        Hook("hook-who-poisons-the-mere", "Discover who is poisoning the fens.",
             "", "dropped", (POISON, SELWYN), S1, S2),
        Hook("hook-gribbles-debt", "Gribble wants his maps paid for in cold iron.",
             "When the party leaves the Barrow.", "paid_off", (GRIBBLE, BRAKKA), S2, S3),
    )


# (session, saved at, in-world date, summary, created, updated, facts, hooks, rejected)
def logs():
    ents = {e.id: e for e in entities()}
    def facts_of(session):
        return tuple(f"{e.id}/{f.id}" for e in ents.values() for f in e.facts if f.session == session)
    return (
        (S1, "2026-12-01T22:40:00", "the 3rd of Frost",
         "The party arrives in Ashenmere in a thick fog. Mayor Dunmore hires them to find the missing Varn heir "
         "and Captain Ashe shows them the sick in the watch-house. Old Marl ferries them across the Mere.",
         (SELWYN, BRAKKA, TILLY, ORIN, HESPER, RHOSWEN, MARL, ODALYS, ASHENMERE, MERE_ROAD, HERON, VIGIL,
          GUILD, HEIR, POISON), (), facts_of(S1), ("hook-find-the-varn-heir", "hook-who-poisons-the-mere"), ()),
        (S2, "2026-12-08T22:55:00", "the 9th of Frost",
         "Tilly lifts a silver key from the mayor's desk and finds his ledger. At the Drowned Chapel the bells ring "
         "under the water and Vesper Crowe appears. Gribble sells the party a map of the Hollow Barrow, and "
         "Kesh dies laughing in his own trap.",
         (VESPER, GRIBBLE, KESH, CHAPEL, BARROW, LANTERN, LAMP, LEDGER, KEY, BELLS),
         (SELWYN, BRAKKA, TILLY, ORIN, HESPER, ODALYS, HERON),
         facts_of(S2),
         ("hook-the-mayors-ledger", "hook-ring-the-bells-silent", "hook-the-silver-key",
          "hook-who-poisons-the-mere", "hook-gribbles-debt"),
         (("fact", "unknown entity", '{"about": "The Cartographer", "text": "Drew every map of the fens."}'),)),
        (S3, "2026-12-15T23:05:00", "the 16th of Frost",
         "Inside the Hollow Barrow the party takes the Crown of Hollow Stars. Back at the chapel Mayor Dunmore "
         "reveals himself as the Pale Lantern's paymaster and turns on them; Magistrate Valdemar-Ashgrove "
         "sentences Tilly in absentia. Lady Isolde's ghost names her poisoner.",
         (ISOLDE, PERPETUA, CROWN), (SELWYN, BRAKKA, TILLY, ORIN, HESPER, GRIBBLE, BARROW, CHAPEL),
         facts_of(S3), ("hook-find-the-varn-heir", "hook-the-mayors-ledger", "hook-ring-the-bells-silent",
                        "hook-gribbles-debt"), ()),
    )


NOTES = """# The Ashenmere Vigil (demo campaign)

A short 5th-edition game for trying out the app: four level-3 adventurers, a fog-bound fen town, a cult and
a cursed crown. Everything in the encyclopedia comes from the memory files in this folder.

## Where things stand
The party holds the Crown of Hollow Stars. Mayor Dunmore has turned out to be the Pale Lantern's paymaster,
the drowned bells are still ringing, and Tilly is wanted for the theft of the silver key.
"""


def write_campaign(folder, force):
    memory = folder / "memory"
    if memory.exists() and not force:
        raise SystemExit(f"{memory} already exists. Use --force to overwrite the demo files in it.")
    (memory / "entities").mkdir(parents=True, exist_ok=True)
    (memory / "log").mkdir(parents=True, exist_ok=True)
    for entity in entities():
        (memory / "entities" / f"{entity.id}.toml").write_bytes(entity_toml(entity).encode("utf-8"))
    (memory / "hooks.toml").write_bytes(hooks_toml(hooks()).encode("utf-8"))
    for session, saved_at, date, summary, created, updated, facts, hook_ids, rejected in logs():
        text = log_toml(session, saved_at, date, summary, created, updated, facts, hook_ids, rejected)
        (memory / "log" / f"{session}.toml").write_bytes(text.encode("utf-8"))
    save_campaign(folder, PARTY, len(PARTY), "Ashenmere, Valdemar-Ashgrove, Hollow Barrow, Pale Lantern")
    (folder / "campaign_notes.md").write_text(NOTES, encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Write a demo campaign with three sessions of memory.")
    parser.add_argument("--data-root", help="the app's data folder (default: the app's usual one)")
    parser.add_argument("--name", default="The Ashenmere Vigil", help="campaign folder name")
    parser.add_argument("--force", action="store_true", help="overwrite the demo files if memory already exists")
    args = parser.parse_args(argv)
    root = Path(args.data_root) if args.data_root else app_paths(os.environ, Path.home())[0]
    root.mkdir(parents=True, exist_ok=True)
    folder = create_campaign(root, args.name)
    write_campaign(folder, args.force)
    print(f"Wrote the demo campaign to {folder}")
    print("Open the app, pick that campaign and look at the Campaign tab.")


if __name__ == "__main__":
    main()
