"""The app's look: colour, type and spacing tokens, the roles views tag widgets with, and the one stylesheet.

Stdlib only, so the whole look can be tested without the GUI toolkit. app/theme_qt.py applies it.
"""
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

ASSETS_DIR = Path(__file__).resolve().parent / "assets"

COLOURS = {
    "window": "#17130E",
    "surface": "#221C15",
    "field": "#100D0A",
    "control": "#2F281F",
    "control_hover": "#3B3227",
    "control_pressed": "#28221A",
    "divider": "#3D3329",
    "divider_gold": "#6B5530",
    "edge": "#7A6A55",
    "text": "#EDE3D1",
    "text_muted": "#B5A68D",
    "text_disabled": "#857868",
    "gold": "#D8B25C",
    "gold_hover": "#E6C479",
    "gold_pressed": "#B8944A",
    "on_gold": "#1B150C",
    "teal": "#5CC2B5",
    "teal_deep": "#2A6E67",
    "notice_bg": "#2E2414",
    "alignment_ally": "#78A1E8",
    "alignment_neutral": "#A0A6AD",
    "alignment_enemy": "#F07A82",
}

MARK_COLOURS = {"done": "text_muted", "partial": "text", "new": "text", "unended": "text"}
MARK_COLOUR_HIGHLIGHTED = "text"
MARK_COLOUR_DISABLED = "text_disabled"

ALIGNMENT_COLOURS = {"ally": "alignment_ally", "neutral": "alignment_neutral", "enemy": "alignment_enemy"}

LIST_ITEM_PADDING = (6, 8)  # vertical, horizontal px; shared by the list item rule and the entries row painter

SPACING = {"xs": 4, "sm": 8, "compact": 10, "md": 12, "lg": 16, "dialog": 20, "xl": 24, "xxl": 32}
RADII = {"xs": 4, "sm": 6, "md": 8, "lg": 12}

TYPE = {
    "body": ("body", 11, 400),
    "body_strong": ("body", 11, 700),
    "caption": ("body", 10, 400),
    "timer": ("body", 20, 700),
    "heading": ("heading", 14, 700),
    "title": ("heading", 20, 700),
    "subheading": ("heading", 12, 700),
}


@dataclass(frozen=True)
class FontFamily:
    family: str
    files: tuple
    licence_file: str
    licence_id: str


FONTS = (
    FontFamily("Alegreya", ("Alegreya-Bold.ttf",), "Alegreya-OFL.txt", "OFL-1.1"),
    FontFamily("Source Sans 3", ("SourceSans3-Regular.ttf", "SourceSans3-Bold.ttf"), "SourceSans3-OFL.txt",
               "OFL-1.1"),
)

FONT_ROLES = {
    "heading": ("Alegreya", "Cambria", "Georgia"),
    "body": ("Source Sans 3", "Calibri", "Segoe UI"),
}

ROLES = ("title", "heading", "caption", "timer", "notice", "empty", "primary", "card", "meter", "record", "chip")

MIN_SIZES = {
    "main": (900, 560),
    "wizard": (680, 560),
    "naming": (600, 560),
    "viewer": (720, 520),
    "handoff": (680, 560),
    "import": (600, 560),
    "reclaim": (600, 460),
    "resplit": (600, 440),
    "share": (600, 360),
    "voice_sample": (560, 380),
    "update": (640, 460),
    "update_short": (520, 240),
    "local_ai": (600, 440),
    "build_notes": (600, 420),
    "build_notes_short": (520, 180),
    "memory_review": (860, 560),
    "backgrounds": (800, 560),
    "facts": (860, 560),
    "details": (720, 480),
    "add_entry": (720, 480),
    "entry": (720, 440),
}

PALETTE = {
    "Window": COLOURS["window"],
    "WindowText": COLOURS["text"],
    "Base": COLOURS["field"],
    "AlternateBase": COLOURS["surface"],
    "Text": COLOURS["text"],
    "Button": COLOURS["control"],
    "ButtonText": COLOURS["text"],
    "Highlight": COLOURS["teal_deep"],
    "HighlightedText": COLOURS["text"],
    "PlaceholderText": COLOURS["text_muted"],
    "ToolTipBase": COLOURS["control"],
    "ToolTipText": COLOURS["text"],
    "Link": COLOURS["teal"],
    "Mid": COLOURS["edge"],
    "Dark": COLOURS["field"],
}

