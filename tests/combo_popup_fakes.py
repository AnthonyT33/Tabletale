"""Opening a drop-down and measuring what of it can be seen; run as a script to do so under another UI scale."""
import json
import sys

from qt_fakes import qt_application

SCROLLER = "QComboBoxPrivateScroller"
SCALED_ITEM_COUNTS = (2, 5)
_WINDOWS = []  # PySide invalidates the view's wrapper when the last wrapper of its window is dropped


def names(count):
    return [f"Mara {number}" for number in range(1, count + 1)]


def settle(milliseconds=30):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    QApplication.processEvents()
    QTest.qWait(milliseconds)


def plain_box(count, selected=0):
    from PySide6.QtWidgets import QComboBox
    box = QComboBox()
    box.addItems(names(count))
    box.setCurrentIndex(selected)
    return box


def name_box(count):
    from app.name_box import NameBox
    box = NameBox(lambda _index: None, lambda _text: None, "Name")
    box.show_options(names(count), 0 if count else -1)
    return box


def screen_area():
    from PySide6.QtWidgets import QApplication
    return QApplication.primaryScreen().availableGeometry()


def host_for(box, where="middle"):
    """A shown frameless window holding only the box, at the top, middle or bottom of the screen."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QVBoxLayout, QWidget
    host = QWidget()
    host.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
    layout = QVBoxLayout(host)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(box)
    host.resize(260, host.sizeHint().height())
    area = screen_area()
    top = {"top": area.top(), "middle": area.center().y() - host.height() // 2,
           "bottom": area.bottom() - host.height() + 1}[where]
    host.move(area.center().x() - host.width() // 2, top)
    host.show()
    settle()
    return host


def centre_on(widget):
    """Move the widget's window so that the widget sits in the middle of the screen."""
    window = widget.window()
    offset = screen_area().center() - widget.mapToGlobal(widget.rect().center())
    window.move(window.pos() + offset)
    settle()


def give_focus(box):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    box.window().activateWindow()
    assert QTest.qWaitForWindowActive(box.window())
    box.setFocus(Qt.FocusReason.MouseFocusReason)
    settle()
    assert box.hasFocus()


def open_popup(box):
    """Open the list as a click does: the box takes keyboard focus first, which changes its frame."""
    give_focus(box)
    box.showPopup()
    settle()
    return box.view()


def close_popup(box):
    box.hidePopup()
    settle()


def row_rects(view):
    model = view.model()
    return [view.visualRect(model.index(row, 0, view.rootIndex())) for row in range(model.rowCount(view.rootIndex()))]


def popup_window(view):
    window = view.window()
    _WINDOWS.append(window)
    return window


def seen_area(view):
    """The viewport as far as the pop-up window shows it, in viewport coordinates."""
    from PySide6.QtCore import QRect
    viewport, window = view.viewport(), popup_window(view)
    top_left = viewport.mapFromGlobal(window.mapToGlobal(window.rect().topLeft()))
    return viewport.rect().intersected(QRect(top_left, window.size()))


def rows_wholly_seen(view):
    """Rows whose whole height is on view. Width is not judged: Qt lays combo rows wider than the viewport."""
    area = seen_area(view)
    return [row for row, rect in enumerate(row_rects(view))
            if area.top() <= rect.top() and rect.bottom() <= area.bottom()]


def inside_screen(view):
    return screen_area().contains(popup_window(view).geometry())


def visible_scroll_arrows(view):
    from PySide6.QtWidgets import QWidget
    return [child for child in popup_window(view).findChildren(QWidget)
            if child.metaObject().className() == SCROLLER and child.isVisible()]


def fit_problems(view):
    """Why the open pop-up does not show every row whole with nothing to scroll; empty when it does."""
    if not view.isVisible():
        return ["no pop-up is open"]
    rects = row_rects(view)
    if not rects:
        return ["the list has no rows"]
    problems = []
    cut = sorted(set(range(len(rects))) - set(rows_wholly_seen(view)))
    if cut:
        problems.append(f"F1 rows not wholly visible: {cut}; viewport {view.viewport().height()} px, "
                        f"rows need {sum(rect.height() for rect in rects)} px")
    arrows = visible_scroll_arrows(view)
    bar = view.verticalScrollBar()
    if arrows or bar.isVisible():
        problems.append(f"F2 scroll arrows visible: {len(arrows)}; scroll bar visible: {bar.isVisible()}")
    if bar.minimum() != bar.maximum():
        problems.append(f"F3 the list still scrolls: range {bar.minimum()} to {bar.maximum()}")
    spare = view.viewport().height() - sum(rect.height() for rect in rects)
    if spare >= rects[0].height() / 2:
        problems.append(f"F4 blank band of {spare} px under {len(rects)} rows of {rects[0].height()} px")
    return problems


def scaled_report():
    qt_application()
    from PySide6.QtWidgets import QApplication

    from app.theme_qt import apply_theme
    apply_theme(QApplication.instance())
    report = {"scale": QApplication.primaryScreen().devicePixelRatio()}
    for kind, build in (("plain", plain_box), ("name box", name_box)):
        for count in SCALED_ITEM_COUNTS:
            box = build(count)
            host = host_for(box)
            report[f"{kind} with {count}"] = fit_problems(open_popup(box))
            close_popup(box)
            host.close()
    return report


if __name__ == "__main__":
    sys.stdout.write(json.dumps(scaled_report()))
