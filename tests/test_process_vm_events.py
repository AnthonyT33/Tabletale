import pytest
from process_vm_fakes import CANCELLED, DONE, Harness, error, progress, stage, step

BAR_CASES = [
    pytest.param([progress("{}", 30, 120)], 250, id="a-quarter-of-the-way"),
    pytest.param([progress("{}", 200, 120)], 1000, id="past-the-end-is-clamped"),
    pytest.param([progress("{}", 5, 0)], 1000, id="an-unknown-total-counts-as-full"),
    pytest.param([stage("{}", "done")], 1000, id="done-fills-the-bar"),
    pytest.param([], 1000, id="cached-alone-fills-the-bar"),
]


def with_stage(events, name):
    return [{**e, "stage": name} for e in events]


@pytest.mark.parametrize("name, other", [("mic", "game"), ("game", "mic")])
@pytest.mark.parametrize("events, expected", BAR_CASES)
def test_a_transcription_bar_follows_its_own_stages_events_and_never_the_other_ones(
        tmp_path, name, other, events, expected):
    h = Harness(tmp_path)
    h.run("S3")
    started = [stage(name, "started")] if events else [stage(name, "cached")]
    h.runner.feed(*started, *with_stage(events, name))
    bars = h.tick().bars
    assert bars[name] == expected
    assert bars[other] == 0
    assert bars["speakers"] == 0


def test_a_started_transcription_bar_resets_to_zero_before_its_first_progress(tmp_path):
    h = Harness(tmp_path)
    h.run("S3")
    h.runner.feed(stage("mic", "done"), stage("mic", "started"))
    assert h.tick().bars["mic"] == 0


def test_the_speakers_bar_is_busy_while_it_runs_then_full_and_the_render_stage_keeps_the_running_headline(
        tmp_path):
    from app.messages import MESSAGES
    h = Harness(tmp_path)
    h.run("S3")
    h.runner.feed(stage("speakers", "started"))
    state = h.tick()
    assert state.bars["speakers"] is None
    assert state.bars["mic"] == 0 and state.bars["game"] == 0
    h.runner.feed(stage("speakers", "done"))
    assert h.tick().bars["speakers"] == 1000
    h.runner.feed(stage("render", "started"), step("write_transcript"))
    state = h.tick()
    assert state.status == MESSAGES["process_running"].format(session="S3")
    assert state.step == MESSAGES["process_step_write_transcript"]

    cached = Harness(tmp_path / "again")
    cached.run("S3")
    cached.runner.feed(stage("speakers", "cached"))
    assert cached.tick().bars["speakers"] == 1000


@pytest.mark.parametrize("events, finished, expected", [
    pytest.param([{"type": "skipped", "file": "a"}, {"type": "skipped", "file": "b"}, DONE], True,
                 "done+skipped:2", id="done-with-two-skipped-chunks"),
    pytest.param([DONE], True, "done", id="done-alone-has-no-skipped-text"),
    pytest.param([CANCELLED], True, "process_cancelled", id="cancelled"),
    pytest.param([error("no_token")], True, "process_no_token", id="no-token"),
    pytest.param([error("diarization_model_unavailable")], True, "process_model_unavailable",
                 id="model-unavailable"),
    pytest.param([error("session_notes_unreadable")], True, "process_notes_unreadable",
                 id="notes-unreadable"),
    pytest.param([error("campaign_file_unusable")], True, "process_campaign_file",
                 id="campaign-file-unusable"),
    pytest.param([error("failed")], True, "process_failed", id="failed"),
    pytest.param([error("weird")], True, "process_failed", id="an-unknown-kind-is-a-failure"),
    pytest.param([], True, "process_failed", id="no-terminal-event-is-a-failure"),
    pytest.param([DONE, error("failed")], True, "done", id="the-first-terminal-event-wins"),
])
def test_the_outcome_message_follows_the_first_terminal_event_and_every_run_ends_idle(
        tmp_path, events, finished, expected):
    from app.messages import MESSAGES
    h = Harness(tmp_path)
    h.run("S3")
    state = h.finish(*events)

    done_text = MESSAGES["process_done"].format(folder=str(h.session_path("S3")))
    assert not h.vm.running()
    assert state.cancel_enabled is False
    assert state.sessions_enabled is True
    if expected == "done":
        assert state.status == done_text
    elif expected.startswith("done+skipped"):
        skipped_text = MESSAGES["process_skipped"].format(count=2)
        assert done_text in state.status and skipped_text in state.status
        assert state.status.index(done_text) < state.status.index(skipped_text)
    else:
        assert state.status == MESSAGES[expected]
    if expected.startswith("done"):
        assert state.bars == {"mic": 1000, "game": 1000, "speakers": 1000}


@pytest.mark.parametrize("events, status_key", [
    pytest.param([CANCELLED], "process_cancelled", id="cancelled"),
    pytest.param([error("diarization_model_unavailable")], "process_model_unavailable",
                 id="an-error"),
    pytest.param([], "process_failed", id="no-terminal-event"),
])
def test_a_run_that_did_not_finish_leaves_no_bar_busy_and_keeps_the_ones_already_full(
        tmp_path, events, status_key):
    from app.messages import MESSAGES
    h = Harness(tmp_path)
    h.run("S3")
    h.runner.feed(stage("mic", "done"), stage("speakers", "started"))
    assert h.tick().bars["speakers"] is None
    state = h.finish(*events)
    assert state.bars == {"mic": 1000, "game": 0, "speakers": 0}
    assert state.status == MESSAGES[status_key]
    assert not h.vm.running()
