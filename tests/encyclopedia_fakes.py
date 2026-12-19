"""The encyclopedia fixture campaign (in memory and on disk) and the exact pages it must render."""
from pathlib import Path

from core.memory_store import Link, log_toml
from memory_select_fakes import S1, S2, S3, S4, align, ent, fct, hk, store, write_store

VAEL = "person-lord-vael"
ANNA = "person-x-anna"
ZOE = "person-zoe"
GONE = "person-gone"
THORN = "place-thornwick"
ASH = "faction-ash-court"
LEDGER = "item-ledger"
SUCCESSION = "thread-succession"
HOOK_A, HOOK_B, HOOK_C = "hook-a", "hook-b", "hook-c"

SALES = "She sells maps."


def entity_ref(entity_id):
    return ("entity", entity_id)


def hook_ref(hook_id):
    return ("hook", hook_id)


def session_ref(session):
    return ("session", session)


def ef_entities():
    return (
        ent(VAEL, "Lord Vael", aliases=("the Baron", "  "), status="alive", summary="Rules\n  Thornwick.",
            first_seen=S1, alignment=align(("enemy", S2), ("neutral", S1)),
            facts=(fct("f1", "He hides a key.", S2),
                   fct("f2", "He banned weapons.", S1, known_by="party"),
                   fct("f3", "Zoë saw his ledger.", S2, known_by="characters", characters=(ZOE, GONE),
                       in_game=False, contradicts="He has no ledger."),
                   fct("f4", "He fears the mill.", S3, known_by="party")),
            links=(Link(THORN, "rules", S1), Link(GONE, "owes", S1))),
        ent(ANNA, "anna", facts=(fct("a1", SALES, S1, known_by="party"),)),
        ent(ZOE, "Zoë", role="pc", player="Ann", first_seen=S1,
            links=(Link(VAEL, "distrusts", S2),)),
        ent(THORN, "Thornwick", summary="A walled river town.", first_seen=S1,
            facts=(fct("t1", "Its gate is shut.", S1, known_by="party"),)),
        ent(ASH, "Ash Court"),
        ent(LEDGER, "Ledger", first_seen=S2),
        ent(SUCCESSION, "The succession"),
    )


def ef_hooks():
    return (hk(HOOK_B, "Bandits.", status="dropped", session=S1, updated=""),
            hk(HOOK_A, "The mill hides a crypt.", status="open", session=S1, updated=S2,
               trigger="When the party visits the mill.", about=(VAEL, GONE)),
            hk(HOOK_C, "a debt comes due.", status="paid_off", session=S2, updated=S2, about=(ZOE,)))


def ef_store():
    return store(ef_entities(), ef_hooks())


def ef_log():
    from core.memory_store import LogEntry
    return (
        LogEntry(session=S1, saved_at="2026-12-02T10:30:05", in_world_date="3rd of Frost",
                 summary="Arrived in\nThornwick.", created=(THORN, ZOE, VAEL, GONE), updated=(),
                 facts=(), hooks=(HOOK_A, HOOK_B), rejected=()),
        LogEntry(session=S2, saved_at="2026-12-09T09:00:00", in_world_date="", summary="",
                 created=(LEDGER,), updated=(VAEL, ZOE), facts=(), hooks=(HOOK_A, HOOK_C),
                 rejected=(("fact", "unknown entity", '{"about": "Nobody"}'),)))


def log_text(entry):
    return log_toml(entry.session, entry.saved_at, entry.in_world_date, entry.summary, entry.created,
                    entry.updated, entry.facts, entry.hooks, entry.rejected)


def log_path(campaign_dir, session):
    return Path(campaign_dir) / "memory" / "log" / f"{session}.toml"


def write_log(campaign_dir, entry):
    path = log_path(campaign_dir, entry.session)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(log_text(entry).encode("utf-8"))
    return path


def write_ef(root, name="Camp"):
    """The fixture campaign written under `<root>/data/<name>`; returns that folder."""
    campaign = write_store(Path(root) / "data" / name, ef_entities(), ef_hooks())
    for entry in ef_log():
        write_log(campaign, entry)
    return campaign


def pairs(lines):
    """`(text, (kind, key) or None)` for each line of a page or an index."""
    return [(line.text, (line.target.kind, line.target.key) if line.target else None) for line in lines]


def texts(lines):
    return [line.text for line in lines]


def h(text):
    return (text, None)


