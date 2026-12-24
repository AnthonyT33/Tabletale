"""The Edit facts dialog's view-model: adding, changing, deleting, and what it says when it can't."""
import pytest
from encyclopedia_fakes import open_by_text
from memory_edit_fakes import (A, B, BUSY, C, NOT_SAVED_END, NOT_SAVED_START, NOW, RANDY, JobSwitch, entry,
                               fact_of, fact_texts, fail_replacing, files_under, fixture_h, randy, unreadable)
from memory_fakes import S
from memory_select_fakes import break_memory, ent, fct, write_store

from app.encyclopedia_vm import EncyclopediaViewModel

KNOWN = "Randy told Grak a secret."
CHANGED_FACT = ("This fact changed since you opened it, so nothing was saved. The list shows the current "
                "version; what you typed is still here.")
CHANGED_DELETE = ("This fact changed since you opened it, so it wasn't deleted. The list shows the current "
                  "version.")


def open_vm(camp, busy=None):
    from app.facts_vm import FactsViewModel
    return FactsViewModel(camp.dir, RANDY, busy=busy or JobSwitch(), now=lambda: NOW)


def delete_question(text):
    return f'Delete this fact?\n\n"{text}"\n\nThe AI can\'t add the same sentence to this entry again.'


def row_of(vm, text):
    (index,) = [i for i, row in enumerate(vm.state().rows) if row.startswith(text)]
    return index


def listed(vm):
    return [row.rsplit(" (", 1)[0] for row in vm.state().rows]


def with_known_fact(tmp_path):
    facts = randy().facts + (fct(f"{S}-f4", KNOWN, S, known_by="characters", characters=("person-grak",)),)
    return fixture_h(tmp_path, extra=[ent("person-grak", "Grak")], randy_entry=randy(facts=facts))


def test_adding_changing_and_deleting_keep_the_list_and_the_disk_in_step(tmp_path):
    camp = with_known_fact(tmp_path)
    memory = camp.dir / "memory"
    vm = open_vm(camp)
    page = EncyclopediaViewModel()
    page.load(camp.dir)
    open_by_text(page, next(text for text in page.state().entries if text.startswith("Randy")))
    assert set(vm.state().rows) <= set(page.state().lines)
    assert listed(vm) == [A, B, C, KNOWN]
    untouched = files_under(memory)

    vm.add()
    state = vm.state()
    assert (state.form, state.text, state.chosen) == ("New fact", "", 0)
    assert state.who == ("Only the Dungeon Master", "The party")
    vm.edit("Never saved.")
    vm.cancel()
    vm.select(row_of(vm, A))
    vm.delete()
    assert vm.state().question == delete_question(A)
    vm.answer(False)
    assert (vm.state().form, vm.state().question) == ("", "")
    assert files_under(memory) == untouched

    vm.add()
    vm.edit("Randy hates boats.")
    vm.save()

    assert vm.state().form == ""
    assert listed(vm) == fact_texts(camp.dir) == [A, B, C, KNOWN, "Randy hates boats."]
    assert fact_of(camp.dir, "Randy hates boats.").known_by == "dm"
    assert vm.state().selected == 4
    assert vm.state().rows[4].endswith("written by hand)")

    vm.select(row_of(vm, KNOWN))
    vm.change()
    state = vm.state()
    assert (state.form, state.text, state.chosen) == ("Change this fact", KNOWN, 2)
    assert state.who == ("Only the Dungeon Master", "The party", "Only Grak")
    vm.edit("Randy told Grak everything.")
    vm.save()

    changed = fact_of(camp.dir, "Randy told Grak everything.")
    assert (changed.known_by, changed.characters) == ("characters", ("person-grak",))
    assert listed(vm) == fact_texts(camp.dir)

    vm.select(row_of(vm, A))
    vm.change()
    vm.choose_who(1)
    vm.save()

    assert fact_of(camp.dir, A).known_by == "party"
    assert "party knows" in vm.state().rows[row_of(vm, A)]

    vm.select(row_of(vm, A))
    vm.delete()
    vm.answer(True)

    assert listed(vm) == fact_texts(camp.dir) == [B, C, "Randy told Grak everything.", "Randy hates boats."]
    assert entry(camp.dir).removed_facts == (KNOWN, A)
    assert vm.state().selected == 0


def save_waits_for_the_job(camp, vm, job):
    vm.change()
    vm.edit("Mine.")
    job.running = True
    before = files_under(camp.dir / "memory")

    vm.save()

    assert files_under(camp.dir / "memory") == before
    assert (vm.state().busy_note, vm.state().text) == (BUSY, "Mine.")
    job.running = False
    vm.tick()
    vm.save()
    assert fact_texts(camp.dir)[0] == "Mine."


