import hashlib
import importlib
import os
import subprocess
import sys

import pytest
from icon_readers import REPO, ico_entries, ico_images, png_pixel, rect_svg, seed_root, snapshot

OTHER = (200, 100, 50, 255)


def build_icons():
    return importlib.import_module("tools.build_icons")


def rgba(size, special):
    out = bytearray()
    for y in range(size):
        for x in range(size):
            out += bytes(special.get((x, y), OTHER if size == 16 else (7, 8, 9, 255)))
    return bytes(out)


def test_ico_bytes_lays_out_a_dib_for_16_and_a_png_for_256_with_bgra_bottom_up_rows_and_an_and_mask():
    ico = build_icons().ico_bytes({
        16: rgba(16, {(0, 0): (1, 2, 3, 255), (1, 0): (9, 9, 9, 0)}),
        256: rgba(256, {(0, 0): (10, 20, 30, 255)}),
    })

    entries = ico_entries(ico)
    assert [(e["w"], e["h"]) for e in entries] == [(16, 16), (0, 0)]
    images = ico_images(ico, [16, 256])
    assert entries[0]["length"] == 40 + 1024 + 64
    assert entries[-1]["offset"] + entries[-1]["length"] == len(ico)

    dib = images[16]
    pixels, mask = dib[40:40 + 1024], dib[40 + 1024:]
    assert pixels[-16 * 4:][:4] == bytes([3, 2, 1, 255])
    assert pixels[-16 * 4:][4:8][3] == 0
    assert pixels[:4] == bytes([50, 100, 200, 255])
    assert mask[-4:] == bytes([0x40, 0, 0, 0])
    assert mask[:-4] == bytes(len(mask) - 4)

    assert png_pixel(images[256], 0, 0) == (10, 20, 30, 255)
    assert png_pixel(images[256], 255, 255) == (7, 8, 9, 255)


def test_digest_text_hashes_crlf_normalised_bytes_one_line_per_source_sorted_by_name(tmp_path):
    lf = b'<svg viewBox="0 0 1 1">\n<rect/>\n</svg>\n'
    small = b'<svg viewBox="0 0 1 1">\n<circle/>\n</svg>\n'
    mark = tmp_path / "tabletale.svg"
    mark.write_bytes(lf)
    expected_mark = hashlib.sha256(lf).hexdigest() + "  tabletale.svg\n"

    assert build_icons().digest_text(tmp_path) == expected_mark

    mark.write_bytes(lf.replace(b"\n", b"\r\n"))
    assert build_icons().digest_text(tmp_path) == expected_mark

    (tmp_path / "tabletale-small.svg").write_bytes(small)
    expected_small = hashlib.sha256(small).hexdigest() + "  tabletale-small.svg\n"
    # "-" sorts before ".", so the small SVG's line comes first
    assert build_icons().digest_text(tmp_path) == expected_small + expected_mark


def block_pyside6(monkeypatch):
    for name in [n for n in sys.modules if n == "PySide6" or n.startswith("PySide6.")]:
        monkeypatch.setitem(sys.modules, name, None)
    monkeypatch.setitem(sys.modules, "PySide6", None)


def no_pyside6_in_process(tmp_path, monkeypatch):
    root, icon = seed_root(tmp_path, mark=rect_svg("#D8B25C"))
    before = snapshot(icon)
    block_pyside6(monkeypatch)
    outs = []

    code = build_icons().build(root, out=outs.append)

    assert code == 1
    assert len(outs) == 1 and "PySide6" in outs[0] and "uv run" in outs[0]
    assert snapshot(icon) == before


def no_pyside6_as_script(tmp_path, monkeypatch):
    stub = tmp_path / "stub" / "PySide6"
    stub.mkdir(parents=True)
    (stub / "__init__.py").write_text("raise ImportError('PySide6 is blocked')\n")
    tracked = REPO / "app" / "assets" / "icon"
    before = snapshot(tracked) if tracked.is_dir() else {}
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(stub.parent), os.environ.get("PYTHONPATH", "")]))

    result = subprocess.run([sys.executable, "tools/build_icons.py"], cwd=REPO, env=env, capture_output=True,
                            text=True)

    assert result.returncode == 1, result.stderr
    assert "PySide6" in result.stdout
    assert "Traceback" not in result.stderr
    assert (snapshot(tracked) if tracked.is_dir() else {}) == before


@pytest.mark.parametrize("run", [no_pyside6_in_process, no_pyside6_as_script],
                         ids=["build_in_process", "script_entry"])
def test_a_missing_pyside6_stops_with_one_uv_run_line_no_traceback_and_changes_no_file(
        run, tmp_path, monkeypatch):
    run(tmp_path, monkeypatch)


def test_importing_brand_or_loading_the_build_tool_does_not_import_pyside6():
    probes = {
        "brand": "import sys, app.brand; assert 'PySide6' not in sys.modules",
        "tool": ("import sys, importlib.util; "
                 "s = importlib.util.spec_from_file_location('build_icons_probe', 'tools/build_icons.py'); "
                 "m = importlib.util.module_from_spec(s); s.loader.exec_module(m); "
                 "assert 'PySide6' not in sys.modules"),
    }
    for name, code in probes.items():
        result = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True)
        assert result.returncode == 0, f"{name}: {result.stderr[-400:]}"
