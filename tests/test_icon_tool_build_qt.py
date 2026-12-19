import hashlib
import importlib

import pytest
from icon_readers import ICON_SIZES, OUTPUT_NAMES, ico_images, png_header, rect_svg, seed_root, snapshot
from qt_fakes import qt_application  # noqa: F401  (sets the offscreen platform before Qt loads)

pytest.importorskip("PySide6")

from app.theme import COLOURS  # noqa: E402


def build_icons():
    return importlib.import_module("tools.build_icons")


def run_build(root):
    outs = []
    code = build_icons().build(root, out=outs.append)
    return code, outs


def centre(path, size):
    from PySide6.QtGui import QImage
    colour = QImage(str(path)).pixelColor(size // 2, size // 2)
    return colour.name().lower(), colour.alpha()


def test_build_writes_seven_pngs_an_ico_a_banner_and_the_digest_and_a_second_run_is_byte_identical(tmp_path):
    from PySide6.QtGui import QImage
    mark = rect_svg(COLOURS["gold"])
    root, icon = seed_root(tmp_path, mark=mark, sentinels=False)

    first_code, _ = run_build(root)
    first = snapshot(icon)
    second_code, _ = run_build(root)

    assert (first_code, second_code) == (0, 0)
    assert set(OUTPUT_NAMES) <= set(first)
    for size in ICON_SIZES:
        data = first[f"tabletale-{size}.png"]
        assert png_header(data) == (size, size, 8, 6), size
        image = QImage(str(icon / f"tabletale-{size}.png"))
        assert any(image.pixelColor(x, y).alpha() > 0 for x in range(size) for y in range(size)), size
    ico_images(first["tabletale.ico"], ICON_SIZES)
    width, height, _, _ = png_header(first["tabletale-banner.png"])
    assert width >= 2 * height and height >= 96
    normalised = mark.replace(b"\r\n", b"\n")
    assert first["sources.sha256"] == (hashlib.sha256(normalised).hexdigest() + "  tabletale.svg\n").encode()
    assert snapshot(icon) == first


def test_the_small_svg_draws_16_24_and_32_and_the_main_svg_draws_every_larger_size(tmp_path):
    root, icon = seed_root(tmp_path, mark=rect_svg(COLOURS["gold"]), small=rect_svg(COLOURS["teal"]),
                           sentinels=False)

    code, _ = run_build(root)

    assert code == 0
    for size in (16, 24, 32):
        assert centre(icon / f"tabletale-{size}.png", size) == (COLOURS["teal"].lower(), 255), size
    for size in (48, 64, 128, 256):
        assert centre(icon / f"tabletale-{size}.png", size) == (COLOURS["gold"].lower(), 255), size


@pytest.mark.parametrize("case, offender", [
    pytest.param(dict(mark=None), "tabletale.svg", id="no_mark_svg"),
    pytest.param(dict(mark=b"this is not an svg"), "tabletale.svg", id="mark_is_not_svg"),
    pytest.param(dict(mark=rect_svg("#D8B25C"), small=b"<svg"), "tabletale-small.svg", id="invalid_small_svg"),
    pytest.param(dict(mark=rect_svg("#D8B25C"), font=False), "Alegreya-Bold.ttf", id="no_font"),
])
def test_a_failed_build_returns_one_names_the_offending_file_and_leaves_the_icon_folder_untouched(
        tmp_path, case, offender):
    root, icon = seed_root(tmp_path, **case)
    before = snapshot(icon)

    code, outs = run_build(root)

    assert code == 1
    assert len(outs) == 1 and offender in outs[0]
    assert snapshot(icon) == before
