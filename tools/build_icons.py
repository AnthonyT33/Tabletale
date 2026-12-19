"""Build the app icon files from the source SVGs in app/assets/icon.

    uv run python tools/build_icons.py

Writes seven PNGs, the Windows .ico, the README banner and sources.sha256 (last). Needs PySide6, so run it in
the app's environment. The outputs are committed; rerun this after changing a source SVG.
"""
import hashlib
import os
import struct
import sys
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from app import brand  # noqa: E402
from app.theme import COLOURS  # noqa: E402

FONT_FILE = "Alegreya-Bold.ttf"
FONT_FAMILY = "Alegreya"
BANNER_W, BANNER_H = 1280, 320
MARK_PX, MARK_TOP, TEXT_GAP, TEXT_PX = 192, 64, 40, 128
FRAME_INSET, FRAME_RADIUS, FRAME_PEN = 16, 24, 2


class BuildError(Exception):
    """A build step failed; the message is one plain line for the person running the build."""


def _chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def _png_bytes(size, rgba):
    rows = b"".join(b"\x00" + rgba[y * size * 4:(y + 1) * size * 4] for y in range(size))
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + _chunk(b"IDAT", zlib.compress(rows, 9)) + _chunk(b"IEND", b""))


def _dib_bytes(size, rgba):
    """A 32-bit BGRA DIB, bottom-up, followed by a 1-bit AND mask that is set where alpha is 0."""
    header = struct.pack("<IiiHHIIiiII", 40, size, 2 * size, 1, 32, 0, 0, 0, 0, 0, 0)
    pixels, mask = bytearray(), bytearray()
    mask_row = (size + 31) // 32 * 4
    for y in range(size - 1, -1, -1):
        row = rgba[y * size * 4:(y + 1) * size * 4]
        bits = bytearray(mask_row)
        for x in range(size):
            r, g, b, a = row[x * 4:x * 4 + 4]
            pixels += bytes((b, g, r, a))
            if a == 0:
                bits[x // 8] |= 0x80 >> (x % 8)
        mask += bits
    return header + bytes(pixels) + bytes(mask)


def ico_bytes(rgba_by_size):
    """A Windows .ico holding one entry per size: a PNG for 256, a BGRA DIB with an AND mask for the rest."""
    sizes = sorted(rgba_by_size)
    images = [_png_bytes(s, rgba_by_size[s]) if s == 256 else _dib_bytes(s, rgba_by_size[s]) for s in sizes]
    out = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    for size, image in zip(sizes, images):
        out += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(image), offset)
        offset += len(image)
    return out + b"".join(images)


def digest_text(icon_dir):
    """One `<sha256>  <name>` line per source SVG present, sorted by name, hashed with CRLF turned into LF."""
    lines = []
    for name in sorted((brand.MARK_SVG, brand.SMALL_SVG)):
        path = Path(icon_dir) / name
        if path.is_file():
            data = path.read_bytes().replace(b"\r\n", b"\n")
            lines.append(f"{hashlib.sha256(data).hexdigest()}  {name}\n")
    return "".join(lines)


def _import_qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6 import QtCore, QtGui, QtSvg, QtWidgets
    except ImportError as exc:
        raise BuildError("PySide6 is not installed here. Run this as: uv run python tools/build_icons.py") from exc
    return {
        "QBuffer": QtCore.QBuffer,
        "QIODevice": QtCore.QIODevice,
        "QRectF": QtCore.QRectF,
        "Qt": QtCore.Qt,
        "QColor": QtGui.QColor,
        "QFont": QtGui.QFont,
        "QFontDatabase": QtGui.QFontDatabase,
        "QImage": QtGui.QImage,
        "QPainter": QtGui.QPainter,
        "QPainterPath": QtGui.QPainterPath,
        "QPen": QtGui.QPen,
        "QSvgRenderer": QtSvg.QSvgRenderer,
        "QApplication": QtWidgets.QApplication,
    }


def _load_renderer(qt, path):
    if not path.is_file():
        raise BuildError(f"{path.name} is missing.")
    renderer = qt["QSvgRenderer"](str(path))
    if not renderer.isValid():
        raise BuildError(f"{path.name} is not a valid SVG.")
    return renderer


def _load_font(qt, path):
    font_id = qt["QFontDatabase"].addApplicationFont(str(path)) if path.is_file() else -1
    if font_id < 0 or FONT_FAMILY not in qt["QFontDatabase"].applicationFontFamilies(font_id):
        raise BuildError(f"{path.name} could not be loaded as the {FONT_FAMILY} font.")


