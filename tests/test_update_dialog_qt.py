import pytest
from qt_fakes import qt_application
from update_fakes import BODY, FakeClock, FakeDialogVm, fake_state

pytest.importorskip("PySide6")

PAST_GUARD = 1000.0
NOTES = "<b>x</b>\n## y"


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


@pytest.fixture
def open_dialog(qt_app):
    from PySide6.QtTest import QTest
    made = []

    def build(state=None, *, now=100.0, ready=True):
        """The dialog shown on `state`'s face at clock `now`; with `ready` the clock then moves well past the key guard."""
        from app.update_dialog import UpdateDialog
        vm = FakeDialogVm(state)
        clock = FakeClock(now)
        dialog = UpdateDialog(vm, None, clock=clock)
        made.append(dialog)
        dialog.show()
        dialog.activateWindow()
        QTest.qWaitForWindowActive(dialog)
        qt_app.processEvents()
        if ready:
            clock.now = PAST_GUARD
        return vm, clock, dialog

    yield build
    for dialog in made:
        dialog.hide()


def visible_buttons(dialog):
    from PySide6.QtWidgets import QPushButton
    return [b for b in dialog.findChildren(QPushButton) if b.isVisible()]


def button(dialog, text):
    found = [b for b in visible_buttons(dialog) if b.text() == text]
    assert len(found) == 1, f"no single visible {text!r} button among {[b.text() for b in visible_buttons(dialog)]}"
    return found[0]


def notes_box(dialog):
    from PySide6.QtWidgets import QPlainTextEdit
    boxes = dialog.findChildren(QPlainTextEdit)
    assert len(boxes) == 1
    return boxes[0]


def press(dialog, key):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.keyClick(dialog.focusWidget() or dialog, getattr(Qt.Key, "Key_" + key))


def focus(qt_app, widget):
    widget.setFocus()
    qt_app.processEvents()


def offer(**fields):
    return fake_state("offer", notes=NOTES, **fields)


def downloading(progress=0.4):
    return fake_state("downloading", progress=progress, message="12.4 MB of 31.0 MB")


@pytest.mark.parametrize("kind", ["offer", "downloading", "failed", "changelog"])
def test_notes_show_literally_in_a_read_only_plain_text_box_on_every_face_that_shows_them(open_dialog, kind):
    _, _, dialog = open_dialog(fake_state(kind, notes=NOTES, message="x"))
    box = notes_box(dialog)
    assert box.isVisible()
    assert box.isReadOnly()
    assert box.toPlainText() == NOTES


def test_the_offer_shows_three_choices_with_update_as_the_default_and_initial_focus(open_dialog):
    vm, _, dialog = open_dialog(offer())

    shown = {b.text() for b in visible_buttons(dialog)}
    update = button(dialog, message("update_button"))
    assert shown == {message("update_button"), message("update_later"), message("update_skip")}
    assert len(visible_buttons(dialog)) == 3
    assert [b.text() for b in visible_buttons(dialog) if b.isDefault()] == [message("update_button")]
    assert dialog.focusWidget() is update
    assert vm.calls == []


def test_enter_on_remind_me_later_answers_later_only_never_update(open_dialog, qt_app):
    vm, _, dialog = open_dialog(offer())
    focus(qt_app, button(dialog, message("update_later")))

    press(dialog, "Return")

    assert vm.calls == [("answer", "later")]


def test_enter_on_the_skip_button_answers_skip_only_never_update(open_dialog, qt_app):
    vm, _, dialog = open_dialog(offer())
    focus(qt_app, button(dialog, message("update_skip")))

    press(dialog, "Return")

    assert vm.calls == [("answer", "skip")]


def test_enter_on_cancel_while_downloading_does_nothing_and_space_cancels_once(open_dialog, qt_app):
    vm, _, dialog = open_dialog(downloading())
    cancel = button(dialog, message("update_cancel"))
    focus(qt_app, cancel)
    assert [b.text() for b in visible_buttons(dialog)] == [message("update_cancel")]

    press(dialog, "Return")
    assert vm.calls == []

    press(dialog, "Space")
    assert vm.calls == [("cancel",)]


