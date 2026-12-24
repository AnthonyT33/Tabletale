import importlib
import re
import subprocess
import sys
from pathlib import Path

import pytest
from theme_fakes import (ALLOWED_BORDER_PROPS, BORDER_COLOUR_PROPS, BORDER_PROPS, COLOUR_PROPS, REPO_ROOT,
                         all_families, border_signature, contrast, font_entries, hexes,
                         no_families, only_body_families, parse_qss, px, qss_problems, urls, weight_of)

BLOCKED = ["soundfile", "scipy", "torch", "torchaudio", "faster_whisper", "ctranslate2",
           "pyannote", "pyaudiowpatch", "PySide6", "process", "record", "live", "common",
           "huggingface_hub", "requests", "keyring"]
ROLE_NAMES = {"title", "heading", "caption", "timer", "notice", "empty", "primary", "card", "meter", "record", "chip"}
MIN_SIZE_KEYS = {"main", "wizard", "naming", "viewer", "handoff", "import", "reclaim", "resplit", "share",
                 "voice_sample", "update", "update_short", "local_ai",
                 "build_notes", "build_notes_short", "memory_review", "backgrounds", "facts", "details",
                 "add_entry", "entry"}
PALETTE_ROLES = {"Window", "WindowText", "Base", "AlternateBase", "Text", "Button", "ButtonText", "Highlight",
                 "HighlightedText", "PlaceholderText", "ToolTipBase", "ToolTipText", "Link"}
FOCUS_SELECTORS = ["QPushButton:focus", "QLineEdit:focus", "QPlainTextEdit:focus", "QComboBox:focus",
                   "QListWidget:focus", "QCheckBox:focus", "QTabBar::tab:focus"]
TYPE_FLOOR_PT = 9
TYPE_KEY_BY_SELECTOR = {"QWidget": "body", 'QLabel[role="title"]': "title", 'QLabel[role="heading"]': "heading",
                        'QLabel[role="caption"]': "caption", 'QLabel[role="timer"]': "timer"}


@pytest.fixture(scope="module")
def theme():
    return importlib.import_module("app.theme")


def families_outcomes(theme):
    return {"all": all_families(theme), "body only": only_body_families(theme), "none": no_families(theme)}


def sheets(theme):
    return {name: theme.stylesheet(f) for name, f in families_outcomes(theme).items()}


def rules_dict(theme, families=None):
    return [(sel, dict(decls)) for sel, decls in theme.rules(all_families(theme) if families is None else families)]


def pairs(theme):
    return [(fg.lower(), bg.lower(), kind, key) for fg, bg, kind, key in theme.CONTRAST_PAIRS]


def test_theme_module_imports_without_the_gui_toolkit_or_the_audio_and_ml_stack():
    code = (f"import sys\nfor m in {BLOCKED!r}:\n    sys.modules[m] = None\n"
            "from app import theme\n"
            "assert theme.stylesheet(theme.resolve_fonts([])).strip()\nprint('imported')\n")
    result = subprocess.run([sys.executable, "-c", code], cwd=REPO_ROOT, capture_output=True, text=True,
                            encoding="utf-8")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "imported"


def test_every_colour_token_is_an_opaque_six_digit_hex(theme):
    assert theme.COLOURS
    for name, value in theme.COLOURS.items():
        assert re.fullmatch(r"#[0-9A-Fa-f]{6}", value), f"{name}: {value!r}"


def test_stylesheet_uses_only_token_colours_and_the_allowed_border_properties(theme):
    tokens = {v.lower() for v in theme.COLOURS.values()}
    colour_values = tokens | {"transparent"}
    for outcome, sheet in sheets(theme).items():
        lowered = sheet.lower()
        for banned in ("rgb(", "rgba(", "hsl(", "hsv(", "palette(", "qlineargradient("):
            assert banned not in lowered, f"{outcome}: {banned}"
        for found in hexes(sheet):
            assert found in tokens, f"{outcome}: {found} is not a token"
        for selector, decls in parse_qss(sheet):
            for name, value in decls:
                where = f"{outcome}: {selector} {name}: {value}"
                if name in COLOUR_PROPS:
                    assert value.lower() in colour_values, where
                if name in BORDER_COLOUR_PROPS or name == "outline":
                    assert value in ("none", "0") or value.lower().split()[-1] in colour_values, where
                if name.startswith("border"):
                    assert name in ALLOWED_BORDER_PROPS, where


