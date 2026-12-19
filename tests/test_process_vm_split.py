from process_vm_fakes import Harness


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def opened_naming(tmp_path):
    h = Harness(tmp_path, naming=True, resplit=True)
    h.pick("S1")
    assert h.vm.open_naming() is h.naming_result
    return h


def test_the_naming_screen_is_made_with_a_fourth_argument_that_starts_a_re_split_with_the_confirmed_count(
        tmp_path):
    h = opened_naming(tmp_path)
    assert len(h.naming_extra[-1]) == 1
    on_split = h.naming_extra[-1][0]

    on_split(h.session_path("S1"), 5)

    state = h.tick()
    assert h.runner.resplits == [5]
    assert h.runner.starts == [(h.session_path("S1"), h.settings_dir, False)]
    assert state.status == message("resplit_running", session="S1")


def test_a_split_confirmed_while_recording_starts_nothing_and_says_it_could_not_start(tmp_path):
    h = opened_naming(tmp_path)
    on_split = h.naming_extra[-1][0]
    h.recording = True

    on_split(h.session_path("S1"), 5)

    assert h.runners == []
    h.recording = False
    assert h.tick().status == message("resplit_not_started")
