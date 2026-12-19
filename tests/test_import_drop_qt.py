import pytest
from import_fakes import CHOICE, JOIN_ORDER, NAME_AT_100, ImportHarness
from qt_fakes import qt_application

pytest.importorskip("PySide6")

NOTES = ("notes.txt", 50)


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
def shown(qt_app):
    widgets = []

    def show(widget):
        widgets.append(widget)
        widget.show()
        qt_app.processEvents()
        return widget

    yield show
    for widget in widgets:
        timer = getattr(widget, "timer", None)
        if timer is not None:
            timer.stop()
        widget.close()


def wait_until(condition):
    from PySide6.QtTest import QTest
    for _ in range(150):
        if condition():
            return
        QTest.qWait(20)
    raise AssertionError("the dialog never reached the expected state")


def msg(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


class Picker:
    def __init__(self):
        self.calls = []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return []


@pytest.fixture
def rig(tmp_path, shown):
    from app.import_dialog import ImportDialog
    h = ImportHarness(tmp_path)
    picker = Picker()
    dialog = shown(ImportDialog(h.vm, None, pick_files=picker))
    return h, dialog, picker


def know(h, *entries):
    for name, when in entries:
        h.mtimes[h.path(name)] = when
    return [h.path(name) for name, _ in entries]


def rows(dialog):
    texts = [dialog.files.item(i).text() for i in range(dialog.files.count())]
    return [] if texts == [msg("import_no_files")] else texts


def labelled(dialog, text):
    from PySide6.QtWidgets import QLabel
    found = [label for label in dialog.findChildren(QLabel) if label.text() == text]
    assert len(found) == 1, (text, [label.text() for label in dialog.findChildren(QLabel)])
    return found[0]


class Drag:
    """Synthetic drag events for one dialog; `shift` makes the platform propose a move, as a Shift-drag does."""

    def __init__(self, dialog, *, paths=(), urls=(), text=None, possible="copy-or-move", shift=False):
        from PySide6.QtCore import QMimeData, Qt, QUrl
        self.dialog = dialog
        self.mime = QMimeData()
        if paths or urls:
            self.mime.setUrls([QUrl.fromLocalFile(p) for p in paths] + [QUrl(u) for u in urls])
        if text is not None:
            self.mime.setText(text)
        actions = Qt.DropAction
        self.possible = {"copy-or-move": actions.CopyAction | actions.MoveAction, "move": actions.MoveAction,
                         "copy": actions.CopyAction}[possible]
        self.modifiers = Qt.KeyboardModifier.ShiftModifier if shift else Qt.KeyboardModifier.NoModifier

    def _send(self, event):
        from PySide6.QtWidgets import QApplication
        QApplication.sendEvent(self.dialog, event)
        self.sent = event
        return event

    def enter(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtGui import QDragEnterEvent
        return self._send(QDragEnterEvent(QPoint(20, 20), self.possible, self.mime, Qt.MouseButton.LeftButton,
                                          self.modifiers))

    def move(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtGui import QDragMoveEvent
        self.enter()
        return self._send(QDragMoveEvent(QPoint(20, 20), self.possible, self.mime, Qt.MouseButton.LeftButton,
                                         self.modifiers))

    def _drop_event(self):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QDropEvent
        return QDropEvent(QPointF(20, 20), self.possible, self.mime, Qt.MouseButton.LeftButton, self.modifiers)

    def drop(self):
        """The whole sequence Qt delivers: an enter, then the drop to the widget that accepted the enter."""
        self.enter()
        return self._send(self._drop_event())

    def handler_drop(self):
        """The dialog's drop handler alone, as if Qt had delivered the drop, whatever the enter said."""
        event = self._drop_event()
        self.dialog.dropEvent(event)
        self.sent = event
        return event


def drop_files(h, dialog, *entries):
    """Drops the files and returns the Drag, which owns the mime data the event points at."""
    drag = Drag(dialog, paths=know(h, *entries))
    drag.drop()
    return drag


def test_the_import_dialog_picker_is_asked_with_the_shared_recordings_filter(rig, monkeypatch):
    from app.import_vm import import_filter
    from app.messages import MESSAGES
    monkeypatch.setitem(MESSAGES, "import_filter", "Zzz")
    h, dialog, picker = rig

    dialog.choose.click()

    assert len(picker.calls) == 1
    asked = [*picker.calls[0][0], *picker.calls[0][1].values()]
    assert import_filter() in asked


def test_dropped_files_are_listed_like_chosen_ones_and_a_second_drop_replaces_the_list(rig):
    h, dialog, picker = rig

    drag = drop_files(h, dialog, *CHOICE)

    assert drag.sent.isAccepted() is True
    assert rows(dialog) == JOIN_ORDER
    assert dialog.name.text() == NAME_AT_100
    assert dialog.start.isEnabled() is True
    assert picker.calls == []

    drop_files(h, dialog, ("y.mp3", 400), ("z.mp3", 500))

    assert rows(dialog) == ["y.mp3", "z.mp3"]


@pytest.mark.parametrize("stage", [
    pytest.param("drop", id="a-a-drop-proposing-move-is-accepted-as-copy"),
    pytest.param("enter", id="b-a-drag-enter-proposing-move-is-accepted-as-copy"),
    pytest.param("move", id="c-a-drag-move-proposing-move-is-accepted-as-copy"),
])
def test_a_drag_that_proposes_a_move_is_accepted_only_as_a_copy(rig, stage):
    from PySide6.QtCore import Qt
    h, dialog, _ = rig
    drag = Drag(dialog, paths=know(h, ("a.wav", 10)), shift=True)

    event = getattr(drag, stage)()

    assert event.proposedAction() == Qt.DropAction.MoveAction
    assert event.isAccepted() is True
    assert event.dropAction() == Qt.DropAction.CopyAction


@pytest.mark.parametrize("stage", ["enter", "move", "drop", "handler_drop"])
def test_a_drag_that_offers_nothing_but_a_move_is_refused_and_a_drop_of_it_lists_nothing(rig, stage):
    h, dialog, _ = rig
    drag = Drag(dialog, paths=know(h, ("a.wav", 10)), possible="move")

    event = getattr(drag, stage)()

    assert event.isAccepted() is False
    assert rows(dialog) == []


def test_after_a_drop_proposing_a_move_the_dropped_files_are_still_there_unchanged(rig):
    h, dialog, _ = rig
    paths = know(h, *CHOICE)
    for path in paths:
        h.audio.mkdir(exist_ok=True)
        (h.audio / path.rsplit("/", 1)[-1]).write_bytes(b"recording " + path.encode())

    drag = Drag(dialog, paths=paths, shift=True)
    drag.drop()

    for path in paths:
        assert (h.audio / path.rsplit("/", 1)[-1]).read_bytes() == b"recording " + path.encode()
    wait_until(lambda: rows(dialog) == JOIN_ORDER)


REFUSED_AT_ENTER = [
    pytest.param(dict(text="just some words"), id="a-text-with-no-urls"),
    pytest.param(dict(urls=["https://example.com/x.mp3"]), id="b-a-web-link"),
    pytest.param(dict(paths=["/rec/a.mp3"], urls=["https://example.com/x.mp3"]), id="c-a-file-and-a-web-link"),
]


@pytest.mark.parametrize("kwargs", REFUSED_AT_ENTER)
def test_a_drag_that_is_not_only_local_files_is_refused_at_enter_and_a_drop_of_it_lists_nothing(rig, kwargs):
    h, dialog, _ = rig
    know(h, ("a.mp3", 10))

    entering, dropping = Drag(dialog, **kwargs), Drag(dialog, **kwargs)

    assert entering.enter().isAccepted() is False
    assert dropping.handler_drop().isAccepted() is False

    assert rows(dialog) == []
    assert dialog.notice.isVisible() is False


def test_a_local_file_of_an_unsupported_type_is_accepted_at_enter_so_that_its_drop_can_say_why_not(rig):
    h, dialog, _ = rig

    drag = Drag(dialog, paths=know(h, NOTES))

    assert drag.enter().isAccepted() is True


def test_while_an_import_runs_drags_are_refused_and_a_drop_leaves_the_list_as_it_was(rig):
    h, dialog, _ = rig
    drop_files(h, dialog, *CHOICE)
    wait_until(lambda: rows(dialog) == JOIN_ORDER)
    dialog.start.click()
    wait_until(lambda: len(h.runners) == 1 and h.runner.starts)
    wait_until(lambda: dialog.choose.isEnabled() is False)
    other = know(h, ("y.mp3", 400))
    entering, dropping = Drag(dialog, paths=other), Drag(dialog, paths=other)

    assert entering.enter().isAccepted() is False
    assert dropping.handler_drop().isAccepted() is False

    assert rows(dialog) == JOIN_ORDER


def test_a_dropped_file_of_the_wrong_type_is_named_in_the_notice_and_the_list_stays_as_it_was(rig):
    h, dialog, _ = rig
    drop_files(h, dialog, ("keep.wav", 10))
    assert rows(dialog) == ["keep.wav"]

    drop_files(h, dialog, NOTES)

    assert dialog.notice.isVisible() is True
    assert dialog.notice.text() == msg("import_wrong_type", file="notes.txt", type=".txt")
    assert rows(dialog) == ["keep.wav"]


def test_only_the_dialog_takes_drops_and_the_two_line_edits_refuse_them(rig):
    h, dialog, _ = rig

    assert dialog.acceptDrops() is True
    assert dialog.name.acceptDrops() is False
    assert dialog.start_time.acceptDrops() is False


def test_the_drop_hint_is_shown_and_enabled_when_idle_and_dims_with_choose_files_while_running(rig):
    h, dialog, _ = rig
    hint = labelled(dialog, msg("import_drop_hint"))

    assert hint.isVisible() is True
    assert hint.isEnabled() is True
    assert dialog.choose.isEnabled() is True

    drop_files(h, dialog, *CHOICE)
    wait_until(lambda: rows(dialog) == JOIN_ORDER)
    dialog.start.click()
    wait_until(lambda: dialog.choose.isEnabled() is False)

    assert hint.isEnabled() is False
    assert hint.isVisible() is True
