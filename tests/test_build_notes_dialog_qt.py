"""The Build notes dialog: what it offers, what it saves before starting, and that nothing starts by accident."""
import hashlib
import json
from datetime import datetime
from types import SimpleNamespace

import pytest
from ai_pass_helpers import snapshot
from build_notes_fakes import SESSION, NotesHarness, make_ai_root, write_game_master, write_party
from local_ai_fakes import LARGE, model_path
from memory_fakes import FIRST_SESSION_BLOCK, paste
from qt_fakes import qt_application

pytest.importorskip("PySide6")

OTHER = "Someone not in this list"
BOTH = ("large_gpu", "small_gpu")
THREE = {"Anthony": "Ra", "Jordan": "Dungeon Master", "Nolan": "Randy"}
NO_TITLE = {"Anthony": "Ra", "Nolan": "Randy"}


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


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def write_sample(campaign, person):
    from core.voice_sample import SAMPLE_AUDIO, SAMPLE_INFO
    (campaign / SAMPLE_AUDIO).write_bytes(b"audio")
    info = {"person": person, "sha256": hashlib.sha256(b"audio").hexdigest()}
    (campaign / SAMPLE_INFO).write_text(json.dumps(info), encoding="utf-8")


@pytest.fixture
def shown(qt_app):
    dialogs = []

    def show(vm):
        from app.notes_dialog import NotesDialog
        dialog = NotesDialog(vm)
        dialogs.append(dialog)
        dialog.show()
        dialog.activateWindow()
        qt_app.processEvents()
        return dialog

    yield show
    for dialog in dialogs:
        dialog.close()


@pytest.fixture
def open_dialog(tmp_path, shown):
    def make(party=THREE, *, downloaded=BOTH, sample=None, saved=False, arrange=None):
        from app.notes_vm import NotesViewModel
        campaign = tmp_path / "Camp"
        session = campaign / "sessions" / SESSION
        session.mkdir(parents=True)
        write_party(campaign, party)
        if sample is not None:
            write_sample(campaign, sample)
        if saved is not False:
            write_game_master(campaign, saved)
        ai_root, files = make_ai_root(tmp_path, *downloaded)
        app_dir = tmp_path / "app"
        app_dir.mkdir()
        (app_dir / "config.toml").write_text('[session]\nmy_name = "Anthony"\n', encoding="utf-8")
        rig = SimpleNamespace(campaign=campaign, session=session, ai_root=ai_root, files=files, starts=[])
        if arrange is not None:
            arrange(rig)

        def on_start(session_dir, model_class):
            stored = campaign / "game_master.json"
            rig.starts.append((session_dir, model_class,
                               json.loads(stored.read_text(encoding="utf-8")) if stored.is_file() else None))
            return True

        rig.before = snapshot(campaign)
        rig.dialog = shown(NotesViewModel(session, on_start, app_dir=app_dir, ai_root=ai_root,
                                          catalogue=files.catalogue))
        return rig

    return make


def combo(dialog):
    from PySide6.QtWidgets import QComboBox
    (box,) = dialog.findChildren(QComboBox)
    return box


def items(dialog):
    box = combo(dialog)
    return [box.itemText(i) for i in range(box.count())]


def labels(dialog):
    from PySide6.QtWidgets import QLabel
    return [label for label in dialog.findChildren(QLabel) if label.isVisibleTo(dialog) and label.text()]


def texts(dialog):
    return [label.text() for label in labels(dialog)]


def radios(dialog):
    from PySide6.QtWidgets import QRadioButton
    return [r for r in dialog.findChildren(QRadioButton) if r.isVisibleTo(dialog)]


def buttons(dialog):
    from PySide6.QtWidgets import QPushButton
    return {b.text(): b for b in dialog.findChildren(QPushButton) if b.isVisibleTo(dialog)}


def start(dialog):
    return buttons(dialog)[message("build_notes_start")]