DISABLED_PALETTE = {"WindowText": COLOURS["text_disabled"], "Text": COLOURS["text_disabled"],
                    "ButtonText": COLOURS["text_disabled"]}

_PAIRS = (
    ("text", "window", "text", "body"),
    ("text", "surface", "text", "body"),
    ("text", "field", "text", "body"),
    ("text", "control", "text", "body"),
    ("text", "control_hover", "text", "body"),
    ("text", "control_pressed", "text", "body"),
    ("text", "notice_bg", "text", "body_strong"),
    ("text", "teal_deep", "text", "body"),
    ("text_muted", "window", "text", "caption"),
    ("text_muted", "surface", "text", "caption"),
    ("text_muted", "field", "text", "body"),
    ("text_muted", "control", "text", "body"),
    ("text_muted", "control_pressed", "text", "body"),
    ("gold", "window", "text", "title"),
    ("gold", "surface", "text", "title"),
    ("on_gold", "gold", "text", "body_strong"),
    ("on_gold", "gold_hover", "text", "body_strong"),
    ("on_gold", "gold_pressed", "text", "body_strong"),
    ("teal", "field", "text", "body"),
    ("edge", "surface", "non_text", None),
    ("edge", "window", "non_text", None),
    ("edge", "field", "non_text", None),
    ("teal", "surface", "non_text", None),
    ("teal", "window", "non_text", None),
    ("teal", "field", "non_text", None),
    ("teal", "control", "non_text", None),
    ("text", "surface", "non_text", None),
    ("gold", "window", "non_text", None),
    ("gold", "field", "non_text", None),
    ("gold", "notice_bg", "non_text", None),
    ("teal_deep", "field", "non_text", None),
    ("text_muted", "field", "non_text", None),
    ("text_disabled", "surface", "disabled", None),
    ("text_disabled", "window", "disabled", None),
    ("teal_deep", "window", "non_text", None),
    *((token, bg, "text", "body") for token in ALIGNMENT_COLOURS.values()
      for bg in ("window", "surface", "field", "control")),
    ("text", "window", "non_text", None),
    ("text", "field", "non_text", None),
    ("text", "teal_deep", "non_text", None),
    ("gold", "surface", "non_text", None),
    ("text_muted", "surface", "large", "timer"),
)

CONTRAST_PAIRS = tuple((COLOURS[fg], COLOURS[bg], kind, key) for fg, bg, kind, key in _PAIRS)

_FONT_BODY = "font-family: {font_body}; "
_FONT_HEADING = "font-family: {font_heading}; "

