"""Stores, log entries and text readers for the memory link graph and the generated map."""
from core.memory_store import Link, LogEntry, MemoryStore
from memory_select_fakes import S1, S2, S3, ent, fct, hk

VAEL = "person-lord-vael"
ZOE = "person-zoe"
THORN = "place-thornwick"
GONE = "person-gone"

HEADINGS = ["# Campaign memory map", "## Entities", "## Quests afoot", "## Sessions"]
SECTIONS = ("Entities", "Quests afoot", "Sessions")


def lg(session, summary="", created=(), updated=()):
    return LogEntry(session=session, saved_at="", in_world_date="", summary=summary,
                    created=tuple(created), updated=tuple(updated), facts=(), hooks=(), rejected=())


def lnk(to, relation, session=""):
    return Link(to=to, relation=relation, session=session)


def mstore(entities=(), hooks=(), saved=()):
    return MemoryStore({e.id: e for e in entities}, tuple(hooks), frozenset(saved))


def m1_entities():
    return [
        ent(ZOE, "Zoë", role="pc", player="Ann", aliases=("Zoe the Bard",), first_seen=S1,
            links=(lnk(VAEL, "distrusts", ""),)),
        ent(VAEL, "Lord Vael", aliases=("the Baron", "  "), status="alive", summary="Rules Thornwick.",
            first_seen=S1, facts=(fct("f1", "He hides a key.", S2),),
            links=(lnk(THORN, "rules", S1), lnk(GONE, "fears", S2), lnk(ZOE, "  ", S2))),
        ent(THORN, "Thornwick", first_seen=S1, summary="A walled river town.",
            facts=(fct("f2", "The walls are old.", S3),)),
    ]


def m1_hooks():
    return [hk("hook-heir", "Who is the heir?", about=(), session=S1, updated=""),
            hk("hook-paid", "Old debt.", status="paid_off"),
            hk("hook-crypt", "The mill hides a crypt.", about=(VAEL, GONE, "  ", VAEL),
               session=S1, updated=S2)]


def m1_log():
    return (lg(S2, "The party reached\nThornwick.", updated=(VAEL,)),
            lg(S1, "", created=(VAEL, ZOE, THORN)))


def m1_store():
    return mstore(m1_entities(), m1_hooks(), saved=(S1, S2))


def header(entities, open_quests, quests, sessions):
    return ["# Campaign memory map", "",
            "Made by the app from the files in this folder; it is rewritten from them, so don't edit it.",
            "Every entry starts with its id. An entity is in entities/<id>.toml, the quests are in "
            "hooks.toml and a session's log is log/<session>.toml.",
            f"Entities: {entities}. Open quests: {open_quests} of {quests}. Sessions: {sessions}."]


def left_out(n):
    return f"- ({n} older ones left out to keep this map short.)"


def section(text, name):
    """The lines of one `## name` section, without its heading, its blank line or the blank line after it."""
    assert text.endswith("\n") and not text.endswith("\n\n")
    lines = text.split("\n")
    start = lines.index(f"## {name}")
    assert lines[start + 1] == ""
    body = []
    for line in lines[start + 2:]:
        if line.startswith("## "):
            break
        body.append(line)
    while body and body[-1] == "":
        body.pop()
    return body


def blocks(body):
    """The section's lines grouped into blocks: a `- ` line and the indented lines under it."""
    out = []
    for line in body:
        if line.startswith("- "):
            out.append([line])
        else:
            out[-1].append(line)
    return out


def block_of(text, section_name, ident):
    for block in blocks(section(text, section_name)):
        if block[0].startswith(f"- {ident}:"):
            return block
    raise AssertionError(f"no block for {ident}")
