import json

import pytest
from process_job_fakes import GTX1060, Job
from processing_fakes import Rig, dump, make_cfg
from resplit_fakes import CLUSTERS_NOTE
from test_process_cli import fresh_stdout, run_main


@pytest.fixture
def job(tmp_path):
    made = Job(tmp_path, gpu=GTX1060)
    yield made
    made.close()


def test_the_child_looks_for_the_sessions_saved_number_and_says_so_in_the_voices_line(job):
    dump(job.session_dir / "session_players.json", {"players": 2})

    assert job.run() == 0

    voices = [e for e in job.events() if e["type"] == "voices"]
    assert [(e["min"], e["max"], e["players"]) for e in voices] == [(2, 3, 2)]


@pytest.mark.parametrize("change, kept", [
    pytest.param({"players": 0, "min": 0, "max": 0}, True, id="zero"),
    pytest.param({"players": 5}, True, id="five"),
    pytest.param({"players": True}, False, id="a-boolean"),
    pytest.param({"players": -1}, False, id="negative"),
    pytest.param({"players": None}, False, id="missing"),
])
def test_a_voices_line_is_an_event_only_with_a_whole_number_of_players(change, kept):
    from app.process_runner import parse_event
    line = {"type": "voices", "found": 2, "min": 3, "max": 4, "notes": 1, **change}
    if line["players"] is None:
        del line["players"]

    assert parse_event(json.dumps(line)) == (line if kept else None)


def test_the_command_line_uses_the_sessions_number_and_names_it_as_the_source_on_stderr_only(
        tmp_path, monkeypatch, capsys):
    from app.messages import MESSAGES
    rig = Rig(tmp_path, cfg=make_cfg(num_table_speakers=4), notes=[CLUSTERS_NOTE])
    dump(rig.session_dir / "session_players.json", {"players": 2})

    run_main(monkeypatch, rig)

    captured = capsys.readouterr()
    assert [(c["min_speakers"], c["max_speakers"]) for c in rig.engines.diarize_calls] == [(2, 3)]
    assert MESSAGES["voices_from_session"] in captured.err
    assert MESSAGES["voices_from_campaign"] not in captured.err
    assert captured.out == fresh_stdout(rig.session_dir.resolve())