def test_keys_are_ignored_for_half_a_second_after_the_offer_shows_and_then_answer_it(open_dialog):
    vm, clock, dialog = open_dialog(offer(), now=100.0, ready=False)

    clock.now = 100.49
    for key in ("Return", "Space", "Escape"):
        press(dialog, key)
    assert vm.calls == []
    assert dialog.isVisible()

    clock.now = 100.5
    press(dialog, "Return")
    assert vm.calls == [("answer", "update")]


def test_a_mouse_click_answers_the_offer_even_inside_the_key_guard_window(open_dialog):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    vm, _, dialog = open_dialog(offer(), now=100.0, ready=False)

    QTest.mouseClick(button(dialog, message("update_button")), Qt.MouseButton.LeftButton)

    assert vm.calls == [("answer", "update")]


def test_the_key_guard_covers_the_changelog_dialog_too(open_dialog):
    vm, clock, dialog = open_dialog(fake_state("changelog", notes=BODY), now=100.0, ready=False)

    clock.now = 100.49
    press(dialog, "Return")
    assert vm.calls == []

    clock.now = 100.5
    press(dialog, "Return")
    assert vm.calls == [("dismiss",)]


def test_escape_and_the_close_box_on_the_offer_both_mean_remind_me_later_once(open_dialog):
    vm, _, dialog = open_dialog(offer())
    press(dialog, "Escape")
    assert vm.calls == [("answer", "later")]
    assert not dialog.isVisible()

    vm, _, dialog = open_dialog(offer())
    dialog.close()
    assert vm.calls == [("answer", "later")]
    assert not dialog.isVisible()


def test_escape_and_the_close_box_while_downloading_both_mean_cancel(open_dialog):
    vm, _, dialog = open_dialog(downloading())
    press(dialog, "Escape")
    assert vm.calls == [("cancel",)]

    vm, _, dialog = open_dialog(downloading())
    dialog.close()
    assert vm.calls == [("cancel",)]


def test_escape_and_the_close_box_are_ignored_while_the_app_is_closing_for_the_installer(open_dialog):
    vm, _, dialog = open_dialog(fake_state("handover", notes=BODY, progress=1.0, close_app=True))

    press(dialog, "Escape")
    dialog.close()

    assert vm.calls == []
    assert dialog.isVisible()


def test_escape_closes_a_failed_dialog_without_answering_or_cancelling(open_dialog):
    vm, _, dialog = open_dialog(fake_state("failed", notes=BODY, message=message("update_mismatch")))
    assert [b.text() for b in visible_buttons(dialog)] == [message("update_close")]

    press(dialog, "Escape")

    assert vm.calls == []
    assert not dialog.isVisible()


@pytest.mark.parametrize("state", [fake_state("changelog", notes=BODY), fake_state("unfinished")])
def test_escape_on_the_changelog_and_on_the_unfinished_message_means_ok_and_dismisses_once(open_dialog, state):
    vm, _, dialog = open_dialog(state)
    assert [b.text() for b in visible_buttons(dialog)] == [message("update_ok")]

    press(dialog, "Escape")

    assert vm.calls == [("dismiss",)]


def own_minimum(dialog):
    layout_min = dialog.layout().minimumSize()
    return layout_min.width(), layout_min.height()


def test_the_offer_uses_the_update_size_and_the_short_unfinished_message_uses_the_smaller_update_short_size(
        open_dialog):
    from app import theme

    _, _, dialog = open_dialog(offer())
    size = dialog.minimumSize()
    assert (size.width(), size.height()) == tuple(theme.effective_min_size("update", own_minimum(dialog)))

    _, _, short = open_dialog(fake_state("unfinished"))
    size = short.minimumSize()
    assert (size.width(), size.height()) == tuple(theme.effective_min_size("update_short", own_minimum(short)))
    assert size.width() < 640


def visible_text(dialog):
    from PySide6.QtWidgets import QLabel
    return [label.text() for label in dialog.findChildren(QLabel) if label.isVisible()]


def wait_until(condition, budget_ms):
    from PySide6.QtTest import QTest
    waited = 0
    while not condition() and waited < budget_ms:
        QTest.qWait(20)
        waited += 20
    return condition()