_RULES = (
    ("QWidget", _FONT_BODY + "color: {text}; font-size: 11pt;"),
    ("QDialog", "background-color: {window};"),
    ("QToolTip", "color: {text}; background-color: {control}; border: 1px solid {edge}; padding: 4px 8px;"),

    # border-radius: 0px on title and heading is deliberate: on Qt 6.12 a QLabel
    # that sets only border-bottom draws no line at all without it.
    ("QLabel[role=\"title\"]", _FONT_HEADING + "font-size: 20pt; font-weight: 700; color: {gold}; "
     "padding-bottom: 6px; border-bottom: 1px solid {divider_gold}; border-radius: 0px;"),
    ("QLabel[role=\"heading\"]", _FONT_HEADING + "font-size: 14pt; font-weight: 700; color: {text}; "
     "padding-bottom: 4px; border-bottom: 1px solid {divider_gold}; border-radius: 0px;"),
    ("QLabel[role=\"caption\"]", "font-size: 10pt; color: {text_muted};"),
    ("QLabel[role=\"caption\"]:disabled", "color: {text_disabled};"),
    ("QLabel[role=\"timer\"]", "font-size: 20pt; font-weight: 700; color: {text};"),
    ("QLabel[role=\"timer\"][quiet=\"true\"]", "color: {text_muted};"),
    ("QLabel[role=\"notice\"]", "color: {text}; background-color: {notice_bg}; border: 1px solid {gold}; "
     "border-radius: {r_sm}px; padding: 8px 12px; font-weight: 700;"),
    ("QLabel[role=\"empty\"]", "color: {text_muted}; padding: 12px 4px;"),
    ("QLabel[alert=\"false\"]", "border-left: 3px solid transparent; padding-left: 9px; border-radius: 0px;"),
    ("QLabel[alert=\"true\"]", "font-weight: 700; border-left: 3px solid {gold}; padding-left: 9px; "
     "border-radius: 0px;"),

    ("QFrame[role=\"card\"]", "background-color: {surface}; border: 1px solid {divider}; border-radius: {r_lg}px;"),

    ("QPushButton", "color: {text}; background-color: {control}; border: 1px solid {edge}; "
     "border-radius: {r_md}px; padding: 7px 14px;"),
    ("QPushButton:hover", "color: {text}; background-color: {control_hover}; border-color: {text_muted};"),
    ("QPushButton:pressed", "color: {text}; background-color: {control_pressed};"),
    ("QPushButton:focus", "border: 2px solid {teal}; padding: 6px 13px;"),
    ("QPushButton:disabled", "color: {text_disabled}; background-color: {surface}; border: 1px solid {divider};"),

    ("QPushButton[role=\"primary\"]", "color: {on_gold}; background-color: {gold}; border: 1px solid {gold_pressed}; "
     "border-radius: {r_md}px; padding: 8px 18px; font-weight: 700;"),
    ("QPushButton[role=\"primary\"]:hover", "color: {on_gold}; background-color: {gold_hover};"),
    ("QPushButton[role=\"primary\"]:pressed", "color: {on_gold}; background-color: {gold_pressed};"),
    ("QPushButton[role=\"primary\"]:focus", "border: 2px solid {text}; padding: 7px 17px;"),
    ("QPushButton[role=\"primary\"]:disabled", "color: {text_disabled}; background-color: {surface}; "
     "border: 1px solid {divider_gold};"),

    ("QPushButton[role=\"primary\"][quiet=\"true\"]", "color: {text}; background-color: {control}; "
     "border: 1px solid {edge};"),
    ("QPushButton[role=\"primary\"][quiet=\"true\"]:hover", "color: {text}; background-color: {control_hover}; "
     "border-color: {text_muted};"),
    ("QPushButton[role=\"primary\"][quiet=\"true\"]:pressed", "color: {text}; background-color: {control_pressed};"),
    ("QPushButton[role=\"primary\"][quiet=\"true\"]:focus", "border: 2px solid {teal}; padding: 7px 17px;"),
    ("QPushButton[role=\"primary\"][quiet=\"true\"]:disabled", "color: {text_disabled}; "
     "background-color: {surface}; border: 1px solid {divider};"),

    ("QPushButton[role=\"record\"]", "color: {on_gold}; background-color: {gold}; border: 1px solid {gold_pressed}; "
     "border-radius: {r_md}px; padding: 7px 18px; font-weight: 700; min-width: 160px;"),
    ("QPushButton[role=\"record\"]:hover", "color: {on_gold}; background-color: {gold_hover};"),
    ("QPushButton[role=\"record\"]:pressed", "color: {on_gold}; background-color: {gold_pressed};"),
    ("QPushButton[role=\"record\"]:focus", "border: 2px solid {text}; padding: 6px 17px;"),
    ("QPushButton[role=\"record\"]:disabled", "color: {text_disabled}; background-color: {surface}; "
     "border: 1px solid {divider_gold};"),
    ("QPushButton[role=\"record\"][quiet=\"true\"]", "color: {text}; background-color: {control}; "
     "border: 1px solid {edge};"),
    ("QPushButton[role=\"record\"][quiet=\"true\"]:hover", "color: {text}; background-color: {control_hover}; "
     "border-color: {text_muted};"),
    ("QPushButton[role=\"record\"][quiet=\"true\"]:pressed", "color: {text}; background-color: {control_pressed};"),
    ("QPushButton[role=\"record\"][quiet=\"true\"]:focus", "border: 2px solid {teal}; padding: 6px 17px;"),
    ("QPushButton[role=\"record\"][quiet=\"true\"]:disabled", "color: {text_disabled}; "
     "background-color: {surface}; border: 1px solid {divider};"),

    ("QPushButton[role=\"chip\"]", "color: {text}; background-color: transparent; border: 1px solid {edge}; "
     "border-radius: {r_md}px; padding: 3px 9px; text-align: left; font-weight: 400;"),
    ("QPushButton[role=\"chip\"]:hover", "background-color: {control}; border-color: {text_muted};"),
    ("QPushButton[role=\"chip\"]:pressed", "background-color: {control_pressed};"),
    ("QPushButton[role=\"chip\"]:checked", "color: {text}; background-color: {teal_deep}; "
     "border: 1px solid {teal}; font-weight: 700;"),
    ("QPushButton[role=\"chip\"]:focus", "border: 2px solid {teal}; padding: 2px 8px;"),
    ("QPushButton[role=\"chip\"]:checked:focus", "border: 2px solid {text}; padding: 2px 8px;"),
    ("QPushButton[role=\"chip\"][dimmed=\"true\"]", "color: {text_muted}; border: 1px dashed {edge};"),
    ("QPushButton[role=\"chip\"][dimmed=\"true\"]:checked", "color: {text}; border: 1px dashed {teal};"),
    ("QPushButton[role=\"chip\"][dimmed=\"true\"]:focus", "border: 2px solid {teal};"),
    ("QPushButton[role=\"chip\"][dimmed=\"true\"]:checked:focus", "border: 2px solid {text};"),
)

