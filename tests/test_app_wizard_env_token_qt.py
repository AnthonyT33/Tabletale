import pytest
from qt_fakes import qt_application
from wizard_fakes import SERVICE_USER, TOK, build_wizard, settle

pytest.importorskip("PySide6")

TOK_MASK = "hf_…1234"


@pytest.fixture(scope="module")
def qt_app():
    return qt_application()


@pytest.fixture
def make_dialog(qt_app):
    from app.wizard_window import WizardDialog
    dialogs = []

    def make(rig):
        dialog = WizardDialog(rig.vm)
        dialogs.append(dialog)
        dialog.show()
        qt_app.processEvents()
        return dialog

    yield make
    for dialog in dialogs:
        dialog.timer.stop()
        dialog.close()


def settle_dialog(rig):
    from PySide6.QtTest import QTest
    for _ in range(60):
        QTest.qWait(20)
        if not rig.vm.tick().busy:
            break
    else:
        raise AssertionError("the dialog stayed busy")
    QTest.qWait(250)


def test_the_offer_row_shows_the_masked_line_and_use_it_checks_and_saves_the_env_token(
        tmp_path, make_dialog):
    rig = build_wizard(tmp_path, env={"HF_TOKEN": TOK})
    dialog = make_dialog(rig)
    assert dialog.env_offer.isVisible() is True
    assert dialog.env_offer.text() == rig.vm.tick().env_offer
    assert TOK_MASK in dialog.env_offer.text()
    assert "SENTINEL" not in dialog.env_offer.text()
    assert dialog.use_env.text() == "Use it"
    assert dialog.use_env.isVisible() is True
    assert dialog.use_env.isEnabled() is True

    dialog.use_env.click()
    settle_dialog(rig)
    assert rig.hub.calls[0] == ("whoami", TOK)
    assert rig.store.data == {SERVICE_USER: TOK}
    assert dialog.env_offer.isVisible() is False
    assert dialog.use_env.isVisible() is False


@pytest.mark.parametrize("make", [
    pytest.param(lambda p: build_wizard(p, env={}), id="a-verify-page-without-an-env-token"),
    pytest.param(lambda p: build_wizard(p, "one", "welcome", env={"HF_TOKEN": TOK}),
                 id="b-env-token-on-another-page"),
])
def test_the_offer_row_is_hidden_when_there_is_no_offer_to_show(tmp_path, make_dialog, make):
    dialog = make_dialog(make(tmp_path))
    assert dialog.env_offer.isVisible() is False
    assert dialog.use_env.isVisible() is False


def test_enter_in_the_paste_box_never_presses_use_it(tmp_path, make_dialog, qt_app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    rig = build_wizard(tmp_path, env={"HF_TOKEN": TOK})
    dialog = make_dialog(rig)
    assert dialog.use_env.autoDefault() is False
    assert dialog.use_env.isDefault() is False

    dialog.token.setFocus()
    QTest.keyClicks(dialog.token, "hello")
    QTest.keyClick(dialog.token, Qt.Key.Key_Return)
    qt_app.processEvents()
    settle(rig.vm)
    assert TOK not in [call[-1] for call in rig.hub.calls]
