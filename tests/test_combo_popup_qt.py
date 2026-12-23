"""Every drop-down list in the app opens tall enough for its rows."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from combo_popup_fakes import (centre_on, close_popup, fit_problems, host_for, inside_screen, name_box, names,
                               open_popup, plain_box, popup_window, rows_wholly_seen, settle, visible_scroll_arrows)
from handoff_fakes import HandoffRig
from home_fakes import HomeRig
from naming_fakes import NamingRig, message
from process_vm_fakes import Harness
from qt_fakes import qt_application
from voice_sample_fakes import SampleRig
from wizard_fakes import FakeAudioDeps, build_wizard
from wizard_fakes import settle as settle_wizard

pytest.importorskip("PySide6")

TESTS = Path(__file__).resolve().parent
BOXES = {"plain": plain_box, "name box": name_box}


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


@pytest.fixture(autouse=True)
def no_error_inside_a_qt_callback(monkeypatch):
    """Qt prints an exception raised in an event handler instead of passing it to the caller."""
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda kind, value, _trace: errors.append(f"{kind.__name__}: {value}"))
    yield errors
    assert errors == []


@pytest.fixture
def hosted(qt_app):
    opened = []

    def show(box, where="middle"):
        opened.append((box, host_for(box, where)))
        return box

    yield show
    for box, host in opened:
        close_popup(box)
        host.close()
    settle()


@pytest.mark.parametrize("count", [1, 2, 5, 10])
def test_a_drop_down_shows_every_row_whole_with_nothing_to_scroll(hosted, count):
    view = open_popup(hosted(plain_box(count)))

    assert fit_problems(view) == []


@pytest.mark.parametrize("count", [1, 2, 5, 10])
def test_the_full_list_of_a_name_box_shows_every_row_whole_with_nothing_to_scroll(hosted, count):
    view = open_popup(hosted(name_box(count)))

    assert fit_problems(view) == []


def test_a_refilled_drop_down_takes_the_height_of_its_new_rows_both_longer_and_shorter(hosted):
    box = hosted(plain_box(2))
    open_popup(box)
    close_popup(box)

    for count in (5, 2):
        box.clear()
        box.addItems(names(count))
        view = open_popup(box)

        assert fit_problems(view) == [], f"refilled with {count}"
        close_popup(box)


@pytest.mark.parametrize("where, selected", [("middle", 4), ("bottom", 0), ("top", 4)])
def test_a_drop_down_near_a_screen_edge_shows_every_row_and_stays_on_screen(hosted, where, selected):
    view = open_popup(hosted(plain_box(5, selected), where))

    assert fit_problems(view) == []
    assert inside_screen(view), popup_window(view).geometry()


@pytest.mark.parametrize("kind", ["plain", "name box"])
def test_a_list_taller_than_the_screen_shows_ten_rows_on_screen_and_scrolls_to_its_last(hosted, kind):
    view = open_popup(hosted(BOXES[kind](40)))

    assert len(rows_wholly_seen(view)) >= 10
    assert inside_screen(view), popup_window(view).geometry()

    view.scrollToBottom()
    settle()

    assert 39 in rows_wholly_seen(view)


def test_a_long_list_opens_on_its_selected_last_row_when_a_taskbar_shortens_the_screen(hosted, monkeypatch):
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QScreen
    from PySide6.QtWidgets import QApplication

    # Offscreen has no taskbar. Qt's own C++ sizing still sees the whole screen; only Python callers see this.
    shorter = QApplication.primaryScreen().availableGeometry().adjusted(0, 0, 0, -120)
    monkeypatch.setattr(QScreen, "availableGeometry", lambda _screen: QRect(shorter))

    view = open_popup(hosted(plain_box(40, 39)))

    assert inside_screen(view), popup_window(view).geometry()
    assert 39 in rows_wholly_seen(view)


def test_a_list_too_long_for_the_screen_keeps_a_scroll_arrow_in_sight(hosted):
    view = open_popup(hosted(plain_box(40)))

    assert visible_scroll_arrows(view) != []


@pytest.fixture
def screen_box(qt_app, tmp_path):
    """Builds a real screen and returns one of its own drop-downs, shown and ready to fill."""
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QComboBox, QScrollArea

    windows = []

    def show(window, width=None, height=None):
        windows.append(window)
        if width:
            window.resize(width, height)
        window.show()
        window.activateWindow()
        settle()
        return window

    def boxes_named(window, key):
        return [box for box in window.findChildren(QComboBox) if box.accessibleName() == message(key)]

    def campaign_picker():
        window = HomeRig(tmp_path).window()
        window.timer.stop()
        return show(window, 1280, 720).campaign

    def session_picker():
        from app.process_panel import ProcessPanel
        panel = ProcessPanel(Harness(tmp_path).vm)
        panel.timer.stop()
        return show(panel, 1000, 600).sessions

    def assistant_picker():
        from app.handoff_dialog import HandoffDialog
        (box,) = show(HandoffDialog(HandoffRig(tmp_path).vm())).findChildren(QComboBox)
        return box

    def audio_box(position):
        from app.wizard_window import WizardDialog
        rig = build_wizard(tmp_path, "one", "audio", audio=FakeAudioDeps())
        dialog = WizardDialog(rig.vm)
        dialog.timer.stop()
        settle_wizard(rig.vm)
        dialog.timer.timeout.emit()
        show(dialog)
        boxes = [box for box in dialog.findChildren(QComboBox) if box.isVisible()]
        assert len(boxes) == 2
        return boxes[position]

    def naming_box(key):
        from app.naming_dialog import NamingDialog
        dialog = show(NamingDialog(NamingRig(tmp_path).vm()), 700, 700)
        box = boxes_named(dialog, key)[1]
        for area in dialog.findChildren(QScrollArea):
            if area.isAncestorOf(box):
                area.ensureWidgetVisible(box)
        return box

    def person_box():
        from app.voice_sample_dialog import VoiceSampleDialog
        rig = SampleRig(tmp_path / "Camp")
        dialog = show(VoiceSampleDialog(rig.vm(), None, pick_file=lambda *_args, **_kwargs: ""))
        (box,) = boxes_named(dialog, "voice_sample_person_label")
        return box

    makers = {"campaign picker": campaign_picker, "session picker": session_picker,
              "assistant picker": assistant_picker, "microphone": lambda: audio_box(0),
              "speakers or headphones": lambda: audio_box(1),
              "player box": lambda: naming_box("naming_player_label"),
              "character box": lambda: naming_box("naming_character_label"), "person box": person_box}
    built = []

    def build(screen):
        box = makers[screen]()
        built.append(box)
        assert box.isVisible() and box.isEnabled()
        assert box.visibleRegion().boundingRect() != QRect()
        return box

    yield build
    for box in built:
        close_popup(box)
    for window in windows:
        timer = getattr(window, "timer", None)
        if timer is not None:
            timer.stop()
        window.close()
    settle()


def hold_five(box, screen):
    """Five rows; the session picker keeps the rows, and so the icons, that its panel added."""
    if screen == "session picker":
        while box.count() > 5:
            box.removeItem(box.count() - 1)
        assert all(not box.itemIcon(row).isNull() for row in range(5))
    else:
        box.clear()
        box.addItems(names(5))
    box.setCurrentIndex(0)
    assert box.count() == 5


@pytest.mark.parametrize("screen", ["campaign picker", "session picker", "assistant picker", "microphone",
                                    "speakers or headphones", "player box", "character box", "person box"])
def test_the_drop_down_on_a_real_screen_shows_every_row_whole(screen_box, screen):
    box = screen_box(screen)
    hold_five(box, screen)
    centre_on(box)

    view = open_popup(box)

    assert box.count() == 5
    assert fit_problems(view) == []


@pytest.mark.parametrize("scale", [1.25, 1.5])
def test_drop_downs_show_every_row_whole_at_a_larger_windows_scale(scale):
    env = {name: value for name, value in os.environ.items() if name != "QT_SCREEN_SCALE_FACTORS"}
    env.update(QT_SCALE_FACTOR=str(scale), QT_QPA_PLATFORM="offscreen",
               PYTHONPATH=os.pathsep.join([str(TESTS.parent), str(TESTS)]))

    child = subprocess.run([sys.executable, str(TESTS / "combo_popup_fakes.py")], env=env, capture_output=True,
                           text=True, timeout=60)

    assert child.returncode == 0, child.stderr[-2000:]
    assert "Traceback" not in child.stderr, child.stderr[-2000:]
    assert json.loads(child.stdout) == {"scale": scale, "plain with 2": [], "plain with 5": [],
                                        "name box with 2": [], "name box with 5": []}


@pytest.mark.parametrize("matches", [1, 7, 12])
def test_the_suggestion_pop_up_shows_up_to_seven_whole_rows_and_no_blank_band(hosted, matches):
    from PySide6.QtTest import QTest

    box = name_box(3)
    box.show_names(["Zed", *names(matches)])
    hosted(box)
    box.window().activateWindow()
    assert QTest.qWaitForWindowActive(box.window())
    box.lineEdit().setFocus()
    box.lineEdit().clear()

    QTest.keyClicks(box.lineEdit(), "Mara")
    settle()
    popup = box.lineEdit().completer().popup()

    assert popup.isVisible()
    assert popup.model().rowCount() == matches
    shown = min(matches, 7)
    assert set(range(shown)) <= set(rows_wholly_seen(popup))
    row = popup.sizeHintForRow(0)
    assert popup.viewport().height() - shown * row < row / 2
    if matches <= 7:
        bar = popup.verticalScrollBar()
        assert bar.minimum() == bar.maximum()
    popup.hide()


@pytest.mark.parametrize("kind", ["plain", "name box"])
def test_end_then_enter_in_the_open_list_picks_the_last_row_once_and_closes_it(hosted, kind):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    box = hosted(BOXES[kind](5))
    picked = []
    box.activated.connect(picked.append)
    view = open_popup(box)
    assert view.isVisible()

    QTest.keyClick(view, Qt.Key.Key_End)
    QTest.keyClick(view, Qt.Key.Key_Return)
    settle()

    assert not view.isVisible()
    assert box.currentIndex() == 4
    assert picked == [4]


def test_opening_a_drop_down_with_nothing_to_choose_shows_no_pop_up_and_raises_nothing(hosted):
    from PySide6.QtWidgets import QApplication

    box = hosted(plain_box(0, -1))

    view = open_popup(box)

    assert not view.isVisible()
    assert QApplication.activePopupWidget() is None
