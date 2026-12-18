from copy import deepcopy
from uuid import uuid4

from nicos.clients.gui.utils import loadUi
from nicos.guisupport.qt import QListWidgetItem, Qt, QTableWidgetItem
from nicos.utils import findResource
from nicos_ess.gui.panels.panel import PanelBase

# The SciCat id of the sample. It links the data files to the sample, so it is
# kept with the sample but not shown as editable metadata.
SAMPLE_ID = "sample_id"


def _new_sample_id():
    """Return a new id in the format SciCat uses."""
    return str(uuid4())


class SamplePanel(PanelBase):
    def __init__(self, parent, client, options):
        PanelBase.__init__(self, parent, client, options)

        self.applied_samples = []
        self.pending_samples = []
        self._build_ui()
        self.ignore_table_changes = False
        self._on_sample_selected()  # start with nothing selected
        self.initialise_connection_status_listeners()

    def set_sample_data(self, data):
        self.applied_samples = data
        self.pending_samples = deepcopy(self.applied_samples)

    def save_sample_data(self, samples):
        # Setting the samples will trigger an on_keyChange.
        samples_dict = {index: sample for index, sample in enumerate(samples)}
        self.client.run(f"Exp.sample.set_samples({samples_dict})")

    def initialise_connection_status_listeners(self):
        PanelBase.initialise_connection_status_listeners(self)
        self.client.register(self, "sample/samples")

    def on_keyChange(self, key, value, time, expired):
        if key == "sample/samples":
            self.set_sample_data([dict(x) for x in value.values()])
            self.update_list_widget_data()

    def on_client_connected(self):
        PanelBase.on_client_connected(self)
        self.set_sample_data(self.client.eval("session.experiment.get_samples()"))
        self.update_list_widget_data()

    def on_client_disconnected(self):
        self.list.clear()
        PanelBase.on_client_disconnected(self)

    def has_changes(self):
        return self.pending_samples != self.applied_samples

    def _update_reminder_label(self):
        if self.has_changes():
            self.apply_reminder_label.setText(
                "Changes to the samples have not been applied!"
            )
            self.btn_apply_changes.setHidden(False)
            self.btn_discard_changes.setHidden(False)
        else:
            self.apply_reminder_label.setText("")
            self.btn_apply_changes.setHidden(True)
            self.btn_discard_changes.setHidden(True)

    def setViewOnly(self, viewonly):
        self.list.setEnabled(not viewonly)
        self.btn_new.setEnabled(not viewonly)
        if viewonly:
            # deselecting sample disables everything else
            self.list.setCurrentRow(-1)

    def _update_enabled_widgets(self):
        has_selection = bool(self.list.selectedItems())
        self.txt_sample_name.setEnabled(has_selection)
        self.table.setEnabled(has_selection)
        self.btn_duplicate.setEnabled(has_selection)
        self.btn_delete.setEnabled(has_selection)
        self.sample_label.setEnabled(has_selection)
        self.metadata_label.setEnabled(has_selection)

    def update_list_widget_data(self):
        selected_row = self.list.currentRow()
        self.list.clear()
        for i, sample in enumerate(self.pending_samples):
            item = QListWidgetItem(sample.get("samplename"))
            item.setData(Qt.ItemDataRole.UserRole, i)
            self.list.addItem(item)
        self._on_sample_selected()
        self.list.setCurrentRow(selected_row)

    def _populate_table(self, data):
        data = deepcopy(data)

        sample = data.pop("samplename")
        data.pop(SAMPLE_ID, None)
        self.txt_sample_name.setText(str(sample))
        for i, (key, value) in enumerate(data.items()):
            self.table.setItem(i, 0, QTableWidgetItem(str(key)))
            self.table.setItem(i, 1, QTableWidgetItem(str(value)))

    def _on_sample_selected(self):
        self.ignore_table_changes = True
        self.table.clearContents()
        self.txt_sample_name.clear()
        selected_items = self.list.selectedItems()
        if selected_items:
            index = selected_items[0].data(Qt.ItemDataRole.UserRole)
            if index < len(self.pending_samples):
                self._populate_table(self.pending_samples[index])
        self._update_reminder_label()
        self._update_enabled_widgets()
        self.ignore_table_changes = False

    def on_sample_name_changed(self, text):
        name = text.strip()
        if not name:
            return  # an empty name is not saved, the sample keeps its last name
        selected_item = self.list.selectedItems()[0]
        selected_item.setText(name)
        index = selected_item.data(Qt.ItemDataRole.UserRole)
        self.pending_samples[index]["samplename"] = name
        self._update_reminder_label()

    def on_table_item_changed(self, item):
        if self.ignore_table_changes:
            return
        index = self.list.currentItem().data(Qt.ItemDataRole.UserRole)
        old_sample = self.pending_samples[index]
        new_sample = {"samplename": old_sample["samplename"], **self._get_table_data()}
        if SAMPLE_ID in old_sample:
            new_sample[SAMPLE_ID] = old_sample[SAMPLE_ID]
        self.pending_samples[index] = new_sample
        self._update_reminder_label()

    def _new_sample_btn_clicked(self):
        new_sample_index = len(self.pending_samples)
        new_name = "untitled"
        self.pending_samples.append(
            {"samplename": new_name, SAMPLE_ID: _new_sample_id()}
        )

        item = QListWidgetItem(new_name)
        item.setData(Qt.ItemDataRole.UserRole, new_sample_index)
        self.list.addItem(item)
        self.list.setCurrentItem(item)

    def _duplicate_sample_btn_clicked(self):
        sample_to_duplicate = self.list.currentItem()
        index = sample_to_duplicate.data(Qt.ItemDataRole.UserRole)
        name = sample_to_duplicate.text()
        new_sample_index = len(self.pending_samples)

        self.pending_samples.append(deepcopy(self.pending_samples[index]))
        self.pending_samples[~0]["samplename"] = name
        # the copy is a new sample, so it gets its own id
        self.pending_samples[~0][SAMPLE_ID] = _new_sample_id()

        item = QListWidgetItem(name)
        item.setData(Qt.ItemDataRole.UserRole, new_sample_index)
        self.list.addItem(item)
        self.list.setCurrentItem(item)

    def _apply_changes_btn_clicked(self):
        if self._has_duplicate_property_names():
            self.showError("Please make sure no metadata has the same property name.")
            return
        self.save_sample_data(self.pending_samples)

    def _has_duplicate_property_names(self):
        cells = [self.table.item(row, 0) for row in range(self.table.rowCount())]
        names = [cell.text().strip() for cell in cells if cell is not None]
        names = [name for name in names if name]  # empty ones are not saved
        return len(names) != len(set(names))

    def _get_table_data(self):
        table_data = {}
        for row in range(self.table.rowCount()):
            if self.table.item(row, 0) is None:
                continue
            key = self.table.item(row, 0).text().strip()
            val_item = self.table.item(row, 1)
            val = val_item.text().strip() if val_item else ""
            if key:
                table_data[key] = val
        return table_data

    def _discard_changes_btn_clicked(self):
        self.pending_samples = deepcopy(self.applied_samples)
        self.update_list_widget_data()

    def _delete_sample_btn_clicked(self):
        selected_item = self.list.currentItem()
        index = selected_item.data(Qt.ItemDataRole.UserRole)

        del self.pending_samples[index]
        self.update_list_widget_data()
        new_index = max(index - 1, 0)
        self.list.setCurrentRow(new_index)

    def _build_ui(self):
        loadUi(self, findResource("nicos_ess/gui/panels/ui_files/samples.ui"))
        self.table.setColumnWidth(0, 200)
        # todo: add this to the ESS stylesheet instead of inline here?
        self.table.setStyleSheet(
            "QHeaderView:disabled { background-color: #d4d8dc; color: #a0a0a9; }"
        )
        policy = self.btn_apply_changes.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.btn_apply_changes.setSizePolicy(policy)
        self._add_signals()

    def _add_signals(self):
        self.list.itemSelectionChanged.connect(self._on_sample_selected)
        self.btn_new.clicked.connect(self._new_sample_btn_clicked)
        self.btn_duplicate.clicked.connect(self._duplicate_sample_btn_clicked)
        self.btn_delete.clicked.connect(self._delete_sample_btn_clicked)
        self.btn_apply_changes.clicked.connect(self._apply_changes_btn_clicked)
        self.btn_discard_changes.clicked.connect(self._discard_changes_btn_clicked)
        self.txt_sample_name.textEdited.connect(self.on_sample_name_changed)
        self.table.itemChanged.connect(self.on_table_item_changed)
