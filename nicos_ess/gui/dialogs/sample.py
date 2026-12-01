from nicos.clients.gui.utils import loadUi
from nicos.guisupport.qt import (
    QHeaderView,
    QStandardItem,
    QStandardItemModel,
    pyqtSlot,
)
from nicos.utils import findResource
from nicos_ess.gui.dialogs.device_dialog import DeviceDialog


class SampleDialog(DeviceDialog):
    """Dialog to view the current sample and select another one."""

    def __init__(self, control, devname, parent=None):
        DeviceDialog.__init__(self, control, devname, parent)
        loadUi(self, findResource("nicos_ess/gui/panels/ui_files/sample.ui"))

        self.samples = {}
        self.current_sample_number = None

        self.metadata_model = QStandardItemModel(0, 2, self)
        self.metadata_model.setHorizontalHeaderLabels(["Property", "Value"])
        self.metadata_table.setModel(self.metadata_model)
        self.metadata_table.setColumnWidth(0, 150)
        self.metadata_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Interactive
        )

        self._set_samples(self.params.get("samples", {}))
        self._show_sample(self.params.get("samplenumber"))
        self.resize(self.width(), self.sizeHint().height())

    def _set_samples(self, samples):
        self.samples = {n: s for n, s in (samples or {}).items() if "samplename" in s}
        self.samples_combo.clear()
        for number, sample in self.samples.items():
            self.samples_combo.addItem(f"{number} : {sample['samplename']}", number)

    def _show_sample(self, sample_number):
        self.current_sample_number = sample_number
        sample = self.samples.get(sample_number, {})
        self.sampleName.setText(sample.get("samplename", ""))
        self.samples_combo.setCurrentIndex(self.samples_combo.findData(sample_number))

        self.metadata_model.removeRows(0, self.metadata_model.rowCount())
        for key, value in sample.items():
            if key != "samplename":
                self.metadata_model.appendRow(
                    [QStandardItem(str(key)), QStandardItem(str(value))]
                )

        table = self.metadata_table
        empty = self.metadata_model.rowCount() == 0
        table.setMinimumHeight(2 * table.minimumSizeHint().height() if empty else 0)

    @pyqtSlot()
    def on_set_btn_clicked(self):
        sample_number = self.samples_combo.currentData()
        if sample_number is not None:
            self.exec_command(f"{self.devname}.select({sample_number!r})")

    @pyqtSlot()
    def on_clear_sample_btn_clicked(self):
        dev = self.devname
        self.exec_command(
            f"{dev}.samplenumber = None; {dev}.samplename = ''; {dev}.poll()"
        )

    @pyqtSlot()
    def on_close_btn_clicked(self):
        self.close()

    def on_param_changed(self, name, value, timestamp):
        if name == "samples":
            # Keep a sample that the user picked but did not set yet.
            pending = self.samples_combo.currentData()
            self._set_samples(value)
            self._show_sample(self.current_sample_number)
            if pending in self.samples:
                self.samples_combo.setCurrentIndex(self.samples_combo.findData(pending))
        elif name == "samplenumber":
            self._show_sample(value)
