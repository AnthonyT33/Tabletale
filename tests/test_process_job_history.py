import json

import pytest
from process_job_fakes import GTX1060, Billed, Job, Segments, terminal_events
from processing_fakes import GAME_SEGMENTS, MIC_SEGMENTS, SESSION_NAME, dump

BILL = {"load_whisper": 4, "mic": 6, "game": 100, "diarize": 30}
FIRST_RUN = {"mic": [0.5], "game": [2.0], "speakers": [0.6], "render": [0.0]}


@pytest.fixture
def job(tmp_path):
    made = []

    def build(**kwargs):
        made.append(Job(tmp_path, gpu=GTX1060, **kwargs))
        return made[-1]
    yield build
    for built in made:
        built.close()


def history(j):
    from core.run_history import load_history
    return load_history(j.history_path)


def assert_ratios(got, want):
    assert set(got) == set(want)
    for stage in want:
        assert got[stage] == pytest.approx(want[stage]), stage


def test_a_finished_run_records_each_stage_ratio_from_the_childs_own_clock_whatever_the_manifest_dates_say(job):
    j = job()
    j.charge(**BILL)
    manifest = json.loads((j.session_dir / "manifest.json").read_text(encoding="utf-8"))
    manifest["session_start_epoch"] = 0
    manifest["runs"] = [{"start_offset": 0.0, "started": "1999-01-01T00:00:00"}]
    dump(j.session_dir / "manifest.json", manifest)

    assert j.run() == 0

    assert j.events()[-1] == {"type": "done"}
    loaded = history(j)
    assert list(loaded) == [j.expected_key()]
    assert_ratios(loaded[j.expected_key()], FIRST_RUN)


def test_a_cancelled_run_records_nothing_not_even_its_finished_stages(job):
    j = job()
    j.charge(**BILL)
    j.rig.engines.game_segments = Billed(
        Segments(101, after_first=lambda: j.pipe.write("cancel\n")), j.clock, BILL["game"])

    assert j.run() == 1

    events = j.events()
    assert {"type": "stage", "stage": "mic", "status": "done"} in events
    assert [e["type"] for e in terminal_events(events)] == ["cancelled"]
    assert not j.history_path.exists()


def test_a_failed_run_records_nothing_and_leaves_an_existing_history_file_byte_identical(job):
    from core.processing import ProcessingError
    j = job()
    j.charge(**BILL)
    j.history_path.write_text('{"devices": {"k": {"game": [1.0]}}}', encoding="utf-8")
    before = j.history_path.read_bytes()
    j.rig.engines.diarize_error = ProcessingError("diarization_model_unavailable", "SECRET-TEXT")

    assert j.run() == 1

    assert j.events()[-1] == {"type": "error", "kind": "diarization_model_unavailable"}
    assert j.history_path.read_bytes() == before


def test_a_history_file_that_cannot_be_written_never_changes_the_outcome_of_the_run(job):
    j = job()
    j.charge(**BILL)
    j.history_path.mkdir()

    assert j.run() == 0

    events = j.events()
    assert [e["type"] for e in terminal_events(events)] == ["done"]
    assert events[0] == {"type": "estimate", "stages": {}}
    assert events[-1] == {"type": "done"}


def test_a_re_split_records_the_speaker_and_render_stages_again_but_never_the_cached_mic_and_game(job):
    j = job()
    j.charge(**BILL)
    assert j.run() == 0

    assert j.run([*j.argv(), "--resplit", "4"]) == 0

    assert_ratios(history(j)[j.expected_key()], {"mic": [0.5], "game": [2.0], "speakers": [0.6, 0.6],
                                          "render": [0.0, 0.0]})


def test_the_history_file_holds_no_session_campaign_path_or_transcript_words(job):
    j = job()
    j.charge(**BILL)
    assert j.run() == 0

    text = j.history_path.read_text(encoding="utf-8")

    heard = {w for s in (*MIC_SEGMENTS, *GAME_SEGMENTS) for w in s.text.split()} - {"..."}
    assert heard
    for private in (SESSION_NAME, "Camp", str(j.tmp), "Zo", "Anthony", "Bryn", *heard):
        assert private not in text, private
