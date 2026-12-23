import json

import pytest
from auto_process_fakes import ON, add_chunked, record_and_stop, selected_row, text
from process_vm_fakes import CANCELLED, DONE, FakeChimePlayer, Harness, error, label
from processing_fakes import dump


def assert_one_start(h, folder):
    assert len(h.runners) == 1
    assert h.runner.starts == [(folder, h.settings_dir, False)]
    assert h.runner.resplits == [None]


def on_s3_with_n_listed(tmp_path, settings=ON, **session):
    """N is already a row when S3 is picked, as a resumed session is, so only the hand-over can move to it."""
    h = Harness(tmp_path, settings=settings)
    folder = add_chunked(h.campaign, "N", **session)
    h.pick("S3")
    return h, folder


def started_by_stop(tmp_path, **kwargs):
    h = Harness(tmp_path, settings=ON, **kwargs)
    h.pick("S3")
    folder = record_and_stop(h)
    return h, folder


@pytest.mark.parametrize("unprocessed_only, listed_as, leftover", [
    (False, "new", None), (True, "new", None), (True, "done", "for_ai.md"),
    (False, "partial", "work/table_words.json"),
], ids=["new", "new-filter-on", "resumed-processed-before-filter-on", "resumed-partly-processed"])
def test_stopping_starts_one_process_run_for_the_recorded_session_and_selects_it(
        tmp_path, unprocessed_only, listed_as, leftover):
    h = Harness(tmp_path, settings=ON)
    folder = None
    if leftover is not None:
        folder = add_chunked(h.campaign, "N")
        (folder / leftover).parent.mkdir(exist_ok=True)
        (folder / leftover).write_bytes(b"x")
    h.pick("S3")
    h.vm.set_unprocessed_only(unprocessed_only)

    folder = record_and_stop(h, folder=folder)
    state = h.tick()

    assert_one_start(h, folder)
    assert selected_row(state) == label(listed_as, "N")
    assert state.busy is True
    assert state.status == text("auto_process_running", folder)
    h.tick()
    assert len(h.runners) == 1


@pytest.mark.parametrize("settings", [None, {"auto_process": None}, {"auto_process": "yes"}],
                         ids=["no-setting", "stored-null", "stored-string"])
def test_without_a_stored_true_stopping_changes_neither_selection_nor_status(tmp_path, settings):
    (called, folder), (twin, other) = (on_s3_with_n_listed(tmp_path / name, settings) for name in ("called", "twin"))
    record_and_stop(called, folder=folder)
    record_and_stop(twin, folder=other, call=False)

    state, expected = called.tick(), twin.tick()

    assert called.runners == []
    assert state.auto_process is False
    assert selected_row(state) == selected_row(expected) == label("new", "S3")
    assert state.status == expected.status


@pytest.mark.parametrize("start_on, switch_to, runs", [(False, True, 1), (True, False, 0)],
                         ids=["off-to-on", "on-to-off"])
def test_the_switch_value_at_the_moment_of_stop_decides(tmp_path, start_on, switch_to, runs):
    h = Harness(tmp_path, settings={"auto_process": start_on})
    h.pick("S3")
    h.recording = True
    h.tick()
    h.vm.set_auto_process(switch_to)

    record_and_stop(h)
    h.tick()

    assert len(h.runners) == runs


@pytest.mark.parametrize("mic", [1, 0], ids=["with-audio", "nothing-saved"])
def test_a_failed_recording_is_selected_but_not_processed_until_process_now_is_pressed(tmp_path, mic):
    h, folder = on_s3_with_n_listed(tmp_path, mic=mic)
    record_and_stop(h, failed=True, folder=folder)
    state = h.tick()

    assert h.runners == []
    assert selected_row(state) == label("new", "N")
    assert state.status == text("auto_process_problem", folder)

    h.vm.start()
    state = h.tick()
    assert_one_start(h, folder)
    assert state.status == text("process_running", folder)


@pytest.mark.parametrize("mic, table, runs", [(0, 0, 0), (1, 0, 1), (0, 1, 1)],
                         ids=["nothing-recorded", "mic-only", "game-only"])
def test_only_a_session_with_no_chunk_on_either_track_is_left_unprocessed(tmp_path, mic, table, runs):
    h, folder = on_s3_with_n_listed(tmp_path, mic=mic, table=table)
    record_and_stop(h, folder=folder)
    state = h.tick()

    assert len(h.runners) == runs
    assert selected_row(state) == label("new", "N")
    assert state.status == text("auto_process_running" if runs else "auto_process_empty", folder)


