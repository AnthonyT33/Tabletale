import colorsys
import importlib
from itertools import combinations

import pytest
from theme_fakes import all_families, luminance

from core.memory_store import ALIGNMENTS

TINTED = 0.25
MIN_HUE_GAP = 30
BACKGROUNDS = ("window", "surface", "field", "control")
AVOIDED = ("gold", "gold_hover", "gold_pressed", "teal", "teal_deep")


@pytest.fixture(scope="module")
def theme():
    return importlib.import_module("app.theme")


def alignment_hex(theme, alignment):
    return theme.COLOURS[theme.ALIGNMENT_COLOURS[alignment]]


def hue_and_saturation(hex_colour):
    r, g, b = (int(hex_colour.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))
    hue, saturation, _ = colorsys.rgb_to_hsv(r, g, b)
    return hue * 360, saturation


def hue_gap(a, b):
    gap = abs(a - b) % 360
    return min(gap, 360 - gap)


def test_each_alignment_has_its_own_colour_token_that_no_other_token_shares(theme):
    assert set(theme.ALIGNMENT_COLOURS) == set(ALIGNMENTS)
    assert all(token in theme.COLOURS for token in theme.ALIGNMENT_COLOURS.values())
    own = [alignment_hex(theme, a).lower() for a in ALIGNMENTS]
    assert len(set(own)) == len(own)
    others = {v.lower() for k, v in theme.COLOURS.items() if k not in theme.ALIGNMENT_COLOURS.values()}
    assert not set(own) & others


@pytest.mark.parametrize("alignment", ALIGNMENTS)
def test_an_alignment_colour_is_mid_light_and_listed_as_body_text_on_every_list_background(theme, alignment):
    colour = alignment_hex(theme, alignment)
    assert 0.30 <= luminance(colour) <= 0.45
    listed = {(fg.lower(), bg.lower(), kind, key) for fg, bg, kind, key in theme.CONTRAST_PAIRS}
    for background in BACKGROUNDS:
        assert (colour.lower(), theme.COLOURS[background].lower(), "text", "body") in listed, background


def test_tinted_alignment_colours_stay_30_degrees_of_hue_from_gold_and_teal_and_from_each_other(theme):
    tinted = {a: hue_and_saturation(alignment_hex(theme, a)) for a in ALIGNMENTS}
    tinted = {a: hue for a, (hue, saturation) in tinted.items() if saturation >= TINTED}
    assert len(tinted) >= 2
    for alignment, hue in tinted.items():
        for token in AVOIDED:
            assert hue_gap(hue, hue_and_saturation(theme.COLOURS[token])[0]) >= MIN_HUE_GAP, (alignment, token)
    for (a, hue_a), (b, hue_b) in combinations(tinted.items(), 2):
        assert hue_gap(hue_a, hue_b) >= MIN_HUE_GAP, (a, b)


def test_a_disabled_vertical_scrollbar_handle_paints_nothing_so_an_always_on_bar_with_nothing_to_scroll_shows_only_its_track(theme):
    painted = {}
    for selector, decls in theme.rules(all_families(theme)):
        if selector == "QScrollBar::handle:vertical:disabled":
            painted.update(dict(decls))

    assert painted.get("background-color") == "transparent"


@pytest.mark.parametrize("alignment", ALIGNMENTS)
def test_an_idle_aligned_row_takes_its_alignment_hue_and_a_selected_or_hovered_one_takes_parchment(theme, alignment):
    assert theme.row_text_colour(alignment, False, False) == alignment_hex(theme, alignment)
    assert theme.row_text_colour(alignment, True, False) == theme.COLOURS["text"]
    assert theme.row_text_colour(alignment, False, True) == theme.COLOURS["text"]
    assert theme.row_text_colour(alignment, True, True) == theme.COLOURS["text"]


def test_a_row_without_an_alignment_is_always_parchment_and_an_unknown_alignment_is_refused(theme):
    for selected, hovered in ((False, False), (True, False), (False, True), (True, True)):
        assert theme.row_text_colour("", selected, hovered) == theme.COLOURS["text"]
    with pytest.raises(ValueError):
        theme.row_text_colour("x", False, False)


def test_the_list_item_rule_takes_its_padding_from_the_one_shared_constant(theme):
    vertical, horizontal = theme.LIST_ITEM_PADDING
    assert (vertical, horizontal) == (6, 8)
    item = {}
    for selector, decls in theme.rules(all_families(theme)):
        if selector == "QListWidget::item":
            item.update(dict(decls))
    assert item["padding"] == f"{vertical}px {horizontal}px"


def test_the_disabled_vertical_handle_rule_comes_after_the_hover_handle_rule(theme):
    selectors = [selector for selector, _decls in theme.rules(all_families(theme))]
    assert selectors.index("QScrollBar::handle:vertical:disabled") > selectors.index("QScrollBar::handle:hover")


@pytest.mark.parametrize("args, token", [
    pytest.param(("", False, False, "note"), "text_muted", id="idle-note-is-muted"),
    pytest.param(("", False, False, "heading"), "text", id="idle-heading-is-parchment"),
    pytest.param(("", False, False), "text", id="no-kind-is-plain"),
    pytest.param(("enemy", False, False, ""), "enemy", id="plain-kind-keeps-the-alignment-hue"),
    pytest.param(("", False, True, "note"), "text", id="hovered-note-is-parchment"),
    pytest.param(("", False, False, "bold"), None, id="unknown-kind-is-refused"),
])
def test_a_row_kind_picks_the_text_colour_note_muted_and_every_other_kind_as_before(theme, args, token):
    if token is None:
        with pytest.raises(ValueError):
            theme.row_text_colour(*args)
    else:
        expected = alignment_hex(theme, token) if token == "enemy" else theme.COLOURS[token]
        assert theme.row_text_colour(*args) == expected
