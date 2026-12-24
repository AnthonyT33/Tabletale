"""The status and summary dialog's view-model, and what the Campaign tab shows and offers around it."""
import pytest
from encyclopedia_fakes import follow_by_text, open_by_text, write_log
from memory_edit_fakes import (BUSY, NOT_SAVED_END, NOT_SAVED_START, NOW, RANDY, JobSwitch, entry,
                               fail_replacing, files_under, fixture_h, randy, unreadable)
from memory_fakes import S
from memory_map_fakes import lg
from memory_select_fakes import break_memory, ent, hk, write_store

from app.encyclopedia_vm import EncyclopediaViewModel

FIRE, GOLD = "Missing since the fire", "A smuggler who owes Vael gold."
SEEN, CAPTAIN = "Seen in Harrowgate", "A captain."
BY_HAND, UNSAVED = "Written by hand", "Not saved yet"
CHANGED = ("This changed since you opened it, so nothing was saved. The saved text is next to yours. Press "
           "Save to keep yours.")
GONE = ("This entry is no longer in the campaign memory, so nothing was saved. Copy your text if you need it, "
        "then close this window.")


def too_long(field, count):
    return f"The {field} is {count} characters and the limit is 300. Shorten it, then press Save again."


def camp_with(root, **fields):
    return fixture_h(root, randy_entry=randy(**{"status": FIRE, "summary": GOLD, **fields}))


def open_vm(camp, job=None):
    from app.details_vm import DetailsViewModel
    return DetailsViewModel(camp.dir, RANDY, busy=job or JobSwitch(), now=lambda: NOW)


def on_disk(camp):
    found = entry(camp.dir)
    return found.status, found.summary, found.by_hand


def boxes(vm):
    state = vm.state()
    return state.status, state.summary


def marks(vm):
    state = vm.state()
    return state.status_mark, state.summary_mark


def newer_versions(vm):
    state = vm.state()
    return state.status_saved, state.summary_saved


def change_on_disk(camp, status, summary):
    write_store(camp.dir, [randy(status=status, summary=summary)])


def open_named(vm, name):
    open_by_text(vm, next(text for text in vm.state().entries if text.startswith(name)))


def test_the_page_marks_only_the_hand_written_line_and_the_ai_is_shown_no_mark(tmp_path):
    from core.memory_select import memory_for_handoff
    plain = camp_with(tmp_path / "plain")
    marked = camp_with(tmp_path / "marked", by_hand=("status",))
    page = EncyclopediaViewModel()
    page.load(marked.dir)

    open_named(page, "Randy")

    lines = list(page.state().lines)
    assert f"Status: {FIRE} (written by hand)" in lines
    assert f"Summary: {GOLD}" in lines
    shown = memory_for_handoff(marked.dir, "Randy went home.", "")
    assert FIRE in shown
    assert shown == memory_for_handoff(plain.dir, "Randy went home.", "")


def test_edit_summary_is_offered_only_while_an_entrys_page_is_open(tmp_path):
    asked = []
    made = object()

    def make_details(campaign_dir, entity_id):
        asked.append((campaign_dir, entity_id))
        return made

    vm = EncyclopediaViewModel(make_details=make_details)
    camp = fixture_h(tmp_path / "full")
    write_store(camp.dir, hooks=[hk("hook-bell", "Find the bell.", session=S, updated=S)])
    write_log(camp.dir, lg(S, "Arrived.", created=(RANDY,)))
    empty, broken = tmp_path / "Empty", tmp_path / "Broken"
    empty.mkdir()
    break_memory(broken)

    def assert_not_offered():
        assert vm.state().details_enabled is False
        assert vm.open_details() is None

    for unusable in (None, broken, empty, camp.dir):
        vm.load(unusable)
        assert_not_offered()

    open_named(vm, "Randy")
    assert vm.state().details_enabled is True
    assert vm.open_details() is made
    assert asked == [(camp.dir, RANDY)]

    follow_by_text(vm, next(line for line in vm.state().lines if line.startswith(f"{S}: ")))
    assert_not_offered()
    open_named(vm, "Find the bell.")
    assert vm.state().title.startswith("Find the bell")
    assert_not_offered()

    bare = EncyclopediaViewModel()
    bare.load(camp.dir)
    open_named(bare, "Randy")
    assert (bare.state().details_enabled, bare.open_details()) == (False, None)


def test_the_dialog_shows_both_texts_and_saves_what_differs(tmp_path):
    camp = camp_with(tmp_path, by_hand=("status",))
    vm = open_vm(camp)
    state = vm.state()
    assert boxes(vm) == (FIRE, GOLD)
    assert (state.status_length, state.summary_length) == ("22 of 300 characters", "30 of 300 characters")
    assert marks(vm) == (BY_HAND, "")
    assert newer_versions(vm) == (None, None)
    assert (state.save_enabled, state.notice, state.message, state.busy_note) == (False, "", "", "")

    vm.edit_summary("A smuggler.")
    assert (vm.state().save_enabled, marks(vm)) == (True, (BY_HAND, UNSAVED))
    vm.edit_summary(GOLD)
    assert (vm.state().save_enabled, marks(vm)) == (False, (BY_HAND, ""))

    vm.edit_summary("A smuggler.\nOwes gold.")
    vm.save()

    assert on_disk(camp) == (FIRE, "A smuggler. Owes gold.", ("status", "summary"))
    assert boxes(vm) == (FIRE, "A smuggler. Owes gold.")
    assert (vm.state().notice, vm.state().save_enabled) == ("Saved.", False)
    assert marks(vm) == (BY_HAND, BY_HAND)

    vm.edit_status("")
    vm.save()

    assert on_disk(camp) == ("", "A smuggler. Owes gold.", ("summary",))
    assert (boxes(vm)[0], marks(vm)) == ("", ("", BY_HAND))

    change_on_disk(camp, "", "x" * 400)
    long = open_vm(camp)
    assert long.state().summary_length == "400 of 300 characters"
    assert long.state().save_enabled is False
    long.edit_summary("x" * 312)
    assert long.state().summary_length == "312 of 300 characters: 12 too many"


