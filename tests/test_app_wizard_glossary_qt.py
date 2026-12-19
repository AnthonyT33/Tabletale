import pytest
from qt_fakes import qt_application
from wizard_fakes import build_wizard

pytest.importorskip("PySide6")


@pytest.fixture(scope="module")
def qt_app():
    return qt_application()


@pytest.fixture
def campaign_panel(qt_app, tmp_path):
    from app.wizard_window import WizardDialog
    rig = build_wizard(tmp_path, "one", "campaign")
    dialog = WizardDialog(rig.vm)
    dialog.show()
    dialog.timer.stop()
    panel = dialog.campaign
    panel.render(rig.vm.tick())
    qt_app.processEvents()
    yield rig.vm, panel
    dialog.close()


def test_the_names_box_is_a_labelled_multi_line_box_with_a_hint_and_never_shows_the_default(
        campaign_panel):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLabel, QPlainTextEdit

    from app.messages import MESSAGES
    from core.campaign import DEFAULT_GLOSSARY
    vm, panel = campaign_panel
    box = panel.glossary
    assert isinstance(box, QPlainTextEdit)

    labels = panel.findChildren(QLabel)
    named = [label for label in labels if label.text() == MESSAGES["campaign_glossary_label"]]
    assert len(named) == 1
    assert named[0].buddy() is box
    hints = [label for label in labels if label.text() == MESSAGES["campaign_glossary_hint"]]
    assert len(hints) == 1
    assert hints[0].isVisible() is True
    assert box.accessibleDescription() == MESSAGES["campaign_glossary_hint"]

    shown = [label.text() for label in labels] + [box.toPlainText(), box.placeholderText()]
    for text in shown:
        assert DEFAULT_GLOSSARY not in text
        for word in ("roll20", "prompt", "whisper"):
            assert word not in text.casefold()

    box.setFocus()
    QTest.keyClicks(box, "Zhaan")
    QTest.keyClick(box, Qt.Key.Key_Return)
    QTest.keyClicks(box, "Waterdeep")
    state = vm.tick()
    assert state.glossary == "Zhaan\nWaterdeep"
    assert state.step == "campaign"

    QTest.keyClick(box, Qt.Key.Key_Tab)
    assert "\t" not in box.toPlainText()


def test_rendering_leaves_the_typed_text_and_caret_alone_but_shows_text_set_in_the_view_model(
        campaign_panel):
    from PySide6.QtTest import QTest
    vm, panel = campaign_panel
    box = panel.glossary
    box.setFocus()
    QTest.keyClicks(box, "Zhaan")
    panel.render(vm.tick())
    QTest.keyClicks(box, ", Strahd")
    assert vm.tick().glossary == "Zhaan, Strahd"
    assert box.toPlainText() == "Zhaan, Strahd"

    vm.set_glossary("Ireena")
    panel.render(vm.tick())
    assert box.toPlainText() == "Ireena"
