"""The "Process a session" panel: a thin PySide6 view over ProcessViewModel."""
import time

from math import ceil

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFontMetricsF
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QProgressBar, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from app.encyclopedia_panel import make_label
from app.handoff_dialog import HandoffDialog
from app.import_dialog import ImportDialog
from app.messages import MESSAGES, TRACK_NAMES
from app.naming_dialog import NamingDialog
from app.notes_dialog import NotesDialog
from app.process_marks import LOGICAL, mark_icons
from app.process_vm import BAR_FULL
from app.reclaim_dialog import ReclaimDialog
from app.resplit_dialog import ResplitDialog
from app.share_dialog import ShareDialog
from app.theme_qt import set_role, set_spacing
from app.viewer_dialog import TranscriptDialog

TICK_MS = 100
PLAYERS_PADDING = 28  # the box's padding, border and text margin
BAR_TITLES = {"mic": TRACK_NAMES["mic"].capitalize(), "game": TRACK_NAMES["table"].capitalize(),
              "speakers": "Who is speaking"}


class ProcessPanel(QWidget):
    notes_saved = Signal()

    def __init__(self, vm):
        super().__init__()
        self.vm = vm
        self._notes_saved = 0
        self._shown_sessions = None
        self._icons = mark_icons()
        self.filter_box = QCheckBox()
        self.filter_box.clicked.connect(self.vm.set_unprocessed_only)
        self.sessions = QComboBox()
        self.sessions.setIconSize(QSize(LOGICAL, LOGICAL))
        self.sessions.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.sessions.setMinimumContentsLength(16)
        self.sessions.activated.connect(self._pick)
        self.process = QPushButton()
        self.process.clicked.connect(self._start_process)
        self.resplit_button = QPushButton(MESSAGES["resplit_button"])
        self.resplit_button.clicked.connect(self._open_resplit)
        self.import_button = QPushButton(MESSAGES["import_button"])
        self.import_button.clicked.connect(self._open_import)
        self.naming_button = QPushButton(MESSAGES["naming_button"])
        self.naming_button.clicked.connect(self._open_naming)
        self.view_button = QPushButton(MESSAGES["viewer_button"])
        self.view_button.clicked.connect(self._open_viewer)
        self.handoff_button = QPushButton(MESSAGES["handoff_button"])
        self.handoff_button.clicked.connect(self._open_handoff)
        self.cancel = QPushButton("Cancel")
        self.cancel.clicked.connect(lambda: self.vm.cancel(time.monotonic()))
        self.bars = {}
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        buttons = QHBoxLayout()
        for button in (self.naming_button, self.view_button, self.handoff_button, self.cancel):
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        set_spacing(layout, gap="sm")
        title = QLabel("Process a session")
        set_role(title, "heading")
        heading = QHBoxLayout()
        heading.setContentsMargins(0, 0, 0, 0)
        set_spacing(heading, gap="sm")
        heading.addWidget(title, 1)
        heading.addWidget(self.filter_box, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(heading)
        layout.addLayout(self._make_picker_row())
        QWidget.setTabOrder(self.sessions, self.chime_box)
        start_row = QHBoxLayout()
        start_row.setContentsMargins(0, 0, 0, 0)
        set_spacing(start_row, gap="sm")
        start_row.addWidget(self.process, 1)
        start_row.addWidget(self.resplit_button, 0)
        start_row.addWidget(self.import_button, 0)
        layout.addLayout(start_row)
        layout.addLayout(buttons)
        self._add_storage_and_meters(layout)
        self.status_area = self._make_status_area()
        layout.addWidget(self.status_area, 1)
        QWidget.setTabOrder(self.share_button, self.log_button)
        QWidget.setTabOrder(self.players_box, self.status_area)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(TICK_MS)
        self._tick()

    def _make_picker_row(self):
        """The session picker with the done-sound check box at the end of its row."""
        self.chime_box = QCheckBox(MESSAGES["process_done_chime"])
        self.chime_box.setToolTip(MESSAGES["process_done_chime_tip"])
        self.chime_box.setAccessibleDescription(MESSAGES["process_done_chime_tip"])
        self.chime_box.clicked.connect(self.vm.set_done_chime)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        set_spacing(row, gap="sm")
        row.addWidget(self.sessions, 1)
        row.addWidget(self.chime_box, 0, Qt.AlignmentFlag.AlignVCenter)
        self._make_auto_box()
        return row

    def _make_auto_box(self):
        """The process-on-stop check box; it has no parent here because the window places it on its tab strip."""
        self.auto_box = QCheckBox(MESSAGES["auto_process_label"])
        self.auto_box.setToolTip(MESSAGES["auto_process_tip"])
        self.auto_box.setAccessibleDescription(MESSAGES["auto_process_tip"])
        self.auto_box.clicked.connect(self.vm.set_auto_process)

    def _make_status_area(self):
        """The status label in a scroll area that is a Tab stop only while its text overflows."""
        area = QScrollArea()
        area.setObjectName("processStatus")
        area.setWidget(self.status)
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        area.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Ignored)
        self.status.ensurePolished()
        area.setMinimumHeight(ceil(QFontMetricsF(self.status.font()).lineSpacing()))
        area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        area.verticalScrollBar().rangeChanged.connect(
            lambda _low, high: area.setFocusPolicy(Qt.FocusPolicy.TabFocus if high > 0 else Qt.FocusPolicy.NoFocus))
        return area

    def _add_storage_and_meters(self, layout):
        """The storage row, then one row per meter (label then bar) with the players box to their right."""
        self.reclaim_button = QPushButton(MESSAGES["reclaim_button"])
        self.reclaim_button.clicked.connect(self._open_reclaim)
        self.share_button = QPushButton(MESSAGES["share_button"])
        self.share_button.clicked.connect(self._open_share)
        layout.addLayout(self._make_storage_row())
        labels = [QLabel(text) for text in BAR_TITLES.values()]
        for label in labels:
            label.ensurePolished()
        column = max(label.sizeHint().width() for label in labels)
        meters = QVBoxLayout()
        meters.setContentsMargins(0, 0, 0, 0)
        set_spacing(meters, gap="xs")
        for (name, _), label in zip(BAR_TITLES.items(), labels, strict=True):
            label.setMinimumWidth(column)
            self.bars[name] = QProgressBar()
            self.bars[name].setTextVisible(False)
            set_role(self.bars[name], "meter")
            meter = QHBoxLayout()
            meter.setContentsMargins(0, 0, 0, 0)
            set_spacing(meter, gap="sm")
            meter.addWidget(label, 0)
            meter.addWidget(self.bars[name], 1, Qt.AlignmentFlag.AlignVCenter)
            meters.addLayout(meter)
        block = QHBoxLayout()
        block.setContentsMargins(0, 0, 0, 0)
        set_spacing(block, gap="lg")
        block.addLayout(meters, 1)
        block.addLayout(self._make_players_column(), 0)
        group = QVBoxLayout()
        group.setContentsMargins(0, 0, 0, 0)
        set_spacing(group, gap="xs")
        group.addLayout(block)
        group.addLayout(self._make_activity_row(column))
        layout.addLayout(group)

    def _make_players_column(self):
        """The "Players this session" label over its short number box and note."""
        label = make_label("caption", wrap=False)
        label.setText(MESSAGES["session_players_label"])
        note = make_label("caption", wrap=False)
        note.setText(MESSAGES["session_players_note"])
        note.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.players_labels = (label, note)
        self.players_box = QLineEdit()
        self.players_box.setPlaceholderText(MESSAGES["session_players_not_set"])
        self.players_box.setAccessibleName(label.text())
        label.setBuddy(self.players_box)
        self.players_box.ensurePolished()
        widest = max(self.players_box.fontMetrics().horizontalAdvance(text)
                     for text in ("0000", MESSAGES["session_players_not_set"]))
        self.players_box.setFixedWidth(widest + PLAYERS_PADDING)
        self.players_box.editingFinished.connect(self._take_players)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        set_spacing(row, gap="sm")
        row.addWidget(self.players_box, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(note, 0, Qt.AlignmentFlag.AlignVCenter)
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        set_spacing(column, gap="xs")
        column.addWidget(label)
        column.addLayout(row)
        column.addStretch(1)
        return column

    def _take_players(self):
        accepted = self.vm.set_players(self.players_box.text())
        self.players_box.setModified(False)
        return accepted

    def _start_process(self):
        """Take the typed players number first; a session with a number not used yet asks to split again."""
        if not self._take_players():
            self.players_box.setFocus()
            self.players_box.selectAll()
            return
        resplitting = self.vm.open_pending_resplit()
        if resplitting is None:
            self.vm.start()
        else:
            ResplitDialog(resplitting, self).exec()

    def _show_players(self, state):
        """Show the box's state; text being typed is left alone while the box is on."""
        box = self.players_box
        if (not state.players_enabled or not box.isModified()) and box.text() != state.players:
            box.setText(state.players)
        for widget in (box, *self.players_labels):
            widget.setEnabled(state.players_enabled)
        box.setFocusPolicy(Qt.FocusPolicy.StrongFocus if state.players_enabled else Qt.FocusPolicy.NoFocus)
        if box.toolTip() != state.players_tip:
            for widget in (box, *self.players_labels):
                widget.setToolTip(state.players_tip)
            box.setAccessibleDescription(state.players_tip)

    def _make_storage_row(self):
        """Build notes, Free up space, Share and one trailing slot: the campaign size when idle, the run time when busy."""
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        self.campaign_size = make_label("caption")
        self.campaign_size.setAlignment(right)
        self.run_left = make_label("caption")
        self.run_left.setObjectName("processRunLeft")
        self.run_left.setTextFormat(Qt.TextFormat.PlainText)
        self.run_left.setWordWrap(True)
        self.run_left.setAlignment(right)
        self.run_left.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.log_button = QPushButton(MESSAGES["process_log_button"])
        self.log_button.setObjectName("processLog")
        self.log_button.clicked.connect(self.vm.open_log)
        self.log_button.hide()
        self.notes_button = QPushButton(MESSAGES["build_notes_button"])
        self.notes_button.clicked.connect(self._open_notes)
        storage = QHBoxLayout()
        storage.setContentsMargins(0, 0, 0, 0)
        set_spacing(storage, gap="sm")
        storage.addWidget(self.notes_button, 0)
        storage.addWidget(self.reclaim_button, 0)
        storage.addWidget(self.share_button, 0)
        storage.addWidget(self.log_button, 0)
        storage.addWidget(self.campaign_size, 1)
        storage.addWidget(self.run_left, 1)
        storage.addStretch(0)  # keeps the buttons their own width while both captions are hidden
        return storage

    def _make_activity_row(self, column):
        """A busy bar the width of the meter labels, then the step line; both are hidden while no run goes."""
        self.activity = QProgressBar()
        self.activity.setObjectName("processActivity")
        self.activity.setTextVisible(False)
        set_role(self.activity, "meter")
        self.activity.setFixedWidth(column)
        self.activity.setRange(0, BAR_FULL)
        self.activity.hide()
        self.step_line = QLabel("")
        self.step_line.setTextFormat(Qt.TextFormat.PlainText)
        self.step_line.setWordWrap(False)
        self.step_line.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.step_line.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.step_line.hide()
        self.step_detail = self._make_step_detail()
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        set_spacing(row, gap="sm")
        row.addWidget(self.activity, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.step_line, 1)
        row.addWidget(self.step_detail)
        return row

    def _make_step_detail(self):
        """The caption after the step line, as wide as its widest text so the percent never moves."""
        detail = make_label("caption")
        detail.setObjectName("processStepDetail")
        detail.setTextFormat(Qt.TextFormat.PlainText)
        detail.setWordWrap(False)
        detail.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        detail.setContentsMargins(4, 0, 0, 0)
        detail.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        detail.ensurePolished()
        widest = [MESSAGES["process_step_percent_left"].format(percent=100, left=MESSAGES[key].format(minutes=55, hours=12))
                  for key in ("time_left_under_minute", "time_left_minute", "time_left_minutes", "time_left_hour",
                              "time_left_hours")]
        detail.setMinimumWidth(max(detail.fontMetrics().horizontalAdvance(text) for text in widest) + 4 + 2)
        detail.hide()
        return detail

    def _show_alert(self, stalled):
        """The status label's `alert` property exists only while stalled, so ordinary texts keep their place."""
        if stalled == (self.status.property("alert") is True):
            return
        self.status.setProperty("alert", True if stalled else None)
        # unpolish/polish does not refresh the QSS padding of an already polished label (PySide6 6.12.1); a
        # widget-level style forces it, and must be dropped again or it dangles when the app style is replaced.
        self.status.setStyle(self.status.style())
        self.status.setStyle(None)

    def _pick(self, index):
        self.vm.select_session(index)
        self._tick()

    def _tick(self):
        state = self.vm.tick(time.monotonic())
        self._show_sessions(state)
        self.filter_box.blockSignals(True)
        self.filter_box.setText(state.unprocessed_label)
        self.filter_box.setChecked(state.unprocessed_only)
        self.filter_box.blockSignals(False)
        self.filter_box.setEnabled(state.sessions_enabled)
        for box, on in ((self.chime_box, state.done_chime), (self.auto_box, state.auto_process)):
            box.blockSignals(True)
            box.setChecked(on)
            box.blockSignals(False)
        self.sessions.setCurrentIndex(state.selected)
        self.sessions.setEnabled(state.sessions_enabled)
        self.process.setText(state.process_label)
        self.process.setEnabled(state.process_enabled)
        self.resplit_button.setEnabled(state.resplit_enabled)
        self.resplit_button.setToolTip(state.resplit_tip)
        self.import_button.setEnabled(state.import_enabled)
        self.naming_button.setEnabled(state.name_enabled)
        self.view_button.setEnabled(state.view_enabled)
        self.handoff_button.setEnabled(state.handoff_enabled)
        self.reclaim_button.setEnabled(state.reclaim_enabled)
        self.share_button.setEnabled(state.share_enabled)
        self.notes_button.setEnabled(state.notes_enabled)
        self.log_button.setVisible(state.log_shown)
        self.log_button.setToolTip(state.log_tip)
        self.log_button.setAccessibleDescription(state.log_tip)
        self.campaign_size.setText(state.campaign_size)
        self.campaign_size.setVisible(bool(state.campaign_size) and not state.busy and not state.log_shown)
        self.run_left.setText(state.run_left)
        self.run_left.setVisible(state.busy)
        self.cancel.setEnabled(state.cancel_enabled)
        for name, bar in self.bars.items():
            level = state.bars[name]
            bar.setRange(0, 0 if level is None else BAR_FULL)
            bar.setValue(level or 0)
        self.activity.setRange(0, 0 if state.busy else BAR_FULL)
        self.activity.setValue(0)
        self.activity.setVisible(state.busy)
        self.activity.setAccessibleName(state.step)
        self.step_line.setVisible(state.busy)
        self.step_line.setText(state.step)
        self.step_detail.setText(state.step_detail)
        self.step_detail.setVisible(state.busy and bool(state.step_detail))
        self.activity.setAccessibleDescription(state.step_detail)
        self._show_players(state)
        self._show_alert(state.stalled)
        if self.status.text() != state.status:
            self.status.setText(state.status)
            self.status_area.verticalScrollBar().setValue(0)
        if state.notes_saved != self._notes_saved:
            self._notes_saved = state.notes_saved
            self.notes_saved.emit()

    def _show_sessions(self, state):
        """Fill the picker; when only the texts changed, rewrite them in place so an open popup stays open."""
        previous, shown = self._shown_sessions, (list(state.sessions), list(state.marks))
        if shown == previous:
            return
        self._shown_sessions = shown
        self.sessions.blockSignals(True)
        if previous is not None and previous[1] == shown[1]:
            for index, text in enumerate(state.sessions):
                self.sessions.setItemText(index, text)
        else:
            self.sessions.clear()
            for text, mark in zip(state.sessions, state.marks, strict=True):
                self.sessions.addItem(self._icons[mark], text)
        self.sessions.blockSignals(False)

    def _open_reclaim(self):
        reclaiming = self.vm.open_reclaim()
        if reclaiming is not None:
            ReclaimDialog(reclaiming, self).exec()

    def _open_share(self):
        sharing = self.vm.open_share()
        if sharing is not None:
            ShareDialog(sharing, self).exec()

    def _open_resplit(self):
        resplitting = self.vm.open_resplit()
        if resplitting is not None:
            ResplitDialog(resplitting, self).exec()

    def _open_import(self):
        importing = self.vm.open_import()
        if importing is not None:
            ImportDialog(importing, self).exec()

    def _open_notes(self):
        notes = self.vm.open_notes()
        if notes is not None:
            NotesDialog(notes, self).exec()

    def _open_naming(self):
        naming = self.vm.open_naming()
        if naming is not None:
            NamingDialog(naming, self).exec()

    def _open_viewer(self):
        viewer = self.vm.open_viewer()
        if viewer is not None:
            TranscriptDialog(viewer, self).exec()

    def _open_handoff(self):
        handoff = self.vm.open_handoff()
        if handoff is not None:
            HandoffDialog(handoff, self).exec()

    def confirm_close(self):
        """True when the window may close: nothing is processing, or the user chose to stop it."""
        if self.vm.request_close():
            return True
        box = QMessageBox(self)
        box.setText(self.vm.close_question())
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        return self.vm.answer_close(box.exec() == QMessageBox.StandardButton.Yes)
