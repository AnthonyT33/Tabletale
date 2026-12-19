"""Stdlib readers and fixtures for the icon tests: PNG header and pixels, the ICO layout, and a seeded project root."""
import shutil
import struct
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)
OUTPUT_NAMES = [*(f"tabletale-{n}.png" for n in ICON_SIZES), "tabletale.ico", "tabletale-banner.png",
                "sources.sha256"]
MARK = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">\n<rect width="100" height="100" fill="%s"/>\n</svg>\n'


def rect_svg(colour):
    return MARK % colour.encode()


def seed_root(tmp_path, *, mark=None, small=None, font=True, sentinels=True):
    """A project root holding the icon folder: optional source SVGs, sentinel bytes in every output, and the font."""
    root = tmp_path / "project"
    icon = root / "app" / "assets" / "icon"
    icon.mkdir(parents=True)
    if font:
        fonts = root / "app" / "assets" / "fonts"
        fonts.mkdir(parents=True)
        shutil.copy(REPO / "app" / "assets" / "fonts" / "Alegreya-Bold.ttf", fonts / "Alegreya-Bold.ttf")
    if mark is not None:
        (icon / "tabletale.svg").write_bytes(mark)
    if small is not None:
        (icon / "tabletale-small.svg").write_bytes(small)
    if sentinels:
        for name in OUTPUT_NAMES:
            (icon / name).write_bytes(b"SENTINEL " + name.encode())
    return root, icon


def snapshot(folder):
    return {p.name: p.read_bytes() for p in sorted(Path(folder).iterdir()) if p.is_file()}

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
IEND = b"\x00\x00\x00\x00IEND\xaeB`\x82"


def png_chunks(data):
    assert data[:8] == PNG_SIGNATURE, "not a PNG"
    pos, chunks = 8, []
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        chunks.append((kind, data[pos + 8:pos + 8 + length]))
        pos += 12 + length
    return chunks


def png_header(data):
    """(width, height, bit depth, colour type) read from IHDR."""
    chunks = png_chunks(data)
    assert chunks[0][0] == b"IHDR"
    width, height, depth, colour = struct.unpack(">IIBB", chunks[0][1][:10])
    return width, height, depth, colour


def png_pixel(data, x, y):
    """The (r, g, b, a) of one pixel of an 8-bit RGBA PNG, unfiltered by hand."""
    width, height, depth, colour = png_header(data)
    assert (depth, colour) == (8, 6)
    raw = zlib.decompress(b"".join(body for kind, body in png_chunks(data) if kind == b"IDAT"))
    stride, bpp = width * 4, 4
    rows, prior = [], bytearray(stride)
    for row in range(height):
        start = row * (stride + 1)
        method, line = raw[start], bytearray(raw[start + 1:start + 1 + stride])
        for i in range(stride):
            left = line[i - bpp] if i >= bpp else 0
            up = prior[i]
            upleft = prior[i - bpp] if i >= bpp else 0
            if method == 1:
                line[i] = (line[i] + left) & 255
            elif method == 2:
                line[i] = (line[i] + up) & 255
            elif method == 3:
                line[i] = (line[i] + (left + up) // 2) & 255
            elif method == 4:
                p = left + up - upleft
                pa, pb, pc = abs(p - left), abs(p - up), abs(p - upleft)
                pred = left if pa <= pb and pa <= pc else (up if pb <= pc else upleft)
                line[i] = (line[i] + pred) & 255
        rows.append(line)
        prior = line
    return tuple(rows[y][x * 4:x * 4 + 4])


def ico_entries(data):
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    assert (reserved, kind) == (0, 1), "not an ICO"
    entries = []
    for i in range(count):
        w, h, colours, res, planes, bpp, length, offset = struct.unpack("<BBBBHHII", data[6 + 16 * i:22 + 16 * i])
        entries.append(dict(w=w, h=h, colours=colours, reserved=res, planes=planes, bpp=bpp, length=length,
                            offset=offset))
    return entries


def ico_images(data, sizes):
    """Check the whole ICO layout against `sizes` and return {size: entry bytes}."""
    entries = ico_entries(data)
    assert [(e["w"] or 256) for e in entries] == sorted(sizes), "directory sizes"
    images, spans = {}, []
    for e in entries:
        size = e["w"] or 256
        assert e["h"] == e["w"]
        assert (e["colours"], e["reserved"], e["planes"], e["bpp"]) == (0, 0, 1, 32), size
        assert e["offset"] >= 6 + 16 * len(entries), size
        assert e["offset"] + e["length"] <= len(data), size
        spans.append((e["offset"], e["offset"] + e["length"]))
        body = data[e["offset"]:e["offset"] + e["length"]]
        if size == 256:
            assert png_header(body) == (256, 256, 8, 6)
            assert body.endswith(IEND), "PNG entry is cut short"
        else:
            hdr = struct.unpack("<IiiHHIIiiII", body[:40])
            assert (hdr[0], hdr[1], hdr[2], hdr[3], hdr[4], hdr[5]) == (40, size, 2 * size, 1, 32, 0), size
            mask_row = (size + 31) // 32 * 4
            assert e["length"] == 40 + size * size * 4 + mask_row * size, size
        images[size] = body
    spans.sort()
    for (_, end), (start, _) in zip(spans, spans[1:]):
        assert end <= start, "entries overlap"
    return images
