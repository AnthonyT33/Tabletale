import importlib
import io
import re
import subprocess
import tokenize

import pytest
from theme_fakes import (LICENCE_MARKER, REPO_ROOT, font_entries, read_sfnt, weight_class, windows_names)

MAX_ASSET_BYTES = 3 * 1024 * 1024
STYLE_FREE_EXCEPTIONS = {"theme.py", "theme_qt.py"}
INLINE_STYLE_PATTERNS = {
    "setStyleSheet(": re.compile(r"\bsetStyleSheet\s*\("),
    "QColor(": re.compile(r"\bQColor\s*\("),
    "numeric minimum size": re.compile(r"\bsetMinimum(?:Size|Width|Height)\s*\(\s*\d"),
}
HEX_IN_STRING = re.compile(r"#[0-9A-Fa-f]{3,8}(?![0-9A-Za-z])")


@pytest.fixture(scope="module")
def theme():
    return importlib.import_module("app.theme")


def asset_files(theme):
    return sorted(p for p in theme.ASSETS_DIR.rglob("*") if p.is_file())


def string_literals(source):
    literal_types = {tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", tokenize.STRING)}
    return [t.string for t in tokenize.generate_tokens(io.StringIO(source).readline) if t.type in literal_types]


def test_bundled_fonts_are_static_named_and_weighted_as_declared_with_an_open_licence(theme):
    entries = font_entries(theme)
    assert entries
    fonts_dir = theme.ASSETS_DIR / "fonts"
    weights = {}
    for entry in entries:
        assert entry.files and entry.family and entry.licence_file and entry.licence_id, entry
        for name in entry.files:
            path = fonts_dir / name
            where = f"{entry.family}: {name}"
            assert path.is_file(), where
            version, tables, data = read_sfnt(path)
            assert version in (b"\x00\x01\x00\x00", b"OTTO"), where
            assert "fvar" not in tables, f"{where} is a variable font"
            weight = weight_class(tables, data)
            assert weight in (400, 700), f"{where}: weight {weight}"
            names = windows_names(tables, data)
            assert names.get(1) == entry.family, f"{where}: family name {names.get(1)!r}"
            assert names.get(2) in ("Regular", "Bold"), f"{where}: style name {names.get(2)!r}"
            weights.setdefault(entry.family, set()).add(weight)
        licence = fonts_dir / entry.licence_file
        assert licence.is_file() and licence.stat().st_size > 0, entry.licence_file
        assert LICENCE_MARKER[entry.licence_id] in licence.read_text(encoding="utf-8", errors="replace").lower()
    for name, (role, _size, weight) in theme.TYPE.items():
        family = theme.FONT_ROLES[role][0]
        assert weight in weights[family], f"{name}: {family} has no weight {weight} bundled"


def test_assets_folder_holds_only_declared_fonts_licences_and_png_images_within_the_size_budget(theme):
    declared = {n for e in font_entries(theme) for n in (*e.files, e.licence_file)}
    present = {p.name for p in (theme.ASSETS_DIR / "fonts").iterdir()}
    assert present, "no bundled fonts"
    assert present <= declared, f"undeclared files: {sorted(present - declared)}"
    assert sum(p.stat().st_size for p in asset_files(theme)) <= MAX_ASSET_BYTES
    images = theme.ASSETS_DIR / "images"
    if images.is_dir():
        assert all(p.suffix == ".png" for p in images.rglob("*") if p.is_file())


def test_assets_are_published_and_not_swallowed_by_either_gitignore(theme):
    files = [p.relative_to(REPO_ROOT).as_posix() for p in asset_files(theme)]
    assert files
    private_paths = REPO_ROOT / "publish" / "private-paths.txt"
    excludes = REPO_ROOT / "publish" / "public.gitignore"
    if not (private_paths.is_file() and excludes.is_file()):
        pytest.skip("publish/ files are not part of this checkout")
    private = [line.strip().rstrip("/") for line in
               private_paths.read_text(encoding="utf-8").splitlines()
               if line.strip() and not line.startswith("#")]
    for rel in files:
        for line in private:
            assert rel != line and not rel.startswith(line + "/"), f"{rel} is under private path {line}"
    result = subprocess.run(["git", "-c", f"core.excludesFile={excludes}", "check-ignore", "--no-index", *files],
                            cwd=REPO_ROOT, capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 1, f"ignored: {result.stdout}"


def test_readme_license_section_names_every_bundled_font_family_licence_and_folder(theme):
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    section = re.search(r"^## License\s*$(.*?)(?=^## |\Z)", readme, re.M | re.S)
    assert section, "README has no License section"
    text = section.group(1)
    assert "app/assets/fonts" in text
    for entry in font_entries(theme):
        assert entry.family in text, entry.family
        assert LICENCE_MARKER[entry.licence_id] in text.lower(), f"{entry.family}: {entry.licence_id}"


def test_no_view_module_styles_itself_with_inline_styles_colours_or_numeric_minimums():
    modules = sorted(p for p in (REPO_ROOT / "app").glob("*.py") if p.name not in STYLE_FREE_EXCEPTIONS)
    assert modules
    problems = []
    for path in modules:
        source = path.read_text(encoding="utf-8")
        for label, pattern in INLINE_STYLE_PATTERNS.items():
            problems += [f"{path.name}: {label}" for _ in pattern.finditer(source)]
        problems += [f"{path.name}: hex colour in {lit!r}" for lit in string_literals(source)
                     if HEX_IN_STRING.search(lit)]
    assert problems == []
