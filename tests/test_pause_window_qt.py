import pytest
from pause_fakes import PauseRig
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


@pytest.fixture(name="window")
def window_and_rig(tmp_path, qt_app):
    from app.window import RecordingWindow
    rig = PauseRig(tmp_path)
    shown = RecordingWindow(rig.vm)
    shown.timer.stop()
    shown.resize(1280, 720)
    shown.show()
    qt_app.processEvents()
    yield shown, rig
    shown.timer.stop()
    shown.close()


def tick(window):
    window.timer.timeout.emit()


def only(window, kind, text):
    found = [w for w in window.findChildren(kind) if w.text() == text]
    assert len(found) == 1, (kind.__name__, text, len(found))
    return found[0]


def test_the_window_pauses_and_continues_with_one_toggle_button_and_says_paused_in_the_note_and_top_bar(
        window):
    from PySide6.QtWidgets import QLabel, QPushButton

    from app.messages import MESSAGES
    window, rig = window

    tick(window)
    idle_buttons = {b: b.isVisible() for b in window.findChildren(QPushButton)}

    window.start.click()
    tick(window)
    session = rig.session
    toggle = only(window, QPushButton, MESSAGES["pause"])
    assert idle_buttons[toggle] is False
    assert toggle.isVisible() is True
    assert not [label for label in window.findChildren(QLabel)
                if label.isVisible() and label.text() == MESSAGES["paused_note"]]

    toggle.click()
    tick(window)
    assert (session.pause_calls, session.unpause_calls, session.state) == (1, 0, "paused")
    assert toggle.text() == MESSAGES["unpause"]
    assert toggle.isVisible() is True
    note = only(window, QLabel, MESSAGES["paused_note"])
    assert note.isVisible() is True
    assert window.record.text() == MESSAGES["shell_record_paused"]

    toggle.click()
    tick(window)
    assert (session.pause_calls, session.unpause_calls, session.state) == (1, 1, "recording")
    assert toggle.text() == MESSAGES["pause"]
    assert note.isVisible() is False

    toggle.click()
    tick(window)
    window.start.click()
    tick(window)
    assert session.state == "stopped"
    assert toggle.isVisible() is False
    assert note.isVisible() is False
