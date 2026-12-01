from nicos.clients.gui.utils import dialogFromUi
from nicos.guisupport.qt import (
    QCursor,
    QDialog,
    QGroupBox,
    QMenu,
    QMessageBox,
    QSizePolicy,
    Qt,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from nicos.guisupport.typedvalue import (
    ComboWidget,
    DeviceParamEdit,
)
from nicos.utils import findResource
from nicos_ess.gui.panels.utils import (
    attach_status_resources,
)


class ParametersTable(QWidget):
    """Shows the parameters of a device in a device dialog.

    The table has no parent, because a dialog puts it into its layout only in
    expert mode or when the user asks for it. A child widget outside the layout
    would paint over the dialog.
    """

    def __init__(self, control, devname):
        QWidget.__init__(self)
        attach_status_resources(self)

        self.control = control
        self.client = control.client
        self.devname = devname

        self.paramItems = {}
        self.param_info = {}
        self.param_values = {}

        layout = QVBoxLayout()
        group_box = QGroupBox("Parameters")
        sublayout = QVBoxLayout()

        self.tree_widget = QTreeWidget()
        self.tree_widget.setColumnCount(2)
        self.tree_widget.setHeaderLabels(["Name", "Value"])
        self.tree_widget.setRootIsDecorated(False)
        self.tree_widget.itemClicked.connect(self.edit_param)
        self.tree_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree_widget.customContextMenuRequested.connect(self.on_context_menu)

        sublayout.addWidget(self.tree_widget)
        group_box.setLayout(sublayout)
        layout.addWidget(group_box)

        self.setLayout(layout)
        self.setSizePolicy(
            QSizePolicy.Policy.MinimumExpanding,
            QSizePolicy.Policy.MinimumExpanding,
        )

    def set_params(self, params, param_info, show_lowlevel=True):
        self.param_values = params
        self.param_info = param_info

        self.paramItems.clear()
        self.tree_widget.clear()

        for key, value in sorted(params.items()):
            if param_info.get(key):
                # normally, show only userparams, except in expert mode
                is_userparam = param_info[key]["userparam"]
                if is_userparam or show_lowlevel:
                    self.paramItems[key] = item = QTreeWidgetItem(
                        self.tree_widget, [key, str(value)]
                    )
                    # display non-userparams in grey italics
                    if not is_userparam:
                        item.setFont(0, self.lowlevelFont[True])
                        item.setForeground(
                            0,
                            self.lowlevelBrush[True],
                        )

    def update_param(self, name, value):
        if name in self.paramItems:
            self.paramItems[name].setText(1, str(value))

    def edit_param(self, item):
        pname = item.text(0)

        if not self.param_info[pname]["settable"] or self.client.viewonly:
            return

        mainunit = self.param_values.get("unit", "main")
        punit = (self.param_info[pname]["unit"] or "").replace("main", mainunit)

        dlg = dialogFromUi(
            self, findResource("nicos_ess/gui/panels/ui_files/devices_param.ui")
        )

        if pname in ("temperature", "electric_field", "magnetic_field"):
            devices = self._devices_outside_system_setup()
            current = self.param_values.get(pname)
            dlg.target = ComboWidget(
                self, devices, current if current in devices else ""
            )
        else:
            dlg.target = DeviceParamEdit(self, dev=self.devname, param=pname)
            dlg.target.setClient(self.client)
        dlg.paramName.setText(f"Parameter: {self.devname}.{pname}")
        dlg.paramDesc.setText(self.param_info[pname]["description"])
        dlg.paramValue.setText(str(self.param_values[pname]) + " " + punit)
        dlg.targetLayout.addWidget(dlg.target)
        dlg.resize(dlg.sizeHint())
        dlg.target.setFocus()
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return

        try:
            new_value = dlg.target.getValue()
        except ValueError:
            self.log.exception("invalid value for typed value")
            # shouldn't happen, but if it does, at least give an indication that
            # something went wrong
            QMessageBox.warning(
                self, "Error", "The entered value is invalid for this parameter."
            )
            return

        self.control.run(f"set('{self.devname}', '{pname}', {new_value!r})")

    def _devices_outside_system_setup(self):
        system = self.client.eval(
            "list(session.getSetupInfo().get('system', {}).get('devices', {}))", []
        )
        system = {name.lower() for name in system}
        return [
            name for name in self.client.getDeviceList() if name.lower() not in system
        ]

    def on_context_menu(self, pos):
        item = self.tree_widget.itemAt(pos)
        if not item:
            return

        menu = QMenu(self)
        refreshAction = menu.addAction("Refresh")
        menu.addAction("Refresh all")

        # QCursor.pos is more reliable then the given pos
        action = menu.exec(QCursor.pos())

        if action:
            cmd = "session.getDevice({!r}).pollParams({})".format(
                self.devname,
                repr(item.text(0)) if action == refreshAction else "",
            )
            # poll even non volatile parameter as requested explicitly
            self.client.eval(cmd, None)