def test_the_dialog_follows_the_view_model_after_update_is_chosen_and_closes_itself_at_the_handover(open_dialog):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QProgressBar
    from app.update_dialog import HANDOVER_MS, TICK_MS
    vm, _, dialog = open_dialog(offer())
    QTest.mouseClick(button(dialog, message("update_button")), Qt.MouseButton.LeftButton)
    assert vm.calls == [("answer", "update")]

    vm.current = downloading(0.4)
    QTest.qWait(TICK_MS * 3)

    bars = [b for b in dialog.findChildren(QProgressBar) if b.isVisible()]
    assert len(bars) == 1
    assert (bars[0].value() - bars[0].minimum()) / (bars[0].maximum() - bars[0].minimum()) == pytest.approx(0.4, abs=0.01)
    assert "12.4 MB of 31.0 MB" in visible_text(dialog)
    assert dialog.isVisible()

    vm.current = fake_state("handover", notes=BODY, progress=1.0, close_app=True)

    assert wait_until(lambda: not dialog.isVisible(), (HANDOVER_MS + TICK_MS) * 3)
    assert vm.calls == [("answer", "update")]


def test_the_dialog_closes_on_escape_the_close_box_and_reject_when_the_cancel_takes_effect(open_dialog):
    for act in (lambda d: press(d, "Escape"), lambda d: d.close(), lambda d: d.reject()):
        vm, _, dialog = open_dialog(downloading())
        act(dialog)
        assert vm.calls == [("cancel",)]
        assert not dialog.isVisible()


def test_a_refused_cancel_keeps_the_downloading_dialog_open_until_the_view_model_reaches_the_handover(open_dialog):
    from app.update_dialog import HANDOVER_MS, TICK_MS
    for act in (lambda d: press(d, "Escape"), lambda d: d.close(), lambda d: d.reject()):
        vm, _, dialog = open_dialog(downloading())
        vm.cancel_result = False

        act(dialog)

        assert vm.calls == [("cancel",)]
        assert dialog.isVisible()

        vm.current = fake_state("handover", notes=BODY, progress=1.0, close_app=True)

        assert wait_until(lambda: not dialog.isVisible(), (HANDOVER_MS + TICK_MS) * 3)
        assert vm.calls == [("cancel",)]


def checking():
    return fake_state("checking", version="", notes="")


def visible_bars(dialog):
    from PySide6.QtWidgets import QProgressBar
    return [bar for bar in dialog.findChildren(QProgressBar) if bar.isVisible()]


def minimum_of(dialog):
    size = dialog.minimumSize()
    return size.width(), size.height()


def size_for(key, dialog):
    from app import theme
    return tuple(theme.effective_min_size(key, own_minimum(dialog)))


def wait_for_button(dialog, key):
    from app.update_dialog import TICK_MS
    text = message(key)
    assert wait_until(lambda: text in [b.text() for b in visible_buttons(dialog)], TICK_MS * 10), key


def test_the_checking_face_is_a_busy_bar_with_a_cancel_that_enter_does_not_press(open_dialog):
    vm, _, dialog = open_dialog(checking())

    assert message("update_checking_title") in visible_text(dialog)
    assert [(bar.minimum(), bar.maximum()) for bar in visible_bars(dialog)] == [(0, 0)]
    assert not notes_box(dialog).isVisible()
    assert [b.text() for b in visible_buttons(dialog)] == [message("update_cancel")]
    assert minimum_of(dialog) == size_for("update_short", dialog)
    assert dialog.minimumWidth() < 640
    cancel = button(dialog, message("update_cancel"))
    assert dialog.focusWidget() is cancel
    assert not cancel.isDefault()

    press(dialog, "Return")
    assert vm.calls == []
    assert dialog.isVisible()

    press(dialog, "Escape")
    assert vm.calls == [("cancel",)]
    assert not dialog.isVisible()

    vm, _, dialog = open_dialog(checking())
    dialog.close()
    assert vm.calls == [("cancel",)]
    assert not dialog.isVisible()


def test_an_offer_arriving_on_the_checking_dialog_grows_it_and_restarts_the_key_guard(open_dialog, qt_app):
    vm, clock, dialog = open_dialog(checking(), now=100.0, ready=False)

    clock.now = 200.0
    vm.current = offer()
    wait_for_button(dialog, "update_button")
    qt_app.processEvents()

    assert sorted(b.text() for b in visible_buttons(dialog)) == sorted(
        message(key) for key in ("update_button", "update_later", "update_skip"))
    assert minimum_of(dialog) == size_for("update", dialog)

    clock.now = 200.49
    press(dialog, "Return")
    assert vm.calls == []
    assert dialog.isVisible()

    clock.now = 200.5
    press(dialog, "Return")
    assert vm.calls == [("answer", "update")]

    vm.current = fake_state("failed", notes=NOTES, message="x")
    wait_for_button(dialog, "update_close")
    assert minimum_of(dialog) == size_for("update", dialog)


