import importlib

import pytest
from theme_fakes import all_families, no_families, px

SUGGESTIONS = "QListView#nameSuggestions"


@pytest.fixture(scope="module")
def theme():
    return importlib.import_module("app.theme")


def rule_list(theme, families):
    return [(selector, dict(decls)) for selector, decls in theme.rules(families)]


def merged(rules, selector):
    found = {}
    for sel, decls in rules:
        if sel == selector:
            found.update(decls)
    return found


@pytest.fixture(params=["all fonts", "no fonts"])
def rules(request, theme):
    families = all_families(theme) if request.param == "all fonts" else no_families(theme)
    return rule_list(theme, families)


@pytest.mark.parametrize("state", ["enabled", "disabled"])
def test_the_text_inside_an_editable_combo_draws_no_box_of_its_own_in_either_state(rules, state):
    inner = merged(rules, f"QComboBox QLineEdit:{state}")

    assert inner["background-color"] == "transparent"
    assert px(inner["border"]) == 0 and "solid" not in inner["border"]
    assert px(inner["padding"]) == 0
    assert px(inner.get("border-radius", "0px")) == 0


def test_an_empty_editable_combo_keeps_its_placeholder_in_the_muted_text_colour(theme, rules):
    inner = merged(rules, "QComboBox QLineEdit:enabled")

    assert inner["placeholder-text-color"].lower() == theme.COLOURS["text_muted"].lower()


@pytest.mark.parametrize("selector", ["QLineEdit", "QLineEdit:disabled"])
def test_an_empty_line_edit_keeps_its_placeholder_in_the_muted_text_colour_enabled_or_not(theme, rules, selector):
    assert merged(rules, selector)["placeholder-text-color"].lower() == theme.COLOURS["text_muted"].lower()


def test_the_text_inside_an_editable_combo_has_no_focus_ring_of_its_own(rules):
    inner_focus = [sel for sel, _ in rules if "QComboBox" in sel and "QLineEdit" in sel and ":focus" in sel]

    assert inner_focus == []
    assert "border" in merged(rules, "QComboBox:focus")


def test_the_name_suggestion_pop_up_looks_like_the_combo_pop_up(theme, rules):
    colours = theme.COLOURS
    popup = merged(rules, SUGGESTIONS)
    combo_popup = merged(rules, "QComboBox QAbstractItemView")

    assert popup["color"] == colours["text"]
    assert popup["background-color"] == colours["field"]
    assert popup["border"] == f"1px solid {colours['edge']}"
    assert popup["selection-background-color"] == colours["teal_deep"]
    for prop in ("color", "background-color", "border", "selection-color", "selection-background-color", "padding"):
        assert popup[prop] == combo_popup[prop], prop


def test_suggestion_rows_are_padded_and_hover_and_highlight_use_the_list_colours_with_highlight_last(theme, rules):
    colours = theme.COLOURS
    selectors = [sel for sel, _ in rules]
    hover = merged(rules, f"{SUGGESTIONS}::item:hover")
    selected = merged(rules, f"{SUGGESTIONS}::item:selected")

    assert px(merged(rules, f"{SUGGESTIONS}::item")["padding"]) == 6
    assert hover == {"color": colours["text"], "background-color": colours["control"]}
    assert selected == {"color": colours["text"], "background-color": colours["teal_deep"]}
    assert selectors.index(f"{SUGGESTIONS}::item:hover") < selectors.index(f"{SUGGESTIONS}::item:selected")
