import json

import pytest


def parse(line):
    from app.process_runner import parse_event
    return parse_event(json.dumps(line))


def test_a_step_line_with_a_known_id_is_an_event():
    assert parse({"type": "step", "step": "find_speakers"}) == {"type": "step", "step": "find_speakers"}


def test_every_step_id_the_core_defines_is_accepted():
    from core.processing import STEPS
    for step_id in STEPS:
        assert parse({"type": "step", "step": step_id}) == {"type": "step", "step": step_id}


@pytest.mark.parametrize("line, expected", [
    pytest.param({"type": "step", "step": "find_speakers", "text": "<b>x</b>"},
                 {"type": "step", "step": "find_speakers"}, id="an-extra-key-is-dropped"),
    pytest.param({"type": "step", "step": "bogus"}, None, id="an-unknown-id"),
    pytest.param({"type": "step", "step": "starting"}, None, id="starting-is-the-apps-own-step"),
    pytest.param({"type": "step", "step": ["find_speakers"]}, None, id="an-unhashable-id"),
    pytest.param({"type": "step", "step": {"a": 1}}, None, id="a-dict-id"),
    pytest.param({"type": "step", "step": 3}, None, id="a-number-id"),
    pytest.param({"type": "step"}, None, id="no-id"),
])
def test_a_step_line_is_an_event_only_for_a_known_string_id_and_never_carries_extra_keys(line, expected):
    assert parse(line) == expected