def test_contrast_oracle_and_every_listed_pair_meet_their_threshold(theme):
    assert contrast("#767676", "#FFFFFF") >= 4.5
    assert contrast("#777777", "#FFFFFF") < 4.5
    tokens = {v.lower() for v in theme.COLOURS.values()}
    thresholds = {"text": 4.5, "large": 3.0, "non_text": 3.0}
    assert theme.CONTRAST_PAIRS
    for fg, bg, kind, key in pairs(theme):
        where = f"{fg} on {bg} ({kind}, {key})"
        assert fg in tokens and bg in tokens, where
        assert kind in (*thresholds, "disabled"), where
        if kind in ("text", "large"):
            assert key in theme.TYPE, where
        else:
            assert key is None, where
        if kind == "large":
            _role, size, weight = theme.TYPE[key]
            assert size >= 18 or (size >= 14 and weight >= 700), where
        if kind in thresholds:
            assert contrast(fg, bg) >= thresholds[kind], f"{where}: {contrast(fg, bg):.3f}"


def test_every_colour_a_rule_paints_is_covered_by_a_listed_contrast_pair(theme):
    listed = pairs(theme)

    def kinds(fg, bg):
        return {kind for f, b, kind, _ in listed if (f, b) == (fg, bg)}

    def backgrounds(decls):
        return [decls[k].lower() for k in ("background", "background-color") if k in decls]

    disabled_fgs = {fg for fg, _bg, kind, _ in listed if kind == "disabled"}
    colours_used = {d["color"].lower() for _s, d in rules_dict(theme) if d.get("color", "").startswith("#")}
    assert colours_used, "no rule sets a text colour"
    for selector, decls in rules_dict(theme):
        for fg_prop, bg_values in (("color", backgrounds(decls)),
                                   ("selection-color", [decls["selection-background-color"].lower()]
                                    if "selection-background-color" in decls else [])):
            fg = decls.get(fg_prop, "").lower()
            for bg in bg_values:
                if not (fg.startswith("#") and bg.startswith("#")):
                    continue
                found = kinds(fg, bg)
                where = f"{selector}: {fg_prop} {fg} on {bg}"
                assert found, f"{where} is not a listed pair"
                if ":disabled" in selector:
                    assert found & {"text", "large", "disabled"}, f"{where} has no text-grade pair"
                else:
                    assert found & {"text", "large"}, f"{where} has no text or large pair"
        selection_bg = decls.get("selection-background-color", "").lower()
        for bg in backgrounds(decls):
            if selection_bg.startswith("#") and bg.startswith("#"):
                assert "non_text" in kinds(selection_bg, bg), f"{selector}: selection {selection_bg} on {bg}"
        colour = decls.get("color", "").lower()
        if colour.startswith("#"):
            assert any(f == colour for f, _b, _k, _t in listed), f"{selector}: {colour} is no pair's foreground"
            if ":disabled" not in selector:
                assert colour not in disabled_fgs, f"{selector}: {colour} is a disabled-only foreground"


