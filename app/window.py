"""The recording window: a thin PySide6 view over RecordingViewModel."""
import time
from functools import partial

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QHBoxLayout, QInputDialog, QLabel,
                               QMenuBar, QMessageBox, QProgressBar, QPushButton, QTabWidget, QVBoxLayout,
                               QWidget)

from app.add_entry_dialog import AddEntryDialog
from app.backgrounds_dialog import BackgroundsDialog
from app.details_dialog import DetailsDialog
from app.diagnostics_widgets import DiagnosticsRow
from app.encyclopedia_panel import EncyclopediaPanel
from app.entry_dialog import EntryDialog
from app.facts_dialog import FactsDialog
from app.home_panel import HomePanel
from app.home_vm import record_button
from app.local_ai_dialog import LocalAiDialog
from app.memory_review_dialog import MemoryReviewDialog
from app.memory_review_widgets import waiting
from app.messages import MESSAGES, TRACK_NAMES
from app.notes_widgets import ElidedLabel, NotesGroup
from app.paths import APP_NAME
from app.process_panel import ProcessPanel
from app.setup_menu import MENU_ENTRIES
from app.theme import SPACING
from app.theme_qt import apply_min_size, make_card, set_role, set_spacing
from app.update_dialog import UpdateDialog
from core.session import TRACKS

METER_STEPS = 1000
TICK_MS = 100


def _set_quiet(widget, quiet):
    """Set the `quiet` look (a control that steps back in this state) and restyle only when it changes."""
    if widget.property("quiet") != quiet:
        widget.setProperty("quiet", quiet)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


