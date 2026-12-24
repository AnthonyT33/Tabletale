import pytest
from lean_fakes import FakeSizes, HeldSubmit, LeanHarness, message
from process_vm_fakes import DONE, ORDER, error, label
from session_tree import EXPECTED, add_session


def storage(chunks, merged=0, other=0):
    from core.session_storage import StorageSize
    return StorageSize(chunks, merged, other)


def suffixed(name, status, size_text):
    return message("session_row_size", row=label(status, name), size=size_text)


def test_known_sizes_are_added_to_their_picker_rows_and_the_campaign_caption_is_passed_through(tmp_path):
    sizes = FakeSizes({"S1": storage(1048576, 524288), "S2": storage(0, 0, 1), "S4": storage(0, 0, 2048)},
                      text="Campaign size: 5.2 GB")
    h = LeanHarness(tmp_path, sizes=sizes)

    state = h.tick()

    assert list(state.sessions) == [
        label(status, name) if name not in ("S1", "S2", "S4") else suffixed(name, status, {
            "S1": "1.5 MB", "S2": "1 KB", "S4": "2 KB"}[name])
        for name, status in EXPECTED]
    assert state.campaign_size == "Campaign size: 5.2 GB"


@pytest.mark.parametrize("pending", [
    pytest.param(True, id="sizes-still-pending"),
    pytest.param(False, id="no-sizes-seam"),
])
def test_rows_stay_exactly_as_before_while_no_size_is_known_or_there_is_no_sizes_seam(tmp_path, pending):
    h = LeanHarness(tmp_path, sizes=FakeSizes(text=message("storage_campaign_working")) if pending else False)

    state = h.tick()

    assert list(state.sessions) == [label(status, name) for name, status in EXPECTED]
    assert state.campaign_size == (message("storage_campaign_working") if pending else "")


def test_a_real_sizes_object_fills_the_rows_in_once_its_job_finishes_and_the_next_tick_polls_it(tmp_path):
    from app.storage_sizes import SessionSizes
    submit = HeldSubmit()
    sizes = SessionSizes(submit, measure_session=lambda p: storage(1048576, 524288),
                         measure_campaign=lambda c: storage(0, 0, 12 * 1048576))
    h = LeanHarness(tmp_path, sizes=sizes)

    before = h.tick()
    assert list(before.sessions) == [label(status, name) for name, status in EXPECTED]
    assert before.campaign_size == message("storage_campaign_working")

    submit.release_all()
    after = h.tick()

    assert list(after.sessions) == [suffixed(name, status, "1.5 MB") for name, status in EXPECTED]
    assert after.campaign_size == message("storage_campaign_total", size="12.0\u00a0MB")


def trigger_campaign_change(h, mark):
    other = h.campaign.parent / "Other"
    add_session(other, "X1", 10, files=["for_ai.md"])
    mark()
    h.dir = other
    h.tick()
    return other, ["X1"]


def trigger_run_finished(h, mark):
    h.run("S3")
    mark()
    h.finish(DONE)
    return h.campaign, ORDER


def trigger_recording_stopped(h, mark):
    h.recording = True
    h.tick()
    mark()
    h.recording = False
    h.tick()
    return h.campaign, ORDER


def trigger_imported(h, mark):
    folder = add_session(h.campaign, "S9", 500)
    mark()
    h.vm.imported(folder)
    h.tick()
    return h.campaign, [*ORDER, "S9"]


def trigger_reclaim_finished(h, mark):
    h.pick("S1")
    h.vm.open_reclaim()
    session, on_done = h.reclaim_calls[0]
    mark()
    on_done(session)
    h.tick()
    return h.campaign, ORDER