_FIELD_NORMAL = ("color: {text}; background-color: {field}; border: 1px solid {edge}; border-radius: {r_md}px; "
                 "padding: 6px 10px; selection-color: {text}; selection-background-color: {teal_deep};")
_PLACEHOLDER = " placeholder-text-color: {text_muted};"


def _field_rules(cls):
    """The field rules for one widget class; only line edits mute their placeholder text."""
    muted = _PLACEHOLDER if cls == "QLineEdit" else ""
    return (
        (cls, _FIELD_NORMAL + muted),
        (f"{cls}:hover", "border-color: {text_muted};"),
        (f"{cls}:focus", "border: 2px solid {teal}; padding: 5px 9px;"),
        (f"{cls}:disabled", "color: {text_disabled}; background-color: {surface}; border-color: {divider};" + muted),
    )


_RULES_AFTER_FIELDS = (
    ("QLineEdit[readOnly=\"true\"]", "color: {text_muted}; background-color: {field};"),
    ("QComboBox::drop-down", "border: 0; width: 24px;"),
    ("QComboBox::down-arrow", "image: url(\"{chevron_down}\"); width: 12px; height: 12px;"),
    ("QComboBox QAbstractItemView", "color: {text}; background-color: {field}; border: 1px solid {edge}; "
     "selection-color: {text}; selection-background-color: {teal_deep}; outline: 0; padding: 4px;"),
    ("QComboBox QLineEdit:enabled", "background-color: transparent; border: 0; border-radius: 0px; padding: 0px; "
     "placeholder-text-color: {text_muted};"),
    ("QComboBox QLineEdit:disabled", "background-color: transparent; border: 0; border-radius: 0px; padding: 0px;"),
    ("QComboBox", "placeholder-text-color: {text_muted};"),
    ("QListView#nameSuggestions", "color: {text}; background-color: {field}; border: 1px solid {edge}; "
     "selection-color: {text}; selection-background-color: {teal_deep}; outline: 0; padding: 4px;"),
    ("QListView#nameSuggestions::item", "padding: 6px 6px;"),
    ("QListView#nameSuggestions::item:hover", "color: {text}; background-color: {control};"),
    ("QListView#nameSuggestions::item:selected", "color: {text}; background-color: {teal_deep};"),

    ("QListWidget", "color: {text}; background-color: {field}; border: 1px solid {edge}; "
     "border-radius: {r_sm}px; padding: 4px; outline: 0;"),
    ("QListWidget::item", f"padding: {LIST_ITEM_PADDING[0]}px {LIST_ITEM_PADDING[1]}px; border-radius: {{r_xs}}px;"),
    ("QListWidget::item:hover", "color: {text}; background-color: {control};"),
    ("QListWidget::item:selected", "color: {text}; background-color: {teal_deep};"),
    ("QListWidget:focus", "border: 2px solid {teal}; padding: 3px;"),

    ("QTabBar", "qproperty-drawBase: 0;"),
    ("QTabWidget::pane", "border: 0; border-top: 1px solid {divider};"),
    ("QTabBar::tab", "color: {text_muted}; background-color: {window}; border: 0; "
     "border-bottom: 1px solid {divider}; padding: 8px 20px 10px 20px; margin-right: 4px; min-width: 112px; "
     "font-weight: 400;"),
    ("QTabBar::tab:hover", "color: {text}; background-color: {window}; border-bottom: 1px solid {edge};"),
    ("QTabBar::tab:selected", "color: {text}; background-color: {window}; border-bottom: 3px solid {gold}; "
     "padding-bottom: 8px; font-weight: 700;"),
    ("QTabBar::tab:focus", "border: 2px solid {teal}; border-radius: {r_sm}px; padding: 6px 18px 8px 18px;"),

    ("QProgressBar", "color: {text}; background-color: {field}; border: 1px solid {edge}; "
     "border-radius: {r_xs}px; min-height: 20px; max-height: 20px; text-align: center; font-size: 10pt;"),
    ("QProgressBar::chunk", "background-color: {teal_deep}; border-radius: 3px;"),
    ("QProgressBar[role=\"meter\"]", "min-height: 10px; max-height: 10px;"),
    ("QProgressBar[role=\"meter\"]::chunk", "background-color: {teal};"),

    ("QCheckBox", "spacing: 8px; padding: 4px 6px; border: 1px solid transparent; border-radius: {r_sm}px;"),
    ("QCheckBox:focus", "border: 1px solid {teal};"),
    ("QCheckBox::indicator", "width: 18px; height: 18px; border: 1px solid {edge}; border-radius: {r_xs}px; "
     "background-color: {field};"),
    ("QCheckBox::indicator:hover", "border: 1px solid {text_muted};"),
    ("QCheckBox::indicator:checked", "background-color: {gold}; border: 1px solid {gold_pressed};"),
    ("QCheckBox:disabled", "color: {text_disabled};"),
    ("QCheckBox::indicator:disabled", "background-color: {surface}; border: 1px solid {divider};"),
    ("QCheckBox::indicator:checked:disabled", "background-color: {divider_gold}; border: 1px solid {divider_gold};"),

    ("QRadioButton", "spacing: 8px; padding: 4px 6px; border: 1px solid transparent; border-radius: {r_sm}px;"),
    ("QRadioButton:focus", "border: 1px solid {teal};"),
    ("QRadioButton::indicator", "width: 18px; height: 18px; border: 1px solid {edge}; border-radius: 10px; "
     "background-color: {field};"),
    ("QRadioButton::indicator:hover", "border: 1px solid {text_muted};"),
    ("QRadioButton::indicator:checked", "background-color: {gold}; border: 1px solid {gold_pressed};"),
    ("QRadioButton:disabled", "color: {text_disabled};"),
    ("QRadioButton::indicator:disabled", "background-color: {surface}; border: 1px solid {divider};"),
    ("QRadioButton::indicator:checked:disabled",
     "background-color: {divider_gold}; border: 1px solid {divider_gold};"),

    ("QMenuBar", "color: {text}; background-color: {window}; border-bottom: 1px solid {divider}; padding: 2px 8px;"),
    ("QMenuBar::item", "padding: 6px 12px; border-radius: {r_sm}px;"),
    ("QMenuBar::item:selected", "color: {text}; background-color: {teal_deep};"),
    ("QMenuBar::item:pressed", "color: {text}; background-color: {teal_deep};"),
    ("QMenu", "color: {text}; background-color: {field}; border: 1px solid {edge}; padding: 6px;"),
    ("QMenu::item", "padding: 6px 24px 6px 12px;"),
    ("QMenu::item:selected", "color: {text}; background-color: {teal_deep};"),
    ("QMenu::item:disabled", "color: {text_muted}; background-color: {field};"),
    ("QMenu#setupMenu::item", "padding: 6px 24px 6px 20px;"),
    # the indicator rules' order decides which look wins: checked, then selected, then disabled
    ("QMenu::indicator", "width: 18px; height: 18px; border: 1px solid {edge}; border-radius: {r_xs}px; "
     "background-color: {field}; subcontrol-origin: padding; subcontrol-position: left center; left: 12px;"),
    ("QMenu::indicator:checked", "background-color: {gold}; border: 1px solid {gold_pressed}; "
     "image: url(\"{check_mark}\");"),
    ("QMenu::indicator:selected", "border: 1px solid {text};"),
    ("QMenu::indicator:disabled", "background-color: {field}; border: 1px solid {edge};"),
    ("QMenu::indicator:checked:disabled", "background-color: {divider_gold}; border: 1px solid {edge};"),
    ("QMenu::separator", "height: 1px; background-color: {divider}; margin: 6px 8px;"),

    ("QScrollArea", "background-color: transparent; border: 0;"),
    ("QScrollArea > QWidget > QWidget", "background-color: transparent;"),
    ("QScrollArea#speakerNotes", "background-color: {field}; border: 1px solid {edge}; border-radius: {r_sm}px; "
     "padding: 1px;"),
    ("QScrollArea#speakerNotes:focus", "border: 2px solid {teal}; padding: 0px;"),
    ("QScrollArea#speakerNotes QLabel", "color: {text_muted}; padding: 6px 10px;"),
    ("QScrollArea#processStatus", "border: 0; border-right: 3px solid transparent; border-radius: 0px;"),
    ("QScrollArea#processStatus:focus", "border-right: 3px solid {teal};"),
    ("QScrollBar:vertical", "background-color: {field}; width: 12px; border: 0; margin: 0;"),
    ("QScrollBar:horizontal", "background-color: {field}; height: 12px; border: 0; margin: 0;"),
    ("QScrollBar::handle:vertical", "background-color: {edge}; border-radius: {r_xs}px; min-height: 32px; "
     "margin: 2px;"),
    ("QScrollBar::handle:horizontal", "background-color: {edge}; border-radius: {r_xs}px; min-width: 32px; "
     "margin: 2px;"),
    ("QScrollBar::handle:hover", "background-color: {text_muted};"),
    ("QScrollBar::handle:vertical:disabled", "background-color: transparent;"),
    ("QScrollBar::add-line", "border: 0; width: 0px; height: 0px;"),
    ("QScrollBar::sub-line", "border: 0; width: 0px; height: 0px;"),
    ("QScrollBar::add-page", "background-color: transparent;"),
    ("QScrollBar::sub-page", "background-color: transparent;"),
)

