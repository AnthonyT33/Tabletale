import pytest
from process_job_fakes import GTX1060, ZOE, Job, without_voices, full_run_events
from processing_fakes import engine_calls, snapshot
from resplit_fakes import CLUSTERS_NOTE


@pytest.fixture
def job(tmp_path):
    made = []

    def build(**kwargs):
        made.append(Job(tmp_path, gpu=GTX1060, **kwargs))
        return made[-1]
    yield build
    for built in made:
        built.close()


def resplit_argv(j, count="4"):
    return [*j.argv(), "--resplit", count]


def test_a_resplit_run_looks_for_the_typed_count_to_one_more_records_it_and_ends_done(job):
    j = job()
    j.rig.seed()

    assert j.run(resplit_argv(j)) == 0

    assert j.events()[-1] == {"type": "done"}
    assert [(c["min_speakers"], c["max_speakers"]) for c in j.rig.engines.diarize_calls] == [(4, 5)]
    assert j.rig.read_json("work/diarization.json")["requested"] == {
        "min": 4, "max": 5, "source": "resplit", "players": 4}


@pytest.mark.parametrize("tail", [
    pytest.param(["--resplit", "0"], id="a-zero"),
    pytest.param(["--resplit", "21"], id="b-above-twenty"),
    pytest.param(["--resplit", "x"], id="c-not-a-number"),
    pytest.param(["--resplit"], id="d-no-number"),
    pytest.param(["--resplit", "4", "extra"], id="e-an-extra-argument"),
    pytest.param(["--relabel", "--resplit", "4"], id="f-together-with-relabel"),
])
def test_a_resplit_run_with_a_bad_argument_ends_with_one_failed_line_and_changes_nothing(job, tail):
    j = job()
    j.rig.seed()
    before = snapshot(j.tmp)

    assert j.run([*j.argv(), *tail]) == 1

    assert j.events() == [{"type": "error", "kind": "failed"}]
    assert engine_calls(j.rig.log) == []
    assert snapshot(j.tmp) == before


def test_a_resplit_needs_the_token_even_when_the_speaker_work_is_already_cached(job):
    j = job(token=None, config_token="", environ={})
    j.rig.seed()
    before = snapshot(j.tmp)

    assert j.run(resplit_argv(j)) == 1

    assert j.events() == [{"type": "error", "kind": "no_token"}]
    assert engine_calls(j.rig.log) == []
    assert snapshot(j.tmp) == before


def test_a_fresh_speaker_stage_sends_one_voices_line_after_the_speakers_stage_and_before_done(job):
    j = job()
    j.rig.engines.notes = [CLUSTERS_NOTE]

    assert j.run() == 0

    events = j.events()
    voices = [e for e in events if e["type"] == "voices"]
    assert voices == [{"type": "voices", "found": 2, "min": 4, "max": 5, "notes": 1, "players": 4}]
    at = events.index(voices[0])
    assert events.index({"type": "stage", "stage": "speakers", "status": "done"}) < at
    assert at < events.index({"type": "done"})
    assert without_voices(events) == full_run_events(ZOE)


def test_a_cached_speaker_stage_sends_no_voices_line(job):
    j = job()
    j.rig.seed()

    assert j.run() == 0

    assert [e for e in j.events() if e["type"] == "voices"] == []
