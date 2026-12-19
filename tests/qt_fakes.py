"""Qt helpers shared by the PySide6 tests: bundled-font registration and the body font in its three forms."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

FONT_FORMS = ("plain", "bold", "underlined")


def qt_application():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def body_font(form="plain"):
    """The theme's body font (11 pt, resolved family from the bundled fonts) as plain, bold or underlined."""
    from PySide6.QtGui import QFont, QFontDatabase

    from app import theme
    for family in theme.FONTS:
        for file in family.files:
            QFontDatabase.addApplicationFont(str(theme.ASSETS_DIR / "fonts" / file))
    resolved = theme.resolve_fonts(QFontDatabase.families())["body"]
    font = QFont(resolved)
    font.setPointSize(theme.TYPE["body"][1])
    font.setBold(form == "bold")
    font.setUnderline(form == "underlined")
    return font
