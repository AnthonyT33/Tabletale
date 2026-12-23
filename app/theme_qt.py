"""Applies app.theme to Qt: fonts, palette, stylesheet, role tags and window minimum sizes."""
import sys
from functools import partial

from PySide6.QtCore import QEvent, QObject, QSize, QTimer
from PySide6.QtGui import QColor, QFontDatabase, QIcon, QPalette, QPixmap
from PySide6.QtWidgets import QFrame, QVBoxLayout, QWidget

from app.brand import ICON_DIR, ICON_SIZES, png_name, set_app_user_model_id
from app.theme import (ASSETS_DIR, DISABLED_PALETTE, FONTS, PALETTE, ROLES, SPACING, effective_min_size,
                       resolve_fonts, stylesheet)

_RECHECK = {QEvent.Type.LayoutRequest, QEvent.Type.Show, QEvent.Type.Polish, QEvent.Type.StyleChange,
            QEvent.Type.FontChange}


def _palette():
    palette = QPalette()
    for name, colour in PALETTE.items():
        palette.setColor(getattr(QPalette.ColorRole, name), QColor(colour))
    for name, colour in DISABLED_PALETTE.items():
        palette.setColor(QPalette.ColorGroup.Disabled, getattr(QPalette.ColorRole, name), QColor(colour))
    return palette


_POPUP_CLASS = "QComboBoxPrivateContainer"


class _PopupRows(QObject):
    """Makes a drop-down's pop-up tall enough for its rows, keeping it on screen.

    Fusion's pop-up for a non-editable box takes its top and bottom margins from the closed box's unfocused
    padding but its height from the focused padding, which is 1px less on each side. The 2px shortfall then
    brings up a scroll arrow that hides most of the last row.
    """

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind in (QEvent.Type.Show, QEvent.Type.Move) and watched.metaObject().className() == _POPUP_CLASS:
            if kind == QEvent.Type.Show:
                # Qt is still laying out the pop-up when this arrives, so measure on the next turn of the event loop.
                QTimer.singleShot(0, watched, partial(_show_every_row, watched))
            elif watched.isVisible():
                # The window system can shift a screen-high pop-up after it is shown, pushing its end off screen.
                watched.setGeometry(_on_screen(watched, watched.geometry()))
        return False


def _on_screen(popup, geometry):
    area = popup.screen().availableGeometry()
    geometry.moveTop(max(area.top(), min(geometry.top(), area.bottom() - geometry.height() + 1)))
    return geometry


def _show_every_row(popup):
    box = popup.parentWidget()
    box._popup_window = popup  # PySide invalidates box.view()'s wrapper when the pop-up's last wrapper is dropped
    if not popup.isVisible() or box.isEditable():
        return  # an editable box gets Qt's other pop-up, which is sized correctly and capped in rows
    view = box.view()
    arrows = [child for child in popup.findChildren(QWidget)
              if child.metaObject().className() == "QComboBoxPrivateScroller" and not child.isHidden()]
    rows = sum(view.sizeHintForRow(row) for row in range(box.count()))
    missing = rows - view.viewport().height() - sum(arrow.height() for arrow in arrows)
    area = popup.screen().availableGeometry()
    geometry = popup.geometry()
    height = min(geometry.height() + max(missing, 0), area.height())
    all_fit = height >= geometry.height() + missing
    geometry.setHeight(height)
    popup.setGeometry(_on_screen(popup, geometry))
    view.scrollTo(view.currentIndex())  # a pop-up shrunk to the available area can leave the selected row below it
    if all_fit:
        for arrow in arrows:
            arrow.hide()  # Qt only re-checks them when the scroll range changes, and they hold the range open


_POPUP_ROWS = _PopupRows()  # one instance, so applying the theme again does not stack filters


def apply_theme(qt_app):
    """Load the bundled fonts, then set the Fusion style, palette and stylesheet; returns the font families used."""
    for family in FONTS:
        for name in family.files:
            QFontDatabase.addApplicationFont(str(ASSETS_DIR / "fonts" / name))
    families = resolve_fonts(QFontDatabase.families())
    qt_app.setStyle("Fusion")
    qt_app.setPalette(_palette())
    qt_app.setStyleSheet(stylesheet(families))
    qt_app.installEventFilter(_POPUP_ROWS)
    return families


def load_app_icon(icon_dir=ICON_DIR):
    """The app icon built from the PNGs in icon_dir; files that are missing or unreadable are skipped."""
    icon = QIcon()
    for size in ICON_SIZES:
        pixmap = QPixmap(str(icon_dir / png_name(size)))
        if not pixmap.isNull():
            icon.addPixmap(pixmap)
    return icon


def apply_app_icon(qt_app, icon_dir=ICON_DIR, platform=sys.platform, setter=None):
    """Set the taskbar identity, then the window icon every window and dialog inherits; returns the icon."""
    set_app_user_model_id(platform, setter)
    icon = load_app_icon(icon_dir)
    if not icon.isNull():
        qt_app.setWindowIcon(icon)
    return icon


def set_role(widget, role):
    """Tag a widget with one of the theme's roles; call before the widget is first shown."""
    if role not in ROLES:
        raise ValueError(f"unknown theme role {role!r}")
    widget.setProperty("role", role)
    if role in ("title", "heading"):
        widget.setIndent(0)  # Qt indents a bordered label's text by half an "x", which would misalign the title


def colour(hex_value):
    """A QColor for a theme colour value."""
    return QColor(hex_value)


def set_spacing(layout, margin=None, gap=None):
    """Set a layout's outer margin and gap from the theme's spacing keys; a margin pair is (sides, top and bottom)."""
    if margin is not None:
        sides, ends = (margin, margin) if isinstance(margin, str) else margin
        layout.setContentsMargins(SPACING[sides], SPACING[ends], SPACING[sides], SPACING[ends])
    if gap is not None:
        layout.setSpacing(SPACING[gap])


def make_card():
    """A card frame and its vertical layout, for a group of related controls."""
    frame = QFrame()
    set_role(frame, "card")
    layout = QVBoxLayout(frame)
    set_spacing(layout, "md", "xs")
    return frame, layout


class _MinSize(QObject):
    """Keeps a window's minimum size at the larger of its table size and its layout's own minimum.

    With wrap=True the height also covers the layout's minimum height for the window's current
    width, which Qt ignores when wrapped labels need more room than the layout's plain minimum,
    and is rechecked on every resize. Other windows keep the table height.
    """

    def __init__(self, window, key, wrap):
        super().__init__()
        self._window, self._key, self._wrap = window, key, wrap
        self._events = _RECHECK | {QEvent.Type.Resize} if wrap else _RECHECK
        window.installEventFilter(self)
        self._update()

    def eventFilter(self, _watched, event):
        if event.type() in self._events:
            self._update()
        return False

    def _update(self):
        hint = self._window.minimumSizeHint()
        height = hint.height()
        layout = self._window.layout()
        if self._wrap and layout is not None and layout.hasHeightForWidth():
            height = max(height, layout.totalMinimumHeightForWidth(self._window.width()))
        size = QSize(*effective_min_size(self._key, (hint.width(), height)))
        if size != self._window.minimumSize():
            self._window.setMinimumSize(size)


def apply_min_size(window, key, wrap=False):
    """Set the window's minimum size now and keep it right whenever its layout's minimum changes.

    Pass wrap=True for a window whose wrapped text needs more height than its layout's minimum
    reports (the wizard).
    """
    # Held by the window, not parented to it: a parented child is invalidated by Qt while the window
    # is still being torn down, and its late events then reach a wrapper with no attributes left.
    window._min_size_filter = _MinSize(window, key, wrap)