@pytest.mark.parametrize("role", ["heading", "body"])
def test_font_resolution_prefers_bundled_then_falls_back_in_order(theme, role):
    prefs = theme.FONT_ROLES[role]
    assert prefs[0] in {e.family for e in font_entries(theme)}
    assert len(prefs) >= 3
    resolve = theme.resolve_fonts
    assert resolve(list(prefs))[role] == prefs[0]
    assert resolve(list(reversed(prefs)))[role] == prefs[0]
    assert resolve(list(prefs[1:]))[role] == prefs[1]
    assert resolve([prefs[2].upper()])[role] == prefs[2]
    assert resolve([prefs[1].lower(), prefs[2]])[role] == prefs[1]
    assert resolve([])[role] == ""
    assert resolve(["Comic Sans MS", "Wingdings"])[role] == ""
    assert resolve(n for n in prefs[1:])[role] == prefs[1]
    assert set(resolve([])) == set(theme.FONT_ROLES)


def font_declarations(theme, sheet, selector_part):
    return [dict(d).get("font-family") for sel, d in parse_qss(sheet) if selector_part in sel]


def test_font_family_is_quoted_and_dropped_only_where_its_family_is_unresolved(theme):
    heading, body = theme.FONT_ROLES["heading"][0], theme.FONT_ROLES["body"][0]
    sheet = theme.stylesheet(all_families(theme))
    widget = [d for sel, d in parse_qss(sheet) if sel == "QWidget"]
    assert widget and dict(widget[0]).get("font-family", "").startswith(f'"{body}"')
    for role in ("title", "heading"):
        declared = [f for f in font_declarations(theme, sheet, f'[role="{role}"]') if f]
        assert declared, role
        assert all(f.startswith(f'"{heading}"') for f in declared), role

    sheet = theme.stylesheet(only_body_families(theme))
    for role in ("title", "heading"):
        assert not [f for f in font_declarations(theme, sheet, f'[role="{role}"]') if f], role
    widget = [d for sel, d in parse_qss(sheet) if sel == "QWidget"]
    assert dict(widget[0]).get("font-family", "").startswith(f'"{body}"')

    sheet = theme.stylesheet(no_families(theme))
    assert "font-family" not in sheet
    assert '""' not in sheet


def test_stylesheet_is_well_formed_and_renders_the_rules_for_every_font_outcome(theme):
    root = theme.ASSETS_DIR.resolve()
    for outcome, families in families_outcomes(theme).items():
        sheet = theme.stylesheet(families)
        assert qss_problems(sheet) == [], outcome
        assert parse_qss(sheet) == [(s, list(d.items())) for s, d in theme.rules(families)], outcome
        for url in urls(sheet):
            assert "\\" not in url, f"{outcome}: {url}"
            assert url.startswith("/") or re.match(r"[A-Za-z]:/", url), f"{outcome}: {url} is relative"
            target = Path(url)
            assert target.is_file(), f"{outcome}: {url} does not exist"
            assert target.resolve().is_relative_to(root), f"{outcome}: {url} is outside the assets folder"


def test_every_role_has_a_rule_and_every_role_selector_names_a_role(theme):
    assert ROLE_NAMES <= set(theme.ROLES)
    for outcome, families in families_outcomes(theme).items():
        selectors = [sel for sel, _d in theme.rules(families)]
        for role in ROLE_NAMES:
            assert any(f'[role="{role}"]' in s for s in selectors), f"{outcome}: {role}"
        for selector in selectors:
            for named in re.findall(r'\[role="([^"]*)"\]', selector):
                assert named in theme.ROLES, f"{outcome}: {selector}"


def weight_cue(decls):
    return "font-weight" in decls and weight_of(decls["font-weight"]) >= 600


def border_cue(decls):
    return any(px(v) >= 1 for k, v in decls.items() if k in BORDER_PROPS)


def test_notice_and_selected_tab_carry_a_cue_other_than_colour(theme):
    rules = rules_dict(theme)
    notice = [d for s, d in rules if '[role="notice"]' in s]
    assert notice and any(weight_cue(d) or border_cue(d) for d in notice)
    for selector, decls in rules:
        if selector == "QLabel":
            assert not weight_cue(decls) and not border_cue(decls)
    tab = next(d for s, d in rules if s == "QTabBar::tab")
    selected = next(d for s, d in rules if s == "QTabBar::tab:selected")
    weight_differs = "font-weight" in selected and weight_of(selected["font-weight"]) != weight_of(
        tab.get("font-weight", "400"))
    border_differs = any(px(v) != px(tab.get(k, "0")) for k, v in selected.items() if k in BORDER_PROPS)
    assert weight_differs or border_differs


