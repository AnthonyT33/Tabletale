import pytest
from qt_fakes import qt_application
from resplit_fakes import make_resplit_session
from voice_sample_fakes import SampleRig, message, write_sample

pytest.importorskip("PySide6")
pytest.importorskip("soundfile")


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
def make(qt_app, tmp_path):
    from PySide6.QtTest import QTest

    from app.resplit_dialog import ResplitDialog
    from app.resplit_vm import ResplitViewModel
    made = []

    def build(source="import", saved=None):
        session = make_resplit_session(tmp_path, labels=("A", "B"), source=source,
                                       requested={"min": 4, "max": 5, "source": "campaign"})
        rig = SampleRig(session.parent.parent, party=("Jordan",))
        if saved:
            write_sample(rig.campaign, 12, person=saved)
        factory = rig.factory()
        vm = ResplitViewModel(session, lambda folder, count: None, make_sample=factory)
        dialog = ResplitDialog(vm)
        made.append(dialog)
        dialog.show()
        dialog.activateWindow()
        QTest.qWaitForWindowActive(dialog)
        qt_app.processEvents()
        return rig, factory, vm, dialog

    yield build
    for dialog in made:
        dialog.done(0)


def buttons(dialog):
    from PySide6.QtWidgets import QPushButton
    return {b.text(): b for b in dialog.findChildren(QPushButton)}


def sample_button(dialog):
    return buttons(dialog).get(message("voice_sample_button"))


def caption_texts(dialog):
    from PySide6.QtWidgets import QLabel
    return [label.text() for label in dialog.findChildren(QLabel) if label.isVisible()]


def test_an_import_shows_the_sample_button_and_the_status_caption(make):
    rig, _, vm, dialog = make(saved="Jordan")

    assert sample_button(dialog).isVisible() is True
    assert message("voice_sample_saved", person="Jordan") in caption_texts(dialog)


def test_a_live_session_shows_neither_the_sample_button_nor_its_caption(make):
    rig, _, vm, dialog = make(source=None, saved="Jordan")

    button = sample_button(dialog)

    assert button is None or button.isVisible() is False
    assert message("voice_sample_saved", person="Jordan") not in caption_texts(dialog)
    assert message("voice_sample_none") not in caption_texts(dialog)


def test_the_button_opens_the_sample_dialog_on_the_view_model_the_row_handed_out_and_the_caption_then_refreshes(
        make, monkeypatch, qt_app):
    from app.voice_sample_dialog import VoiceSampleDialog
    rig, factory, vm, dialog = make()
    opened = []

    def run_and_save(self):
        opened.append(self)
        self.vm.set_person("Jordan")
        self.vm.choose_file(rig.good)
        self.vm.save()
        return 1
    monkeypatch.setattr(VoiceSampleDialog, "exec", run_and_save)
    assert message("voice_sample_none") in caption_texts(dialog)
    button = sample_button(dialog)
    button.setFocus()
    qt_app.processEvents()

    button.click()
    qt_app.processEvents()

    assert len(opened) == 1 and opened[0].vm is factory.made[0]
    assert factory.folders == [rig.campaign]
    assert message("voice_sample_saved", person="Jordan") in caption_texts(dialog)
    assert message("voice_sample_none") not in caption_texts(dialog)
    assert button.hasFocus() is True
    assert dialog.isVisible() is True


def test_tab_goes_from_the_count_box_to_the_sample_button_then_re_split_then_cancel(make, qt_app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLineEdit
    rig, _, vm, dialog = make()
    dialog.findChild(QLineEdit).setFocus()
    qt_app.processEvents()
    visited = []

    for _ in range(3):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        visited.append(QApplication.focusWidget().text())

    assert visited == [message("voice_sample_button"), message("resplit_start"), "Cancel"]
