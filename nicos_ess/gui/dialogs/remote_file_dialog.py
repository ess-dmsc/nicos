import os
import time

from nicos.clients.gui.utils import loadUi
from nicos.guisupport.qt import (
    QAbstractItemView,
    QAbstractTableModel,
    QAction,
    QCursor,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QRegularExpression,
    QRegularExpressionValidator,
    Qt,
    QVBoxLayout,
    pyqtSignal,
    pyqtSlot,
)
from nicos.utils import findResource
from nicos_ess.gui.utils import get_ess_icon, get_icon

USER_SCRIPT = 0
INSTRUMENT_SCRIPT = 1
FOLDER_ICON = get_icon("folder_open-24px.svg")
FILE_ICON = get_ess_icon("document-24px.svg")


class FilenameDialog(QDialog):
    def __init__(self, title, label_text, post_label_text="", text=""):
        super().__init__()
        self.setWindowTitle(title)
        self.layout = QVBoxLayout()

        label = QLabel(label_text)
        post_label = QLabel(post_label_text)
        self.txt_name = QLineEdit()
        self.txt_name.setText(text)

        # Limit what chars are acceptable in a folder/filename
        self.txt_name.setValidator(
            QRegularExpressionValidator(QRegularExpression(r"[A-Za-z0-9_-]+"), self)
        )
        self.txt_name.textChanged.connect(self.on_name_changed)

        hlayout = QHBoxLayout()
        hlayout.addWidget(label)
        hlayout.addWidget(self.txt_name)
        if post_label_text:
            hlayout.addWidget(post_label)

        self.button_box = QDialogButtonBox()
        self.button_box.addButton(QDialogButtonBox.StandardButton.Cancel)
        self.btn_ok = self.button_box.addButton(QDialogButtonBox.StandardButton.Ok)
        self.btn_ok.setEnabled(False)
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)

        self.layout.addItem(hlayout)
        self.layout.addWidget(self.button_box)
        self.setLayout(self.layout)

    def on_name_changed(self, name):
        self.btn_ok.setEnabled(name.strip() != "")


class FileTableModel(QAbstractTableModel):
    data_updated = pyqtSignal()

    def __init__(self, headers):
        super().__init__()
        self._headers = headers
        self._table_data = []

    def headerData(self, section, orientation, role):
        if (
            role == Qt.ItemDataRole.DisplayRole
            and orientation == Qt.Orientation.Horizontal
        ):
            return self._headers[section]

    def columnCount(self, index):
        return len(self._headers)

    def rowCount(self, index):
        return len(self._table_data)

    def _emit_update(self):
        self.layoutChanged.emit()
        self.data_updated.emit()

    def sort(self, column, order):
        if column == 0 and order == Qt.SortOrder.DescendingOrder:
            self._table_data.sort(key=lambda x: x[0])
        elif column == 0 and order == Qt.SortOrder.AscendingOrder:
            self._table_data.sort(key=lambda x: x[0], reverse=True)
        elif column == 1 and order == Qt.SortOrder.DescendingOrder:
            self._table_data.sort(key=lambda x: x[2])
        elif column == 1 and order == Qt.SortOrder.AscendingOrder:
            self._table_data.sort(key=lambda x: x[2], reverse=True)
        self._emit_update()

    def data(self, index, role):
        row, column = index.row(), index.column()
        if role == Qt.ItemDataRole.DisplayRole or role == Qt.ItemDataRole.EditRole:
            return self._table_data[row][column]

        if role == Qt.ItemDataRole.DecorationRole and column == 0:
            # All table data is stored as strings
            if self._table_data[row][3]:
                return FOLDER_ICON
            return FILE_ICON

    def get_row(self, row_index):
        if 0 <= row_index < len(self._table_data):
            return self._table_data[row_index]
        return None

    def set_data(self, data):
        self._table_data = data
        self._emit_update()


class RelativePathTracker:
    def __init__(self):
        self._path = []
        self._indexes = []

    def push(self, directory, index):
        self._path.append(directory)
        self._indexes.append(index)

    def pop(self):
        return self._path.pop(), self._indexes.pop()

    def path(self):
        return os.path.join(*self._path) if self._path else ""


