import pytest
from qt_fakes import qt_application
from wizard_fakes import build_wizard

pytest.importorskip("PySide6")


@pytest.fixture(scope="module")
def qt_app():
    return qt_application()


def main_window(tmp_path):
    from app.viewmodel import RecordingViewModel
    from app.window import RecordingWindow

    def never(campaign_dir):
        raise AssertionError("no session is built while managing campaigns")

    return RecordingWindow(RecordingViewModel(tmp_path / "Data", tmp_path / "settings", never))


def test_the_main_window_is_titled_tabletale(qt_app, tmp_path):
    window = main_window(tmp_path)
    try:
        assert window.windowTitle() == "Tabletale"
    finally:
        window.timer.stop()


def test_the_setup_wizard_dialog_is_titled_tabletale_setup(qt_app, tmp_path):
    from app.wizard_window import WizardDialog
    dialog = WizardDialog(build_wizard(tmp_path, "first_run", step=None).vm)
    assert dialog.windowTitle() == "Tabletale setup"


def test_the_new_campaign_warning_box_is_titled_tabletale(qt_app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QInputDialog, QMessageBox
    shown = []
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *args, **kwargs: ("", True)))
    monkeypatch.setattr(QMessageBox, "warning",
                        staticmethod(lambda parent, title, text, *args, **kwargs: shown.append(title)))
    window = main_window(tmp_path)
    try:
        window.new_campaign.click()
    finally:
        window.timer.stop()
    assert shown == ["Tabletale"]