@pytest.mark.parametrize("trigger", [
    pytest.param(trigger_campaign_change, id="a-the-campaign-changes"),
    pytest.param(trigger_run_finished, id="b-a-run-finishes"),
    pytest.param(trigger_recording_stopped, id="c-recording-stops"),
    pytest.param(trigger_imported, id="d-a-session-is-imported"),
    pytest.param(trigger_reclaim_finished, id="e-a-free-up-space-job-finishes"),
])
def test_sizes_are_requested_again_after_exactly_the_events_that_change_the_listing(tmp_path, trigger):
    h = LeanHarness(tmp_path)
    h.tick()
    idle = len(h.sizes.requests)
    assert idle >= 1
    for _ in range(3):
        h.tick()
    assert len(h.sizes.requests) == idle
    seen = []

    campaign, names = trigger(h, lambda: seen.append(len(h.sizes.requests)))

    assert len(h.sizes.requests) > seen[0]
    last_campaign, last_paths = h.sizes.requests[-1]
    assert last_campaign == campaign
    assert set(last_paths) == {campaign / "sessions" / name for name in names}


def scenario_done(h):
    h.pick("S1")


def scenario_new(h):
    h.pick("S3")


def scenario_partial(h):
    h.pick("S2")


def scenario_unended(h):
    h.pick("S7")


def scenario_child_on_another_session(h):
    h.run("S3")
    other = h.campaign.parent / "Other"
    add_session(other, "X1", 10, files=["for_ai.md"])
    h.dir = other
    state = h.tick()
    assert h.vm.running()
    assert state.sessions[state.selected] == label("done", "X1")


def scenario_recording(h):
    h.pick("S1")
    h.recording = True


def scenario_close_confirmation_open(h):
    h.run("S3")
    assert h.vm.request_close() is False
    h.runner.feed(finished=True)
    h.tick()
    h.vm.select_session(ORDER.index("S1"))


GATE = [
    pytest.param(scenario_done, True, False, id="a-done-and-idle"),
    pytest.param(scenario_new, False, False, id="b-new"),
    pytest.param(scenario_partial, False, False, id="c-partial"),
    pytest.param(scenario_unended, False, False, id="d-unended"),
    pytest.param(scenario_child_on_another_session, False, False, id="e-a-child-runs-on-another-session"),
    pytest.param(scenario_recording, False, False, id="f-recording"),
    pytest.param(scenario_close_confirmation_open, False, False, id="g-close-confirmation-pending"),
    pytest.param(scenario_done, False, True, id="h-no-factory"),
]


@pytest.mark.parametrize("prepare, expected, drop_factory", GATE)
def test_free_up_space_is_enabled_only_for_a_done_session_when_nothing_else_is_going_on(
        tmp_path, prepare, expected, drop_factory):
    h = LeanHarness(tmp_path, reclaim=not drop_factory)
    h.tick()
    prepare(h)

    state = h.tick()

    assert state.reclaim_enabled is expected


@pytest.mark.parametrize("prepare, expected, drop_factory", GATE)
def test_share_is_enabled_only_for_a_done_session_when_nothing_else_is_going_on(
        tmp_path, prepare, expected, drop_factory):
    h = LeanHarness(tmp_path, share=not drop_factory)
    h.tick()
    prepare(h)

    state = h.tick()

    assert state.share_enabled is expected


def test_open_free_up_space_refuses_while_a_child_runs_and_otherwise_hands_the_factory_the_selected_session(
        tmp_path):
    busy = LeanHarness(tmp_path / "busy")
    busy.run("S1")
    assert busy.vm.open_reclaim() is None
    assert busy.reclaim_calls == []

    idle = LeanHarness(tmp_path / "idle")
    idle.pick("S1")
    assert idle.vm.open_reclaim() is idle.reclaim_result
    assert len(idle.reclaim_calls) == 1
    session, on_done = idle.reclaim_calls[0]
    assert session == idle.session_path("S1")
    assert callable(on_done)


def test_open_share_refuses_while_a_child_runs_and_otherwise_hands_the_factory_the_selected_session(tmp_path):
    busy = LeanHarness(tmp_path / "busy")
    busy.run("S1")
    assert busy.vm.open_share() is None
    assert busy.share_calls == []

    idle = LeanHarness(tmp_path / "idle")
    idle.pick("S1")
    assert idle.vm.open_share() is idle.share_result
    assert idle.share_calls == [(idle.session_path("S1"),)]


def test_a_child_that_stopped_because_the_recording_was_deleted_gets_its_own_status(tmp_path):
    h = LeanHarness(tmp_path)
    h.run("S3")

    state = h.finish(error("audio_removed"))

    assert state.status == message("process_audio_removed")
