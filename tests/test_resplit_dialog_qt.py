import pytest
from qt_fakes import qt_application
from resplit_fakes import CLUSTERS_NOTE, make_resplit_session

pytest.importorskip("PySide6")


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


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


class BoxPresser:
    """Answers the confirm box that opens, by button click or by a key, and records what it saw."""

    def __init__(self, how):
        from PySide6.QtCore import QTimer
        self.how = how
        self.seen = []
        self.answers = []
        self.open_after_key = []
        self.timer = QTimer()
        self.timer.setInterval(20)
        self.timer.timeout.connect(self._poll)
        self.timer.start()

    def _poll(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication, QMessageBox
        boxes = [w for w in QApplication.topLevelWidgets() if isinstance(w, QMessageBox) and w.isVisible()]
        if not boxes:
            return
        box = boxes[0]
        if box in self.seen:
            return
        self.seen.append(box)
        self.title, self.text = box.windowTitle(), box.text()
        yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
        if self.how in ("yes", "no"):
            box.button(yes if self.how == "yes" else no).click()
            return
        QTest.keyClick(box, Qt.Key.Key_Return if self.how == "enter" else Qt.Key.Key_Escape)
        self.open_after_key.append(box.isVisible())
        clicked = box.clickedButton()
        self.answers.append(box.standardButton(clicked) if clicked is not None else None)
        if box.isVisible():
            box.reject()


@pytest.fixture
def make(qt_app, tmp_path):
    from PySide6.QtTest import QTest

    from app.resplit_dialog import ResplitDialog
    from app.resplit_vm import ResplitViewModel
    made = []

    def build(how="no", notes=None):
        session = make_resplit_session(tmp_path, labels=("A", "B"),
                                       requested={"min": 4, "max": 5, "source": "campaign"}, notes=notes)
        calls = []
        vm = ResplitViewModel(session, lambda folder, count: calls.append((folder, count)))
        dialog = ResplitDialog(vm)
        presser = BoxPresser(how)
        made.append((dialog, presser))
        dialog.show()
        dialog.activateWindow()
        QTest.qWaitForWindowActive(dialog)
        qt_app.processEvents()
        return session, vm, dialog, calls, presser

    yield build
    for dialog, presser in made:
        presser.timer.stop()
        dialog.done(0)


def count_box(dialog):
    from PySide6.QtWidgets import QLineEdit
    return dialog.findChild(QLineEdit)


def button(dialog, text):
    from PySide6.QtWidgets import QPushButton
    return next(b for b in dialog.findChildren(QPushButton) if b.text() == text)


def labels_with(dialog, text):
    from PySide6.QtWidgets import QLabel
    return [label for label in dialog.findChildren(QLabel) if label.text() == text]


def test_typing_a_count_and_confirming_yes_starts_the_job_once_and_closes_the_dialog(make):
    session, vm, dialog, calls, presser = make("yes", notes=[CLUSTERS_NOTE])
    assert dialog.windowTitle() == message("resplit_title", session=session.name)
    count_box(dialog).setText("5")

    button(dialog, message("resplit_start")).click()

    assert len(presser.seen) == 1
    assert presser.title == dialog.windowTitle()
    assert presser.text == message("resplit_confirm", low=5, high=6)
    assert calls == [(session, 5)]
    assert not dialog.isVisible()


@pytest.mark.parametrize("act, text", [("cancel", "5"), ("bad-count", "abc")])
def test_cancel_closes_with_no_call_and_a_bad_count_shows_the_notice_with_no_box(make, act, text):
    session, vm, dialog, calls, presser = make("yes")
    count_box(dialog).setText(text)

    button(dialog, "Cancel" if act == "cancel" else message("resplit_start")).click()

    assert presser.seen == []
    assert calls == []
    if act == "cancel":
        assert not dialog.isVisible()
    else:
        assert dialog.isVisible()
        notice = labels_with(dialog, message("resplit_bad_count"))
        assert len(notice) == 1 and notice[0].isVisible()


@pytest.mark.parametrize("key", ["enter", "escape"])
def test_pressing_enter_or_escape_on_the_confirm_box_answers_no_and_leaves_the_dialog_open(make, key):
    from PySide6.QtWidgets import QMessageBox
    session, vm, dialog, calls, presser = make(key)
    count_box(dialog).setText("5")

    button(dialog, message("resplit_start")).click()

    assert len(presser.seen) == 1
    assert presser.open_after_key == [False]
    assert presser.answers == [QMessageBox.StandardButton.No]
    assert calls == []
    assert dialog.isVisible()
