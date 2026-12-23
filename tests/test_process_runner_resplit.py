import json
import subprocess

import pytest
from test_process_runner import FakePopen, release_reader_threads, runner_with  # noqa: F401

VOICES = {"type": "voices", "found": 2, "min": 3, "max": 4, "notes": 1, "players": 3}


def test_a_well_formed_voices_line_is_an_event():
    from app.process_runner import parse_event
    assert parse_event(json.dumps(VOICES)) == VOICES


@pytest.mark.parametrize("change", [
    pytest.param({"found": True}, id="a-a-boolean-found-count"),
    pytest.param({"found": -1}, id="b-a-negative-found-count"),
    pytest.param({"found": 2.0}, id="c-a-float-found-count"),
    pytest.param({"min": 5, "max": 4}, id="d-a-minimum-above-the-maximum"),
    pytest.param({"notes": None}, id="e-a-missing-notes-count"),
])
def test_a_malformed_voices_line_is_not_an_event(change):
    from app.process_runner import parse_event
    line = {**VOICES, **change}
    if line["notes"] is None:
        del line["notes"]
    assert parse_event(json.dumps(line)) is None


def test_start_with_resplit_appends_the_resplit_flag_and_its_count_and_never_both_modes(tmp_path):
    session, settings = tmp_path / "Camp" / "sessions" / "S1", tmp_path / "settings"
    popen, refused = FakePopen(), FakePopen()

    runner_with(popen, prefix=("py", "-m", "app.process_job")).start(session, settings, resplit=4)
    with pytest.raises(ValueError):
        runner_with(refused, prefix=("py", "-m", "app.process_job")).start(
            session, settings, relabel=True, resplit=4)

    assert [list(args) for args, _ in popen.calls] == [
        ["py", "-m", "app.process_job", str(session), str(settings), "--resplit", "4"]]
    assert popen.calls[0][1]["stdin"] == subprocess.PIPE
    assert refused.calls == []
