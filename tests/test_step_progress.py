import pytest


def left(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


@pytest.mark.parametrize("seconds, key, fields", [
    pytest.param(0, "time_left_under_minute", {}, id="zero"),
    pytest.param(59.9, "time_left_under_minute", {}, id="just-under-a-minute"),
    pytest.param(60, "time_left_minute", {}, id="a-minute"),
    pytest.param(89.9, "time_left_minute", {}, id="just-under-ninety-seconds"),
    pytest.param(90, "time_left_minutes", {"minutes": 2}, id="ninety-seconds-rounds-half-up"),
    pytest.param(150, "time_left_minutes", {"minutes": 3}, id="two-and-a-half-minutes-rounds-half-up"),
    pytest.param(899, "time_left_minutes", {"minutes": 15}, id="just-under-fifteen-minutes"),
    pytest.param(930, "time_left_minutes", {"minutes": 15}, id="past-fifteen-minutes-the-nearest-five"),
    pytest.param(1350, "time_left_minutes", {"minutes": 25}, id="twenty-two-and-a-half-rounds-up-to-twenty-five"),
    pytest.param(3599, "time_left_minutes", {"minutes": 60}, id="just-under-an-hour-is-sixty-minutes"),
    pytest.param(3600, "time_left_hour", {}, id="an-hour"),
    pytest.param(5399, "time_left_hour", {}, id="just-under-ninety-minutes"),
    pytest.param(5400, "time_left_hours", {"hours": 2}, id="ninety-minutes-rounds-half-up"),
    pytest.param(9000, "time_left_hours", {"hours": 3}, id="two-and-a-half-hours-rounds-half-up"),
])
def test_the_time_left_is_a_coarse_phrase_with_edges_at_the_stated_seconds_and_half_up_rounding(
        seconds, key, fields):
    from app.step_progress import time_left_text
    assert time_left_text(seconds) == left(key, **fields)