_ALL_RULES = (*_RULES, *_field_rules("QLineEdit"), *_field_rules("QPlainTextEdit"), *_field_rules("QComboBox"),
              *_RULES_AFTER_FIELDS)

_SUBSTITUTIONS = {**COLOURS, **{f"r_{name}": px for name, px in RADII.items()},
                  "chevron_down": (ASSETS_DIR / "images" / "chevron-down.png").as_posix(),
                  "check_mark": (ASSETS_DIR / "images" / "check.png").as_posix()}
_FONT_PLACEHOLDER = re.compile(r"\{font_(\w+)\}")


def row_text_colour(alignment: str, selected: bool, hovered: bool, kind: str = "") -> str:
    """The text colour of a list row: its alignment hue when idle, parchment when selected, hovered or unaligned.

    An idle note row is muted."""
    if alignment and alignment not in ALIGNMENT_COLOURS:
        raise ValueError(f"unknown alignment {alignment!r}")
    if kind not in ("", "heading", "note"):
        raise ValueError(f"unknown row kind {kind!r}")
    if selected or hovered:
        return COLOURS["text"]
    if kind == "note":
        return COLOURS["text_muted"]
    return COLOURS[ALIGNMENT_COLOURS[alignment]] if alignment else COLOURS["text"]


def resolve_fonts(available: Iterable[str]) -> dict[str, str]:
    """Per font role, the first preferred family that is available (case-insensitive), or "" when none is."""
    known = {name.lower() for name in available}
    return {role: next((name for name in prefs if name.lower() in known), "") for role, prefs in FONT_ROLES.items()}


