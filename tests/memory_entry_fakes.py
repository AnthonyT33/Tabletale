"""The campaign used by the rename, kind and delete tests: an NPC, Varr, whom every kind of record refers to."""
from encyclopedia_fakes import write_log
from memory_edit_fakes import NOW, PARTY, RANDY, MILL, files_under, fixture_h, randy, store_of
from memory_fakes import S, paste
from memory_map_fakes import lg, lnk
from memory_select_fakes import align, ent, fct, hk, write_store

VARR = "person-varr"
HAND = "faction-black-hand"
OLDER = "2026-11-24_1900"
DEBT, MAP = "The flour debt is unpaid.", "A map is missing."


def varr(**over):
    fields = {"aliases": ("the Tinker",), "voice": "voice-varr", "first_seen": S, "status": "hiding",
              "alignment": align(("enemy", S)),
              "facts": (fct(f"{S}-f6", "He mends kettles.", S), fct(f"{S}-f7", "He limps.", S)),
              "links": (lnk(MILL, "sleeps at", S),)}
    return ent(VARR, "Varr", **{**fields, **over})


def mill():
    return ent(MILL, "The Mill", first_seen=S, facts=(
        fct(f"{S}-f4", "The wheel is cracked.", S, known_by="characters", characters=(VARR, RANDY)),
        fct(f"{S}-f5", "A ledger is under the floor.", S, known_by="characters", characters=(VARR,))))


def black_hand():
    return ent(HAND, "Black Hand", aliases=("The Hand",), first_seen=S, alignment=align(("ally", S)),
               links=(lnk(VARR, "employs", S),))


def fixture_v(root, extra=()):
    camp = fixture_h(root, extra=[mill(), black_hand(), varr(), *extra],
                     randy_entry=randy(links=(lnk(VARR, "trusts", S),)))
    write_store(camp.dir, hooks=[hk("hook-flour-debt", DEBT, about=(VARR, MILL), session=S, updated=S),
                                 hk("hook-lost-map", MAP, about=(VARR,), session=S, updated=S)])
    write_log(camp.dir, lg(S, "Arrived.", created=(RANDY, MILL, HAND, VARR)))
    pastes = camp.dir / "memory" / "pastes"
    pastes.mkdir()
    (pastes / f"{S}.md").write_bytes(paste(
        {"session_summary": "Arrived.",
         "entities": [{"name": "Varr", "kind": "person", "status": "hiding"}]}).encode("utf-8"))
    return camp


def rename(campaign, entity_id, name=None, kind=None, keep_old=True, party=PARTY, shown=None):
    from core.memory_edit import rename_entry
    shown = shown or store_of(campaign).entities[entity_id]
    rename_entry(campaign, entity_id, shown.name, shown.kind, shown.name if name is None else name,
                 kind or shown.kind, keep_old, party, NOW)


def delete(campaign, entity_id, party=PARTY, shown=None):
    from core.memory_edit import delete_entry
    delete_entry(campaign, shown or store_of(campaign).entities[entity_id], party, NOW)


def entry_file(campaign, entity_id):
    return campaign / "memory" / "entities" / f"{entity_id}.toml"


def memory_bytes(campaign):
    return files_under(campaign / "memory")


def changed_names(before, after):
    return {name for name in set(before) | set(after) if before.get(name) != after.get(name)}


def backups(campaign):
    folder = campaign / "memory_backups"
    return sorted(folder.iterdir()) if folder.is_dir() else []


def linked_lines(vm):
    state = vm.state()
    return [line for line, link in zip(state.lines, state.line_links) if link]


def open_row(vm, start):
    state = vm.state()
    (index,) = [i for i, (text, link) in enumerate(zip(state.entries, state.entry_links))
                if link and text.startswith(start)]
    vm.open_entry(index)


def choose_tab(vm, start):
    vm.set_tab(next(i for i, label in enumerate(vm.state().tabs) if label.startswith(start)))