def test_escape_just_as_the_result_arrives_keeps_the_dialog_open_on_the_new_face(open_dialog):
    vm, _, dialog = open_dialog(checking())
    vm.cancel_result = False
    vm.on_cancel = lambda: setattr(vm, "current", offer())

    press(dialog, "Escape")

    wait_for_button(dialog, "update_button")
    assert dialog.isVisible()
    assert vm.calls == [("cancel",)]


@pytest.mark.parametrize("kind", ["up_to_date", "check_failed"])
def test_a_finished_check_with_no_offer_shows_one_button_that_dismisses(open_dialog, kind):
    failure = "The site is down. Try again later."
    state = fake_state(kind, version="", notes="", current="3.4.5", message=failure if kind == "check_failed" else "")
    title, body, ack_key = {
        "up_to_date": ("update_none_title", None, "update_ok"),
        "check_failed": ("update_check_failed_title", failure, "update_close"),
    }[kind]
    vm, _, dialog = open_dialog(state)

    assert message(title) in visible_text(dialog)
    assert (body or message("update_none", current="3.4.5")) in visible_text(dialog)
    assert [b.text() for b in visible_buttons(dialog)] == [message(ack_key)]
    assert not notes_box(dialog).isVisible()
    assert visible_bars(dialog) == []
    assert minimum_of(dialog) == size_for("update_short", dialog)
    ack = button(dialog, message(ack_key))
    assert dialog.focusWidget() is ack
    assert ack.isDefault()

    press(dialog, "Escape")
    assert vm.calls == [("dismiss",)]
    assert not dialog.isVisible()

    vm, _, dialog = open_dialog(state)
    dialog.close()
    assert vm.calls == [("dismiss",)]


def inside(area, x=0, y=0):
    """A point offset from the area's top-left corner."""
    return area[0] + x, area[1] + y


@pytest.mark.parametrize("case", ["room_on_every_side", "bottom_right_corner", "already_large", "short_screen",
                                  "up_to_date"])
def test_the_dialog_grows_about_its_centre_and_stays_on_screen(open_dialog, qt_app, monkeypatch, case):
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QScreen
    from PySide6.QtTest import QTest

    from app.update_dialog import TICK_MS

    # offscreen has no taskbar; the origin is not 0,0 so that clamping to 0 cannot pass
    area = (100, 70, 1200, 400 if case == "short_screen" else 900)
    monkeypatch.setattr(QScreen, "availableGeometry", lambda _screen: QRect(*area))
    vm, _, dialog = open_dialog(checking())
    if case == "already_large":
        dialog.resize(760, 600)
        qt_app.processEvents()
    frame = dialog.frameGeometry()
    start = {
        "room_on_every_side": inside(area, 250, 200),
        "bottom_right_corner": inside(area, area[2] - frame.width(), area[3] - frame.height()),
        # partly off the area: a dialog that does not need to grow is still left where it is
        "already_large": inside(area, area[2] - 300, area[3] - 200),
        "short_screen": inside(area, 250, 100),
        "up_to_date": inside(area, 250, 200),
    }[case]
    dialog.move(*start)
    qt_app.processEvents()
    before = QRect(dialog.frameGeometry())

    if case == "up_to_date":
        vm.current = fake_state("up_to_date", version="", notes="")
        wait_for_button(dialog, "update_ok")
    else:
        vm.current = offer()
        wait_for_button(dialog, "update_button")
    QTest.qWait(TICK_MS * 3)
    after = QRect(dialog.frameGeometry())

    if case in ("already_large", "up_to_date"):
        assert after == before
        assert minimum_of(dialog) == size_for("update" if case == "already_large" else "update_short", dialog)
        return
    assert after.width() > before.width() and after.height() > before.height()
    if case == "room_on_every_side":
        assert abs((after.x() + after.width() / 2) - (before.x() + before.width() / 2)) <= 1
        assert abs((after.y() + after.height() / 2) - (before.y() + before.height() / 2)) <= 1
    elif case == "bottom_right_corner":
        assert QRect(*area).contains(after), after
    else:
        assert after.y() == area[1], after
