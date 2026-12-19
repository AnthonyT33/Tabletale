"""Names of the app icon files and the Windows taskbar identity, shared by the build tool, the app and the tests.

Stdlib only, so the icon build tool can import it before PySide6.
"""
import sys

from app.theme import ASSETS_DIR

ICON_DIR = ASSETS_DIR / "icon"
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)
SMALL_SIZES = (16, 24, 32)
MARK_SVG = "tabletale.svg"
SMALL_SVG = "tabletale-small.svg"
ICO_NAME = "tabletale.ico"
BANNER_NAME = "tabletale-banner.png"
DIGEST_NAME = "sources.sha256"
# Fixed forever: the installer's shortcut carries the same id, and Windows matches the two.
APP_USER_MODEL_ID = "Tabletale.App"


def png_name(size):
    return f"tabletale-{size}.png"


def _windows_setter(app_id):
    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)


def set_app_user_model_id(platform=sys.platform, setter=None):
    """Give the process its own taskbar identity on Windows; elsewhere, and on any failure, do nothing."""
    if platform != "win32":
        return
    try:
        (setter or _windows_setter)(APP_USER_MODEL_ID)
    except (OSError, AttributeError):
        pass
