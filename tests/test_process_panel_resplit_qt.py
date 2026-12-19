import pytest
from process_vm_fakes import ORDER, Harness
from qt_fakes import qt_application
from resplit_fakes import make_resplit_session

pytest.importorskip("PySide6")


@pytest.fixture(scope="module")
def qt_app():
    app = qt_application()
    style, sheet, palette = app.style().objectName(), app.styleSheet(), app.palette()
    from app.theme_qt import apply_theme
    apply_theme(app)
    yield app
    app.setStyle(style)
    app.setStyleSheet(sheet)
    app.setPalette(palette)


@pytest.fixture
def shown(qt_app):
    widgets = []

    def show(widget):
        widgets.append(widget)
        widget.show()
        qt_app.processEvents()
        return widget

    yield show
    for widget in widgets:
        timer = getattr(widget, "timer", None)
        if timer is not None:
            timer.stop()
        widget.close()


def wait_until(condition):
    from PySide6.QtTest import QTest
    for _ in range(100):
        if condition():
            return
        QTest.qWait(20)
    raise AssertionError("the panel never reached the expected state")


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def button(panel, text):
    from PySide6.QtWidgets import QPushButton
    found = [b for b in panel.findChildren(QPushButton) if b.text() == text]
    assert len(found) == 1, text
    return found[0]


def row_of(widget):
    """The innermost layout that holds the widget directly."""
    from PySide6.QtWidgets import QLayout

    def search(layout):
        if layout.indexOf(widget) >= 0:
            return layout
        for i in range(layout.count()):
            child = layout.itemAt(i).layout()
            if child is not None:
                found = search(child)
                if found is not None:
                    return found
        return None

    parent = widget.parentWidget()
    while parent is not None:
        if parent.layout() is not None:
            found = search(parent.layout())
            if found is not None:
                assert isinstance(found, QLayout)
                return found
        parent = parent.parentWidget()
    raise AssertionError("the widget is in no layout")


def test_re_split_sits_between_process_and_import_follows_the_state_and_opens_the_dialog_on_the_vm(
        tmp_path, shown, monkeypatch):
    from PySide6.QtWidgets import QHBoxLayout

    from app.process_panel import ProcessPanel
    from app.resplit_dialog import ResplitDialog
    from app.resplit_vm import ResplitViewModel
    opened = []
    for name in ("exec", "open", "show"):
        monkeypatch.setattr(ResplitDialog, name, lambda self, *args: opened.append(self) or 0)
    h = Harness(tmp_path, resplit=True)
    session = make_resplit_session(tmp_path / "other", labels=("A", "B"))
    h.resplit_result = ResplitViewModel(session, lambda folder, count: None)
    h.tick()
    h.vm.select_session(ORDER.index("S1"))
    panel = shown(ProcessPanel(h.vm))
    re_split = button(panel, message("resplit_button"))
    importing = button(panel, message("import_button"))
    naming = button(panel, message("naming_button"))

    row = row_of(panel.process)
    assert isinstance(row, QHBoxLayout)
    assert [row.indexOf(w) for w in (panel.process, re_split, importing)] == [0, 1, 2]
    assert row_of(naming) is not row

    wait_until(lambda: re_split.isEnabled())
    assert re_split.toolTip() == ""

    h.vm.select_session(ORDER.index("S3"))
    wait_until(lambda: not re_split.isEnabled())
    assert re_split.toolTip() == message("resplit_not_ready")

    h.vm.select_session(ORDER.index("S1"))
    wait_until(lambda: re_split.isEnabled())
    re_split.click()

    assert len(opened) == 1
    assert opened[0].windowTitle() == message("resplit_title", session=session.name)
    assert h.resplit_calls[-1][0] == h.session_path("S1")