S1_ENTRY = (f"{S1}: Arrived in Thornwick.", session_ref(S1))
S2_ENTRY = (S2, session_ref(S2))

BRIEFING_ENTRY = ("Previously on (briefing for the next session)", ("briefing", ""))

INDEX = [
    BRIEFING_ENTRY,
    h("People"), ("anna", entity_ref(ANNA)), ("Lord Vael — enemy", entity_ref(VAEL)), ("Zoë", entity_ref(ZOE)),
    h("Places"), ("Thornwick", entity_ref(THORN)),
    h("Factions"), ("Ash Court", entity_ref(ASH)),
    h("Items"), ("Ledger", entity_ref(LEDGER)),
    h("Plot threads"), ("The succession", entity_ref(SUCCESSION)),
    h("Quests"), ("a debt comes due. (fulfilled)", hook_ref(HOOK_C)),
    ("Bandits. (abandoned)", hook_ref(HOOK_B)), ("The mill hides a crypt. (afoot)", hook_ref(HOOK_A)),
    h("Sessions"), S2_ENTRY, S1_ENTRY,
]

HOOK_A_ENTRY = ("The mill hides a crypt. (afoot)", hook_ref(HOOK_A))
VAEL_ENTRY = ("Lord Vael — enemy", entity_ref(VAEL))

VAEL_PAGE = [
    ("Kind: person, NPC", None),
    ("Also called: the Baron", None),
    ("Status: alive", None),
    ("Summary: Rules Thornwick.", None),
    (f"First seen: {S1}", session_ref(S1)),
    ("Toward the party: enemy", None),
    h("Toward the party over time"),
    (f"neutral since {S1}", session_ref(S1)),
    (f"enemy since {S2}", session_ref(S2)),
    h("Facts"),
    (f"He banned weapons. ({S1}, party knows)", session_ref(S1)),
    (f"He hides a key. ({S2}, DM only)", session_ref(S2)),
    (f"Zoë saw his ledger. ({S2}, known to Zoë, out of game)", session_ref(S2)),
    ("Contradicts an earlier note: He has no ledger.", None),
    (f"He fears the mill. ({S3}, party knows)", None),
    h("Connections"),
    ("Lord Vael rules Thornwick", entity_ref(THORN)),
    h("Linked from"), ("Zoë distrusts Lord Vael", entity_ref(ZOE)),
    h("Quests"), HOOK_A_ENTRY,
    h("Sessions"), S1_ENTRY, S2_ENTRY,
]

THORNWICK_PAGE = [
    ("Kind: place", None),
    ("Summary: A walled river town.", None),
    (f"First seen: {S1}", session_ref(S1)),
    h("Facts"), (f"Its gate is shut. ({S1}, party knows)", session_ref(S1)),
    h("Linked from"), ("Lord Vael rules Thornwick", entity_ref(VAEL)),
    h("Sessions"), S1_ENTRY,
]

LANDING_TITLE = "New since last session"
HOOK_C_ENTRY = ("a debt comes due. (fulfilled)", hook_ref(HOOK_C))

EF_LANDING = [
    (f"Last session: {S2}", session_ref(S2)),
    h("New entries"), ("Ledger", entity_ref(LEDGER)),
    h("Changed entries"), VAEL_ENTRY, ("Zoë", entity_ref(ZOE)),
    h("Quests"), HOOK_A_ENTRY, HOOK_C_ENTRY,
]

PICK = "Pick an entry on the left to read it."
NO_RESULTS = "Nothing matches your search. Try fewer or shorter words."
NO_RESULTS_TAB = "None of the matches are in this category. Pick All to see them."
TAB_EMPTY = "Nothing in this category yet."

S1_PAGE = [
    ("In-world date: 3rd of Frost", None),
    ("Summary: Arrived in Thornwick.", None),
    h("New entries"),
    ("Thornwick", entity_ref(THORN)), ("Zoë", entity_ref(ZOE)), VAEL_ENTRY,
    h("Facts"),
    (f"anna: {SALES} ({S1}, party knows)", entity_ref(ANNA)),
    (f"Lord Vael: He banned weapons. ({S1}, party knows)", entity_ref(VAEL)),
    (f"Thornwick: Its gate is shut. ({S1}, party knows)", entity_ref(THORN)),
    h("Quests"), HOOK_A_ENTRY, ("Bandits. (abandoned)", hook_ref(HOOK_B)),
]