class RecordingWindow(QWidget):
    def __init__(self, vm, run_setup=None, process_vm=None, encyclopedia_vm=None, home_vm=None, update_vm=None,
                 diagnostics_vm=None, local_ai_vm=None):
        super().__init__()
        self.vm = vm
        self.diagnostics = None if diagnostics_vm is None else DiagnosticsRow(diagnostics_vm)
        self.encyclopedia_vm = encyclopedia_vm
        self.encyclopedia = None
        self.home_vm = home_vm
        self.home = None
        self.update_vm = update_vm
        self.local_ai_vm = local_ai_vm
        self._update_open = False
        self._button = None
        self._run_setup = run_setup
        self._setup_actions = []
        self._setup_note = None
        self._shown_modal = None
        self._mode = "idle"
        self._paused = False
        self._notes_epoch = None
        self.setWindowTitle(APP_NAME)

        self.campaign = QComboBox()
        self.campaign.activated.connect(lambda _: self.vm.select_campaign(self.campaign.currentText()))
        self.new_campaign = QPushButton("New campaign")
        self.new_campaign.clicked.connect(self._new_campaign)
        self.start = QPushButton()
        self.start.clicked.connect(self._start_or_stop)
        self.elapsed = QLabel()
        self.devices = ElidedLabel()
        self.meters = {}
        self.checks = {}
        self._make_notes()
        self.banners = QLabel()
        self.banners.setWordWrap(True)
        set_role(self.banners, "notice")
        set_role(self.start, "primary")
        set_role(self.elapsed, "timer")
        set_role(self.devices, "caption")
        self.devices.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.devices.setVisible(False)

        top = QHBoxLayout()
        top.addWidget(self.campaign, 1)
        top.addWidget(self.new_campaign)
        self._add_record_button(top)
        layout = QVBoxLayout(self)
        set_spacing(layout, "md", "sm")
        if run_setup is not None:
            self._build_setup_menu(layout)
        layout.addLayout(top)
        layout.addWidget(self.banners)
        self._build_tabs(layout, process_vm)

        self._refresh_campaigns()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(TICK_MS)
        self._tick()
        apply_min_size(self, "main")

    def _make_notes(self):
        # A text margin below Qt's 4 px: this card is the tightest place the notes box is shown in.
        self.notes_group = NotesGroup("", MESSAGES["notes_purpose"], document_margin=2)
        self.notes = self.notes_group.box
        self.notes.textChanged.connect(self._notes_edited)
        self.notes.left.connect(lambda: self.vm.flush_notes(time.monotonic()))

    def _add_record_button(self, top):
        self.record = QPushButton()
        self.record.clicked.connect(self._record_clicked)
        set_role(self.record, "record")
        top.addSpacing(SPACING["sm"])
        top.addWidget(self.record)

    def _build_tabs(self, layout, process_vm):
        self.tabs = QTabWidget()
        if self.home_vm is not None:
            self.home_vm.load(self.vm.campaign_dir())
            self.home = HomePanel(self.home_vm, self.diagnostics)
            self.tabs.addTab(self.home, MESSAGES["shell_home_tab"])
        self.tabs.addTab(self._build_process_part(process_vm), MESSAGES["shell_process_tab"])
        if self.encyclopedia_vm is not None:
            self.encyclopedia = EncyclopediaPanel(self.encyclopedia_vm)
            self._connect_memory_dialogs()
            self.tabs.addTab(self.encyclopedia, MESSAGES["shell_campaign_tab"])
        self.tabs.currentChanged.connect(self._tab_changed)
        layout.addWidget(self.tabs, 1)
        self.setTabOrder(self.new_campaign, self.record)
        self.setTabOrder(self.record, self.tabs)
        if self.process_panel is not None:
            self._place_auto_box(self.process_panel.auto_box)

    def _place_auto_box(self, box):
        """Put the box at the right end of the tab strip, where it adds no height, after the tabs in Tab order."""
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, SPACING["xl"], SPACING["xs"])
        row.setSpacing(0)
        row.addWidget(box)
        self.tabs.setCornerWidget(holder, Qt.Corner.TopRightCorner)
        # the tab bar, not the tab widget: after the tab widget Qt can put the box behind every page
        self.setTabOrder(self.tabs.tabBar(), box)

    def _build_process_part(self, process_vm):
        part = self._process_part = QWidget()
        row = QHBoxLayout(part)
        set_spacing(row, ("md", "sm"), "lg")
        card, layout = make_card()
        row.addWidget(card, 1)
        self._add_pause_controls(layout)
        self._add_meter_rows(layout)
        layout.addLayout(self.notes_group.layout, 1)
        self.setTabOrder(self.start, self.notes)
        self._add_process_panel(row, process_vm)
        return part

    def _add_meter_rows(self, layout):
        """One row per track, label then meter, with its check line underneath while it has something to say."""
        labels = [QLabel(TRACK_NAMES[track].capitalize()) for track in TRACKS]
        for label in labels:
            label.ensurePolished()
        column = max(label.sizeHint().width() for label in labels)
        for track, label in zip(TRACKS, labels, strict=True):
            label.setMinimumWidth(column)
            meter = QProgressBar()
            meter.setRange(0, METER_STEPS)
            meter.setTextVisible(False)
            set_role(meter, "meter")
            check = QLabel()
            check.setWordWrap(True)
            check.setVisible(False)
            self.meters[track], self.checks[track] = meter, check
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(SPACING["sm"])
            row.addWidget(label)
            row.addWidget(meter, 1, Qt.AlignmentFlag.AlignVCenter)
            layout.addLayout(row)
            layout.addWidget(check)

    def _add_pause_controls(self, layout):
        """The Pause/Continue toggle beside Start/Stop, and the timer with the device names or the paused note."""
        self.pause_button = QPushButton()
        self.pause_button.clicked.connect(self._pause_or_continue)
        set_role(self.pause_button, "primary")
        self.pause_button.setVisible(False)
        self.pause_note = QLabel()
        self.pause_note.setWordWrap(True)
        self.pause_note.setTextFormat(Qt.TextFormat.PlainText)
        self.pause_note.setVisible(False)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(SPACING["sm"])
        buttons.addWidget(self.pause_button, 1)
        buttons.addWidget(self.start, 1)
        layout.addLayout(buttons)
        timing = QHBoxLayout()
        timing.setContentsMargins(0, 0, 0, 0)
        timing.setSpacing(SPACING["md"])
        timing.addWidget(self.elapsed)
        timing.addWidget(self.devices, 1)
        timing.addWidget(self.pause_note, 1)
        layout.addLayout(timing)
        self.setTabOrder(self.pause_button, self.start)

    def _campaign_shown(self):
        return self.encyclopedia is not None and self.tabs.currentWidget() is self.encyclopedia

    def _home_shown(self):
        return self.home is not None and self.tabs.currentWidget() is self.home

    def _tab_changed(self, _index):
        if self._campaign_shown():
            self.encyclopedia_vm.load(self.vm.campaign_dir())
            self.encyclopedia.refresh()
        elif self._home_shown():
            self.home_vm.load(self.vm.campaign_dir())
            self.home.refresh()
        self._apply_quiet()

    def _apply_quiet(self):
        """What depends on the tab on show: the record button's plain look and the process-on-stop box."""
        on_process = self.tabs.currentWidget() is self._process_part
        _set_quiet(self.record, not self._button.starts or on_process)
        if self.process_panel is not None:
            self.process_panel.auto_box.setVisible(on_process)

    def _connect_memory_dialogs(self):
        panel, vm = self.encyclopedia, self.encyclopedia_vm
        for requested, open_vm, dialog_class, came_from in (
                (panel.review_requested, vm.open_review, MemoryReviewDialog, panel.review),
                (panel.add_entry_requested, vm.open_add_entry, AddEntryDialog, panel.add_entry),
                (panel.backgrounds_requested, vm.open_backgrounds, BackgroundsDialog, panel.backgrounds),
                (panel.facts_requested, vm.open_facts, FactsDialog, panel.edit_facts),
                (panel.details_requested, vm.open_details, DetailsDialog, panel.edit_details),
                (panel.rename_requested, vm.open_rename, EntryDialog, panel.rename_entry)):
            requested.connect(partial(self._run_memory_dialog, open_vm, dialog_class, came_from))

    def _run_memory_dialog(self, open_vm, dialog_class, came_from):
        """Run a dialog over the campaign memory, then show the Campaign tab what it changed."""
        with waiting():
            vm = open_vm()
            dialog = None if vm is None else dialog_class(vm, self)
        if dialog is None:
            return
        dialog.exec()
        dialog.deleteLater()
        self._tab_changed(self.tabs.currentIndex())
        added = getattr(vm, "added_id", None)
        if added is not None:
            self.encyclopedia_vm.show_entry(added)
            self.encyclopedia.refresh()
        # a delete hides the button that opened the dialog, and the list too when nothing is left
        panel = self.encyclopedia
        next((w for w in (came_from, panel.entries, panel.add_entry) if w.isVisible()), came_from).setFocus()

    def _record_clicked(self):
        self.tabs.setCurrentWidget(self._process_part)
        if self._mode != "recording":
            self.vm.request_start(time.monotonic())

    def _add_process_panel(self, row, process_vm):
        self.process_panel = ProcessPanel(process_vm) if process_vm is not None else None
        if self.process_panel is not None:
            card, layout = make_card()
            layout.addWidget(self.process_panel, 1)
            # a finished notes run changed what the Campaign and Home tabs show, so the one on show reloads
            self.process_panel.notes_saved.connect(lambda: self._tab_changed(self.tabs.currentIndex()))
            row.addWidget(card, 1)

    def _build_setup_menu(self, layout):
        bar = QMenuBar()
        layout.setMenuBar(bar)
        menu = bar.addMenu(MESSAGES["setup_menu"])
        self._setup_note = menu.addAction("")
        self._setup_note.setEnabled(False)
        self._setup_note.setVisible(False)
        for label, mode, step in MENU_ENTRIES:
            action = QAction(label, self)
            action.triggered.connect(lambda _=False, m=mode, s=step: self._setup(m, s))
            menu.addAction(action)
            self._setup_actions.append(action)
            if mode == "all":
                menu.addSeparator()
        if self.local_ai_vm is not None and self.local_ai_vm.available():
            self._add_local_ai_entry(menu)
        if self.update_vm is not None and self.update_vm.available():
            self._add_update_entries(menu)

    def _add_local_ai_entry(self, menu):
        menu.addSeparator()
        entry = QAction(MESSAGES["local_ai_menu"], self)
        entry.triggered.connect(lambda _=False: self._open_local_ai())
        menu.addAction(entry)
        self._setup_actions.append(entry)

    def _open_local_ai(self):
        if self.local_ai_vm.open(self.vm.setup_allowed()):
            LocalAiDialog(self.local_ai_vm, self).exec()

    def _add_update_entries(self, menu):
        """Check for updates, then the switch for the check made at startup."""
        menu.setObjectName("setupMenu")  # the theme widens this menu's left gutter for the switch's box
        menu.addSeparator()
        check = QAction(MESSAGES["update_menu_check"], self)
        check.triggered.connect(lambda _=False: self._check_for_updates())
        startup = QAction(MESSAGES["update_menu_startup"], self)
        startup.setCheckable(True)
        startup.setChecked(self.update_vm.startup_check_on())
        startup.triggered.connect(lambda on: self._set_startup_check(startup, on))
        menu.addActions([check, startup])
        self._setup_actions += [check, startup]

    def _check_for_updates(self):
        if self.update_vm.check_now(self.vm.setup_allowed()):
            self._open_update_dialog()

    def _set_startup_check(self, action, on):
        problem = self.update_vm.set_startup_check(on)
        if problem:
            action.setChecked(not on)
            QMessageBox.warning(self, APP_NAME, problem)

    def _setup(self, mode, step):
        try:
            self._run_setup(mode, step)
        finally:
            self._refresh_campaigns()

    def _refresh_campaigns(self):
        self.campaign.clear()
        self.campaign.addItems(self.vm.campaigns())
        if self.vm.selected is not None:
            self.campaign.setCurrentText(self.vm.selected)
        else:
            self.campaign.setCurrentIndex(-1)

    def _new_campaign(self):
        name, ok = QInputDialog.getText(self, "New campaign", "Campaign name:")
        if not ok:
            return
        problem = self.vm.create_campaign(name)
        if problem:
            QMessageBox.warning(self, APP_NAME, problem)
        self._refresh_campaigns()

    def _start_or_stop(self):
        now = time.monotonic()
        if self._mode == "recording":
            self.vm.request_stop(now)
        else:
            self.vm.request_start(now)

    def _pause_or_continue(self):
        now = time.monotonic()
        if self._paused:
            self.vm.request_unpause(now)
        else:
            self.vm.request_pause(now)

    def _notes_edited(self):
        self.vm.edit_notes(self._notes_epoch, self.notes.toPlainText(), time.monotonic())

    def _tick(self):
        now = time.monotonic()
        state = self.vm.tick(now)
        started = self._mode != "recording" and state.mode == "recording"
        self._mode = state.mode
        self._paused = state.paused
        self._button = record_button(state)
        self.record.setText(self._button.label)
        self.record.setEnabled(self._button.enabled)
        if started:
            self.tabs.setCurrentWidget(self._process_part)
        self._apply_quiet()
        self.start.setText(state.start_label)
        self.start.setEnabled(state.start_enabled)
        self.pause_button.setText(state.pause_label)
        self.pause_button.setEnabled(state.pause_enabled)
        self.pause_button.setVisible(bool(state.pause_label))
        self.pause_note.setText(state.pause_note)
        self.pause_note.setVisible(bool(state.pause_note))
        _set_quiet(self.start, state.paused)
        _set_quiet(self.pause_button, not state.paused)
        _set_quiet(self.elapsed, state.paused)
        self.campaign.setEnabled(state.campaign_enabled)
        self.new_campaign.setEnabled(state.campaign_enabled)
        for action in self._setup_actions:
            action.setEnabled(state.setup_enabled)
        if self._setup_note is not None:
            self._setup_note.setText(state.setup_note)
            self._setup_note.setVisible(bool(state.setup_note))
        self.elapsed.setText(state.elapsed)
        self._show_devices(state)
        for track in TRACKS:
            self.meters[track].setValue(round(state.meters[track] * METER_STEPS))
            self.checks[track].setText(state.checks[track] or "")
            self.checks[track].setVisible(bool(state.checks[track]))
        self.banners.setText("\n\n".join(state.banners))
        self.banners.setVisible(bool(state.banners))
        if state.notes_epoch != self._notes_epoch:
            self._notes_epoch = state.notes_epoch
            self.notes.blockSignals(True)
            self.notes.setPlainText(state.notes)
            self.notes.blockSignals(False)
        self.notes_group.title.setText(state.notes_title)
        self.notes_group.show_status(state.notes_status)
        self.notes.setEnabled(state.notes_enabled)
        if self._campaign_shown() and self.encyclopedia_vm.sync(self.vm.campaign_dir()):
            self.encyclopedia.refresh()
        if self._home_shown() and self.home_vm.sync(self.vm.campaign_dir()):
            self.home.refresh()
        if self.diagnostics is not None:
            self.diagnostics.refresh()
        if state.play_alarm:
            QApplication.beep()
        if state.modal != self._shown_modal:
            self._shown_modal = state.modal
            if state.modal is not None:
                self._ask(state)
        self._update_tick()

    def _show_devices(self, state):
        """One device to a line beside the timer; the paused note takes their place."""
        names = "" if state.paused else "\n".join(state.devices.split(" · ", 1))
        self.devices.setText(names)
        self.devices.setVisible(bool(names))

    def _update_tick(self):
        """Open the update prompt when the view-model has one due and nothing else is open, then close on a handover."""
        if self.update_vm is None or self._update_open:
            return
        if getattr(self.update_vm.state(), "close_app", False):
            self._close_for_update()
            return
        dialogs = (w for w in QApplication.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
        due = self.update_vm.tick(self.vm.setup_allowed() and next(dialogs, None) is None)
        if due is not None:
            self._open_update_dialog()

    def _open_update_dialog(self):
        self._update_open = True
        try:
            UpdateDialog(self.update_vm, self).exec()
        finally:
            self._update_open = False
        if getattr(self.update_vm.state(), "close_app", False):
            self._close_for_update()

    def _close_for_update(self):
        self._update_open = True
        self.close()

    def _ask(self, state):
        now = time.monotonic()
        box = QMessageBox(self)
        box.setText(state.modal_text)
        if state.modal == "resume":
            resume = box.addButton("Resume recording", QMessageBox.ButtonRole.AcceptRole)
            finish = box.addButton("It's finished", QMessageBox.ButtonRole.DestructiveRole)
            later = box.addButton("Not now", QMessageBox.ButtonRole.RejectRole)
            box.setEscapeButton(later)
            box.exec()
            clicked = box.clickedButton()
            choice = "resume" if clicked is resume else "finish" if clicked is finish else "later"
            self.vm.answer_resume(choice, now)
        elif state.modal in ("close_confirm", "notes_close_confirm"):
            box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if state.modal == "notes_close_confirm":
                box.setTextFormat(Qt.TextFormat.PlainText)
                box.setDefaultButton(QMessageBox.StandardButton.No)
                box.setEscapeButton(QMessageBox.StandardButton.No)
            yes = box.exec() == QMessageBox.StandardButton.Yes
            self._shown_modal = None  # the same question can be asked again before the next tick
            if self.vm.answer_close(yes, now):
                self.close()

    def closeEvent(self, event):
        if self.process_panel is not None and not self.process_panel.confirm_close():
            event.ignore()
        elif self.vm.request_close(time.monotonic()):
            event.accept()
        else:
            event.ignore()
