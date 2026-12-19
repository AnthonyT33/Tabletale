import dataclasses
import re
import struct
from collections import namedtuple
from collections.abc import Mapping
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

FontEntry = namedtuple("FontEntry", "family files licence_file licence_id")

COLOUR_PROPS = ("color", "background", "background-color", "selection-color",
                "selection-background-color", "alternate-background-color")
BORDER_PROPS = ("border", "border-top", "border-right", "border-bottom", "border-left")
BORDER_COLOUR_PROPS = (*BORDER_PROPS, "border-color")
ALLOWED_BORDER_PROPS = (*BORDER_COLOUR_PROPS, "border-radius")
LICENCE_IDS = ("OFL-1.1", "Apache-2.0")
LICENCE_MARKER = {"OFL-1.1": "sil open font license", "Apache-2.0": "apache license"}


def _linear(channel):
    c = channel / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex_colour):
    h = hex_colour.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * _linear(r) + 0.7152 * _linear(g) + 0.0722 * _linear(b)


def contrast(fg, bg):
    hi, lo = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def all_family_names(theme):
    return [name for prefs in theme.FONT_ROLES.values() for name in prefs]


def all_families(theme):
    return theme.resolve_fonts(all_family_names(theme))


def no_families(theme):
    return theme.resolve_fonts([])


def only_body_families(theme):
    return theme.resolve_fonts([theme.FONT_ROLES["body"][0]])


def strip_comments(text):
    return re.sub(r"/\*.*?\*/", "", text, flags=re.S)


def parse_qss(text):
    rules = []
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", strip_comments(text)):
        decls = []
        for part in m.group(2).split(";"):
            if part.strip():
                name, _, value = part.partition(":")
                decls.append((name.strip(), value.strip()))
        rules.append((m.group(1).strip(), decls))
    return rules


def qss_problems(text):
    text = strip_comments(text)
    problems = []
    depth = 0
    for ch in text:
        if ch == "{":
            depth += 1
            if depth > 1:
                problems.append("nested braces")
        elif ch == "}":
            depth -= 1
            if depth < 0:
                problems.append("closing brace without an opening one")
                depth = 0
    if depth:
        problems.append("unclosed brace")
    leftover = re.sub(r"[^{}]*\{[^{}]*\}", "", text)
    if leftover.strip():
        problems.append(f"text outside a rule: {leftover.strip()[:40]!r}")
    for m in re.finditer(r"([^{}]*)\{([^{}]*)\}", text):
        selector, body = m.group(1).strip(), m.group(2)
        if not selector:
            problems.append("empty selector")
        if "," in selector:
            problems.append(f"comma selector: {selector!r}")
        parts = body.split(";")
        if parts[-1].strip():
            problems.append(f"declaration without a closing semicolon in {selector!r}")
        for part in parts[:-1] if not parts[-1].strip() else parts:
            name, colon, value = part.partition(":")
            if not colon or not name.strip() or not value.strip():
                problems.append(f"bad or empty declaration {part.strip()!r} in {selector!r}")
    return problems


def urls(text):
    return [m.group(2) for m in re.finditer(r"url\(\s*([\"']?)(.*?)\1\s*\)", text)]


def decl_dict(decls):
    return dict(decls)


def px(value):
    m = re.search(r"(\d+(?:\.\d+)?)px", value)
    return float(m.group(1)) if m else 0.0


def weight_of(value):
    value = value.strip().lower()
    return {"normal": 400, "bold": 700}.get(value) or int(value)


def hexes(value):
    return [h.lower() for h in re.findall(r"#[0-9A-Fa-f]+", value)]


def border_signature(decls):
    return tuple(sorted((k, px(v), tuple(hexes(v))) for k, v in decls.items() if k in BORDER_COLOUR_PROPS))


def _values(entry):
    if isinstance(entry, Mapping):
        return list(entry.values())
    if dataclasses.is_dataclass(entry) and not isinstance(entry, type):
        return [getattr(entry, f.name) for f in dataclasses.fields(entry)]
    if isinstance(entry, (tuple, list)):
        return list(entry)
    return list(vars(entry).values())


def font_entries(theme):
    items = theme.FONTS.items() if isinstance(theme.FONTS, Mapping) else [(None, e) for e in theme.FONTS]
    entries = []
    for key, entry in items:
        values = _values(entry)
        strings = [v for v in values if isinstance(v, str)]
        files = next((tuple(v) for v in values if isinstance(v, (tuple, list))), ())
        licence_id = next((s for s in strings if s in LICENCE_IDS), None)
        licence_file = next((s for s in strings if s.lower().endswith(".txt")), None)
        family = key if key is not None else next(
            (s for s in strings if s != licence_id and s != licence_file), None)
        entries.append(FontEntry(family, files, licence_file, licence_id))
    return entries


def read_sfnt(path):
    data = Path(path).read_bytes()
    version = data[:4]
    num_tables = struct.unpack_from(">H", data, 4)[0]
    tables = {}
    for i in range(num_tables):
        tag, _checksum, offset, length = struct.unpack_from(">4sIII", data, 12 + 16 * i)
        tables[tag.decode("latin-1")] = (offset, length)
    return version, tables, data


def weight_class(tables, data):
    return struct.unpack_from(">H", data, tables["OS/2"][0] + 4)[0]


def windows_names(tables, data):
    base = tables["name"][0]
    count, string_offset = struct.unpack_from(">HH", data, base + 2)
    found = {}
    for i in range(count):
        plat, enc, lang, name_id, length, offset = struct.unpack_from(">6H", data, base + 6 + 12 * i)
        if (plat, enc) != (3, 1):
            continue
        start = base + string_offset + offset
        text = data[start:start + length].decode("utf-16-be")
        if name_id not in found or lang == 0x409:
            found[name_id] = text
    return found
