import pytest
from qt_fakes import qt_application

pytest.importorskip("PySide6")

SIZES = (16, 24, 32, 48, 64, 128, 256)


@pytest.fixture(scope="module")
def qt_app():
    app = qt_application()
    style, sheet, palette, icon = app.style().objectName(), app.styleSheet(), app.palette(), app.windowIcon()
    yield app
    app.setStyle(style)
    app.setStyleSheet(sheet)
    app.setPalette(palette)
    app.setWindowIcon(icon)


def write_pngs(folder, sizes):
    from PySide6.QtGui import QImage
    folder.mkdir(parents=True, exist_ok=True)
    for size in sizes:
        image = QImage(size, size, QImage.Format.Format_ARGB32)
        image.fill(0xFFD8B25C)
        assert image.save(str(folder / f"tabletale-{size}.png"))


def sizes_of(icon):
    return sorted((s.width(), s.height()) for s in icon.availableSizes())


def test_the_committed_icon_loads_with_all_seven_sizes(qt_app):
    from app.theme_qt import load_app_icon

    icon = load_app_icon()

    assert not icon.isNull()
    assert {(n, n) for n in SIZES} <= set(sizes_of(icon))


def test_a_missing_unreadable_or_absent_folder_gives_what_loads_or_a_null_icon_and_never_raises(
        qt_app, tmp_path):
    from app.theme_qt import load_app_icon
    partial = tmp_path / "partial"
    write_pngs(partial, (16, 256))
    (partial / "tabletale-32.png").write_bytes(b"this is not a png")
    (tmp_path / "empty").mkdir()

    assert sizes_of(load_app_icon(partial)) == [(16, 16), (256, 256)]
    assert load_app_icon(tmp_path / "empty").isNull()
    assert load_app_icon(tmp_path / "no-such-folder").isNull()


class FakeApp:
    def __init__(self, order):
        self.order, self.icons = order, []

    def setWindowIcon(self, icon):
        self.order.append("icon")
        self.icons.append(icon)


def raising_setter(error):
    def make(order):
        def setter(app_id):
            order.append(f"setter:{app_id}")
            raise error("shell32 refused")
        return setter
    return make


def recording_setter(order):
    return lambda app_id: order.append(f"setter:{app_id}")


@pytest.mark.parametrize("platform, make_setter, populated, order, icon_set", [
    pytest.param("win32", recording_setter, True, ["setter:Tabletale.App", "icon"], True, id="windows"),
    pytest.param("linux", recording_setter, True, ["icon"], True, id="other_platform_skips_the_setter"),
    pytest.param("win32", raising_setter(OSError), True, ["setter:Tabletale.App", "icon"], True,
                 id="setter_oserror_is_swallowed"),
    pytest.param("win32", raising_setter(AttributeError), True, ["setter:Tabletale.App", "icon"], True,
                 id="setter_attributeerror_when_shell32_lacks_the_function_is_swallowed"),
    pytest.param("linux", recording_setter, False, [], False, id="nothing_loads_sets_no_icon"),
])
def test_apply_app_icon_sets_the_explicit_app_id_before_the_window_icon_only_when_there_is_an_icon(
        qt_app, tmp_path, platform, make_setter, populated, order, icon_set):
    from app.theme_qt import apply_app_icon
    folder = tmp_path / "icons"
    folder.mkdir()
    if populated:
        write_pngs(folder, (16, 256))
    recorded = []
    fake = FakeApp(recorded)

    returned = apply_app_icon(fake, icon_dir=folder, platform=platform, setter=make_setter(recorded))

    assert recorded == order
    assert len(fake.icons) == (1 if icon_set else 0)
    if icon_set:
        assert not fake.icons[0].isNull()
        assert returned.cacheKey() == fake.icons[0].cacheKey()
    else:
        assert returned.isNull()


def test_main_sets_the_window_icon_before_the_encoder_message_box_can_show(qt_app, monkeypatch):
    import app.__main__ as entry
    from PySide6.QtGui import QIcon
    qt_app.setWindowIcon(QIcon())
    seen = []

    class Box:
        @staticmethod
        def critical(*args, **kwargs):
            seen.append(qt_app.windowIcon().isNull())

    def no_encoder():
        raise ImportError("no flac")

    monkeypatch.setattr(entry, "QApplication", lambda argv: qt_app)
    monkeypatch.setattr(entry, "QMessageBox", Box)
    monkeypatch.setattr(entry, "FlacEncoder", no_encoder)

    assert entry.main() == 1
    assert seen == [False]