BRANN = "person-brann"
CATO = "person-cato"
DAX = "person-dax"
GUILD = "faction-guild"
WARD = "faction-ward"
KEEP = "place-keep"
HOOK_X = "hook-x"


def af_entities():
    return (
        ent(BRANN, "Brann", first_seen=S1, alignment=align(("ally", S1)),
            facts=(fct("b1", "Brann owes the Guild.", S1, known_by="party"),),
            links=(Link(GUILD, "serves", S1),)),
        ent(CATO, "Cato", facts=(fct("c1", "Cato is totally loyal.", S1, known_by="party"),)),
        ent(DAX, "Dax \u2014 ally"),
        ent(GUILD, "The Guild", first_seen=S1, alignment=align(("enemy", S1), ("neutral", S3), ("ally", S2))),
        ent(WARD, "Ward", alignment=align(("ally", ""))),
        ent(KEEP, "Keep"),
    )


def af_hooks():
    return (hk(HOOK_X, "The Guild calls in a debt.", status="open", session=S1, updated="",
               about=(GUILD, CATO, BRANN)),)


def af_store():
    return store(af_entities(), af_hooks())


def af_log():
    from core.memory_store import LogEntry
    return (
        LogEntry(session=S1, saved_at="2026-12-02T10:30:05", in_world_date="", summary="Met the Guild.",
                 created=(BRANN, GUILD), updated=(CATO,), facts=(), hooks=(HOOK_X,), rejected=()),
        LogEntry(session=S2, saved_at="2026-12-09T09:00:00", in_world_date="", summary="",
                 created=(WARD,), updated=(GUILD,), facts=(), hooks=(), rejected=()))


def write_af(root, name="Camp"):
    """The alignment fixture campaign written under `<root>/data/<name>`; returns that folder."""
    campaign = write_store(Path(root) / "data" / name, af_entities(), af_hooks())
    for entry in af_log():
        write_log(campaign, entry)
    return campaign


def triples(lines):
    """`(text, (kind, key) or None, alignment)` for each line of a page or an index."""
    return [(line.text, (line.target.kind, line.target.key) if line.target else None, line.alignment)
            for line in lines]


def h3(text):
    return (text, None, "")


def row(text, target, alignment=""):
    return (text, target, alignment)


AF_S1_ENTRY = row(f"{S1}: Met the Guild.", session_ref(S1))
AF_S2_ENTRY = row(S2, session_ref(S2))
AF_HOOK_ENTRY = row("The Guild calls in a debt. (afoot)", hook_ref(HOOK_X))
AF_BRANN = row("Brann \u2014 ally", entity_ref(BRANN), "ally")
AF_CATO = row("Cato", entity_ref(CATO))
AF_GUILD = row("The Guild \u2014 neutral", entity_ref(GUILD), "neutral")
AF_WARD = row("Ward \u2014 ally", entity_ref(WARD), "ally")

AF_BRIEFING_ENTRY = row(*BRIEFING_ENTRY)

AF_INDEX = [
    AF_BRIEFING_ENTRY,
    h3("People"), AF_BRANN, AF_CATO, row("Dax \u2014 ally", entity_ref(DAX)),
    h3("Places"), row("Keep", entity_ref(KEEP)),
    h3("Factions"), AF_GUILD, AF_WARD,
    h3("Quests"), AF_HOOK_ENTRY,
    h3("Sessions"), AF_S2_ENTRY, AF_S1_ENTRY,
]

AF_GUILD_PAGE = [
    row("Kind: faction", None),
    row(f"First seen: {S1}", session_ref(S1)),
    row("Toward the party: neutral", None, "neutral"),
    h3("Toward the party over time"),
    row(f"enemy since {S1}", session_ref(S1), "enemy"),
    row(f"ally since {S2}", session_ref(S2), "ally"),
    row(f"neutral since {S3}", None, "neutral"),
    h3("Linked from"), row("Brann serves The Guild", entity_ref(BRANN)),
    h3("Quests"), AF_HOOK_ENTRY,
    h3("Sessions"), AF_S1_ENTRY, AF_S2_ENTRY,
]


S5 = "2026-12-29_1900"
PIP, REEDS, ILSA, BO, TOM, HANA, DIRK, MILL = (
    "person-pip", "faction-reeds", "person-ilsa", "person-bo", "person-tom", "person-hana", "person-dirk",
    "place-mill")
HOOK_BA, HOOK_BB, HOOK_BC, HOOK_BD, HOOK_BE = "hook-a", "hook-b", "hook-c", "hook-d", "hook-e"
ILSA_SECRET = "Ilsa poisoned the well."
ILSA_CLOAK = "Ilsa wears a red cloak."


