"""Minimal NICOS GUI panel showing the current sample and selecting another."""

from nicos.clients.gui.panels import Panel
from nicos.clients.gui.utils import ScriptExecQuestion, loadUi
from nicos.guisupport.qt import QMessageBox, pyqtSlot
from nicos.utils import findResource
from nicos_ess.gui.utils import refresh_widget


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
        loadUi(self, findResource("nicos_ess/gui/panels/ui_files/quick_sample.ui"))

    def updateStatus(self, status, exception=False):
        self._current_status = status

    def setViewOnly(self, viewonly):
        self._viewonly = viewonly
        self._update_buttons()

    @pyqtSlot(int)
    def on_samples_combo_currentIndexChanged(self, index):
        self._update_buttons()

    def _update_buttons(self):
        index = self.samples_combo.currentIndex()
        chosen = self.samples_combo.currentData()
        enabled = not self._viewonly
        self.prev_btn.setEnabled(enabled and index > 0)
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
        sample = self.samples.get(sample_number)
        selected = sample is not None
        self.sample_number.setText(f"#{sample_number}" if selected else "")
        self.sample_number.setVisible(selected)
        name = sample["samplename"] if selected else "No sample selected"
        self.sample_name.setText(name)
        self.sample_name.setToolTip(name if selected else "")
        self.card.setProperty("selected", selected)
        refresh_widget(self.card)
        for label in (self.sample_number, self.sample_name):
            refresh_widget(label)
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

    @pyqtSlot()
    def on_set_btn_clicked(self):
        sample_number = self.samples_combo.currentData()
        if sample_number is not None:
            self._exec_command(f"{self.devname}.select({sample_number!r})")

    @pyqtSlot()
    def on_prev_btn_clicked(self):
        self.samples_combo.setCurrentIndex(self.samples_combo.currentIndex() - 1)

    @pyqtSlot()
    def on_next_btn_clicked(self):
        self.samples_combo.setCurrentIndex(self.samples_combo.currentIndex() + 1)

    @pyqtSlot()
    def on_clear_btn_clicked(self):
        dev = self.devname
        self._exec_command(
            f"{dev}.samplenumber = None; {dev}.samplename = ''; {dev}.poll()"
        )
