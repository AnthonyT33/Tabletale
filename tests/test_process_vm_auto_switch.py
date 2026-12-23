import pytest
from auto_process_fakes import text
from process_vm_fakes import DONE, Harness

SWITCHES = {
    "auto": ("set_auto_process", "auto_process", "auto_process_not_saved"),
    "sound": ("set_done_chime", "done_chime", "process_chime_not_saved"),
}


def switch(h, which, on=True):
    getattr(h.vm, SWITCHES[which][0])(on)


def value(state, which):
    return getattr(state, SWITCHES[which][1])


def notice(which):
    from app.messages import MESSAGES
    return MESSAGES[SWITCHES[which][2]]


def block_settings(h):
    h.settings_dir.write_text("not a folder", encoding="utf-8")


def unblock_settings(h):
    h.settings_dir.unlink()


def finished_run(tmp_path):
    h = Harness(tmp_path)
    h.run("S3")
    done = text("process_done", h.session_path("S3"))
    assert h.finish(DONE).status == done
    return h, done


@pytest.mark.parametrize("on", [True, False], ids=["on", "off"])
def test_the_switch_is_shown_saved_beside_the_sound_setting_and_read_by_a_new_view_model(tmp_path, on):
    from app.process_vm import ProcessViewModel
    from core.settings import load_settings
    h = Harness(tmp_path, settings={"done_chime": True, "auto_process": not on})
    assert h.tick().auto_process is (not on)

    h.vm.set_auto_process(on)

    assert h.tick().auto_process is on
    assert load_settings(h.settings_dir)["auto_process"] is on
    assert load_settings(h.settings_dir)["done_chime"] is True
    again = ProcessViewModel(h.settings_dir, h.make_runner, lambda: h.dir, lambda: False)
    assert again.tick(1.0).auto_process is on


@pytest.mark.parametrize("scene", ["running", "recording", "no-sessions"])
def test_the_switch_works_while_a_run_goes_while_recording_and_with_no_sessions(tmp_path, scene):
    from core.settings import load_settings
    h = Harness(tmp_path, tree=scene != "no-sessions", recording=scene == "recording")
    if scene == "running":
        h.run("S3")
    h.tick()

    h.vm.set_auto_process(True)

    assert h.tick().auto_process is True
    assert load_settings(h.settings_dir)["auto_process"] is True


@pytest.mark.parametrize("running", [False, True], ids=["idle", "during-a-run"])
def test_a_failed_save_keeps_the_old_value_and_only_takes_the_status_line_when_idle(tmp_path, running):
    h = Harness(tmp_path)
    if running:
        h.run("S3")
    before = h.tick().status
    block_settings(h)

    h.vm.set_auto_process(True)
    state = h.tick()

    assert state.auto_process is False
    assert state.status == (before if running else notice("auto"))
    assert h.settings_dir.read_text(encoding="utf-8") == "not a folder"


def test_the_next_successful_save_brings_back_the_finished_runs_text(tmp_path):
    h, done = finished_run(tmp_path)
    block_settings(h)
    h.vm.set_auto_process(True)
    assert h.tick().status == notice("auto")
    unblock_settings(h)

    h.vm.set_auto_process(True)

    state = h.tick()
    assert state.status == done
    assert state.auto_process is True


@pytest.mark.parametrize("failed, other", [("auto", "sound"), ("sound", "auto")],
                         ids=["sound-saves-after-auto-failed", "auto-saves-after-sound-failed"])
def test_saving_one_switch_leaves_the_other_switchs_notice_on_show(tmp_path, failed, other):
    h = Harness(tmp_path)
    h.tick()
    block_settings(h)
    switch(h, failed)
    assert h.tick().status == notice(failed)
    unblock_settings(h)

    switch(h, other)
    state = h.tick()

    assert value(state, other) is True
    assert state.status == notice(failed)


@pytest.mark.parametrize("which", ["auto", "sound"])
def test_a_failed_save_while_recording_is_reported_in_place_of_the_stop_recording_hint(tmp_path, which):
    from app.messages import MESSAGES
    h, done = finished_run(tmp_path)
    h.recording = True
    assert h.tick().status == MESSAGES["process_while_recording"]
    block_settings(h)

    switch(h, which)
    state = h.tick()

    assert state.status == notice(which)
    assert value(state, which) is False
    unblock_settings(h)
    switch(h, which)
    assert h.tick().status == MESSAGES["process_while_recording"]
    h.recording = False
    assert h.tick().status == done