def test_a_job_blocks_saving_and_its_newer_text_is_shown_before_it_can_be_replaced(tmp_path):
    camp = camp_with(tmp_path)
    job = JobSwitch()
    vm = open_vm(camp, job)
    vm.edit_status("Mine.")
    job.running = True
    before = files_under(camp.dir / "memory")

    vm.save()

    assert files_under(camp.dir / "memory") == before
    assert (vm.state().busy_note, boxes(vm)[0]) == (BUSY, "Mine.")
    vm.tick()
    assert (vm.state().busy_note, vm.state().save_enabled) == (BUSY, False)

    change_on_disk(camp, SEEN, CAPTAIN)
    job.running = False
    vm.tick()

    assert vm.state().busy_note == ""
    assert boxes(vm) == ("Mine.", CAPTAIN)
    before = files_under(camp.dir / "memory")

    vm.save()

    assert files_under(camp.dir / "memory") == before
    assert vm.state().notice == CHANGED
    assert newer_versions(vm) == (SEEN, None)
    assert boxes(vm) == ("Mine.", CAPTAIN)

    vm.save()

    assert on_disk(camp) == ("Mine.", CAPTAIN, ("status",))
    assert newer_versions(vm) == (None, None)
    assert vm.state().notice == "Saved."


def type_status_and_save(vm, text="Mine."):
    vm.edit_status(text)
    vm.save()


def status_too_long(camp, vm, patch):
    vm.edit_summary("m" * 302)
    type_status_and_save(vm, "s" * 301)
    assert vm.state().notice == too_long("status", 301)
    assert vm.state().status_length == "301 of 300 characters: 1 too many"
    assert boxes(vm) == ("s" * 301, "m" * 302)
    vm.edit_status("Mine.")
    vm.save()
    assert vm.state().notice == too_long("summary", 302)
    vm.edit_summary(GOLD)


def changed_on_disk(camp, vm, patch):
    change_on_disk(camp, SEEN, CAPTAIN)
    type_status_and_save(vm)
    assert vm.state().notice == CHANGED
    assert boxes(vm) == ("Mine.", CAPTAIN)
    assert newer_versions(vm) == (SEEN, None)
    vm.edit_status("Mine, again.")
    assert (vm.state().notice, vm.state().status_saved) == ("", SEEN)
    change_on_disk(camp, "Seen twice.", CAPTAIN)
    vm.save()
    assert (vm.state().notice, vm.state().status_saved) == (CHANGED, "Seen twice.")
    vm.edit_status("Seen twice.")
    assert (vm.state().status_saved, vm.state().save_enabled) == (None, False)
    vm.edit_status("Mine.")


def entry_gone(camp, vm, patch):
    path = camp.dir / "memory" / "entities" / f"{RANDY}.toml"
    kept = path.read_bytes()
    path.unlink()
    type_status_and_save(vm)
    for _ in range(2):
        assert vm.state().notice == GONE
        assert boxes(vm)[0] == "Mine."
        assert newer_versions(vm) == (None, None)
        vm.save()
    assert not path.exists()
    path.write_bytes(kept)


def not_saved(camp, vm, patch):
    fail_replacing(patch, lambda path: path.name == f"{RANDY}.toml")
    type_status_and_save(vm)
    notice = vm.state().notice.replace("\u200b", "")
    assert notice.startswith(NOT_SAVED_START) and notice.endswith(NOT_SAVED_END)
    assert boxes(vm)[0] == "Mine."


def unreadable_during_a_save(camp, vm, patch):
    path = break_memory(camp.dir)
    type_status_and_save(vm)
    assert vm.state().notice.replace("\u200b", "") == unreadable(path)
    assert boxes(vm)[0] == "Mine."
    path.unlink()


@pytest.mark.parametrize("fail", [status_too_long, changed_on_disk, entry_gone, not_saved,
                                  unreadable_during_a_save])
def test_each_refused_save_says_why_keeps_the_typed_text_and_leaves_the_dialog_usable(
        tmp_path, monkeypatch, fail):
    camp = camp_with(tmp_path)
    vm = open_vm(camp)
    with monkeypatch.context() as patch:
        fail(camp, vm, patch)
    assert entry(camp.dir).status != "Mine."

    vm.save()

    assert entry(camp.dir).status == "Mine."
    assert vm.state().notice == "Saved."

    path = break_memory(camp.dir)
    unusable = open_vm(camp).state()
    assert unusable.message.replace("\u200b", "") == unreadable(path)
    assert unusable.save_enabled is False


def test_a_stored_entry_with_neither_text_opens_as_two_empty_boxes(tmp_path):
    camp = fixture_h(tmp_path, extra=[ent("person-bo", "Bo")])

    vm = open_vm(camp)

    assert boxes(vm) == ("", "")
    assert marks(vm) == ("", "")
    assert vm.state().status_length == "0 of 300 characters"
    assert vm.state().save_enabled is False
