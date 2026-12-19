"""The setup window's parts that need no display: centring, agreement with the app's look, and a missing Tk."""
import importlib

import pytest
from test_bootstrap import REPO
from test_core_isolation import run


@pytest.mark.parametrize("screen, size, expected", [
    pytest.param((1920, 1080), (560, 320), (680, 380), id="even_split"),
    pytest.param((1366, 768), (561, 321), (402, 223), id="odd_remainder_rounds_down"),
    pytest.param((800, 600), (900, 700), (0, 0), id="bigger_than_the_screen_clamps_to_the_corner"),
    pytest.param((560, 320), (560, 320), (0, 0), id="exact_fit"),
])
def test_centre_puts_the_window_in_the_middle_and_never_off_the_top_left(screen, size, expected):
    sw = importlib.import_module("core.setup_window")

    assert sw.centre(*screen, *size) == expected


def test_the_window_copies_of_colours_user_model_id_and_icon_path_equal_the_apps():
    from app import brand, theme
    sw = importlib.import_module("core.setup_window")
    bs = importlib.import_module("core.bootstrap")

    assert {"window", "text", "gold", "teal"} <= set(sw.COLOURS)
    assert {key: theme.COLOURS[key] for key in sw.COLOURS} == sw.COLOURS
    assert sw.APP_USER_MODEL_ID == brand.APP_USER_MODEL_ID
    assert bs.layout(REPO).icon == brand.ICON_DIR / brand.ICO_NAME


def test_without_tkinter_the_modules_still_import_and_opening_the_window_reports_it_unavailable(
        tmp_path):
    code = ("import sys, tempfile\n"
            "sys.modules['tkinter'] = None\n"
            "from core import setup_job, setup_window\n"
            "from core.bootstrap import SetupWindowUnavailable, layout\n"
            "try:\n"
            f"    setup_window.open_setup_window(layout({str(tmp_path)!r}), 'first')\n"
            "except SetupWindowUnavailable:\n"
            "    print('unavailable')\n")

    result = run(code)

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "unavailable"
