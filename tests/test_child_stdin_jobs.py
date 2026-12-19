import time

import pytest
from child_stdin_fakes import TriggeredPoller
from import_fakes import SR, JobRig, constant, tree_state
from process_job_fakes import GTX1060, Job, Segments, terminal_events


@pytest.fixture
def poller(monkeypatch):
    fake = TriggeredPoller()
    monkeypatch.setattr("app.child_stdin.pipe_poller", fake)
    return fake


@pytest.fixture
def job(tmp_path):
    made = Job(tmp_path, gpu=GTX1060)
    yield made
    made.close()


@pytest.fixture
def rig(tmp_path):
    made = JobRig(tmp_path)
    yield made
    made.close()


def test_the_processing_child_cancels_on_a_line_the_shared_stdin_watcher_delivers(job, poller):
    job.rig.engines.mic_segments = Segments(101, after_first=poller.go.set)

    code = job.run()

    events = job.events()
    assert [e["type"] for e in terminal_events(events)] == ["cancelled"]
    assert events[-1] == {"type": "cancelled"}
    assert code == 1
    assert job.rig.engines.pulled["mic"] < 101
    assert not (job.session_dir / "for_ai.md").exists()
    assert poller.asked_with[0] is job.deps.stdin


def test_the_import_child_cancels_on_a_line_the_shared_stdin_watcher_delivers(rig, poller):
    before = tree_state(rig.campaign)
    fired = []

    def after_first_chunk(yielded):
        if yielded >= 62 * SR and not fired:
            fired.append(True)
            poller.go.set()
        if fired:
            time.sleep(0.01)
    rig.decoder.files[rig.files[0]] = constant(0.25, 400 * SR, SR)
    rig.decoder.before_block = after_first_chunk

    code = rig.run()

    events = rig.events()
    assert fired
    assert events[-1] == {"type": "cancelled"}
    assert code == 1
    assert any(e["type"] == "progress" for e in events)
    assert tree_state(rig.campaign) == before
    assert poller.asked_with[0] is rig.deps.stdin
