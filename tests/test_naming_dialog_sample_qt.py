import json

import pytest
from naming_fakes import NamingRig, default_speakers, row
from qt_fakes import qt_application
from voice_sample_fakes import HOSTILE, message

pytest.importorskip("PySide6")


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
def opened(qt_app, tmp_path):
    from PySide6.QtTest import QTest

    from app.naming_dialog import NamingDialog
    made = []

    def build(record, name, loaded=None):
        rig = NamingRig(tmp_path / name)
        rows = default_speakers()
        for label, person in (loaded or {}).items():
            rows[label] = row(person, rows[label]["placeholder"], rows[label]["talk_minutes"], None,
                              f"speakers/{label}.flac")
        rig.speakers_path.write_text(json.dumps(rows), encoding="utf-8")
        if record is not None:
            path = rig.work / "diarization.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["voice_sample"] = record
            path.write_text(json.dumps(data), encoding="utf-8")
        vm = rig.vm()
        dialog = NamingDialog(vm)
        made.append(dialog)
        dialog.resize(600, 560)
        dialog.show()
        dialog.activateWindow()
        QTest.qWaitForWindowActive(dialog)
        qt_app.processEvents()
        return vm, dialog

    yield build
    for dialog in made:
        dialog.done(0)


def visible_labels(dialog):
    from PySide6.QtWidgets import QLabel
    return [label for label in dialog.findChildren(QLabel) if label.isVisible()]


MATCHED = {"person": HOSTILE, "outcome": "matched", "label": "SPEAKER_00", "similarity": 0.9}
LOADED = {"SPEAKER_00": HOSTILE}
NO_MATCH = {"person": HOSTILE, "outcome": "no_match", "label": None, "similarity": 0.4}


def test_a_matched_sample_line_shows_stored_text_literally_wraps_and_is_no_alert(opened):
    from PySide6.QtCore import Qt
    vm, dialog = opened(MATCHED, "matched", LOADED)
    text = message("voice_sample_matched", person=HOSTILE, speaker="Speaker 2")

    (line,) = [label for label in visible_labels(dialog) if label.text() == text]

    assert vm.state().sample == text
    assert line.textFormat() == Qt.TextFormat.PlainText
    assert line.wordWrap() is True
    assert line.property("alert") is False


def test_a_no_match_line_is_an_alert(opened):
    vm, dialog = opened(NO_MATCH, "no-match")
    text = message("voice_sample_no_match", person=HOSTILE)

    (line,) = [label for label in visible_labels(dialog) if label.text() == text]

    assert line.property("alert") is True


def test_with_no_record_the_sample_line_is_hidden(opened):
    _, without = opened(None, "none")
    _, with_line = opened(MATCHED, "matched", LOADED)

    assert len(visible_labels(with_line)) == len(visible_labels(without)) + 1
