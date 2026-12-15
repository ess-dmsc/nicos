from copy import deepcopy

from nicos.clients.gui.utils import loadUi
from nicos.guisupport.qt import (
    QComboBox,
    QEvent,
    QHeaderView,
    QListWidgetItem,
    QPalette,
    QStyledItemDelegate,
    Qt,
    QTableWidgetItem,
)
from nicos.utils import findResource
from nicos_ess.gui.panels.panel import PanelBase

UNITS = ["ug", "mg", "g", "kg", "uL", "mL", "L", "g/cm³", "K", "MPa", "T"]
NO_UNIT = "no unit"


class UnitDropdown(QStyledItemDelegate):
    """Shows the unit as plain text; a dropdown only appears while editing."""

    # how the cell looks when not being edited
    def initStyleOption(self, option, index):
        QStyledItemDelegate.initStyleOption(self, option, index)
        option.displayAlignment = Qt.AlignmentFlag.AlignCenter
        if not option.text and index.siblingAtColumn(0).data():
            option.text = NO_UNIT
            option.palette.setColor(QPalette.ColorRole.Text, Qt.GlobalColor.gray)

    # builds the dropdown when editing starts
    def createEditor(self, parent, option, index):
        editor = QComboBox(parent)
        editor.setFrame(False)
        editor.addItems([NO_UNIT, *UNITS])
        return editor

    # writes the picked unit into the cell
    def setModelData(self, editor, model, index):
        unit = editor.currentText()
        model.setData(index, "" if unit == NO_UNIT else unit)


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

    def has_changes(self):
        return self.pending_samples != self.applied_samples

    def _update_unsaved_marks(self):
        # grey italic in the list for samples that are new or changed
        for row in range(self.list.count()):
            item = self.list.item(row)
            sample = self.pending_samples[item.data(Qt.ItemDataRole.UserRole)]
            if sample in self.applied_samples:
                item.setData(Qt.ItemDataRole.FontRole, None)
                item.setData(Qt.ItemDataRole.ForegroundRole, None)
            else:
                font = item.font()
                font.setItalic(True)
                item.setFont(font)
                item.setForeground(Qt.GlobalColor.gray)

    def _update_reminder_label(self):
        self._update_unsaved_marks()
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
        is_selected = has_selection and self.list.hasFocus()
        self.btn_duplicate.setEnabled(is_selected)
        self.btn_delete.setEnabled(is_selected)
        self.sample_label.setEnabled(has_selection)
        self.metadata_label.setEnabled(has_selection)

    def update_list_widget_data(self):
        selected_row = self.list.currentRow()
        self.list.clear()
        for i, sample in enumerate(self.pending_samples):
            item = QListWidgetItem(sample["samplename"])
            item.setData(Qt.ItemDataRole.UserRole, i)
            self.list.addItem(item)
        self._on_sample_selected()
        self.list.setCurrentRow(selected_row)

    def _populate_table(self, sample):
        self.txt_sample_name.setText(sample["samplename"])
        for i, (key, entry) in enumerate(sample["metadata"].items()):
            self.table.setItem(i, 0, QTableWidgetItem(key))
            self.table.setItem(i, 1, QTableWidgetItem(entry["value"]))
            self.table.setItem(i, 2, QTableWidgetItem(entry["unit"]))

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
        sample = self.pending_samples[index]
        sample["metadata"] = self._get_table_data()
        self._update_reminder_label()

    def _add_sample(self, sample):
        self.pending_samples.append(sample)
        item = QListWidgetItem(sample["samplename"])
        item.setData(Qt.ItemDataRole.UserRole, len(self.pending_samples) - 1)
        self.list.addItem(item)
        self.list.setCurrentItem(item)
        self.txt_sample_name.setFocus()  # set focus on editing field to encourage renaming

    def _new_sample_btn_clicked(self):
        name = self.increment_sample_name("untitled")
        self._add_sample({"samplename": name, "metadata": {}})

    def _duplicate_sample_btn_clicked(self):
        index = self.list.currentItem().data(Qt.ItemDataRole.UserRole)
        sample = deepcopy(self.pending_samples[index])
        sample["samplename"] = self.increment_sample_name(sample["samplename"])
        self._add_sample(sample)

    def increment_sample_name(self, name):
        # count up the number at the end until the name is not taken
        base = name.rstrip("0123456789")
        number = int(name[len(base) :] or 0)
        if base == name:
            base += " "
        taken = {sample["samplename"] for sample in self.pending_samples}
        new_name = name
        while new_name in taken:
            number += 1
            new_name = f"{base}{number}"
        return new_name

    def _apply_changes_btn_clicked(self):
        if self._has_duplicate_property_names():
            self.showError("Please make sure no metadata has the same property name.")
            return
        if self._has_duplicate_sample_names():
            self.showError("Please make sure you have unique sample names.")
            return
        self.save_sample_data(self.pending_samples)

    def _has_duplicate_property_names(self):
        cells = [self.table.item(row, 0) for row in range(self.table.rowCount())]
        names = [cell.text().strip() for cell in cells if cell is not None]
        names = [name for name in names if name]  # empty ones are not saved
        return len(names) != len(set(names))

    def _has_duplicate_sample_names(self):
        names = [sample["samplename"] for sample in self.pending_samples]
        return len(names) != len(set(names))

    def _get_table_data(self):
        metadata = {}
        for row in range(self.table.rowCount()):
            if self.table.item(row, 0) is None:
                continue
            key = self.table.item(row, 0).text().strip()
            val_item = self.table.item(row, 1)
            val = val_item.text().strip() if val_item else ""
            unit_item = self.table.item(row, 2)
            unit = unit_item.text() if unit_item else ""
            if key:
                metadata[key] = {"value": val, "unit": unit}
        return metadata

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
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(2, 100)
        self.table.setItemDelegateForColumn(2, UnitDropdown(self.table))
        # todo: add this to the ESS stylesheet instead of inline here?
        self.table.setStyleSheet(
            "QHeaderView:disabled { background-color: #d4d8dc; color: #a0a0a9; }"
        )
        policy = self.btn_apply_changes.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.btn_apply_changes.setSizePolicy(policy)
        # clicking these must not take the focus away from the list
        self.btn_duplicate.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_delete.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.installEventFilter(self)
        self._add_signals()

    def eventFilter(self, obj, event):
        focus_events = (QEvent.Type.FocusIn, QEvent.Type.FocusOut)
        if obj is self.list and event.type() in focus_events:
            self._update_enabled_widgets()
        return PanelBase.eventFilter(self, obj, event)

    def _add_signals(self):
        self.list.itemSelectionChanged.connect(self._on_sample_selected)
        self.btn_new.clicked.connect(self._new_sample_btn_clicked)
        self.btn_duplicate.clicked.connect(self._duplicate_sample_btn_clicked)
        self.btn_delete.clicked.connect(self._delete_sample_btn_clicked)
        self.btn_apply_changes.clicked.connect(self._apply_changes_btn_clicked)
        self.btn_discard_changes.clicked.connect(self._discard_changes_btn_clicked)
        self.txt_sample_name.textEdited.connect(self.on_sample_name_changed)
        self.table.itemChanged.connect(self.on_table_item_changed)