def test_every_focusable_control_has_a_distinct_non_text_contrast_focus_rule(theme):
    rules = rules_dict(theme)
    by_selector = {}
    for selector, decls in rules:
        by_selector.setdefault(selector, {}).update(decls)
    for selector in FOCUS_SELECTORS:
        assert selector in by_selector, selector
    non_text_fgs = {fg for fg, _bg, kind, _k in pairs(theme) if kind == "non_text"}
    for selector, decls in by_selector.items():
        if ":focus" not in selector:
            continue
        colours = {h for k, v in decls.items() if k in BORDER_COLOUR_PROPS for h in hexes(v)}
        assert colours & non_text_fgs, f"{selector}: focus colour {colours} is no non-text foreground"
        normal = by_selector.get(selector.replace(":focus", ""))
        if normal is not None:
            assert border_signature(decls) != border_signature(normal), f"{selector} looks like its normal state"


def test_type_scale_floors_and_stylesheet_font_values(theme):
    for name, (_role, size, weight) in theme.TYPE.items():
        assert size >= 9, name
        assert weight in (400, 700), name
    assert theme.TYPE["body"][1] >= 10
    for outcome, sheet in sheets(theme).items():
        for selector, decls in parse_qss(sheet):
            for name, value in decls:
                where = f"{outcome}: {selector} {name}: {value}"
                if name == "font-size":
                    assert value.endswith("pt"), where
                    assert float(value[:-2]) >= TYPE_FLOOR_PT, where
                    if selector in TYPE_KEY_BY_SELECTOR:
                        assert float(value[:-2]) == theme.TYPE[TYPE_KEY_BY_SELECTOR[selector]][1], where
                if name == "font-weight":
                    assert value in ("400", "700", "normal", "bold"), where
                if name in ("font", "font-style"):
                    assert "italic" not in value and "oblique" not in value, where


def test_minimum_sizes_stay_within_the_ceiling_and_grow_with_the_layout(theme):
    assert set(theme.MIN_SIZES) == MIN_SIZE_KEYS
    assert theme.MIN_SIZES["local_ai"] == (600, 440)
    assert theme.MIN_SIZES["build_notes"] == (600, 420)
    assert theme.MIN_SIZES["build_notes_short"] == (520, 180)
    assert theme.MIN_SIZES["memory_review"] == (860, 560)
    assert theme.MIN_SIZES["details"] == (720, 480)
    for key, size in theme.MIN_SIZES.items():
        width, height = size
        assert all(isinstance(n, int) and n > 0 for n in size) and len(size) == 2, key
        assert width <= 1024 and height <= 560, key
        effective = theme.effective_min_size
        assert tuple(effective(key, (1, 1))) == (width, height), key
        assert tuple(effective(key, (width // 2, height + 140))) == (width, height + 140), key
        assert tuple(effective(key, (width + 60, height // 2))) == (width + 60, height), key


def test_palette_has_the_required_roles_with_readable_pairs(theme):
    palette = theme.PALETTE
    assert PALETTE_ROLES <= set(palette)
    tokens = {v.lower() for v in theme.COLOURS.values()}
    for role, value in palette.items():
        assert value.lower() in tokens, role
    for fg, bg in [("WindowText", "Window"), ("Text", "Base"), ("ButtonText", "Button"),
                   ("HighlightedText", "Highlight"), ("PlaceholderText", "Base"),
                   ("ToolTipText", "ToolTipBase"), ("Link", "Base")]:
        assert contrast(palette[fg], palette[bg]) >= 4.5, f"{fg} on {bg}"
    assert contrast(palette["Highlight"], palette["Base"]) >= 3.0
