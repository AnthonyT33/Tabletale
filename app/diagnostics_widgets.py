"""The Copy diagnostics button and its status line: a thin PySide6 view over DiagnosticsViewModel."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from app.encyclopedia_panel import make_label
from app.messages import MESSAGES
from app.theme import SPACING


class DiagnosticsRow(QWidget):
    def __init__(self, vm):
        super().__init__()
        self.vm = vm
        self.button = QPushButton(MESSAGES["diagnostics_button"])
        self.button.setToolTip(MESSAGES["diagnostics_tip"])
        self.button.setAccessibleDescription(MESSAGES["diagnostics_tip"])
        self.button.clicked.connect(self._copy)
        # Shown even while empty, or the button would stretch across the row.
        self.status = make_label()
        self.status.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACING["md"])
        row.addWidget(self.button, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.status, 1, Qt.AlignmentFlag.AlignVCenter)

    def refresh(self):
        """Let the view-model finish a copy that is due, and show where it stands."""
        self._show(self.vm.tick())

    def _copy(self):
        self.vm.copy()
        self._show(self.vm.state())

    def _show(self, state):
        if state.enabled != self.button.isEnabled():
            self._set_enabled(state.enabled)
        if state.status != self.status.text():
            self.status.setText(state.status)

    def _set_enabled(self, enabled):
        """Disabling a focused button makes Qt move focus on, to a control a stray key could change.

        So the status line holds focus meanwhile, and gives it back only if it still has it.
        """
        focused = self.window().focusWidget()
        if not enabled and focused is self.button:
            self.status.setFocus()
        self.button.setEnabled(enabled)
        if enabled and focused is self.status:
            self.button.setFocus()
