import pytest
from process_vm_fakes import DONE, Harness, label
from session_tree import EXPECTED, add_session


def every_label():
    return [label(status, name) for name, status in EXPECTED]


def to_do(skip=()):
    return [(name, status) for name, status in EXPECTED if status != "done" and name not in skip]


def to_do_labels(skip=()):
    return [label(status, name) for name, status in to_do(skip)]


TODO7 = to_do_labels()


def count_text(count):
    from app.messages import MESSAGES
    return MESSAGES["process_unprocessed_only"].format(count=count)


def tick_box(h, on=True):
    h.vm.set_unprocessed_only(on)
    return h.tick()


def test_the_first_tick_gives_each_row_its_status_as_a_mark_and_counts_the_rows_that_still_need_work(tmp_path):
    h = Harness(tmp_path)
    state = h.tick()

    assert list(state.marks) == [status for _, status in EXPECTED]
    assert list(state.sessions) == every_label()
    assert state.unprocessed_only is False
    assert state.unprocessed_label == count_text(7)


def test_ticking_the_box_hides_processed_rows_and_keeps_a_selection_that_still_needs_work_else_picks_the_newest_to_do(
        tmp_path):
    h = Harness(tmp_path)
    h.tick()
    h.vm.select_session(4)
    state = tick_box(h)

    assert list(state.sessions) == TODO7
    assert list(state.marks) == [status for _, status in to_do()]
    assert state.selected == 0
    assert state.unprocessed_only is True
    assert state.unprocessed_label == count_text(7)

    other = Harness(tmp_path / "second")
    other.tick()
    other.vm.select_session(5)
    state = tick_box(other)

    assert state.selected == 4
    assert state.sessions[4] == label("unended", "S8")


def test_with_the_box_ticked_picks_use_shown_indexes_and_unticking_keeps_the_picked_session(tmp_path):
    h = Harness(tmp_path)
    h.tick()
    tick_box(h)
    h.vm.select_session(5)
    state = h.tick()

    assert state.selected == 5
    assert state.sessions[5] == label("partial", "S6")
    assert state.process_label == "Carry on processing"
    h.vm.start()
    assert h.runner.starts == [(h.session_path("S6"), h.settings_dir, False)]

    second = Harness(tmp_path / "second")
    second.tick()
    tick_box(second)
    for bad in (7, -1):
        with pytest.raises(ValueError):
            second.vm.select_session(bad)
    assert second.tick().selected == 0

    third = Harness(tmp_path / "third")
    third.tick()
    tick_box(third)
    third.vm.select_session(5)
    third.tick()
    state = tick_box(third, on=False)

    assert list(state.sessions) == every_label()
    assert state.selected == 6


def test_a_session_just_processed_stays_listed_and_selected_until_another_row_is_picked(tmp_path):
    from app.messages import MESSAGES
    h = Harness(tmp_path)
    h.tick()
    tick_box(h)
    h.vm.select_session(1)
    h.tick()
    h.vm.start()
    h.tick()
    (h.session_path("S3") / "for_ai.md").write_bytes(b"x")
    state = h.finish(DONE)

    finished = to_do_labels()
    finished[1] = label("done", "S3")
    assert list(state.sessions) == finished
    assert state.marks[1] == "done"
    assert state.selected == 1
    assert state.unprocessed_label == count_text(6)
    assert state.name_enabled is True
    assert state.handoff_enabled is True
    assert state.status == MESSAGES["process_done"].format(folder=str(h.session_path("S3")))

    h.vm.select_session(0)
    state = h.tick()

    assert list(state.sessions) == to_do_labels(skip=("S3",))
    assert list(state.marks) == [status for _, status in to_do(skip=("S3",))]
    assert state.selected == 0
    assert state.unprocessed_label == count_text(6)


def test_when_nothing_is_left_to_process_the_picker_is_empty_every_action_is_off_and_the_status_says_so(tmp_path):
    from app.messages import MESSAGES
    h = Harness(tmp_path, tree=False)
    add_session(h.campaign, "D2", 20, files=["for_ai.md"])
    add_session(h.campaign, "D1", 10, files=["for_ai.md"])
    h.tick()
    state = tick_box(h)

    assert list(state.sessions) == []
    assert list(state.marks) == []
    assert state.selected == -1
    assert state.status == MESSAGES["process_all_processed"]
    assert state.process_enabled is False
    assert state.name_enabled is False
    assert state.view_enabled is False
    assert state.handoff_enabled is False
    assert state.unprocessed_label == count_text(0)
    h.vm.start()
    assert h.runners == []
    with pytest.raises(ValueError):
        h.vm.select_session(0)

    state = tick_box(h, on=False)
    assert list(state.sessions) == [label("done", "D2"), label("done", "D1")]
    assert state.selected == 0
    assert state.status == ""

    (tmp_path / "second").mkdir()
    empty = Harness(tmp_path / "second", tree=False)
    empty.tick()
    assert tick_box(empty).status == MESSAGES["process_no_sessions"]


def test_refreshing_with_the_box_ticked_keeps_the_filter_and_selects_the_newest_row_only_if_it_needs_work(tmp_path):
    h = Harness(tmp_path)
    h.tick()
    tick_box(h)
    other = tmp_path / "Other"
    add_session(other, "X1", 10)
    add_session(other, "X2", 20, files=["for_ai.md"])
    h.dir = other
    state = h.tick()

    assert list(state.sessions) == [label("new", "X1")]
    assert state.selected == 0
    assert state.unprocessed_only is True

    second = Harness(tmp_path / "second")
    second.tick()
    tick_box(second)
    second.vm.select_session(1)
    second.tick()
    second.recording = True
    second.tick()
    add_session(second.campaign, "S9", 500)
    second.recording = False
    state = second.tick()

    assert list(state.sessions) == [label("new", "S9")] + TODO7
    assert state.selected == 0


def test_the_box_is_locked_while_a_run_is_going_and_works_again_once_it_finishes(tmp_path):
    h = Harness(tmp_path)
    h.run("S3")
    h.vm.set_unprocessed_only(True)
    state = h.tick()

    assert state.unprocessed_only is False
    assert list(state.sessions) == every_label()
    assert state.sessions_enabled is False

    h.finish(DONE)
    state = tick_box(h)
    assert state.unprocessed_only is True
    assert list(state.sessions) == TODO7
