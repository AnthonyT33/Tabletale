import copy

import pytest

CASES = [
    pytest.param({"HF_TOKEN": "hf_A1"}, "hf_A1", id="a-hf-token-only"),
    pytest.param({"HUGGING_FACE_HUB_TOKEN": "hf_B2"}, "hf_B2", id="b-hub-token-only"),
    pytest.param({"HF_TOKEN": "hf_A1", "HUGGING_FACE_HUB_TOKEN": "hf_B2"}, "hf_A1",
                 id="c-hf-token-wins"),
    pytest.param({"HF_TOKEN": "", "HUGGING_FACE_HUB_TOKEN": "hf_B2"}, "hf_B2",
                 id="d-empty-hf-token-falls-through"),
    pytest.param({"HF_TOKEN": " \t\n", "HUGGING_FACE_HUB_TOKEN": "hf_B2"}, "hf_B2",
                 id="e-blank-hf-token-falls-through"),
    pytest.param({"HF_TOKEN": "  hf_A1 \n"}, "hf_A1", id="f-value-is-stripped"),
    pytest.param({}, None, id="g-empty-env"),
    pytest.param({"HF_TOKEN": "  ", "HUGGING_FACE_HUB_TOKEN": "\n"}, None, id="h-both-blank"),
    pytest.param({"HF_HOME": "hf_X", "HF_TOKEN_PATH": "hf_Y", "hf_token": "hf_Z"}, None,
                 id="i-other-names-never-match"),
]


@pytest.mark.parametrize("env, expected", CASES)
def test_env_token_picks_the_first_non_empty_stripped_value_with_hf_token_first(env, expected):
    from core.hf_token import env_token
    before = copy.deepcopy(env)
    result = env_token(env)
    if expected is None:
        assert result is None
    else:
        assert result == expected
    assert env == before
