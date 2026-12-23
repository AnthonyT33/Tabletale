"""The setup wizard dialog: a thin PySide6 view over WizardViewModel."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QProgressBar, QPushButton, QVBoxLayout)

from app.paths import APP_NAME
from app.theme_qt import apply_min_size, set_role, set_spacing
from app.wizard_audio_panel import AudioPanel
from app.wizard_campaign_panel import CampaignPanel

TICK_MS = 100


class WizardDialog(QDialog):
    def __init__(self, vm):
        super().__init__()
        self.vm = vm
        self._links = None
        self._shown_modal = None
        self._token_cleared = False
        self._offer_shown = False
        self.setWindowTitle(f"{APP_NAME} setup")

        self.position = QLabel()
        self.title = QLabel()
        self.body = QLabel()
        self.body.setWordWrap(True)
        self.link_box = QVBoxLayout()
        self.folder = QLineEdit()
        self.folder.setReadOnly(True)
        self.choose = QPushButton("Choose folder…")
        self.choose.clicked.connect(self._choose_folder)
        self.folder_row = QHBoxLayout()
        self.folder_row.addWidget(self.folder, 1)
        self.folder_row.addWidget(self.choose)
        self.token = QLineEdit()
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.check = QPushButton("Check")
        self.check.clicked.connect(lambda: self.vm.verify(self.token.text()))
        self.token_row = QHBoxLayout()
        self.token_row.addWidget(self.token, 1)
        self.token_row.addWidget(self.check)
        self.token_line = QLabel()
        self.token_line.setWordWrap(True)
        self.download = QPushButton()
        self.download.clicked.connect(self.vm.start_download)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.download_line = QLabel()
        self.download_line.setWordWrap(True)
        self.hardware = QLabel()
        self.hardware.setWordWrap(True)
        self._build_install_widgets()
        self._build_offer_widgets()
        self.audio, self.campaign = AudioPanel(vm), CampaignPanel(vm)
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.back = QPushButton("Back")
        self.back.clicked.connect(self.vm.go_back)
        self.next = QPushButton()
        self.next.clicked.connect(self.vm.go_next)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.back)
        buttons.addWidget(self.next)

        layout = QVBoxLayout(self)
        layout.addWidget(self.position)
        layout.addWidget(self.title)
        layout.addWidget(self.body)
        layout.addLayout(self.link_box)
        layout.addLayout(self.folder_row)
        layout.addWidget(self.hardware)
        for widget in (self.install_plan, self.install, self.install_line):
            layout.addWidget(widget)
        layout.addLayout(self.offer_row)
        layout.addLayout(self.token_row)
        layout.addWidget(self.token_line)
        layout.addWidget(self.download)
        layout.addWidget(self.progress)
        layout.addWidget(self.download_line)
        layout.addWidget(self.audio)
        layout.addWidget(self.campaign)
        layout.addWidget(self.notice)
        layout.addLayout(buttons)
        self._apply_theme(layout)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(TICK_MS)
        self._tick()
        apply_min_size(self, "wizard", wrap=True)

    def _apply_theme(self, layout):
        set_spacing(layout, "xl", "compact")
        for widget, role in ((self.position, "caption"), (self.title, "title"), (self.notice, "notice"),
                             (self.next, "primary")):
            set_role(widget, role)

    def _build_install_widgets(self):
        self.install_plan = QLabel()
        self.install_plan.setWordWrap(True)
        self.install = QPushButton()
        self.install.clicked.connect(self.vm.start_install)
        self.install_line = QLabel()
        self.install_line.setWordWrap(True)

    def _build_offer_widgets(self):
        self.env_offer = QLabel()
        self.env_offer.setWordWrap(True)
        self.env_offer.setTextFormat(Qt.TextFormat.PlainText)
        self.use_env = QPushButton("Use it")
        self.use_env.setAutoDefault(False)
        self.use_env.setDefault(False)
        self.use_env.clicked.connect(self.vm.use_env_token)
        width = max(self.use_env.sizeHint().width(), self.check.sizeHint().width())
        self.use_env.setMinimumWidth(width)
        self.check.setMinimumWidth(width)
        self.offer_row = QHBoxLayout()
        self.offer_row.addWidget(self.env_offer, 1)
        self.offer_row.addWidget(self.use_env)

    def _render_offer(self, state):
        shown = state.step == "verify_download" and bool(state.env_offer)
        self.env_offer.setVisible(shown)
        self.use_env.setVisible(shown)
        self.env_offer.setText(state.env_offer)
        self.use_env.setEnabled(state.use_env_enabled)
        self.use_env.setAccessibleDescription(state.env_offer)
        withdrawn = self._offer_shown and not shown
        self._offer_shown = shown
        return withdrawn

    def done(self, result):
        # The dialog outlives its modal loop, and a later tick would apply a finished job's result.
        self.timer.stop()
        self.vm.close()
        super().done(result)

    def _choose_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Choose a folder", self.folder.text())
        if path:
            self.vm.choose_folder(path)

    def _rebuild_links(self, links):
        while self.link_box.count():
            self.link_box.takeAt(0).widget().deleteLater()
        for i, (label, _url) in enumerate(links):
            button = QPushButton(label)
            button.clicked.connect(lambda _checked=False, i=i: self.vm.open_link(i))
            self.link_box.addWidget(button)

    def _tick(self):
        state = self.vm.tick()
        if state.finished:
            self.accept()
            return
        self.position.setText(state.position)
        self.title.setText(state.title)
        self.body.setText(state.body)
        if state.links != self._links:
            self._links = state.links
            self._rebuild_links(state.links)
        on_folder_page = state.step == "data_folder"
        self.folder.setVisible(on_folder_page)
        self.choose.setVisible(on_folder_page)
        self.folder.setText(state.folder)
        self.hardware.setText("\n".join(state.hardware_lines))
        on_token_page = state.step == "verify_download"
        for widget in (self.token, self.check, self.token_line, self.download, self.download_line):
            widget.setVisible(on_token_page)
        on_install_page = state.step == "install"
        for widget in (self.install_plan, self.install, self.install_line):
            widget.setVisible(on_install_page)
        self.install_plan.setText(state.install_plan)
        self.install.setEnabled(state.install_enabled)
        self.install.setText(state.install_label)
        self.install_line.setText(state.install_line)
        self.audio.setVisible(state.step == "audio")
        self.audio.render(state)
        self.campaign.setVisible(state.step == "campaign")
        self.campaign.render(state)
        self.progress.setVisible(state.progress is not None)
        self.progress.setRange(0, 0 if state.progress_busy else 100)
        self.progress.setValue(state.progress or 0)
        offer_withdrawn = self._render_offer(state)
        self.token.setEnabled(state.check_enabled)
        self.check.setEnabled(state.check_enabled)
        if offer_withdrawn and state.check_enabled:
            self.token.setFocus()
        self.token_line.setText(state.token_line)
        self.download.setEnabled(state.download_enabled)
        self.download.setText(state.download_label)
        self.download_line.setText(state.download_line)
        if state.token_ok and not self._token_cleared:
            self.token.clear()
        self._token_cleared = state.token_ok
        self.notice.setText(state.notice)
        self.notice.setVisible(bool(state.notice))
        self.back.setEnabled(state.back_enabled)
        self.next.setEnabled(state.next_enabled)
        self.next.setText(state.next_label)
        if state.modal != self._shown_modal:
            self._shown_modal = state.modal
            if state.modal == "onedrive":
                self._ask_onedrive(state.modal_text)

    def _ask_onedrive(self, text):
        box = QMessageBox(self)
        box.setText(text)
        keep = box.addButton("Keep this folder anyway", QMessageBox.ButtonRole.DestructiveRole)
        other = box.addButton("Choose another folder", QMessageBox.ButtonRole.AcceptRole)
        box.setEscapeButton(other)
        box.exec()
        self.vm.answer_onedrive(box.clickedButton() is keep)