def bf_entities():
    return (
        ent(PIP, "Pip", role="pc", player="Ann"),
        ent(REEDS, "The Reeds", alignment=align(("ally", S2))),
        ent(ILSA, "Ilsa", alignment=align(("enemy", S4)),
            facts=(fct("i1", ILSA_SECRET, S4), fct("i2", ILSA_CLOAK, S4, known_by="party"))),
        ent(BO, "bo", alignment=align(("enemy", S1), ("neutral", S3), ("ally", S2))),
        ent(TOM, "Old Tom"),
        ent(HANA, "Hana"),
        ent(DIRK, "Dirk", alignment=align(("ally", S1))),
        ent(MILL, "The Mill"),
    )


def bf_hooks():
    return (hk(HOOK_BA, "Find the heir.", status="open", session=S1, updated=""),
            hk(HOOK_BE, "Ilsa's ring.", status="open", session=S3, updated="", trigger="When the moon is full."),
            hk(HOOK_BC, "Burn the mill.", status="open", session=S3, updated="", trigger="  ", about=(HANA,)),
            hk(HOOK_BD, "Old feud.", status="dropped", session=S1, updated=S2, about=(DIRK,)),
            hk(HOOK_BB, "Pay the Reeds.", status="open", session=S2, updated=S4, about=(REEDS, PIP)))


def bf_store():
    return store(bf_entities(), bf_hooks())


def bf_log():
    from core.memory_store import LogEntry

    def entry(session, saved_at, date, summary, created=(), updated=()):
        return LogEntry(session=session, saved_at=saved_at, in_world_date=date, summary=summary,
                        created=created, updated=updated, facts=(), hooks=(), rejected=())
    return (
        entry(S2, "2026-12-09T09:00:00", "1st of Thaw", "Met the Reeds.", created=(REEDS,)),
        entry(S4, "2026-12-23T09:00:00", "", "Ilsa\n  struck  back.", created=(ILSA, PIP, GONE)),
        entry(S1, "2026-12-02T09:00:00", "", "The road north.", created=(TOM,)),
        entry(S3, "2026-12-16T09:00:00", "", "  ", created=(MILL,), updated=(BO,)))


def write_bf(root, name="Camp", log=None):
    """The briefing fixture campaign written under `<root>/data/<name>`; returns that folder."""
    campaign = write_store(Path(root) / "data" / name, bf_entities(), bf_hooks())
    for entry in bf_log() if log is None else log:
        write_log(campaign, entry)
    return campaign


BF_SESSIONS = [
    h3("Last sessions"),
    row(f"{S2}, 1st of Thaw", session_ref(S2)), row("Met the Reeds.", None),
    row(S3, session_ref(S3)),
    row(S4, session_ref(S4)), row("Ilsa struck back.", None),
]

BF_CAST_AND_HOOKS = [
    h3("People and factions to remember"),
    row("bo \u2014 neutral", entity_ref(BO), "neutral"),
    row("Hana", entity_ref(HANA)),
    row("Ilsa \u2014 enemy", entity_ref(ILSA), "enemy"),
    row("The Reeds \u2014 ally", entity_ref(REEDS), "ally"),
    h3("Quests afoot"),
    row("Pay the Reeds.", hook_ref(HOOK_BB)),
    row("Burn the mill.", hook_ref(HOOK_BC)),
    row("Ilsa's ring.", hook_ref(HOOK_BE)),
    row("Brings it back: When the moon is full.", None),
    row("Find the heir.", hook_ref(HOOK_BA)),
]

BF_BRIEFING = [*BF_SESSIONS, *BF_CAST_AND_HOOKS]

BF_LANDING = [
    row(f"Last session: {S4}", session_ref(S4)),
    h3("New entries"), row("Ilsa \u2014 enemy", entity_ref(ILSA), "enemy"), row("Pip", entity_ref(PIP)),
]


def new_vm():
    from app.encyclopedia_vm import EncyclopediaViewModel
    return EncyclopediaViewModel()


def loaded(campaign):
    vm = new_vm()
    vm.load(campaign)
    return vm


def index_of(items, text):
    return list(items).index(text)


def open_by_text(vm, text):
    vm.open_entry(index_of(vm.state().entries, text))


def follow_by_text(vm, text):
    vm.follow(index_of(vm.state().lines, text))