class RemoteFileDialog(QDialog):
    @classmethod
    def get_file(cls, parent, client, directory="", save=False, admin=False, name=None):
        dialog = cls(parent, client, directory, save, admin, name)
        if dialog.exec() == 1:
            return dialog.get_selected_file(), dialog.is_inst_script
        return None, False

    def __init__(self, parent, client, directory, save, admin, name):
        QDialog.__init__(self, parent)
        loadUi(self, findResource("nicos_ess/gui/dialogs/remote_file_dialog.ui"))

        self.client = client
        self.save = save
        self.admin = admin
        self.is_inst_script = False
        self.rel_path_tracker = RelativePathTracker()

        # We store the raw modification time but don't show it.
        # When we sort on modification time we use the raw value
        # which is in seconds since 1970.
        self.table_model = FileTableModel(
            ["Name", "Modified", "Raw modified", "is_dir"]
        )

        self.file_table.setModel(self.table_model)
        self.file_table.verticalHeader().setVisible(False)
        self.file_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        self.file_table.horizontalHeader().setSectionResizeMode(
            1,
            QHeaderView.ResizeMode.ResizeToContents,
        )
        self.file_table.setColumnHidden(2, True)
        self.file_table.setColumnHidden(3, True)
        self.file_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.file_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.file_table.setShowGrid(False)
        self.file_table.setSortingEnabled(True)
        self.file_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

        self.btn_ok.setDefault(True)

        self.file_table.selectionModel().selectionChanged.connect(
            self.on_selection_changed
        )

        # Limit what chars are acceptable in a file name
        self.txt_filename.setValidator(
            QRegularExpressionValidator(QRegularExpression(r"[A-Za-z0-9._=+-]+"), self)
        )

        self.file_table.doubleClicked.connect(self.on_file_double_clicked)

        if self.save:
            self.setWindowTitle("Save Script File As")
            self.btn_ok.setText("Save")
            self.btn_ok.setEnabled(False)
            self.txt_filename.textChanged.connect(self.on_filename_changed)
            self.lbl_info.setText("Save file on the NICOS server")
            if name is not None:
                self.txt_filename.setText(name.strip())
        else:
            self.setWindowTitle("Open Script File")
            self.txt_filename.hide()
            self.lbl_name.hide()
            self.btn_new_folder.hide()

        if self.save or not self.admin:
            self.lbl_script_type.hide()
            self.combo_script_type.hide()

        self.combo_script_type.currentIndexChanged.connect(
            self.on_combo_script_type_changed
        )

        self._update_files_list()
        self._update_path_controls()
        self.file_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.file_table.customContextMenuRequested.connect(self._show_context_menu)
        policy = self.txt_path.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.txt_path.setSizePolicy(policy)

    def _show_context_menu(self, point):
        if self.is_inst_script:
            # Disallow deleting and renaming the commands file.
            return

        row = self.file_table.indexAt(point).row()
        if row < 0:
            return

        rename_action = QAction("Rename...", self)
        rename_action.triggered.connect(lambda: self.rename_item(row))

        delete_action = QAction("Delete", self)
        delete_action.triggered.connect(lambda: self.delete_item(row))
        delete_action.setIcon(get_ess_icon("delete-24px.svg"))

        menu = QMenu()
        menu.addAction(rename_action)
        menu.addAction(delete_action)
        menu.exec(QCursor.pos())

    def delete_item(self, row):
        row = self.table_model.get_row(row)
        base_path = self.rel_path_tracker.path()
        path = os.path.join(base_path, row[0])

        if row[3]:
            # Deleting folder so warn
            reply = QMessageBox.question(
                self,
                "Warning",
                "Deleting a folder will delete all the contents. Are you sure?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.No:
                return

            self.call_eval(
                f"session.experiment.delete_user_script_directory('{path}')",
                None,
            )
        else:
            self.call_eval(
                f"session.experiment.delete_user_script_file('{path}')",
                None,
            )
        self._update_files_list(base_path)

    def rename_item(self, row):
        row = self.table_model.get_row(row)
        base_path = self.rel_path_tracker.path()
        old = os.path.join(base_path, row[0])

        if row[3]:
            dialog = FilenameDialog("Rename Folder", "Enter new name:", text=row[0])
        else:
            dialog = FilenameDialog(
                "Rename Script", "Enter new name:", ".py", row[0].removesuffix(".py")
            )

        if dialog.exec():
            new_name = dialog.txt_name.text()
            new_name += ".py" if not row[3] else ""
            new = os.path.join(base_path, new_name)

            if self.client.eval(
                f"session.experiment.user_script_file_exists('{new}')", None
            ):
                QMessageBox.warning(
                    self,
                    "Already exists",
                    "The entered name is already in use, so cannot rename selected item",
                )
                return

            self.call_eval(
                f"session.experiment.rename_user_script_file('{old}', '{new}')", None
            )

            self._update_files_list(base_path)

    def _update_files_list(self, directory=""):
        if self.is_inst_script:
            files_info, directories = self.call_eval(
                "session.experiment.list_commands_directory()", (None, None)
            )
        else:
            files_info, directories = self.call_eval(
                f"session.experiment.list_user_scripts_directory('{directory}')",
                (None, None),
            )

        if files_info is None:
            raise RuntimeError("Could not retrieve files from NICOS server")

        directories.sort()
        files_info.sort(key=lambda x: x[0])
        self.filenames = {x[0] for x in files_info}

        raw_data = [
            (
                name,
                "",
                "",
                True,
            )
            for name in directories
        ]

        for name, modified in files_info:
            raw_data.append(
                (
                    name,
                    time.ctime(modified),
                    int(modified),
                    False,
                )
            )

        self.file_table.clearSelection()
        self.table_model.set_data(raw_data)

    def on_selection_changed(self, current, _previous):
        if len(current.indexes()) == 0:
            return
        # Only one row can be selected at a time.
        current_row = current.indexes()[0].row()
        row = self.table_model.get_row(current_row)
        if row and not row[3]:
            self.txt_filename.setText(row[0])

    def on_filename_changed(self, name):
        self.btn_ok.setEnabled(name.strip() != "")

    @pyqtSlot()
    def on_btn_new_folder_pressed(self):
        dialog = FilenameDialog("Enter Folder Name", "Enter folder name:")
        if dialog.exec():
            rel_path = self.rel_path_tracker.path()
            path = os.path.join(rel_path, dialog.txt_name.text())
            self.call_eval(
                f"session.experiment.create_user_script_directory('{path}')", None
            )
            self._update_files_list(rel_path)

    @pyqtSlot()
    def on_btn_ok_pressed(self):
        if self.save:
            filename = self.txt_filename.text().strip()

            if filename in self.filenames:
                message = (
                    f'A file named "{filename}" already exists.\n'
                    "Do you want to replace it?"
                )
                buttons = QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                rc = QMessageBox.question(self, "Replace File?", message, buttons)
                if rc == QMessageBox.StandardButton.No:
                    return
            self.accept()

        if not self.file_table.selectionModel().selectedRows():
            # Ignore "open" if nothing selected
            return

        row = self.file_table.selectionModel().selectedRows()[0]
        row_data = self.table_model.get_row(row.row())

        # Clicking 'open' on a folder should open the folder.
        if row_data[3]:
            self.rel_path_tracker.push(row_data[0], row.row())
            self._update_files_list(self.rel_path_tracker.path())
            self._update_path_controls()
            return

        self.txt_filename.setText(row_data[0])
        self.accept()

    @pyqtSlot()
    def on_btn_cancel_pressed(self):
        self.reject()

    def _get_sanitised_filename(self):
        rel_path = self.rel_path_tracker.path()
        filename = os.path.join(rel_path, self.txt_filename.text().strip())
        if not filename.endswith(".py"):
            filename += ".py"
        return filename

    def get_selected_file(self):
        return self._get_sanitised_filename()

    def on_combo_script_type_changed(self, i):
        self.is_inst_script = i != USER_SCRIPT
        self._update_files_list()

    def on_file_double_clicked(self, index):
        is_dir = self.table_model.data(
            self.table_model.index(index.row(), 3),
            Qt.ItemDataRole.DisplayRole,
        )
        filename = self.table_model.data(
            self.table_model.index(index.row(), 0),
            Qt.ItemDataRole.DisplayRole,
        )

        if is_dir:
            self.rel_path_tracker.push(filename, index.row())
            self._update_files_list(self.rel_path_tracker.path())
            self._update_path_controls()
        else:
            self.txt_filename.setText(filename)
            self.on_btn_ok_pressed()

    def _update_path_controls(self):
        path = self.rel_path_tracker.path()
        if path:
            self.txt_path.setVisible(True)
            self.lbl_path.setVisible(True)
            self.btn_up.setVisible(True)
            self.txt_path.setText(path)
        else:
            self.txt_path.setVisible(False)
            self.lbl_path.setVisible(False)
            self.btn_up.setVisible(False)

    @pyqtSlot()
    def on_btn_up_pressed(self):
        _, index = self.rel_path_tracker.pop()
        self._update_files_list(self.rel_path_tracker.path())
        self._update_path_controls()
        # When going up the stack highlight the route
        index = index if index < self.table_model.rowCount(0) else 0
        first_entry = self.table_model.index(index, 0)
        self.file_table.setCurrentIndex(first_entry)

    def call_eval(self, command, default=None):
        try:
            return self.client.eval(
                command,
                default,
            )
        except Exception as err:
            QMessageBox.warning(self, "Error", f"{err}")
            return default
