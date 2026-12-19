import pytest
from handoff_fakes import HandoffRig
from naming_fakes import NamingRig
from qt_fakes import qt_application
from wizard_fakes import SERVICE_USER, TOK, FakeHub, Held, build_wizard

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
    windows = []

    def show(window):
        windows.append(window)
        window.show()
        qt_app.processEvents()
        return window

    yield show
    for window in windows:
        timer = getattr(window, "timer", None)
        if timer is not None:
            timer.stop()
        window.close()


def table_height(key):
    from app.theme import MIN_SIZES
    return MIN_SIZES[key][1]


def layout_own_height(window):
    return window.layout().minimumSize().height()


def wait_until(condition):
    from PySide6.QtTest import QTest
    for _ in range(100):
        if condition():
            return
        QTest.qWait(20)
    raise AssertionError("the dialog never reached the expected state")


def wizard_with_offer(tmp_path, shown, *, hub=None):
    from app.wizard_window import WizardDialog
    held = Held()
    rig = build_wizard(tmp_path, env={"HF_TOKEN": TOK}, executor=held, hub=hub)
    dialog = shown(WizardDialog(rig.vm))
    assert dialog.env_offer.isVisible() is True
    return rig, held, dialog


def test_the_naming_dialog_keeps_the_table_minimum_height(tmp_path, shown):
    from app.naming_dialog import NamingDialog
    dialog = shown(NamingDialog(NamingRig(tmp_path).vm()))
    allowed = max(table_height("naming"), layout_own_height(dialog))
    assert dialog.minimumSize().height() <= allowed


def test_the_handoff_dialog_keeps_the_table_minimum_height(tmp_path, shown):
    from app.handoff_dialog import HandoffDialog
    dialog = shown(HandoffDialog(HandoffRig(tmp_path).vm()))
    allowed = max(table_height("handoff"), layout_own_height(dialog))
    assert dialog.minimumSize().height() <= allowed


def test_the_main_window_with_a_wrapped_banner_keeps_the_table_minimum_height(tmp_path, shown):
    from PySide6.QtTest import QTest

    from app.viewmodel import RecordingViewModel
    from app.window import RecordingWindow

    def make_session(campaign_dir):
        raise OSError("disk unavailable")

    (tmp_path / "Data" / "Camp").mkdir(parents=True)
    vm = RecordingViewModel(tmp_path / "Data", tmp_path / "settings", make_session)
    vm.select_campaign("Camp")
    window = shown(RecordingWindow(vm))
    window.start.click()
    for _ in range(30):
        QTest.qWait(20)
        if window.banners.isVisible():
            break
    assert window.banners.isVisible() is True
    assert window.banners.heightForWidth(window.banners.width()) > window.banners.fontMetrics().lineSpacing()
    allowed = max(table_height("main"), layout_own_height(window))
    assert window.minimumSize().height() <= allowed


def test_the_wizard_at_its_narrowest_is_at_least_as_tall_as_its_wrapped_text_needs(tmp_path, shown):
    _, _, dialog = wizard_with_offer(tmp_path, shown)
    assert dialog.width() == 680
    assert dialog.minimumSize().height() >= dialog.layout().totalMinimumHeightForWidth(680)


def test_the_wizard_link_buttons_are_not_squashed_at_the_minimum_height(tmp_path, shown, qt_app):
    from PySide6.QtWidgets import QPushButton
    _, _, dialog = wizard_with_offer(tmp_path, shown)
    dialog.resize(680, dialog.minimumSize().height())
    qt_app.processEvents()
    links = [b for b in dialog.findChildren(QPushButton)
             if b.isVisible() and b.text().startswith("Open")]
    assert len(links) == 3
    for button in links:
        assert button.height() >= button.sizeHint().height()


def test_widening_the_wizard_lowers_its_minimum_height(tmp_path, shown, qt_app):
    _, _, dialog = wizard_with_offer(tmp_path, shown)
    narrow = dialog.minimumSize().height()
    dialog.resize(1100, dialog.height())
    qt_app.processEvents()
    assert dialog.minimumSize().height() < narrow


def press_use_it(dialog, held, qt_app):
    from PySide6.QtTest import QTest
    dialog.activateWindow()
    assert QTest.qWaitForWindowActive(dialog)
    dialog.use_env.setFocus()
    qt_app.processEvents()
    assert dialog.use_env.hasFocus() is True
    dialog.use_env.click()
    wait_until(lambda: dialog.token.isEnabled() is False)
    held.run()


def test_after_a_failed_use_it_the_paste_box_has_focus(tmp_path, shown, qt_app):
    _, held, dialog = wizard_with_offer(tmp_path, shown, hub=FakeHub(whoami="unauthorized"))
    press_use_it(dialog, held, qt_app)
    wait_until(lambda: dialog.token.isEnabled() is True)
    assert dialog.env_offer.isVisible() is False
    assert dialog.token.hasFocus() is True


def test_after_a_successful_use_it_the_paste_box_does_not_take_focus(tmp_path, shown, qt_app):
    from PySide6.QtTest import QTest
    rig, held, dialog = wizard_with_offer(tmp_path, shown)
    press_use_it(dialog, held, qt_app)
    wait_until(lambda: dialog.env_offer.isVisible() is False)
    QTest.qWait(300)
    assert rig.store.data == {SERVICE_USER: TOK}
    assert dialog.token.hasFocus() is False
