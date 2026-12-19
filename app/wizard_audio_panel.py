"""The audio page's widgets: a thin PySide6 view over the audio fields of the wizard state."""
from PySide6.QtWidgets import QComboBox, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from app.theme_qt import set_role, set_spacing

METER_STEPS = 100


class AudioPanel(QWidget):
    def __init__(self, vm):
        super().__init__()
        self.vm = vm
        self._shown = {}
        self._testing = False
        self.mic = QComboBox()
        self.mic.activated.connect(self.vm.choose_mic)
        self.output = QComboBox()
        self.output.activated.connect(self.vm.choose_output)
        self.test = QPushButton()
        self.test.clicked.connect(self._test_clicked)
        self.mic_meter = self._meter()
        self.table_meter = self._meter()
        self.line = QLabel()
        self.line.setWordWrap(True)
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        set_role(self.notice, "notice")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        set_spacing(layout, gap="compact")
        for label, widget in (("Microphone", self.mic), ("Speakers or headphones", self.output)):
            layout.addWidget(QLabel(label))
            layout.addWidget(widget)
        layout.addWidget(self.test)
        layout.addWidget(QLabel("Your microphone"))
        layout.addWidget(self.mic_meter)
        layout.addWidget(QLabel("Game audio"))
        layout.addWidget(self.table_meter)
        layout.addWidget(self.line)
        layout.addWidget(self.notice)

    @staticmethod
    def _meter():
        meter = QProgressBar()
        meter.setRange(0, METER_STEPS)
        meter.setTextVisible(False)
        set_role(meter, "meter")
        return meter

    def _test_clicked(self):
        if self._testing:
            self.vm.stop_test()
        else:
            self.vm.start_test()

    def _show_options(self, combo, options, index):
        if self._shown.get(combo) != options:
            self._shown[combo] = options
            combo.blockSignals(True)
            combo.clear()
            combo.addItems(options)
            combo.blockSignals(False)
        combo.blockSignals(True)
        combo.setCurrentIndex(index)
        combo.blockSignals(False)

    def render(self, state):
        self._testing = state.testing
        self._show_options(self.mic, state.mic_options, state.mic_index)
        self._show_options(self.output, state.output_options, state.output_index)
        for combo in (self.mic, self.output):
            combo.setEnabled(state.audio_enabled)
        self.test.setEnabled(state.audio_enabled)
        self.test.setText(state.test_label)
        mic_level, table_level = state.meters or (0.0, 0.0)
        self.mic_meter.setValue(round(mic_level * METER_STEPS))
        self.table_meter.setValue(round(table_level * METER_STEPS))
        self.line.setText(state.audio_line)
        self.notice.setText(state.audio_notice)
        self.notice.setVisible(bool(state.audio_notice))
