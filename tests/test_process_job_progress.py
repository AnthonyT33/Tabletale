import pytest
from process_job_fakes import GTX1060, Job, step_line, terminal_events

SEG, GROUP = "speakers_segmentation", "speakers_grouping"


@pytest.fixture
def job(tmp_path):
    made = []

    def build(**kwargs):
        made.append(Job(tmp_path, **kwargs))
        return made[-1]
    yield build
    for built in made:
        built.close()


def step_progress_line(done, total):
    return {"type": "step_progress", "done": done, "total": total}


def test_the_child_prints_each_speaker_step_and_its_counts_between_find_speakers_and_the_speakers_stage_done(job):
    j = job(gpu=GTX1060)
    j.rig.engines.diarize_progress = [(SEG, 0, 2), (SEG, 2, 2), (GROUP, None, None)]

    assert j.run() == 0

    events = j.events()
    at = events.index(step_line("find_speakers"))
    assert events[at + 1:at + 6] == [
        step_line(SEG), step_progress_line(0, 2), step_progress_line(2, 2), step_line(GROUP),
        {"type": "stage", "stage": "speakers", "status": "done"}]
    assert events[-1] == {"type": "done"}
    assert [e["type"] for e in terminal_events(events)] == ["done"]


def test_a_cancel_line_arriving_while_diarize_reports_progress_ends_the_run_cancelled_before_the_speakers_are_saved(job):
    j = job(gpu=GTX1060)
    engines = j.rig.engines
    engines.diarize_progress = [(SEG, i, 40) for i in range(40)]
    engines.diarize_progress_delay = 0.05
    engines.diarize_progress_hook = lambda k: j.pipe.write("cancel\n") if k == 2 else None

    code = j.run()

    events = j.events()
    assert code == 1
    assert [e["type"] for e in terminal_events(events)] == ["cancelled"]
    assert events[-1] == {"type": "cancelled"}
    assert {"type": "stage", "stage": "speakers", "status": "done"} not in events
    assert not (j.session_dir / "work" / "diarization.json").exists()
    assert len([e for e in events if e["type"] == "step_progress"]) < 20
