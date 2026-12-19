import pytest
from qt_fakes import qt_application
from voice_sample_fakes import HOSTILE, SampleRig, message, write_sample

pytest.importorskip("PySide6")
pytest.importorskip("soundfile")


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


class Picker:
    """Stands in for the native single-file picker: records what it was asked and answers with one path."""

    def __init__(self, answer=""):
        self.answer = answer
        self.calls = []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return self.answer


@pytest.fixture
def make(qt_app, tmp_path):
    from PySide6.QtTest import QTest

    from app.voice_sample_dialog import VoiceSampleDialog
    made = []

    def build(*, answer="", sample=None, person=None, party=("Jordan", "Anthony")):
        rig = SampleRig(tmp_path / "Camp", party=party)
        if sample:
            write_sample(rig.campaign, 12, person=sample)
        vm = rig.vm()
        picker = Picker(rig.good if answer == "good" else answer)
        dialog = VoiceSampleDialog(vm, None, pick_file=picker)
        made.append(dialog)
        dialog.show()
        dialog.activateWindow()
        QTest.qWaitForWindowActive(dialog)
        qt_app.processEvents()
        return rig, vm, dialog, picker

    yield build
    for dialog in made:
        dialog.done(0)


def person_box(dialog):
    from PySide6.QtWidgets import QComboBox
    boxes = [c for c in dialog.findChildren(QComboBox) if c.accessibleName() == message("voice_sample_person_label")]
    assert len(boxes) == 1
    return boxes[0]


def button(dialog, text):
    from PySide6.QtWidgets import QPushButton
    found = [b for b in dialog.findChildren(QPushButton) if b.text() == text]
    assert len(found) == 1, (text, [b.text() for b in dialog.findChildren(QPushButton)])
    return found[0]


def label_with(dialog, text):
    from PySide6.QtWidgets import QLabel
    found = [label for label in dialog.findChildren(QLabel) if label.text() == text]
    assert len(found) == 1, (text, [label.text() for label in dialog.findChildren(QLabel)])
    return found[0]


def save_button(dialog):
    return button(dialog, message("voice_sample_save"))


def test_the_person_box_is_editable_lists_the_party_and_opens_on_the_preselected_person(make):
    from PySide6.QtCore import Qt
    rig, vm, dialog, _ = make(sample="Anthony")
    box = person_box(dialog)

    assert dialog.windowTitle() == message("voice_sample_title")
    assert box.isEditable() is True
    assert box.focusPolicy() == Qt.FocusPolicy.StrongFocus
    assert [box.itemText(i) for i in range(box.count())] == ["Jordan", "Anthony"]
    assert box.currentText() == "Anthony"
    assert label_with(dialog, message("voice_sample_saved", person="Anthony")).isVisible()
    assert label_with(dialog, message("voice_sample_help", seconds=10)).isVisible()


@pytest.mark.parametrize("focused, changes", [
    pytest.param(False, False, id="a-an-unfocused-person-box-ignores-the-wheel"),
    pytest.param(True, True, id="b-a-focused-person-box-takes-the-wheel"),
])
def test_the_mouse_wheel_changes_the_person_only_while_the_box_has_keyboard_focus(make, qt_app, focused, changes):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtTest import QTest
    rig, vm, dialog, _ = make()
    box = person_box(dialog)
    assert box.currentText() == "Jordan"
    if focused:
        box.setFocus(Qt.FocusReason.TabFocusReason)
    else:
        save_button(dialog).setFocus()
    qt_app.processEvents()
    assert box.hasFocus() is focused
    over_the_box = QPointF(box.mapTo(dialog, box.rect().center()))

    QTest.wheelEvent(dialog.windowHandle(), over_the_box, QPoint(0, -120))
    qt_app.processEvents()

    assert (box.currentText() != "Jordan") is changes


def test_choose_file_asks_the_picker_once_with_the_shared_recordings_filter_and_then_shows_the_chosen_name(
        make, monkeypatch):
    from app.import_vm import import_filter
    from app.messages import MESSAGES
    monkeypatch.setitem(MESSAGES, "import_filter", "Zzz")
    rig, vm, dialog, picker = make(answer="good")

    button(dialog, message("voice_sample_choose")).click()

    assert len(picker.calls) == 1
    asked = [*picker.calls[0][0], *picker.calls[0][1].values()]
    assert import_filter() in asked
    assert import_filter().startswith("Zzz (")
    assert message("voice_sample_title") in asked
    assert vm.state().file_name == "memo 12-10.M4A"
    assert label_with(dialog, "memo 12-10.M4A").isVisible()


def test_a_save_that_is_refused_keeps_the_dialog_open_shows_the_notice_literally_and_leaves_focus_on_save(make, qt_app):
    from PySide6.QtCore import Qt
    rig, vm, dialog, _ = make()
    save_button(dialog).setFocus()
    qt_app.processEvents()

    save_button(dialog).click()

    notice = label_with(dialog, message("voice_sample_no_file"))
    assert dialog.isVisible() is True
    assert notice.isVisible() is True
    assert notice.textFormat() == Qt.TextFormat.PlainText
    assert save_button(dialog).hasFocus() is True
    assert vm.state().finished is False


def test_a_refused_save_over_a_typed_blank_person_also_leaves_focus_on_save(make, qt_app):
    rig, vm, dialog, _ = make(answer="good")
    button(dialog, message("voice_sample_choose")).click()
    box = person_box(dialog)
    box.lineEdit().setFocus()
    box.lineEdit().setText("")
    save_button(dialog).setFocus()
    qt_app.processEvents()

    save_button(dialog).click()

    assert label_with(dialog, message("voice_sample_no_person")).isVisible()
    assert dialog.isVisible() is True
    assert save_button(dialog).hasFocus() is True


def test_a_good_save_shows_the_wait_cursor_while_it_decodes_stores_the_sample_and_closes_the_dialog(make, qt_app):
    from PySide6.QtWidgets import QApplication
    from voice_sample_fakes import FLAC_NAME, INFO_NAME
    rig, vm, dialog, _ = make(answer="good")
    cursors = []
    rig.decoder.before_block = lambda yielded: cursors.append(QApplication.overrideCursor() is not None)
    button(dialog, message("voice_sample_choose")).click()

    save_button(dialog).click()

    assert cursors and all(cursors)
    assert QApplication.overrideCursor() is None
    assert dialog.isVisible() is False
    assert vm.state().finished is True
    assert (rig.campaign / FLAC_NAME).exists() and (rig.campaign / INFO_NAME).exists()


def test_cancel_closes_the_dialog_and_saves_nothing(make):
    from voice_sample_fakes import INFO_NAME
    rig, vm, dialog, _ = make(answer="good")
    button(dialog, message("voice_sample_choose")).click()

    button(dialog, "Cancel").click()

    assert dialog.isVisible() is False
    assert not (rig.campaign / INFO_NAME).exists()


def test_a_person_named_with_markup_shows_literally_in_the_status_line_and_the_box(make):
    from PySide6.QtCore import Qt
    rig, vm, dialog, _ = make(sample=HOSTILE)

    status = label_with(dialog, message("voice_sample_saved", person=HOSTILE))

    assert status.textFormat() == Qt.TextFormat.PlainText
    assert status.wordWrap() is True
    assert person_box(dialog).currentText() == HOSTILE
