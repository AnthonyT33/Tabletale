import shutil
import tempfile
from pathlib import Path

import pytest
from handoff_fakes import HandoffRig, message
from notes_fakes import NotesRig, WallClock, block_notes, read
from process_vm_fakes import Harness
from qt_fakes import qt_application

pytest.importorskip("PySide6")

SESSION = "2026-12-21_1930"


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


def notes_wait():
    """Milliseconds by which an autosave that was due has certainly happened."""
    from app.viewmodel import NOTES_DEBOUNCE
    return int((NOTES_DEBOUNCE + 1.0) * 1000)


def wait_until(condition):
    from PySide6.QtTest import QTest
    for _ in range(300):
        if condition():
            return
        QTest.qWait(20)
    raise AssertionError("the screen never reached the expected state")


class Boxes:
    """Answers message boxes from a timer, so it also reaches one that blocks in `exec`."""

    def __init__(self, *answers, hold_ms=0, on_open=None, before_answer=None):
        from PySide6.QtCore import QElapsedTimer, QTimer
        self.answers = list(answers)
        self.hold_ms, self.on_open, self.before_answer = hold_ms, on_open, before_answer
        self.seen = []
        self.most_open = 0
        self._boxes = []
        self._held = QElapsedTimer()
        self._timer = QTimer()
        self._timer.timeout.connect(self._poll)

    def __enter__(self):
        self._timer.start(30)
        return self

    def __exit__(self, *exc):
        self._timer.stop()

    def _poll(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication, QMessageBox
        open_boxes = [w for w in QApplication.topLevelWidgets() if isinstance(w, QMessageBox) and w.isVisible()]
        self.most_open = max(self.most_open, len(open_boxes))
        if not open_boxes:
            return
        box = open_boxes[-1]
        if box not in self._boxes:
            self._boxes.append(box)
            no = box.button(QMessageBox.StandardButton.No)
            self.seen.append((box.text(), box.defaultButton() == no))
            if not self._held.isValid() or not self.hold_ms:
                self._held.start()
            if self.on_open:
                self.on_open()
        if self._held.elapsed() < self.hold_ms:
            return
        if self.before_answer:
            self.before_answer()
        answer = self.answers.pop(0) if self.answers else "no"
        if answer == "escape":
            QTest.keyClick(box, Qt.Key.Key_Escape)
        elif answer == "enter":
            QTest.keyClick(box, Qt.Key.Key_Return)
        else:
            button = QMessageBox.StandardButton.Yes if answer == "yes" else QMessageBox.StandardButton.No
            box.button(button).click()
        if not box.isVisible():
            self._boxes.remove(box)


def activate(qt_app, widget):
    from PySide6.QtTest import QTest
    widget.activateWindow()
    assert QTest.qWaitForWindowActive(widget)
    qt_app.processEvents()


def focus(qt_app, widget):
    widget.setFocus()
    qt_app.processEvents()
    assert widget.hasFocus() is True


def press_tab(qt_app, *, back=False):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    if back:
        QTest.keyClick(qt_app.focusWidget(), Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
    else:
        QTest.keyClick(qt_app.focusWidget(), Qt.Key.Key_Tab)
    qt_app.processEvents()


def editors(widget):
    from PySide6.QtWidgets import QPlainTextEdit, QTextEdit
    found = widget.findChildren(QPlainTextEdit) + widget.findChildren(QTextEdit)
    return [editor for editor in found if editor.isVisible()]


def editor(widget, holding=None):
    """The one visible multi-line box, or the one holding exactly `holding`."""
    found = [e for e in editors(widget) if holding is None or e.toPlainText() == holding]
    assert len(found) == 1, (holding, [e.toPlainText() for e in editors(widget)])
    return found[0]


def labels(widget, text):
    from PySide6.QtWidgets import QLabel
    return [label for label in widget.findChildren(QLabel) if label.isVisible() and label.text() == text]


def button(widget, text):
    from PySide6.QtWidgets import QPushButton
    found = [b for b in widget.findChildren(QPushButton) if b.isVisible() and b.text() == text]
    assert len(found) == 1, (text, len(found))
    return found[0]


class Window:
    def __init__(self, qt_app, tmp_path, *, record=True, process=False, size=None, session=SESSION):
        from app.theme import MIN_SIZES
        from app.window import RecordingWindow
        self.app = qt_app
        self.rig = NotesRig(tmp_path / "w", names=(session,), clock=WallClock())
        self.folder = self.rig.folder(session)
        self.process_vm = Harness(tmp_path / "p", recording=True).vm if process else None
        self.blocker = None
        self.widget = RecordingWindow(self.rig.vm, run_setup=lambda mode, step: None,
                                      process_vm=self.process_vm)
        self.widget.resize(*(size or MIN_SIZES["main"]))
        self.widget.show()
        activate(qt_app, self.widget)
        if record:
            self.widget.start.click()
            wait_until(lambda: [e for e in editors(self.widget) if e.isEnabled()])

    @property
    def card(self):
        return self.widget.start.parentWidget()

    @property
    def notes(self):
        return editor(self.card)

    def block(self):
        self.blocker = block_notes(self.folder)

    def tick(self):
        self.widget.timer.timeout.emit()
        self.app.processEvents()

    def close(self):
        if self.blocker is not None and self.blocker.exists():
            self.blocker.rmdir()
        self.widget.timer.stop()
        panel = getattr(self.widget, "process_panel", None)
        if panel is not None and getattr(panel, "timer", None) is not None:
            panel.timer.stop()
        with Boxes("yes", "yes", "yes"):
            self.widget.close()


@pytest.fixture
def make_window(qt_app, tmp_path):
    windows = []

    def make(**kwargs):
        windows.append(Window(qt_app, tmp_path, **kwargs))
        return windows[-1]

    yield make
    for window in windows:
        window.close()


class Dialog:
    def __init__(self, qt_app, tmp_path, *, campaign_prompt=False, count_ticks=False, rig=None):
        from app.handoff_dialog import HandoffDialog
        self.app = qt_app
        self.rig = rig or HandoffRig(tmp_path / "h")
        if campaign_prompt:
            self.rig.campaign_prompt.write_bytes(b"CAMP\n")
        self.vm = self.rig.vm()
        self.ticks = 0
        if count_ticks:
            real = self.vm.tick

            def counted(*args):
                self.ticks += 1
                return real(*args)

            self.vm.tick = counted
        self.widget = HandoffDialog(self.vm)
        self.widget.show()
        activate(qt_app, self.widget)

    @property
    def notes(self):
        return editor(self.widget)

    def show_campaign_tab(self):
        from PySide6.QtWidgets import QTabWidget
        self.widget.findChild(QTabWidget).setCurrentIndex(1)
        self.app.processEvents()


@pytest.fixture
def make_dialog(qt_app, tmp_path):
    dialogs = []

    def make(**kwargs):
        dialogs.append(Dialog(qt_app, tmp_path, **kwargs))
        return dialogs[-1]

    yield make
    for dialog in dialogs:
        blocker = dialog.rig.session / "session_notes.md.tmp"
        if blocker.is_dir():
            blocker.rmdir()
        with Boxes("yes", "yes"):
            dialog.widget.close()


def open_screen(screen, make_window, make_dialog):
    """(screen, its widget, its notes box, the session folder, its purpose key, the saved time it shows)."""
    if screen == "window":
        window = make_window()
        return window.widget, window.notes, window.folder, "notes_purpose", "19:42"
    dialog = make_dialog()
    return dialog.widget, dialog.notes, dialog.rig.session, "handoff_notes_purpose", "10:30"


@pytest.mark.parametrize("screen", ["window", "dialog"])
def test_typed_notes_show_saving_then_the_saved_time_with_no_button_pressed(screen, make_window, make_dialog):
    from PySide6.QtTest import QTest
    widget, box, folder, purpose, time = open_screen(screen, make_window, make_dialog)
    assert labels(widget, message(purpose))

    box.selectAll()
    QTest.keyClicks(box, "Vael")

    wait_until(lambda: labels(widget, message("notes_saving")))
    wait_until(lambda: labels(widget, message("notes_saved_at", time=time)))
    assert read(folder) == "Vael"
    assert labels(widget, message("notes_saved_at", time=time))[0].property("alert") is False


def test_the_purpose_line_is_shown_before_any_recording(make_window):
    window = make_window(record=False)

    assert labels(window.card, message("notes_purpose"))


@pytest.mark.parametrize("screen", ["window", "dialog"])
def test_leaving_the_notes_box_saves_at_once(screen, qt_app, make_window, make_dialog):
    from PySide6.QtTest import QTest
    widget, box, folder, _, _ = open_screen(screen, make_window, make_dialog)
    focus(qt_app, box)
    box.selectAll()
    QTest.keyClicks(box, "Vael")
    assert read(folder) != "Vael"

    focus(qt_app, button(widget, message("pause" if screen == "window" else "handoff_copy")))

    assert read(folder) == "Vael"


def boxed(screen, which, make_window, make_dialog):
    """(the multi-line box named by `which`, the file it saves to or None)."""
    if screen == "window":
        window = make_window()
        return window.notes, window.folder
    dialog = make_dialog()
    if which == "notes":
        return dialog.notes, dialog.rig.session
    dialog.show_campaign_tab()
    return editor(dialog.widget, holding="" if which == "paste" else "DEFAULT\n"), None


@pytest.mark.parametrize("screen, which", [("window", "notes"), ("dialog", "notes"), ("dialog", "paste"),
                                           ("dialog", "prompt")])
def test_tab_leaves_a_multi_line_box_and_pasted_tabs_stay_in_the_text(
        screen, which, qt_app, make_window, make_dialog):
    box, folder = boxed(screen, which, make_window, make_dialog)
    qt_app.clipboard().setText("a\tb")
    focus(qt_app, box)
    box.selectAll()
    box.paste()

    press_tab(qt_app)

    assert qt_app.focusWidget() is not None and qt_app.focusWidget() is not box
    assert box.toPlainText() == "a\tb"
    press_tab(qt_app, back=True)
    assert qt_app.focusWidget() is box
    if folder is not None:
        wait_until(lambda: read(folder) == "a\tb")


def test_the_dialog_has_no_save_notes_button_and_autosaves_under_an_open_question_without_reopening_it(
        make_dialog):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QPushButton
    dialog = make_dialog(campaign_prompt=True)
    assert [b for b in dialog.widget.findChildren(QPushButton) if b.text() == "Save notes"] == []
    blocker = block_notes(dialog.rig.session)
    dialog.notes.selectAll()
    QTest.keyClicks(dialog.notes, "Vael")
    reset = [b for b in dialog.widget.findChildren(QPushButton)
             if b.text() == message("handoff_prompt_reset")][0]
    saved_under_question = []

    with Boxes("no", hold_ms=notes_wait(), on_open=blocker.rmdir,
               before_answer=lambda: saved_under_question.append(read(dialog.rig.session))) as boxes:
        reset.click()
        wait_until(lambda: saved_under_question)
        QTest.qWait(300)

    assert saved_under_question == ["Vael"]
    assert [text for text, _ in boxes.seen] == [message("handoff_reset_confirm")]
    assert boxes.most_open == 1


def test_a_closed_dialog_stops_ticking_and_saving(make_dialog):
    from PySide6.QtTest import QTest
    dialog = make_dialog(count_ticks=True)
    wait_until(lambda: dialog.ticks > 0)

    button(dialog.widget, "Close").click()

    assert dialog.widget.isVisible() is False
    ticks, saved = dialog.ticks, list(dialog.rig.saved)
    dialog.vm.edit_notes("typed after close")
    QTest.qWait(notes_wait())
    assert (dialog.ticks, dialog.rig.saved) == (ticks, saved)


def test_the_dialog_marks_a_failed_save_as_an_alert(make_dialog):
    from PySide6.QtTest import QTest
    dialog = make_dialog()
    block_notes(dialog.rig.session)

    QTest.keyClicks(dialog.notes, "Vael")

    wait_until(lambda: labels(dialog.widget, message("notes_not_saved")))
    assert labels(dialog.widget, message("notes_not_saved"))[0].property("alert") is True


def question():
    return message("notes_close_confirm", sessions=SESSION)


@pytest.mark.parametrize("recording", [False, True], ids=["idle", "recording"])
def test_closing_the_window_over_unsaved_notes_asks_and_only_yes_closes_it(recording, make_window):
    from PySide6.QtTest import QTest
    window = make_window()
    window.block()
    QTest.keyClicks(window.notes, "Vael")
    wait_until(lambda: labels(window.card, message("notes_not_saved")))
    assert labels(window.card, message("notes_not_saved"))[0].property("alert") is True
    if not recording:
        window.widget.start.click()
        window.tick()
    stop_question = [message("close_confirm")] if recording else []
    stop_answer = ["yes"] if recording else []

    with Boxes(*stop_answer, "escape") as boxes:
        window.widget.close()
        wait_until(lambda: len(boxes.seen) == len(stop_question) + 1)
        QTest.qWait(200)
    assert [text for text, _ in boxes.seen] == stop_question + [question()]
    assert boxes.seen[-1][1] is True, "No is the default button"
    assert window.widget.isVisible() is True
    assert window.notes.toPlainText() == "Vael"

    with Boxes("enter") as boxes:
        window.widget.close()
        wait_until(lambda: boxes.seen)
        QTest.qWait(200)
    assert [text for text, _ in boxes.seen] == [question()]
    assert window.widget.isVisible() is True

    with Boxes("yes") as boxes:
        window.widget.close()
        wait_until(lambda: not window.widget.isVisible())
        QTest.qWait(200)
    assert [text for text, _ in boxes.seen] == [question()]


def tab_cycle(qt_app, expected):
    """Focus the first widget of `expected` ((name, widget) pairs) and Tab through; returns the names visited."""
    names = {widget: name for name, widget in expected}
    assert all(widget.isEnabled() for _, widget in expected)
    focus(qt_app, expected[0][1])
    visited = [expected[0][0]]
    for _ in expected[1:]:
        press_tab(qt_app)
        current = qt_app.focusWidget()
        visited.append(names.get(current, type(current).__name__))
    return visited


def session_tab(make_dialog):
    from PySide6.QtWidgets import QComboBox
    dialog = make_dialog()
    assistant = [c for c in dialog.widget.findChildren(QComboBox) if c.isVisible()][0]
    return [("notes", dialog.notes), ("assistant", assistant),
            ("copy", button(dialog.widget, message("handoff_copy"))),
            ("close", button(dialog.widget, "Close"))]


def campaign_tab(make_dialog):
    dialog = make_dialog(campaign_prompt=True)
    dialog.show_campaign_tab()
    widget = dialog.widget
    return [("paste", editor(widget, holding="")),
            ("save campaign notes", button(widget, message("handoff_paste_save"))),
            ("prompt", editor(widget, holding="CAMP\n")),
            ("save prompt", button(widget, message("handoff_prompt_save"))),
            ("reset", button(widget, message("handoff_prompt_reset"))),
            ("close", button(widget, "Close"))]


@pytest.mark.parametrize("tab", [session_tab, campaign_tab])
def test_tab_goes_down_a_dialog_tab_in_the_order_it_reads(tab, qt_app, make_dialog):
    expected = tab(make_dialog)

    assert tab_cycle(qt_app, expected) == [name for name, _ in expected]


def test_tab_goes_from_the_record_cards_notes_on_to_the_process_card(qt_app, make_window):
    window = make_window(process=True)
    expected = [("pause", button(window.card, message("pause"))), ("stop", window.widget.start),
                ("notes", window.notes)]

    assert tab_cycle(qt_app, expected) == ["pause", "stop", "notes"]

    press_tab(qt_app)
    process_card = window.widget.process_panel.parentWidget()
    assert process_card.isAncestorOf(qt_app.focusWidget())


def middle(card, widget):
    from PySide6.QtCore import QPoint
    return widget.mapTo(card, QPoint(0, 0)).y() + widget.height() / 2


def test_each_meter_shares_a_row_with_its_track_label(make_window):
    from PySide6.QtWidgets import QProgressBar
    window = make_window()
    card = window.card
    meters = sorted((m for m in card.findChildren(QProgressBar) if m.isVisible()),
                    key=lambda meter: middle(card, meter))
    assert len(meters) == 2
    for text, meter in zip(("Your microphone", "The game audio"), meters):
        label = labels(card, text)[0]
        assert abs(middle(card, label) - middle(card, meter)) <= 2, text
        assert label.geometry().right() < meter.geometry().left(), text


def test_a_check_line_shows_only_while_its_own_check_is_waiting_or_failed(make_window):
    window = make_window()

    def checks(mic, table):
        window.rig.session.preflight = {"mic": mic, "table": table}
        window.tick()

    checks("waiting", "pass")
    mic = labels(window.card, message("check_waiting_mic"))[0]
    checks("pass", "waiting")
    table = labels(window.card, message("check_waiting_table"))[0]
    assert (mic.isVisible(), table.isVisible()) == (False, True)

    checks("fail", "pass")
    assert (mic.isVisible(), mic.text(), table.isVisible()) == (True, message("check_fail_mic"), False)
    checks("pass", "fail")
    assert (mic.isVisible(), table.isVisible(), table.text()) == (False, True, message("check_fail_table"))
    checks("pass", "pass")
    assert (mic.isVisible(), table.isVisible()) == (False, False)

    checks("waiting", "waiting")
    assert (mic.isVisible(), table.isVisible()) == (True, True)
    window.widget.start.click()
    window.tick()
    assert (mic.isVisible(), table.isVisible()) == (False, False)


def shortened(label):
    """A label that cut its own text on purpose: it shows "…" and offers the full text on hover."""
    return (not label.wordWrap() and bool(label.toolTip())
            and any(line.endswith("…") for line in label.text().split("\n")))


def fits(label):
    if label.wordWrap():
        return label.height() >= label.heightForWidth(label.width())
    if shortened(label):
        metrics, lines = label.fontMetrics(), label.text().split("\n")
        return (label.contentsRect().height() >= metrics.height() * len(lines)
                and all(metrics.horizontalAdvance(line) <= label.contentsRect().width() for line in lines))
    return label.height() >= label.sizeHint().height() and label.width() >= label.sizeHint().width()


def cut_off_labels(card):
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtWidgets import QLabel
    cut = []
    for label in card.findChildren(QLabel):
        if not label.isVisible() or not label.text():
            continue
        inside = card.rect().contains(QRect(label.mapTo(card, QPoint(0, 0)), label.size()))
        if not (inside and fits(label)):
            cut.append(label.text())
    return cut


def lines_shown(container, box, count):
    """Whether the box is wholly inside `container` and its first `count` lines are whole in its text area."""
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtGui import QTextCursor
    box.verticalScrollBar().setValue(0)
    first = box.cursorRect(QTextCursor(box.document()))
    inside = container.rect().contains(QRect(box.mapTo(container, QPoint(0, 0)), box.size()))
    return inside and first.top() + count * first.height() <= box.viewport().height()


@pytest.mark.parametrize("checks, save_fails, lines", [
    pytest.param("pass", True, 3, id="checks-passed-and-a-failed-save-banner"),
    pytest.param("fail", False, 1, id="both-checks-failed"),
    pytest.param("fail", True, 1, id="both-checks-failed-and-a-failed-save-banner"),
])
def test_the_record_card_fits_the_minimum_window_with_long_device_names(
        checks, save_fails, lines, qt_app, make_window):
    from PySide6.QtWidgets import QMenuBar

    from app.theme import MIN_SIZES
    window = make_window(process=True)
    assert min(len(name) for name in window.rig.session.devices.values()) >= 60
    window.rig.session.preflight = {"mic": checks, "table": checks}
    if save_fails:
        window.block()
    window.notes.setPlainText("one\ntwo\nthree")
    if save_fails:
        banner = message("notes_failed", session=SESSION)
        wait_until(lambda: window.widget.banners.isVisible() and banner in window.widget.banners.text())
    window.tick()
    for _ in range(3):
        qt_app.processEvents()

    size = window.widget.size()
    assert (MIN_SIZES["main"], (size.width(), size.height())) == ((900, 560), (900, 560))
    assert [menu for menu in window.widget.findChildren(QMenuBar) if menu.isVisible()]
    assert labels(window.card, message("notes_purpose"))
    assert cut_off_labels(window.card) == []
    assert lines_shown(window.card, window.notes, lines)


def device_labels(card):
    from PySide6.QtWidgets import QLabel
    return [label for label in card.findChildren(QLabel) if label.isVisible() and label.text().startswith("Mic: ")]


def test_the_device_names_sit_beside_the_timer_shortened_and_give_way_to_the_paused_note(make_window):
    from PySide6.QtCore import QPoint
    window = make_window(process=True)
    card = window.card
    long_mic = window.rig.session.devices["mic"]

    window.rig.session.devices = {"mic": long_mic, "table": "Speakers"}
    window.tick()
    [names] = device_labels(card)
    lines = names.text().split("\n")
    assert len(lines) == 2, lines
    mic_line, game_line = lines
    assert mic_line.startswith("Mic: ") and mic_line.endswith("…")
    assert game_line == "Game: Speakers"
    for full in (long_mic, "Speakers"):
        assert full in names.toolTip()
        assert full in names.accessibleName()
    [timer] = labels(card, "1:02:05")
    assert abs(middle(card, names) - middle(card, timer)) <= 3
    assert names.mapTo(card, QPoint(0, 0)).x() >= timer.mapTo(card, QPoint(timer.width(), 0)).x()
    assert cut_off_labels(card) == []

    window.rig.session.devices = {"mic": "Headset", "table": "Speakers"}
    window.tick()
    assert (names.text(), names.toolTip()) == ("Mic: Headset\nGame: Speakers", "")

    button(card, message("pause")).click()
    window.tick()
    assert (names.isVisible(), len(labels(card, message("paused_note")))) == (False, 1)
    button(card, message("unpause")).click()
    window.tick()
    assert (names.isVisible(), len(labels(card, message("paused_note")))) == (True, 0)
    window.widget.start.click()
    window.tick()
    assert (names.isVisible(), len(labels(card, message("paused_note")))) == (False, 0)


def test_a_title_too_long_for_its_row_is_shortened_and_never_pushes_the_failed_status_off(make_window):
    from PySide6.QtWidgets import QLabel
    session = "2026-12-21_1930_second_sitting_after_the_break_2"
    window = make_window(process=True, session=session)
    window.block()
    window.notes.setPlainText("Vael")
    wait_until(lambda: labels(window.card, message("notes_not_saved")))
    window.tick()
    card = window.card
    full = message("notes_for", session=session)

    [title] = [label for label in card.findChildren(QLabel)
               if label.isVisible() and label.text().startswith(full[:10])]
    [status] = labels(card, message("notes_not_saved"))

    assert title.text().endswith("…") and "\n" not in title.text()
    assert title.toolTip() == full
    assert title.height() < 2 * title.fontMetrics().lineSpacing()
    assert fits(status) and card.rect().contains(status.geometry())
    assert abs(middle(card, title) - middle(card, status)) <= 3
    assert title.geometry().right() < status.geometry().left()
    assert (window.widget.size().width(), window.widget.size().height()) == (900, 560)


@pytest.fixture
def long_path_rig():
    """A hand-off rig whose session path has no space or hyphen to wrap at (pytest's `tmp_path` has hyphens)."""
    base = Path(tempfile.mkdtemp(prefix="notes"))
    root = base / ("a" * 35) / ("b" * 35) / ("c" * 35)
    root.mkdir(parents=True)
    yield HandoffRig(root, key="20261201_1900")
    shutil.rmtree(base, ignore_errors=True)


def test_a_failure_notice_holding_a_long_path_wraps_instead_of_widening_the_dialog(
        long_path_rig, qt_app, make_dialog):
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLabel

    from app.theme import MIN_SIZES
    path = str(long_path_rig.session)
    assert len(path) >= 150 and " " not in path and "-" not in path
    assert max(len(part) for part in long_path_rig.session.parts) <= 40
    dialog = make_dialog(rig=long_path_rig)
    assert (MIN_SIZES["handoff"], dialog.widget.width()) == ((680, 560), 680)
    block_notes(dialog.rig.session)
    expected = message("handoff_notes_failed", folder=dialog.rig.session)

    QTest.keyClicks(dialog.notes, "Vael")
    wait_until(lambda: dialog.vm.state().notice == expected)
    for _ in range(3):
        qt_app.processEvents()

    [notice] = [label for label in dialog.widget.findChildren(QLabel)
                if label.isVisible() and label.text().replace("\u200b", "") == expected]
    assert "\u200b" not in dialog.vm.state().notice
    assert dialog.widget.width() == 680
    room = notice.contentsRect()
    needed = notice.fontMetrics().boundingRect(
        QRect(0, 0, room.width(), 10000), Qt.TextFlag.TextWordWrap, notice.text())
    assert (needed.width() <= room.width(), needed.height() <= room.height()) == (True, True)
    assert dialog.widget.rect().contains(notice.geometry())
    assert lines_shown(dialog.widget, dialog.notes, 1)


def test_the_close_question_can_be_asked_again_before_the_window_ticks_in_between(make_window):
    from PySide6.QtTest import QTest
    window = make_window()
    window.block()
    QTest.keyClicks(window.notes, "Vael")
    wait_until(lambda: labels(window.card, message("notes_not_saved")))
    window.widget.start.click()
    window.tick()
    window.widget.timer.stop()

    with Boxes("no", "no") as boxes:
        window.widget.close()
        window.tick()
        wait_until(lambda: len(boxes.seen) == 1)
        window.widget.close()
        window.tick()
        QTest.qWait(200)

    assert [text for text, _ in boxes.seen] == [question(), question()]
    assert window.widget.isVisible() is True