def close_button(dialog):
    return buttons(dialog)[message("local_ai_close")]


def press(dialog, key):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    QTest.keyClick(dialog.focusWidget(), getattr(__import__("PySide6.QtCore").QtCore.Qt.Key, f"Key_{key}"))
    QApplication.processEvents()


@pytest.mark.parametrize("party, sample, saved, listed, selected", [
    pytest.param(THREE, "Brittany", False, ["Anthony", "Jordan", "Nolan", "Brittany", OTHER], "Brittany",
                 id="sample-person-added-and-suggested"),
    pytest.param(THREE, None, False, ["Anthony", "Jordan", "Nolan", OTHER], "Jordan", id="the-title-row"),
    pytest.param(THREE, None, None, ["Anthony", "Jordan", "Nolan", OTHER], OTHER, id="saved-not-in-the-list"),
    pytest.param(THREE, None, "Nolan", ["Anthony", "Jordan", "Nolan", OTHER], "Nolan", id="saved-name"),
    pytest.param(NO_TITLE, None, False, ["Anthony", "Nolan", OTHER], None, id="no-suggestion"),
])
def test_the_dialog_lists_the_players_with_the_suggestion_chosen_or_waits_for_a_choice(
        open_dialog, party, sample, saved, listed, selected):
    rig = open_dialog(party, sample=sample, saved=saved)
    dialog = rig.dialog

    assert dialog.windowTitle() == message("build_notes_title", session=SESSION)
    assert items(dialog) == listed
    assert message("build_notes_no_players") not in texts(dialog)
    if selected is None:
        assert combo(dialog).currentIndex() == -1
        assert combo(dialog).placeholderText() == message("build_notes_gm_choose")
        assert start(dialog).isEnabled() is False
        press(dialog, "Down")
        assert combo(dialog).currentText() == "Anthony"
    else:
        assert combo(dialog).currentText() == selected
    assert start(dialog).isEnabled() is True


def closed_face_ink(box):
    """The painted text of a closed drop-down, as {x: [y, ...]} for the pixels unlike its background."""
    from PySide6.QtWidgets import QStyle, QStyleOptionComboBox
    option = QStyleOptionComboBox()
    box.initStyleOption(option)
    field = box.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, option,
                                       QStyle.SubControl.SC_ComboBoxEditField, box)
    image = box.grab().toImage()
    background = image.pixelColor(field.topLeft()).lightness()
    columns = {}
    for x in range(field.left(), field.right() + 1):
        ys = [y for y in range(field.top(), field.bottom() + 1)
              if abs(image.pixelColor(x, y).lightness() - background) > 80]
        if ys:
            columns[x] = ys
    return field, columns