def test_a_run_that_cannot_start_says_so_and_leaves_the_session_ready_for_process_now(tmp_path):
    h, folder = on_s3_with_n_listed(tmp_path)
    h.start_error = OSError("no python")

    record_and_stop(h, folder=folder)
    state = h.tick()

    assert state.status == text("process_start_failed", folder)
    assert state.busy is False
    assert selected_row(state) == label("new", "N")
    assert state.process_enabled is True


def test_a_run_already_going_is_left_alone(tmp_path):
    h = Harness(tmp_path, settings=ON)
    h.run("S3")
    folder = add_chunked(h.campaign, "N")

    h.vm.recording_stopped(folder, False)
    state = h.tick()

    assert len(h.runners) == 1
    assert selected_row(state) == label("new", "S3")
    assert state.status == text("process_running", h.session_path("S3"))


@pytest.mark.parametrize("case", ["another-campaign", "not-finished"])
def test_a_folder_that_is_not_a_finished_session_of_this_campaign_is_ignored(tmp_path, case):
    sides = []
    for name in ("called", "twin"):
        if case == "not-finished":
            h, folder = on_s3_with_n_listed(tmp_path / name, ended=False)
        else:
            h = Harness(tmp_path / name, settings=ON)
            h.pick("S3")
            # S4 also exists in this campaign, so matching by name alone would act on it.
            folder = add_chunked(tmp_path / name / "Other", "S4")
        sides.append(h)
        record_and_stop(h, folder=folder, call=name == "called")
    called, twin = sides

    state, expected = called.tick(), twin.tick()

    assert called.runners == []
    assert selected_row(state) == selected_row(expected)
    assert state.status == expected.status


@pytest.mark.parametrize("ending, key", [(DONE, "process_done"), (error("no_token"), "process_no_token")],
                         ids=["done", "no-token"])
def test_an_automatic_run_ends_with_the_same_outcome_text_as_process_now(tmp_path, ending, key):
    h, folder = started_by_stop(tmp_path)

    state = h.finish(ending)

    assert state.status == text(key, folder)


def test_a_cancelled_automatic_run_reads_like_any_other_and_the_next_process_now_uses_its_own_text(tmp_path):
    h, folder = started_by_stop(tmp_path)
    h.tick()
    h.vm.cancel(h.now)
    assert h.tick().status == text("process_stopping", folder)
    assert h.finish(CANCELLED).status == text("process_cancelled", folder)

    h.vm.start()

    assert h.tick().status == text("process_running", folder)


def test_an_automatic_run_plays_the_done_sound_once(tmp_path):
    player = FakeChimePlayer()
    h = Harness(tmp_path, chime=player, settings={**ON, "done_chime": True})
    h.pick("S3")
    record_and_stop(h)
    h.tick()

    h.finish(DONE)
    for _ in range(3):
        h.tick()

    assert len(player.paths) == 1


@pytest.mark.parametrize("trigger", ["switching-on", "starting-up", "importing", "unfinished-recording"])
def test_nothing_but_a_stop_handover_starts_a_run_by_itself(tmp_path, trigger):
    h = Harness(tmp_path, tree=False, settings=None if trigger == "switching-on" else ON)
    add_chunked(h.campaign, "Old", 100)
    h.tick()
    if trigger == "switching-on":
        h.vm.set_auto_process(True)
    elif trigger == "importing":
        folder = add_chunked(h.campaign, "N", 500)
        h.vm.imported(folder)
    elif trigger == "unfinished-recording":
        folder = record_and_stop(h, call=False, epoch=500, ended=False)

    state = h.tick()
    for _ in range(3):
        state = h.tick()

    assert h.runners == []
    assert state.auto_process is True
    if trigger == "importing":
        assert state.status == text("import_done", folder)
    elif trigger == "unfinished-recording":
        h.vm.select_session(0)
        state = h.tick()
        assert selected_row(state) == label("unended", "N")
        assert state.status == text("process_unended", folder)


def test_the_run_takes_the_sessions_own_players_number_and_writes_nothing(tmp_path):
    h = Harness(tmp_path, settings=ON, players=True)
    (h.campaign / "campaign.toml").write_text('[party]\n"Zed" = "Z"\n[final]\nnum_table_speakers = 4\n',
                                              encoding="utf-8")
    h.pick("S3")
    h.recording = True
    h.tick()
    folder = add_chunked(h.campaign, "N")
    saved = folder / "session_players.json"
    dump(saved, {"players": 5})
    before = saved.read_bytes()
    h.recording = False

    h.vm.recording_stopped(folder, False)
    state = h.tick()

    assert state.busy is True
    assert state.players == "5"
    h.finish(DONE)
    assert saved.read_bytes() == before
    assert json.loads(saved.read_text(encoding="utf-8")) == {"players": 5}