def delete_waits_for_the_job(camp, vm, job):
    vm.delete()
    job.running = True
    before = files_under(camp.dir / "memory")

    vm.answer(True)

    assert files_under(camp.dir / "memory") == before
    assert vm.state().busy_note == BUSY
    job.running = False
    vm.tick()
    vm.delete()
    vm.answer(True)
    assert fact_texts(camp.dir) == [B, C]


def the_job_changed_the_fact(camp, vm, job):
    vm.change()
    vm.edit("Mine.")
    job.running = True
    write_store(camp.dir, [randy(facts=(fct(f"{S}-f1", "The job's version.", S),) + randy().facts[1:])])
    job.running = False
    before = files_under(camp.dir / "memory")

    vm.save()

    assert files_under(camp.dir / "memory") == before
    state = vm.state()
    assert (state.notice, state.form, state.text) == (CHANGED_FACT, "Change this fact", "Mine.")
    assert listed(vm) == ["The job's version.", B, C]

    vm.save()

    assert vm.state().form == ""
    assert fact_texts(camp.dir) == ["Mine.", B, C]


def the_job_reworded_a_fact_whose_text_was_left_alone(camp, vm, job):
    vm.change()
    vm.choose_who(1)
    write_store(camp.dir, [randy(facts=(fct(f"{S}-f1", "The job's version.", S),) + randy().facts[1:])])
    before = files_under(camp.dir / "memory")

    vm.save()

    assert files_under(camp.dir / "memory") == before
    assert (vm.state().text, vm.state().chosen) == ("The job's version.", 1)

    vm.save()

    assert fact_texts(camp.dir) == ["The job's version.", B, C]
    assert fact_of(camp.dir, "The job's version.").known_by == "party"
    assert entry(camp.dir).removed_facts == ()


@pytest.mark.parametrize("case", [save_waits_for_the_job, delete_waits_for_the_job, the_job_changed_the_fact,
                                  the_job_reworded_a_fact_whose_text_was_left_alone])
def test_a_job_blocks_saving_and_deleting_at_the_moment_of_the_action(tmp_path, case):
    camp = fixture_h(tmp_path)
    job = JobSwitch()
    case(camp, open_vm(camp, job), job)


def blank(camp, vm, patch):
    vm.add()
    vm.edit("  \n ")
    vm.save()
    return "Type the fact first, or press Cancel.", "  \n "


def too_long(camp, vm, patch):
    vm.add()
    vm.edit("x" * 301)
    vm.save()
    return "That is 301 characters and the limit is 300. Shorten it, or split a fact in two.", "x" * 301


def duplicate(camp, vm, patch):
    vm.add()
    vm.edit(B.upper())
    vm.save()
    return "This entry already has that fact.", B.upper()


def changed_before_delete(camp, vm, patch):
    vm.delete()
    write_store(camp.dir, [randy(facts=(fct(f"{S}-f1", "Rewritten.", S),) + randy().facts[1:])])
    vm.answer(True)
    return CHANGED_DELETE, None


def not_saved(camp, vm, patch):
    fail_replacing(patch, lambda path: path.name == f"{RANDY}.toml")
    vm.add()
    vm.edit("New.")
    vm.save()
    return None, "New."


def unreadable_during_a_save(camp, vm, patch):
    vm.add()
    vm.edit("New.")
    path = break_memory(camp.dir)
    vm.save()
    return unreadable(path), "New."


@pytest.mark.parametrize("fail", [blank, too_long, duplicate, changed_before_delete, not_saved,
                                  unreadable_during_a_save])
def test_each_failure_says_what_to_do_and_leaves_the_dialog_usable(tmp_path, monkeypatch, fail):
    camp = fixture_h(tmp_path)
    vm = open_vm(camp)
    with monkeypatch.context() as patch:
        expected, typed = fail(camp, vm, patch)
        state = vm.state()
        notice = state.notice.replace("\u200b", "")

    assert (state.form, state.text) == (("", "") if typed is None else ("New fact", typed))

    if expected is None:
        assert notice.startswith(NOT_SAVED_START) and notice.endswith(NOT_SAVED_END)
    else:
        assert notice == expected
    assert C in fact_texts_after_repair(camp)
    assert "New." not in fact_texts_after_repair(camp)

    vm.cancel()
    vm.add()
    vm.edit("Works again.")
    vm.save()

    assert fact_texts(camp.dir)[-1] == "Works again."

    broken = break_memory(camp.dir)
    unusable = open_vm(camp).state()
    assert unusable.message.replace("\u200b", "") == unreadable(broken)
    assert unusable.rows == ()


def fact_texts_after_repair(camp):
    """Removes the planted unreadable file, if any, then reads Randy's facts."""
    (camp.dir / "memory" / "entities" / "x.toml").unlink(missing_ok=True)
    return fact_texts(camp.dir)
