import json

import pytest


def parse(line):
    from app.process_runner import parse_event
    return parse_event(json.dumps(line))


def progress(**fields):
    return {"type": "step_progress", "done": 3, "total": 7, **fields}


@pytest.mark.parametrize("line, expected", [
    pytest.param(progress(), {"type": "step_progress", "done": 3, "total": 7}, id="a-valid-line"),
    pytest.param(progress(text="x", eta=5), {"type": "step_progress", "done": 3, "total": 7},
                 id="text-and-eta-keys-are-dropped"),
    pytest.param(progress(done=9), {"type": "step_progress", "done": 9, "total": 7},
                 id="done-past-total-is-accepted"),
    pytest.param(progress(total=0), None, id="zero-total"),
    pytest.param(progress(done=-1), None, id="negative-done"),
    pytest.param(progress(done=True), None, id="boolean-done"),
    pytest.param(progress(done=2.5), None, id="float-done"),
    pytest.param(progress(total="7"), None, id="string-total"),
    pytest.param({"type": "step_progress", "total": 7}, None, id="no-done"),
])
def test_a_step_progress_line_is_an_event_only_for_non_negative_whole_counts_and_a_positive_total(line, expected):
    assert parse(line) == expected
