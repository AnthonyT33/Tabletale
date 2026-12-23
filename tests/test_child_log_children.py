import pytest
from import_fakes import FakeFile, ImportHarness
from process_job_fakes import GTX1060, terminal_events

FAILED = {"type": "error", "kind": "failed"}


def exploding_helper():
    raise RuntimeError("Alice said SENTINEL")


@pytest.fixture
def job(tmp_path):
    from process_job_fakes import Job
    made = []

    def build(**kwargs):
        made.append(Job(tmp_path, **kwargs))
        return made[-1]
    yield build
    for built in made:
        built.close()


@pytest.fixture
def rig(tmp_path):
    from import_fakes import JobRig
    made = []

    def build(**kwargs):
        made.append(JobRig(tmp_path, **kwargs))
        return made[-1]
    yield build
    for built in made:
        built.close()


def test_a_processing_crash_prints_the_exception_type_and_frames_to_stderr_but_never_its_message(job, capsys):
    j = job(gpu=GTX1060)

    def diarize(*args, **kwargs):
        exploding_helper()
    j.rig.engines.diarize = diarize

    assert j.run() == 1

    assert terminal_events(j.events()) == [FAILED]
    err = capsys.readouterr().err
    assert "RuntimeError" in err
    assert "exploding_helper" in err
    assert "SENTINEL" not in err


@pytest.mark.parametrize("scenario", ["no-token", "cancelled"])
def test_a_processing_run_that_ends_on_a_known_cause_writes_nothing_new_to_stderr(job, capsys, scenario):
    from process_job_fakes import Segments
    if scenario == "no-token":
        j = job(token=None, config_token="", environ={}, gpu=GTX1060)
    else:
        j = job(gpu=GTX1060)
        j.rig.engines.mic_segments = Segments(101, after_first=lambda: j.pipe.write("cancel\n"))

    assert j.run() == 1

    assert terminal_events(j.events())[0]["type"] in ("error", "cancelled")
    assert capsys.readouterr().err == ""


def test_an_import_crash_prints_the_exception_type_to_stderr_but_never_its_message(rig, capsys):
    r = rig()
    r.decoder.files[r.files[1]] = FakeFile(r.decoder.files[r.files[1]].data, block=100000, duration=20.0,
                                           fail_after=0, error=RuntimeError("SENTINEL"))

    assert r.run() == 1

    assert r.events()[-1] == {"type": "error", "kind": "failed", "file": None}
    err = capsys.readouterr().err
    assert "RuntimeError" in err
    assert "SENTINEL" not in err


def test_an_import_that_ends_on_an_unreadable_file_writes_nothing_new_to_stderr(rig, capsys):
    from import_fakes import SR, constant
    r = rig()
    r.decoder.files[r.files[1]] = constant(-0.5, 20 * SR, 100000, fail_after=1)

    assert r.run() == 1

    assert r.events()[-1] == {"type": "error", "kind": "unreadable", "file": 1}
    assert capsys.readouterr().err == ""


def test_the_import_view_model_asks_the_runner_to_log_to_the_import_log_in_the_campaign_folder(tmp_path):
    from app.child_log import import_log_path
    h = ImportHarness(tmp_path)

    h.start_chosen()

    assert h.runner.log_paths == [import_log_path(h.campaign)]
