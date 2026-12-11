import pytest

DEFAULT = """\
[session]
my_name = "Default"
output_dir = "sessions"

[final]
match_threshold = 0.55
"""
LOCAL = """\
[session]
my_name = "Zo\u00eb"
"""


@pytest.mark.parametrize("files, expected", [
    (("config.toml", "config.local.toml"), "config.local.toml"),
    (("config.toml",), "config.toml"),
    ((), "config.toml"),
], ids=["both", "default-only", "neither"])
def test_config_path_prefers_local_file_and_falls_back_to_default(tmp_path, files, expected):
    from core.config import config_path, read_config
    for name in files:
        (tmp_path / name).write_text(DEFAULT, encoding="utf-8")
    assert config_path(tmp_path) == tmp_path / expected
    if not files:
        with pytest.raises(FileNotFoundError):
            read_config(tmp_path)


def test_local_config_replaces_the_default_file_instead_of_merging_with_it(tmp_path):
    from core.config import read_config
    (tmp_path / "config.toml").write_text(DEFAULT, encoding="utf-8")
    (tmp_path / "config.local.toml").write_text(LOCAL, encoding="utf-8")
    assert read_config(tmp_path) == {"session": {"my_name": "Zo\u00eb"}}
    (tmp_path / "config.local.toml").unlink()
    assert read_config(tmp_path) == {"session": {"my_name": "Default", "output_dir": "sessions"},
                                     "final": {"match_threshold": 0.55}}
