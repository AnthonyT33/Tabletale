import pytest
from import_fakes import CHOICE, JOIN_ORDER, NAME_AT_100, ImportHarness, ImportProcessHarness, done, progress
from qt_fakes import qt_application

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
        for owner in (widget, getattr(widget, "process_panel", None)):
            timer = getattr(owner, "timer", None)
            if timer is not None:
                timer.stop()
        widget.close()


def wait_until(condition):
    from PySide6.QtTest import QTest
    for _ in range(150):
        if condition():
            return
        QTest.qWait(20)
    raise AssertionError("the widget never reached the expected state")


def button(widget, text):
    from PySide6.QtWidgets import QPushButton
    found = [b for b in widget.findChildren(QPushButton) if b.text() == text]
    assert len(found) == 1, (text, [b.text() for b in widget.findChildren(QPushButton)])
    return found[0]


def list_texts(dialog):
    from PySide6.QtWidgets import QLabel, QListWidget
    lst = dialog.findChild(QListWidget)
    rows = [lst.item(i).text() for i in range(lst.count())]
    labels = [label.text() for label in dialog.findChildren(QLabel) if label.isVisibleTo(dialog)]
    return rows, labels


def bar_of(dialog):
    from PySide6.QtWidgets import QProgressBar
    return dialog.findChild(QProgressBar)


def name_field(dialog):
    return dialog.name


class Picker:
    """Stands in for the native file picker: records what it was asked and answers with a fixed choice."""

    def __init__(self, harness, answer):
        self.harness, self.answer, self.calls = harness, answer, []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        for name, when in CHOICE:
            self.harness.mtimes[self.harness.path(name)] = when
        return [self.harness.path(name) for name in self.answer]


def build_dialog(h, shown, picker=None):
    from app.import_dialog import ImportDialog
    codes = []
    dialog = ImportDialog(h.vm, None, pick_files=picker or Picker(h, []))
    dialog.finished.connect(codes.append)
    return shown(dialog), codes


def test_the_process_tab_button_reads_import_recording_follows_the_run_and_opens_the_dialog_on_click(
        tmp_path, shown, monkeypatch):
    from app.import_dialog import ImportDialog
    from app.messages import MESSAGES
    from app.process_panel import ProcessPanel
    from process_vm_fakes import DONE
    opened = []
    monkeypatch.setattr(ImportDialog, "exec", lambda self: opened.append(self) or 0)
    h = ImportProcessHarness(tmp_path)
    inner = ImportHarness(tmp_path / "inner")
    h.import_result = inner.vm
    h.tick()
    h.vm.select_session(1)
    panel = shown(ProcessPanel(h.vm))
    import_button = button(panel, MESSAGES["import_button"])

    assert import_button.isEnabled() is True
    panel.process.click()
    wait_until(lambda: import_button.isEnabled() is False)
    h.runner.feed(DONE, finished=True)
    wait_until(lambda: import_button.isEnabled() is True)

    import_button.click()
    wait_until(lambda: len(opened) == 1)
    assert len(h.import_calls) == 1
    assert h.import_calls[0][0] == h.campaign


def test_an_idle_dialog_shows_the_empty_list_text_a_still_bar_and_an_enabled_cancel_that_closes_it(
        tmp_path, shown):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from app.messages import MESSAGES
    h = ImportHarness(tmp_path)
    dialog, codes = build_dialog(h, shown)

    rows, labels = list_texts(dialog)
    assert MESSAGES["import_no_files"] in rows + labels
    assert [r for r in rows if r != MESSAGES["import_no_files"]] == []
    assert button(dialog, "Cancel").isEnabled() is True
    assert bar_of(dialog).maximum() > 0 and bar_of(dialog).value() == 0

    button(dialog, "Cancel").click()
    wait_until(lambda: codes == [0])
    assert dialog.isVisible() is False
    assert h.runners == []

    escaped, escaped_codes = build_dialog(ImportHarness(tmp_path / "second"), shown)
    QTest.keyClick(escaped, Qt.Key.Key_Escape)
    wait_until(lambda: escaped_codes == [0])


def test_choosing_typing_importing_cancelling_and_finishing_drive_the_view_model_and_close_on_done(
        tmp_path, shown, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from app.import_vm import IMPORT_EXTENSIONS
    from app.messages import MESSAGES
    monkeypatch.setitem(MESSAGES, "import_filter", "Zzz sound files")
    h = ImportHarness(tmp_path)
    picker = Picker(h, [name for name, _ in CHOICE])
    dialog, codes = build_dialog(h, shown, picker)

    button(dialog, MESSAGES["import_choose"]).click()
    wait_until(lambda: list_texts(dialog)[0] == JOIN_ORDER)
    filters = [v for call in picker.calls for v in (*call[0], *call[1].values())
               if isinstance(v, str) and "*." in v]
    assert len(filters) == 1
    assert filters[0].startswith("Zzz sound files")
    for extension in IMPORT_EXTENSIONS:
        assert "*." + extension.lstrip(".") in filters[0]
    assert name_field(dialog).text() == NAME_AT_100

    field = name_field(dialog)
    field.selectAll()
    QTest.keyClicks(field, "Night two")
    button(dialog, MESSAGES["import_start"]).click()
    wait_until(lambda: len(h.runners) == 1 and h.runner.starts)
    assert h.runner.starts[0][1] == "Night two"
    h.runner.feed(progress(30, 120))
    wait_until(lambda: bar_of(dialog).value() == 250)
    assert bar_of(dialog).maximum() == 1000

    button(dialog, "Cancel").click()
    wait_until(lambda: h.runner.cancels == 1)
    assert dialog.isVisible() is True and codes == []
    h.runner.feed({"type": "cancelled"}, finished=True)
    wait_until(lambda: button(dialog, MESSAGES["import_start"]).isEnabled())
    assert dialog.isVisible() is True and codes == []

    button(dialog, MESSAGES["import_start"]).click()
    wait_until(lambda: len(h.runners) == 2 and h.runner.starts)
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    wait_until(lambda: h.runner.cancels == 1)
    QTest.qWait(100)
    assert dialog.isVisible() is True and codes == []
    h.runner.feed(done("Night two"), finished=True)
    wait_until(lambda: codes == [1])
    assert dialog.isVisible() is False
    assert h.imported == [h.campaign / "sessions" / "Night two"]
