import importlib

import pytest


@pytest.fixture(scope="module")
def theme():
    return importlib.import_module("app.theme")


@pytest.mark.parametrize("fg, bg", [("text", "field"), ("text", "teal_deep"), ("gold", "surface")])
def test_the_process_marks_and_check_box_colours_are_listed_as_non_text_contrast_pairs(theme, fg, bg):
    listed = {(f.lower(), b.lower(), kind, key) for f, b, kind, key in theme.CONTRAST_PAIRS}
    assert (theme.COLOURS[fg].lower(), theme.COLOURS[bg].lower(), "non_text", None) in listed
