import dataclasses

import pytest
from process_vm_fakes import Harness
from qt_fakes import qt_application

pytest.importorskip("PySide6")

TIP = "Opens this run's technical log.\nIt is saved at:\nC:\\Data\\S1\\work\\processing-log.txt"
SIZE = "Campaign size: measuring…"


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


class StubViewModel:
    """The real view-model with the log fields forced on every tick; records each `open_log` call."""

    def __init__(self, vm):
        self._vm = vm
        self.fields = {"log_shown": False, "log_tip": "", "campaign_size": SIZE}
        self.opened = 0

    def __getattr__(self, name):
        return getattr(self._vm, name)

    def tick(self, now):
        return dataclasses.replace(self._vm.tick(now), **self.fields)

    def open_log(self):
        self.opened += 1


def build(tmp_path, shown):
    from app.process_panel import ProcessPanel
    stub = StubViewModel(Harness(tmp_path).vm)
    panel = shown(ProcessPanel(stub))
    return stub, panel


def log_button(panel):
    from PySide6.QtWidgets import QPushButton
    return panel.findChild(QPushButton, "processLog")


def layout_holding(panel, widget):
    from PySide6.QtWidgets import QLayout
    for layout in [panel.layout(), *panel.findChildren(QLayout)]:
        if layout is not None and layout.indexOf(widget) >= 0:
            return layout
    raise AssertionError("no layout holds the widget")


def x_in_panel(widget, panel):
    from PySide6.QtCore import QPoint
    return widget.mapTo(panel, QPoint(0, 0)).x()


def test_the_log_button_is_hidden_until_the_state_asks_for_it_and_then_carries_its_text_and_the_tip(
        tmp_path, shown):
    from app.messages import MESSAGES
    stub, panel = build(tmp_path, shown)
    button = log_button(panel)
    wait_until(lambda: panel.campaign_size.text() == SIZE)
    assert button is not None
    assert button.isVisible() is False

    stub.fields.update(log_shown=True, log_tip=TIP)
    wait_until(button.isVisible)

    assert button.text() == MESSAGES["process_log_button"]
    assert button.toolTip() == TIP
    assert button.accessibleDescription() == TIP

    stub.fields.update(log_shown=False, log_tip="")
    wait_until(lambda: not button.isVisible())
    assert button.isEnabled() is True


def test_one_click_on_the_log_button_asks_the_view_model_to_open_the_log_once(tmp_path, shown):
    stub, panel = build(tmp_path, shown)
    button = log_button(panel)
    stub.fields.update(log_shown=True, log_tip=TIP)
    wait_until(button.isVisible)

    button.click()

    assert stub.opened == 1


def test_the_log_button_sits_right_after_share_in_the_storage_row_and_the_buttons_before_it_never_move(
        tmp_path, shown):
    stub, panel = build(tmp_path, shown)
    button = log_button(panel)
    wait_until(lambda: panel.campaign_size.text() == SIZE)
    hidden_x = (x_in_panel(panel.reclaim_button, panel), x_in_panel(panel.share_button, panel))

    stub.fields.update(log_shown=True, log_tip=TIP)
    wait_until(button.isVisible)

    row = layout_holding(panel, panel.share_button)
    assert layout_holding(panel, button) is row
    assert row.indexOf(button) == row.indexOf(panel.share_button) + 1
    assert panel.campaign_size.isVisible() is False
    assert (x_in_panel(panel.reclaim_button, panel), x_in_panel(panel.share_button, panel)) == hidden_x
    assert x_in_panel(button, panel) > x_in_panel(panel.share_button, panel)


def test_tab_goes_from_share_to_the_log_button_and_then_on_to_the_status_area(tmp_path, shown):
    stub, panel = build(tmp_path, shown)
    stub.fields.update(log_shown=True, log_tip=TIP)
    wait_until(log_button(panel).isVisible)

    chain, widget = [], panel.share_button
    for _ in range(300):
        chain.append(widget)
        widget = widget.nextInFocusChain()
        if widget is panel.share_button:
            break

    assert chain.index(log_button(panel)) == 1
    assert chain.index(panel.status_area) > 1
