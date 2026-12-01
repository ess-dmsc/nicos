"""The default device dialog, used for devices without a dialog of their own."""

from nicos.clients.gui.utils import dialogFromUi, loadUi
from nicos.guisupport.qt import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QInputDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSpacerItem,
    pyqtSlot,
)
from nicos.guisupport.typedvalue import (
    DeviceParamEdit,
    DeviceValueEdit,
    EditWidget,
)
from nicos.utils import findResource
from nicos_ess.gui.dialogs.device_dialog import DeviceDialog
from nicos_ess.gui.dialogs.homing_check import HomingCheckDialog
from nicos_ess.gui.panels.parameters_table import ParametersTable
from nicos_ess.gui.panels.utils import (
    convert_limit_to_string,
    setBackgroundBrush,
    setForegroundBrush,
)


class ControlDialog(DeviceDialog):
    """Dialog opened to control and view details for one device."""

    def __init__(self, control, devname, parent=None):
        DeviceDialog.__init__(self, control, devname, parent)
        loadUi(self, findResource("nicos_ess/gui/panels/ui_files/devices_one.ui"))
        self.paramItems = {}
        self.moveBtn = None
        self.target = None
        self.rel_target = None
        self.param_table = ParametersTable(control, devname)

        self._reinit()
        self._show_extension(self.expert)

        if self.target:
            self.target.setFocus()

    def _reinit(self):
        self.deviceName.setText(f"Device: {self.devname}")
        self.setWindowTitle(f"Control {self.devname}")

        # trigger parameter poll
        self.client.eval(f"{self.devname}.asyncPollVolatileParams()", None)

        params = self.params
        self.paraminfo = self.client.getDeviceParamInfo(self.devname)
        # The cache can lack the classes when the dialog opens, for example
        # for an alias, so ask the device itself then.
        classes = set(params.get("classes") or ())
        if not classes:
            classes = set(
                self.client.eval(f"session.getDevice({self.devname!r}).classes", [])
                or ()
            )
        self.param_table.set_params(params, self.paraminfo, self.expert)

        # set description label
        if params.get("description"):
            self.description.setText(params["description"])
        else:
            self.description.setVisible(False)

        # show "Set alias" group box if it is an alias device
        if "alias" in params:
            if params["alias"]:
                self.deviceName.setText(
                    self.deviceName.text() + " (alias for {})".format(params["alias"])
                )
            alias_config = self.client.eval("session.alias_config", {})
            self.aliasTarget = QComboBox(self)
            self.aliasTarget.setEditable(True)
            if self.devname in alias_config:
                items = [t[0] for t in alias_config[self.devname]]
                self.aliasTarget.addItems(items)
                if params["alias"] in items:
                    self.aliasTarget.setCurrentIndex(items.index(params["alias"]))
            self.targetLayoutAlias.takeAt(1).widget().deleteLater()
            self.targetLayoutAlias.insertWidget(1, self.aliasTarget)
            if self.client.viewonly:
                self.setAliasBtn.setEnabled(False)
        else:
            self.aliasGroup.setVisible(False)

        # show current value/status if it is readable
        if "nicos.core.device.Readable" not in classes:
            self.valueFrame.setVisible(False)
            self.btn_history.setVisible(False)
        else:
            self.valuelabel.setText(self.format_value())
            self._show_status()

        if self.client.viewonly:
            self.limitFrame.setVisible(False)
            self.targetFrame.setVisible(False)
            return

        # add a menu for the "More" button
        self.moveBtns.clear()
        menu = QMenu(self)
        if "nicos.core.mixins.HasLimits" in classes:
            menu.addAction(self.actionSetLimits)
        if "nicos.core.mixins.HasOffset" in classes:
            menu.addAction(self.actionAdjustOffset)
        if "nicos.devices.abstract.CanReference" in classes:
            menu.addAction(self.actionHome)
        if "nicos.devices.abstract.Coder" in classes:
            menu.addAction(self.actionSetPosition)
        if "nicos.core.device.Moveable" in classes:
            if not menu.isEmpty():
                menu.addSeparator()
            menu.addAction(self.actionFix)
            menu.addAction(self.actionRelease)
        if "nicos.core.mixins.CanDisable" in classes:
            if not menu.isEmpty():
                menu.addSeparator()
            menu.addAction(self.actionEnable)
            menu.addAction(self.actionDisable)
        if not menu.isEmpty():
            menuBtn = QPushButton("More", self)
            menuBtn.setMenu(menu)
            self.moveBtns.addButton(menuBtn, QDialogButtonBox.ButtonRole.ResetRole)

        def reset(checked):
            self.exec_command(f"reset({self.devrepr})")

        def stop(checked):
            self.exec_command(f"stop({self.devrepr})", immediate=True)

        self.moveBtns.addButton(
            "Reset", QDialogButtonBox.ButtonRole.ResetRole
        ).clicked.connect(reset)

        if (
            "nicos.core.device.Moveable" in classes
            or "nicos.core.device.Measurable" in classes
        ):
            self.moveBtns.addButton(
                "Stop", QDialogButtonBox.ButtonRole.ResetRole
            ).clicked.connect(stop)

        # show target and limits if the device is Moveable
        if "nicos.core.device.Moveable" not in classes:
            self.limitFrame.setVisible(False)
            self.targetFrame.setVisible(False)
            self.relMoveGroup.setVisible(False)
        else:
            if "nicos.core.mixins.HasLimits" not in classes:
                self.limitFrame.setVisible(False)
            else:
                fmtstr = params["fmtstr"]
                self.limitMin.setText(
                    convert_limit_to_string(params["userlimits"][0], fmtstr)
                )
                self.limitMax.setText(
                    convert_limit_to_string(params["userlimits"][1], fmtstr)
                )

            # insert a widget to enter a new device value
            # allowEnter=False because we catch pressing Enter ourselves
            self.target = DeviceValueEdit(
                self, dev=self.devname, useButtons=True, allowEnter=False
            )
            self.target.setClient(self.client)

            def btn_callback(target):
                self.exec_command(f"move({self.devrepr}, {target!r})")

            self.target.valueChosen.connect(btn_callback)
            self.targetFrame.layout().takeAt(1).widget().deleteLater()
            self.targetFrame.layout().insertWidget(1, self.target)

            ALLOWED_RMOVE_CLASSES = [
                "nicos.devices.generic.slit.Slit",
                "nicos.devices.generic.virtual.VirtualMotor",
                "nicos_ess.devices.epics.pva.motor.EpicsMotor",
                "nicos_ess.estia.devices.mover.SeleneMover",
                "nicos_ess.estia.devices.virtual_source.VirtualSource",
                "nicos_ess.loki.devices.cetoni_pump.CetoniPumpController",
            ]

            if not any(
                allowed_class in classes for allowed_class in ALLOWED_RMOVE_CLASSES
            ):
                self.relMoveGroup.setVisible(False)
            else:
                self.valueinfo = self.client.eval(
                    f"session.getDevice({self.devname!r}).valueInfo()", None
                )
                if self.valueinfo:
                    self.valueinfo_names = tuple(
                        [value.name for value in self.valueinfo]
                    )

                    self.selectDevice = QComboBox(self)
                    for name_index, valueinfo_name in enumerate(self.valueinfo_names):
                        self.selectDevice.insertItem(name_index, valueinfo_name)
                    if len(self.valueinfo) < 2:
                        self.selectDevice.setVisible(False)
                    self.selectDevice.currentIndexChanged.connect(self.index_changed)
                    select_device_hint = self.selectDevice.sizeHint()
                    if select_device_hint.isValid():
                        self.selectDevice.setMinimumSize(select_device_hint)

                    self.rel_target = EditWidget(
                        self.devname,
                        typ=float,
                        curvalue=0,
                    )
                    rel_target_hint = self.rel_target.sizeHint()
                    if rel_target_hint.isValid():
                        self.rel_target.setMinimumSize(rel_target_hint)

                    self.relMovFrame.layout().takeAt(0).widget().deleteLater()
                    self.relMovFrame.layout().addWidget(self.selectDevice, 1, 0)

                    minus_button = (
                        self.relMovFrame.layout().itemAtPosition(0, 1).widget()
                    )
                    self.relMovFrame.layout().addWidget(minus_button, 1, 1)

                    self.relMovFrame.layout().takeAt(0).widget().deleteLater()
                    self.relMovFrame.layout().addWidget(self.rel_target, 1, 2)

                    self.step_label = QLabel(
                        f"Step ({self.rmove_selected_device_unit()})", self
                    )
                    self.relMovFrame.layout().addWidget(self.step_label, 0, 2)

                    plus_button = (
                        self.relMovFrame.layout().itemAtPosition(0, 3).widget()
                    )
                    self.relMovFrame.layout().addWidget(plus_button, 1, 3)
                else:
                    self.relMoveGroup.setVisible(False)

            def move(checked):
                try:
                    target = self.target.getValue()
                except ValueError:
                    return
                self.exec_command(f"move({self.devrepr}, {target!r})")

            if self.target.getValue() is not Ellipsis:  # (button widget)
                self.moveBtn = self.moveBtns.addButton(
                    "Move", QDialogButtonBox.ButtonRole.AcceptRole
                )
                self.moveBtn.clicked.connect(move)
            else:
                self.moveBtn = None

            if params.get("fixed"):
                if self.moveBtn:
                    self.moveBtn.setEnabled(False)
                    self.moveBtn.setText("(fixed)")
                if self.target:
                    self.target.setEnabled(False)

    def rmove_selected_device_unit(self):
        selected_device_index = self.selectDevice.currentIndex()
        return self.valueinfo[selected_device_index].unit

    def rmove(self, direction):
        selected_device_index = self.selectDevice.currentIndex()
        value = self.params["value"]
        if isinstance(value, (list, tuple)) and len(value) > 1:
            target = list(value)
            target[selected_device_index] = (
                value[selected_device_index] + direction * self.rel_target.getValue()
            )
        else:
            target = value + direction * self.rel_target.getValue()

        self.exec_command(f"maw({self.devrepr}, {target!r})")

    @pyqtSlot()
    def on_btn_settings_clicked(self):
        self._show_extension(True)

    def _show_extension(self, show):
        if show:
            # make "settings shown" permanent
            self.btn_settings.hide()
            self.main_layout.insertWidget(
                self.main_layout.count() - 1, self.param_table
            )
        else:
            spacer = QSpacerItem(
                0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding
            )
            self.main_layout.insertItem(self.main_layout.count() - 1, spacer)
        sz = self.size()
        sz.setHeight(self.sizeHint().height())
        self.resize(sz)

    @pyqtSlot()
    def on_actionSetLimits_triggered(self):
        dlg = dialogFromUi(
            self, findResource("nicos_ess/gui/panels/ui_files/devices_limits.ui")
        )
        dlg.descLabel.setText(f"Adjust user limits of {self.devname}:")

        userlimits = self.client.getDeviceParam(self.devname, "userlimits")
        dlg.limitMin.setText(
            convert_limit_to_string(userlimits[0], self.params.get("fmtstr", "%s"))
        )
        dlg.limitMax.setText(
            convert_limit_to_string(userlimits[1], self.params.get("fmtstr", "%s"))
        )

        abslimits = self.client.getDeviceParam(self.devname, "abslimits")
        offset = self.client.getDeviceParam(self.devname, "offset")
        if offset is not None:
            abslimits = abslimits[0] - offset, abslimits[1] - offset
        dlg.limitMinAbs.setText(
            convert_limit_to_string(abslimits[0], self.params.get("fmtstr", "%s"))
        )
        dlg.limitMaxAbs.setText(
            convert_limit_to_string(abslimits[1], self.params.get("fmtstr", "%s"))
        )
        target = DeviceParamEdit(dlg, dev=self.devname, param="userlimits")
        target.setClient(self.client)

        def callback():
            self.exec_command(f"resetlimits({self.devrepr})")
            dlg.reject()

        dlg.btn_reset.clicked.connect(callback)
        dlg.targetLayout.addWidget(target)
        res = dlg.exec()
        if res != QDialog.DialogCode.Accepted:
            return
        newlimits = target.getValue()
        if newlimits[0] < abslimits[0] or newlimits[1] > abslimits[1]:
            QMessageBox.warning(
                self,
                "Error",
                "The entered limits are not within the absolute limits for the device.",
            )
            # retry
            self.on_actionSetLimits_triggered()
            return
        self.exec_command(f'set({self.devrepr}, "userlimits", {newlimits})')

    def _get_new_value(self, window_title, desc):
        dlg = dialogFromUi(
            self, findResource("nicos_ess/gui/panels/ui_files/devices_newpos.ui")
        )
        dlg.setWindowTitle(window_title)
        dlg.descLabel.setText(desc)
        dlg.oldValue.setText(self.valuelabel.text())
        target = DeviceValueEdit(dlg, dev=self.devname)
        target.setClient(self.client)
        dlg.targetLayout.addWidget(target)
        target.setFocus()
        res = dlg.exec()
        if res != QDialog.DialogCode.Accepted:
            return None
        return target.getValue()

    @pyqtSlot()
    def on_actionAdjustOffset_triggered(self):
        val = self._get_new_value(
            "Adjust offset", f"Redefine current position of {self.devname}"
        )
        if val is not None:
            self.exec_command(f"adjust({self.devrepr}, {val!r})")

    @pyqtSlot()
    def on_actionSetPosition_triggered(self):
        val = self._get_new_value(
            "Set hardware position", f"Set hardware position of {self.devname}"
        )
        if val is not None:
            if self.devrepr != self.devname:
                cmd = (
                    f"CreateDevice({self.devrepr}); {self.devname}.setPosition({val!r})"
                )
            else:
                cmd = f"{self.devname}.setPosition({val!r})"
            self.exec_command(cmd)

    @pyqtSlot()
    def on_actionHome_triggered(self):
        home_warning_msg = self.params.get("home_warning_msg")
        if home_warning_msg:
            qwindow = HomingCheckDialog(home_warning_msg)
            if not qwindow.exec():
                return

        self.exec_command(f"home({self.devrepr})")

    @pyqtSlot()
    def on_actionFix_triggered(self):
        reason, ok = QInputDialog.getText(
            self, "Fix", f"Please enter the reason for fixing {self.devname}:"
        )
        if not ok:
            return
        self.exec_command(f"fix({self.devrepr}, {reason!r})")

    @pyqtSlot()
    def on_actionRelease_triggered(self):
        self.exec_command(f"release({self.devrepr})")

    @pyqtSlot()
    def on_actionEnable_triggered(self):
        self.exec_command(f"enable({self.devrepr})")

    @pyqtSlot()
    def on_actionDisable_triggered(self):
        self.exec_command(f"disable({self.devrepr})")

    @pyqtSlot()
    def on_setAliasBtn_clicked(self):
        self.exec_command(
            f'set({self.devrepr}, "alias", {self.aliasTarget.currentText()!r})'
        )

    @pyqtSlot()
    def on_toolButtonMinus_clicked(self):
        self.rmove(-1)

    @pyqtSlot()
    def on_toolButtonPlus_clicked(self):
        self.rmove(1)

    @pyqtSlot()
    def index_changed(self):
        selected_device_unit = self.rmove_selected_device_unit()
        self.step_label.setText(f"Step ({selected_device_unit})")

    def _show_status(self):
        status, text = self.status
        self.statuslabel.setText(text)
        self.statusimage.setPixmap(self.statusIcon[status].pixmap(16, 16))
        setForegroundBrush(self.statuslabel, self.fgBrush[status])
        setBackgroundBrush(self.statuslabel, self.bgBrush[status])

    def on_param_changed(self, name, value, timestamp):
        if name in ("value", "fmtstr", "unit"):
            self.valuelabel.setText(self.format_value())
        elif name == "status":
            self._show_status()
        elif name == "fixed":
            if self.moveBtn:
                self.moveBtn.setEnabled(not value)
                self.moveBtn.setText("(fixed)" if value else "Move")
            if self.target:
                self.target.setEnabled(not value)
        elif name == "userlimits":
            fmtstr = self.params.get("fmtstr", "%s")
            self.limitMin.setText(convert_limit_to_string(value[0], fmtstr))
            self.limitMax.setText(convert_limit_to_string(value[1], fmtstr))
        elif name == "alias":
            self.read_params()
            self._reinit()

    @pyqtSlot()
    def on_btn_history_clicked(self):
        self.plot_history()
