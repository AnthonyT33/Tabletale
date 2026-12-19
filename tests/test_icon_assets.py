import hashlib
import re
import xml.etree.ElementTree as ET

from icon_readers import REPO, ico_images, png_header

from app.theme import COLOURS

ICON = REPO / "app" / "assets" / "icon"
SIZES = (16, 24, 32, 48, 64, 128, 256)
FORBIDDEN = {"text", "image", "filter", "mask", "clipPath", "pattern", "foreignObject", "script", "style"}
PAINT_ATTRIBUTES = ("fill", "stroke", "stop-color")


def source_svgs():
    names = [n for n in ("tabletale-small.svg", "tabletale.svg") if (ICON / n).is_file()]
    assert "tabletale.svg" in names, "app/assets/icon/tabletale.svg is missing"
    return [ICON / n for n in names]


def local(tag):
    return tag.rsplit("}", 1)[-1]


def test_every_icon_png_has_its_size_8_bit_rgba_and_the_banner_is_a_wide_png():
    for size in SIZES:
        data = (ICON / f"tabletale-{size}.png").read_bytes()
        assert png_header(data) == (size, size, 8, 6), size
    width, height, _, _ = png_header((ICON / "tabletale-banner.png").read_bytes())
    assert width >= 2 * height and height >= 96


def test_the_committed_ico_holds_exactly_the_seven_sizes_as_a_png_at_256_and_dibs_below():
    ico_images((ICON / "tabletale.ico").read_bytes(), SIZES)


def test_sources_digest_matches_the_source_svgs():
    expected = "".join(hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest() + f"  {p.name}\n"
                       for p in source_svgs())

    actual = (ICON / "sources.sha256").read_bytes().decode()

    assert actual == expected, "an icon source changed without its outputs: rerun tools/build_icons.py"


def test_source_svgs_are_square_use_only_allowed_elements_local_links_and_theme_colours():
    allowed = {value.lower() for value in COLOURS.values()}
    for path in source_svgs():
        root = ET.parse(path).getroot()
        box = [float(v) for v in re.split(r"[\s,]+", root.get("viewBox", "").strip())]
        assert len(box) == 4 and box[2] == box[3] > 0, f"{path.name}: viewBox {root.get('viewBox')}"
        for el in root.iter():
            where = f"{path.name}: <{local(el.tag)}>"
            assert local(el.tag) not in FORBIDDEN, where
            assert "style" not in el.attrib, where
            for name, value in el.attrib.items():
                if local(name) == "href":
                    assert value.startswith("#"), f"{where} href {value}"
            for name in PAINT_ATTRIBUTES:
                value = el.get(name)
                if value is not None:
                    assert (value == "none" or re.fullmatch(r"url\(#[^)]+\)", value)
                            or value.lower() in allowed), f"{where} {name}={value}"