def _new_image(qt, width, height):
    image = qt["QImage"](width, height, qt["QImage"].Format.Format_ARGB32)
    image.fill(qt["Qt"].GlobalColor.transparent)
    return image


def _painter(qt, image):
    painter = qt["QPainter"](image)
    painter.setRenderHint(qt["QPainter"].RenderHint.Antialiasing)
    painter.setRenderHint(qt["QPainter"].RenderHint.TextAntialiasing)
    return painter


def _render_mark(qt, renderer, size):
    image = _new_image(qt, size, size)
    painter = _painter(qt, image)
    renderer.render(painter, qt["QRectF"](0, 0, size, size))
    painter.end()
    return image


def _png_of(qt, image):
    buffer = qt["QBuffer"]()
    buffer.open(qt["QIODevice"].OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise BuildError("A PNG could not be encoded.")
    return bytes(buffer.data())


def _rgba_of(qt, image):
    converted = image.convertToFormat(qt["QImage"].Format.Format_RGBA8888)
    return bytes(converted.constBits())[:image.width() * image.height() * 4]


def _render_banner(qt, mark):
    colour = qt["QColor"]
    image = qt["QImage"](BANNER_W, BANNER_H, qt["QImage"].Format.Format_ARGB32)
    image.fill(colour(COLOURS["window"]))
    painter = _painter(qt, image)
    pen = qt["QPen"](colour(COLOURS["divider_gold"]))
    pen.setWidth(FRAME_PEN)
    painter.setPen(pen)
    painter.setBrush(qt["Qt"].BrushStyle.NoBrush)
    inset = FRAME_INSET + FRAME_PEN / 2
    painter.drawRoundedRect(qt["QRectF"](inset, inset, BANNER_W - 2 * inset, BANNER_H - 2 * inset),
                            FRAME_RADIUS - FRAME_PEN / 2, FRAME_RADIUS - FRAME_PEN / 2)
    font = qt["QFont"](FONT_FAMILY)
    font.setBold(True)
    font.setPixelSize(TEXT_PX)
    font.setHintingPreference(qt["QFont"].HintingPreference.PreferNoHinting)
    path = qt["QPainterPath"]()
    path.addText(0, 0, font, "Tabletale")
    box = path.boundingRect()
    x0 = round((BANNER_W - (MARK_PX + TEXT_GAP + box.width())) / 2)
    mark.render(painter, qt["QRectF"](x0, MARK_TOP, MARK_PX, MARK_PX))
    path.translate(x0 + MARK_PX + TEXT_GAP - box.left(), BANNER_H / 2 - box.center().y())
    painter.setPen(qt["Qt"].PenStyle.NoPen)
    painter.setBrush(colour(COLOURS["gold"]))
    painter.drawPath(path)
    painter.end()
    return image


def _render_all(qt, icon_dir, root):
    """Validate every input, then render every output in memory; nothing is written yet."""
    app = qt["QApplication"].instance() or qt["QApplication"]([])  # noqa: F841  (must outlive the rendering)
    mark = _load_renderer(qt, icon_dir / brand.MARK_SVG)
    small_path = icon_dir / brand.SMALL_SVG
    small = _load_renderer(qt, small_path) if small_path.is_file() else mark
    _load_font(qt, root / "app" / "assets" / "fonts" / FONT_FILE)
    images = {size: _render_mark(qt, small if size in brand.SMALL_SIZES else mark, size)
              for size in brand.ICON_SIZES}
    outputs = {brand.png_name(size): _png_of(qt, image) for size, image in images.items()}
    outputs[brand.ICO_NAME] = ico_bytes({size: _rgba_of(qt, image) for size, image in images.items()})
    outputs[brand.BANNER_NAME] = _png_of(qt, _render_banner(qt, mark))
    return outputs


def build(root, out=print):
    """Write the icon outputs under root/app/assets/icon; returns 0 on success and 1 after printing why not."""
    icon_dir = Path(root) / "app" / "assets" / "icon"
    try:
        outputs = _render_all(_import_qt(), icon_dir, Path(root))
        try:
            for name, data in outputs.items():
                (icon_dir / name).write_bytes(data)
            (icon_dir / brand.DIGEST_NAME).write_text(digest_text(icon_dir), newline="\n")
        except OSError as exc:
            raise BuildError(f"Could not write into {icon_dir}: {exc}") from exc
    except BuildError as exc:
        out(str(exc))
        return 1
    out(f"Built {len(outputs) + 1} files in {icon_dir}")
    return 0


def main():
    return build(REPO)


if __name__ == "__main__":
    sys.exit(main())
