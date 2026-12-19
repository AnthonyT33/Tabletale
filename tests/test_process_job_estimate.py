import json

import pytest
from process_job_fakes import GTX1060, Job, terminal_events

RATIOS = {"mic": [0.5], "game": [1.0], "speakers": [0.4], "render": [0.02]}
EXPECTED = {"mic": 10.0, "game": 50.0, "speakers": 20.0, "render": 1.0}
MIC_STARTED = {"type": "stage", "stage": "mic", "status": "started"}


@pytest.fixture
def job(tmp_path):
    made = []

    def build(**kwargs):
        made.append(Job(tmp_path, gpu=GTX1060, **kwargs))
        return made[-1]
    yield build
    for built in made:
        built.close()


def seed_history(j, key):
    j.history_path.write_text(json.dumps({"devices": {key: RATIOS}}), encoding="utf-8")


@pytest.mark.parametrize("history_key, raw, expected", [
    pytest.param(None, None, {}, id="k0-no-history"),
    pytest.param("config-model", None, {}, id="k1-ratios-under-the-key-of-the-config-model-are-not-used"),
    pytest.param("run-model", None, EXPECTED, id="k2-ratios-under-the-key-of-the-model-the-run-uses"),
    pytest.param(None, "not json", {}, id="k3-a-corrupt-history-file-is-ignored"),
])
def test_the_estimate_line_comes_first_and_holds_the_history_of_this_pcs_key_for_the_models_the_run_uses(
        job, history_key, raw, expected):
    j = job()
    if history_key == "config-model":
        seed_history(j, j.expected_key("m-cfg"))
    elif history_key == "run-model":
        seed_history(j, j.expected_key())
    if raw is not None:
        j.history_path.write_text(raw, encoding="utf-8")

    assert j.run() == 0

    events = j.events()
    assert events[0]["type"] == "estimate"
    assert events[0] == {"type": "estimate", "stages": pytest.approx(expected)}
    assert events.index(MIC_STARTED) > 0
    assert [e["type"] for e in terminal_events(events)] == ["done"]


def test_a_re_split_child_sends_its_estimate_line_before_the_cached_mic_stage(job):
    j = job()
    j.rig.seed()
    seed_history(j, j.expected_key())

    assert j.run([*j.argv(), "--resplit", "4"]) == 0

    events = j.events()
    assert events[0] == {"type": "estimate", "stages": pytest.approx(EXPECTED)}
    assert events.index({"type": "stage", "stage": "mic", "status": "cached"}) > 0
