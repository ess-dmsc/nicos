"""Minimal NICOS GUI panel showing the current sample and selecting another."""

from nicos.clients.gui.panels import Panel
from nicos.clients.gui.utils import ScriptExecQuestion
from nicos.guisupport.qt import (
    QComboBox,
    QGridLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    Qt,
)


class QuickSamplePanel(Panel):
    """Shows the currently selected sample and lets the user select another.

    Options:

    * ``sample_device`` (default "Sample") -- name of the EssSample device.
    """

    panelName = "Current sample"

    def __init__(self, parent, client, options):
        Panel.__init__(self, parent, client, options)
        self.devname = options.get("sample_device", "Sample")
        self.samples = {}
        self.current_sample_number = None
        self._current_status = "idle"
        self._viewonly = False
        self._build_ui()

        self._samples_key = client.register(self, f"{self.devname}/samples")
        self._number_key = client.register(self, f"{self.devname}/samplenumber")
        client.disconnected.connect(self.on_client_disconnected)
        self._show_sample(None)

    def _build_ui(self):
        title = QLabel("Current sample:", self)
        font = title.font()
        font.setBold(True)
        title.setFont(font)
        self.sample_name = QLabel(self)
        self.sample_name.setFont(font)
        # long names must not widen the column
        self.sample_name.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.sample_name.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )

        self.samples_combo = QComboBox(self)
        self.samples_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.samples_combo.setMinimumContentsLength(4)
        self.samples_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.samples_combo.currentIndexChanged.connect(self._update_buttons)
        self.next_btn = QPushButton("Next", self)
        self.next_btn.setToolTip("Put the next sample in the list in the box")
        self.next_btn.clicked.connect(self.on_next_btn_clicked)
        self.set_btn = QPushButton("Set", self)
        self.set_btn.setToolTip("Make the sample in the box the current one")
        self.set_btn.clicked.connect(self.on_set_btn_clicked)
        self.clear_btn = QPushButton("Clear", self)
        self.clear_btn.setToolTip("Unset the current sample")
        self.clear_btn.clicked.connect(self.on_clear_btn_clicked)

        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 6)
        layout.addWidget(title, 0, 0)
        layout.addWidget(self.sample_name, 0, 1, 1, 4)
        layout.addWidget(self.samples_combo, 1, 0, 1, 2)
        layout.addWidget(self.next_btn, 1, 2)
        layout.addWidget(self.set_btn, 1, 3)
        layout.addWidget(self.clear_btn, 1, 4)
        layout.setColumnStretch(1, 1)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        # smaller buttons than the global ESS style (min-width 75px)
        self.setStyleSheet("QPushButton { min-width: 0px; padding: 2px 8px; }")

    def updateStatus(self, status, exception=False):
        self._current_status = status

    def setViewOnly(self, viewonly):
        self._viewonly = viewonly
        self._update_buttons()

    def _update_buttons(self):
        index = self.samples_combo.currentIndex()
        chosen = self.samples_combo.currentData()
        enabled = not self._viewonly
        self.next_btn.setEnabled(enabled and index + 1 < self.samples_combo.count())
        self.set_btn.setEnabled(
            enabled and chosen is not None and chosen != self.current_sample_number
        )
        self.clear_btn.setEnabled(
            enabled and self.current_sample_number in self.samples
        )

    def on_keyChange(self, key, value, time, expired):
        if key == self._samples_key:
            # keep a pick the user has not applied yet
            pending = self.samples_combo.currentData()
            self._set_samples(value)
            self._show_sample(self.current_sample_number)
            if pending in self.samples:
                self.samples_combo.setCurrentIndex(self.samples_combo.findData(pending))
        elif key == self._number_key:
            self._show_sample(value)

    def on_client_disconnected(self):
        self._set_samples({})
        self._show_sample(None)

    def _set_samples(self, samples):
        self.samples = {n: s for n, s in (samples or {}).items() if "samplename" in s}
        self.samples_combo.clear()
        for number, sample in self.samples.items():
            self.samples_combo.addItem(f"{number} : {sample['samplename']}", number)

    def _show_sample(self, sample_number):
        self.current_sample_number = sample_number
        name = self.samples.get(sample_number, {}).get("samplename")
        self.sample_name.setText(name or "No sample selected")
        self.sample_name.setToolTip(name or "")
        self.samples_combo.setCurrentIndex(self.samples_combo.findData(sample_number))
        self._update_buttons()

    def _exec_command(self, command):
        if self._current_status != "idle":
            result = ScriptExecQuestion().exec()
            if result == QMessageBox.StandardButton.Cancel:
                return
            if result == QMessageBox.StandardButton.Apply:
                self.client.tell("exec", command)
                return
        self.client.run(command)

    def on_set_btn_clicked(self):
        sample_number = self.samples_combo.currentData()
        if sample_number is not None:
            self._exec_command(f"{self.devname}.select({sample_number!r})")

    def on_next_btn_clicked(self):
        self.samples_combo.setCurrentIndex(self.samples_combo.currentIndex() + 1)

    def on_clear_btn_clicked(self):
        dev = self.devname
        self._exec_command(
            f"{dev}.samplenumber = None; {dev}.samplename = ''; {dev}.poll()"
        )
