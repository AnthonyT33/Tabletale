import json

import pytest


def parse(line):
    from app.process_runner import parse_event
    return parse_event(json.dumps(line))


def estimate(stages=None, **fields):
    return {"type": "estimate", **({"stages": {"mic": 10.0, "game": 100}} if stages is None else {"stages": stages}),
            **fields}


@pytest.mark.parametrize("line, expected", [
    pytest.param(estimate(), {"type": "estimate", "stages": {"mic": 10.0, "game": 100}}, id="a-valid-line"),
    pytest.param(estimate(eta=5, elapsed=3), {"type": "estimate", "stages": {"mic": 10.0, "game": 100}},
                 id="extra-top-level-keys-are-dropped"),
    pytest.param(estimate({}), {"type": "estimate", "stages": {}}, id="an-empty-dict-is-valid"),
    pytest.param(estimate({"mic": 10.0, "chime": 1}), None, id="unknown-stage-name"),
    pytest.param(estimate({"mic": -1}), None, id="negative-seconds"),
    pytest.param(estimate({"mic": True}), None, id="boolean-seconds"),
    pytest.param(estimate({"mic": float("nan")}), None, id="not-a-number"),
    pytest.param(estimate({"mic": "10"}), None, id="text-seconds"),
    pytest.param(estimate(["mic"]), None, id="stages-is-a-list"),
    pytest.param({"type": "estimate"}, None, id="no-stages-key"),
])
def test_an_estimate_line_is_an_event_only_when_every_stage_is_known_and_its_seconds_a_non_negative_number(
        line, expected):
    assert parse(line) == expected
