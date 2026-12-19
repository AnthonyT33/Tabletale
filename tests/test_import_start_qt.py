import pytest
from import_fakes import error
from import_start_fakes import StartHarness
from qt_fakes import qt_application

pytest.importorskip("PySide6")

FILE = ("a.m4a", 1000.0)
LONG_NAME = "take " * 59 + "end.m4a"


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
    for _ in range(150):
        if condition():
            return
        QTest.qWait(20)
    raise AssertionError("the dialog never reached the expected state")


def msg(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def build_dialog(h, shown):
    from app.import_dialog import ImportDialog
    return shown(ImportDialog(h.vm, None, pick_files=lambda *args, **kwargs: []))


def test_the_start_field_is_labelled_shows_the_hint_and_note_for_each_state_and_hands_typing_to_the_view_model(
        tmp_path, shown):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLabel
    h = StartHarness(tmp_path)
    dialog = build_dialog(h, shown)
    field = dialog.start_time

    labels = [label for label in dialog.findChildren(QLabel) if label.text() == msg("import_start_label")]
    assert len(labels) == 1
    assert labels[0].buddy() is field
    wait_until(lambda: field.placeholderText() == msg("import_start_format"))
    assert field.isEnabled() is False
    assert dialog.start_note.isVisible() is False

    h.pick(FILE)
    wait_until(lambda: field.placeholderText() == msg("import_start_working"))
    assert field.accessibleDescription() == msg("import_start_working")
    assert field.isEnabled() is False and field.text() == ""

    h.submit.complete()
    wait_until(lambda: field.isEnabled())
    assert field.placeholderText() == msg("import_start_format")
    assert field.accessibleDescription() == msg("import_start_format")
    assert field.text() == "1970-01-01 02:16"
    assert dialog.start_note.isVisible() is True
    assert dialog.start_note.text() == msg("import_start_from_file_time", file="a.m4a")

    field.selectAll()
    QTest.keyClicks(field, "2026-12-16 19:30")
    wait_until(lambda: dialog.name.text() == "2026-12-16_1930")
    assert dialog.start_note.isVisible() is False


def test_the_tab_key_visits_choose_files_the_start_field_the_name_import_and_cancel_in_that_order(tmp_path, shown):
    h = StartHarness(tmp_path)
    dialog = build_dialog(h, shown)
    h.pick(FILE)
    h.submit.complete()
    wait_until(lambda: dialog.start_time.isEnabled())
    dialog.choose.setFocus()

    visited = [dialog.focusWidget()]
    for _ in range(5):
        dialog.focusNextPrevChild(True)
        visited.append(dialog.focusWidget())

    assert visited == [dialog.choose, dialog.files, dialog.start_time, dialog.name, dialog.start, dialog.cancel]


def test_wrapped_note_and_notice_text_grow_the_dialog_instead_of_squeezing_the_file_list(tmp_path, shown, qt_app):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QListWidget

    from app.import_dialog import LIST_MIN_HEIGHT
    h = StartHarness(tmp_path)
    dialog = build_dialog(h, shown)
    h.pick((LONG_NAME, 1000.0))
    h.submit.complete()
    wait_until(lambda: dialog.start_note.isVisible())
    dialog.start.click()
    wait_until(lambda: len(h.runners) == 1 and h.runner.starts)
    h.runner.feed(error("unreadable", 0), finished=True)
    wait_until(lambda: dialog.notice.isVisible() and "take take" in dialog.notice.text())

    dialog.resize(600, dialog.height())
    QTest.qWait(50)
    needed = dialog.layout().totalMinimumHeightForWidth(600)
    assert dialog.width() == 600
    assert needed > 560
    assert dialog.minimumSize().height() >= needed

    dialog.resize(600, dialog.minimumSize().height())
    qt_app.processEvents()
    assert dialog.findChild(QListWidget).height() >= LIST_MIN_HEIGHT