def effective_min_size(key: str, layout_min: tuple[int, int]) -> tuple[int, int]:
    """The window's minimum: the table size, or the layout's own minimum where that is larger."""
    width, height = MIN_SIZES[key]
    return max(width, layout_min[0]), max(height, layout_min[1])


def _declarations(template, families):
    declarations = {}
    for part in template.split(";"):
        name, _, value = part.partition(":")
        name, value = name.strip(), value.strip()
        if not name:
            continue
        placeholder = _FONT_PLACEHOLDER.search(value)
        if placeholder:
            family = families.get(placeholder.group(1), "")
            if not family:
                continue
            value = value.replace(placeholder.group(0), f'"{family}"')
        declarations[name] = value.format_map(_SUBSTITUTIONS)
    return declarations


def rules(families: dict[str, str]) -> list[tuple[str, dict[str, str]]]:
    """The ordered rules (selector, declarations); an unresolved font family is left out."""
    return [(selector, declarations) for selector, template in _ALL_RULES
            if (declarations := _declarations(template, families))]


def stylesheet(families: dict[str, str]) -> str:
    """The app stylesheet as QSS text."""
    return "\n".join(
        f"{selector} {{\n" + "".join(f"    {name}: {value};\n" for name, value in declarations.items()) + "}"
        for selector, declarations in rules(families)) + "\n"