def test_a_long_name_ends_in_an_ellipsis_when_closed_and_is_whole_in_the_open_list(open_dialog, qt_app):
    # all capitals with a crossbar: wherever a hard cut lands, ink reaches mid-height, unlike the dots of "…"
    name = "H" * 50
    rig = open_dialog({name: "Dungeon Master", "Nolan": "Randy"})
    box = combo(rig.dialog)
    assert box.currentText() == name
    assert rig.dialog.width() == 600

    field, ink = closed_face_ink(box)

    assert box.fontMetrics().horizontalAdvance(name) > field.width()
    first, last = min(ink), max(ink)
    cap_top, baseline = min(ink[first]), max(ink[first])
    tail = range(last - box.fontMetrics().horizontalAdvance("…") // 2, last + 1)
    assert min(y for x in tail for y in ink.get(x, ())) > cap_top + 0.6 * (baseline - cap_top)

    box.showPopup()
    qt_app.processEvents()
    assert box.view().viewport().width() >= box.view().fontMetrics().horizontalAdvance(name)
    box.hidePopup()


def save_from_a_paste(rig):
    from core.memory_ingest import ingest_paste
    ingest_paste(rig.campaign, rig.session, paste(FIRST_SESSION_BLOCK), {"Jordan": ""}, datetime(2026, 12, 19))


def large_model_file(rig):
    path = model_path(rig.ai_root, LARGE)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(rig.files.data[LARGE])


@pytest.mark.parametrize("downloaded, arrange, shown_key", [
    pytest.param((), None, "build_notes_no_model", id="nothing-downloaded"),
    pytest.param((), large_model_file, "build_notes_no_model", id="a-model-without-an-engine"),
    pytest.param(BOTH, save_from_a_paste, "build_notes_already_saved", id="already-saved"),
    pytest.param((), save_from_a_paste, "build_notes_already_saved", id="already-saved-and-no-model"),
])
def test_with_no_model_or_saved_notes_the_dialog_only_says_so_and_writes_nothing(
        open_dialog, downloaded, arrange, shown_key):
    rig = open_dialog(downloaded=downloaded, arrange=arrange)

    assert texts(rig.dialog) == [message(shown_key)]
    assert list(buttons(rig.dialog)) == [message("local_ai_close")]
    assert close_button(rig.dialog).isDefault() is True
    press(rig.dialog, "Return")
    assert rig.dialog.isVisible() is False
    assert rig.starts == [] and snapshot(rig.campaign) == rig.before


@pytest.mark.parametrize("downloaded, offered, pick_small, started", [
    pytest.param(BOTH, True, False, "large", id="both-keep-the-default"),
    pytest.param(BOTH, True, True, "small", id="both-pick-small"),
    pytest.param(("large_gpu",), False, False, "large", id="large-only"),
    pytest.param(("small_cpu",), False, False, "small", id="small-only-on-the-processor"),
])
def test_two_downloaded_models_are_offered_with_the_large_one_chosen_and_one_is_used_as_it_is(
        open_dialog, downloaded, offered, pick_small, started):
    rig = open_dialog(downloaded=downloaded)
    choices = radios(rig.dialog)
    if offered:
        assert [r.text() for r in choices] == [message("ai_opt_large_gpu"), message("ai_opt_small_gpu")]
        assert [r.isChecked() for r in choices] == [True, False]
        assert message("build_notes_model_label") in texts(rig.dialog)
    else:
        assert choices == []
        assert message("build_notes_model_label") not in texts(rig.dialog)
    if pick_small:
        choices[1].click()

    start(rig.dialog).click()

    assert [(session, model) for session, model, _ in rig.starts] == [(rig.session, started)]


def block_the_choice_file(rig):
    (rig.campaign / "game_master.json").mkdir()


@pytest.mark.parametrize("key_presses, blocked, saved", [
    pytest.param([], False, {"version": 1, "name": "Jordan"}, id="a-name"),
    pytest.param(["Down", "Down"], False, {"version": 1, "name": None}, id="someone-not-listed"),
    pytest.param([], True, None, id="the-save-fails"),
])
def test_the_choice_is_saved_before_the_start_and_a_failed_save_starts_nothing(
        open_dialog, key_presses, blocked, saved):
    rig = open_dialog(arrange=block_the_choice_file if blocked else None)
    for key in key_presses:
        press(rig.dialog, key)

    start(rig.dialog).click()

    if blocked:
        assert rig.starts == []
        assert rig.dialog.isVisible() is True
        assert message("build_notes_choice_not_saved") in texts(rig.dialog)
        combo(rig.dialog).setFocus()
        press(rig.dialog, "Up")
        assert message("build_notes_choice_not_saved") not in texts(rig.dialog)
    else:
        assert [stored for _, _, stored in rig.starts] == [saved]
        assert rig.dialog.isVisible() is False


def test_an_empty_party_is_pointed_out_and_an_unreadable_campaign_file_opens_no_dialog(
        open_dialog, tmp_path):
    rig = open_dialog({})
    assert message("build_notes_no_players") in texts(rig.dialog)
    assert items(rig.dialog) == [OTHER]
    assert start(rig.dialog).isEnabled() is False

    h = NotesDialogHarness(tmp_path / "broken")
    (h.campaign / "campaign.toml").write_text("[party", encoding="utf-8")
    h.pick("S1")

    assert h.vm.open_notes() is None
    assert h.tick().status == ("Couldn't read this campaign's settings. Open Setup and choose \"Add a campaign\" "
                               "with the same name to save them again.")
    assert not (h.campaign / "game_master.json").exists()


class NotesDialogHarness(NotesHarness):
    """`NotesHarness` with the real dialog view-model, over a downloaded model and a campaign with players."""

    def __init__(self, tmp_path, **kwargs):
        super().__init__(tmp_path, **kwargs)
        write_party(self.campaign, THREE)
        self.ai_root, self.ai_files = make_ai_root(tmp_path, *BOTH)
        self.app_dir.mkdir()
        (self.app_dir / "config.toml").write_text('[session]\nmy_name = "Anthony"\n', encoding="utf-8")

    def make_notes(self, session_dir, on_start):
        from app.notes_vm import NotesViewModel
        return NotesViewModel(session_dir, on_start, app_dir=self.app_dir, ai_root=self.ai_root,
                              catalogue=self.ai_files.catalogue)


@pytest.mark.parametrize("meanwhile", ["recording", "another-job"])
def test_start_after_a_recording_or_another_job_began_launches_nothing_and_says_so_in_the_dialog(
        tmp_path, shown, meanwhile):
    h = NotesDialogHarness(tmp_path)
    h.pick("S1")
    dialog = shown(h.vm.open_notes())
    if meanwhile == "recording":
        h.recording = True
    else:
        h.run("S3")
    launched = len(h.popen.calls)

    start(dialog).click()

    assert len(h.popen.calls) == launched == (0 if meanwhile == "recording" else 1)
    assert dialog.isVisible() is True
    assert message("build_notes_not_started") in texts(dialog)


def wheel_down(widget):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication
    centre = QPointF(widget.rect().center())
    QApplication.sendEvent(widget, QWheelEvent(
        centre, QPointF(widget.mapToGlobal(centre.toPoint())), QPoint(0, 0), QPoint(0, -120),
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))


@pytest.mark.parametrize("leave_by", ["escape", "close-button"])
def test_the_dialog_is_plain_wrapped_text_keyboard_reachable_and_never_starts_by_accident(open_dialog, leave_by):
    from PySide6.QtCore import Qt
    rig = open_dialog({"<b>x</b>": "Ra", "Jordan": "Dungeon Master", "Nolan": "Randy"})
    dialog = rig.dialog
    assert len(labels(dialog)) >= 5
    for label in labels(dialog):
        assert label.textFormat() == Qt.TextFormat.PlainText and label.wordWrap() is True, label.text()
    assert items(dialog)[0] == "<b>x</b>"

    box = combo(dialog)
    assert dialog.focusWidget() is box
    for key, expected in (("Up", "<b>x</b>"), ("Down", "Jordan"), ("Down", "Nolan"), ("Down", OTHER)):
        press(dialog, key)
        assert box.currentText() == expected
    wheel_down(box)
    press(dialog, "Up")
    wheel_down(box)
    assert box.currentText() == "Nolan"
    press(dialog, "Return")
    press(dialog, "Enter")

    large, small = radios(dialog)
    press(dialog, "Tab")
    assert dialog.focusWidget() is large
    press(dialog, "Down")
    assert dialog.focusWidget() is small and small.isChecked()
    press(dialog, "Return")
    press(dialog, "Tab")
    assert dialog.focusWidget() is start(dialog)
    press(dialog, "Tab")
    assert dialog.focusWidget() is close_button(dialog)
    assert rig.starts == [] and dialog.isVisible() is True

    if leave_by == "escape":
        press(dialog, "Escape")
    else:
        close_button(dialog).click()

    assert dialog.isVisible() is False
    assert rig.starts == [] and snapshot(rig.campaign) == rig.before
