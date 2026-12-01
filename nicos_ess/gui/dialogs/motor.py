from nicos.clients.gui.utils import dialogFromUi, loadUi
from nicos.guisupport.qt import (
    QDialog,
    QDoubleValidator,
    QInputDialog,
    QMenu,
    QSizePolicy,
    QSpacerItem,
    Qt,
    pyqtSlot,
)
from nicos.guisupport.typedvalue import (
    DeviceParamEdit,
    DeviceValueEdit,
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
from nicos_ess.gui.utils import KeyIgnorer


class MotorDialog(DeviceDialog):
    """Dialog opened to control and view details for an EPIC motor device."""

    def __init__(self, control, devname, parent=None):
        DeviceDialog.__init__(self, control, devname, parent)
        loadUi(self, findResource("nicos_ess/gui/panels/ui_files/motor.ui"))
        self.param_table = ParametersTable(control, devname)

        self._reinit()

        self.txt_target.setFocus()

        # Ignore return/enter press on relative move text box, so as not to trigger a move accidentally.
        self.txt_rmove.installEventFilter(
            KeyIgnorer(self, {Qt.Key.Key_Enter, Qt.Key.Key_Return})
        )

        if self.expert:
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

    def _reinit(self):
        self.update_params()
        params = self.params

        self.deviceName.setText(f"Device: {self.devname}")
        self.setWindowTitle(f"Control {self.devname}")

        double_validator = QDoubleValidator()
        self.txt_target.setValidator(double_validator)
        self.txt_rmove.setValidator(double_validator)

        # Populate value fields
        if params.get("description"):
            self.description.setText(params["description"])
        else:
            self.description.setVisible(False)

        self.update_value()
        self.update_status(*self.status)
        self.update_user_limits(params["userlimits"])
        self.update_hw_limits(params["hwuserlimits"])
        self.update_units(params["unit"])
        self.txt_target.setText(str(params["target"]))
        self.txt_speed.setText(str(params["speed"]))
        self.update_offset(params["offset"])

        # add a menu for the "More" button
        menu = QMenu(self)
        menu.addAction(self.actionHome)
        menu.addSeparator()
        menu.addAction(self.actionSetPosition)
        menu.addSeparator()
        menu.addAction(self.actionFix)
        menu.addAction(self.actionRelease)
        menu.addSeparator()
        menu.addAction(self.actionEnable)
        menu.addAction(self.actionDisable)
        self.btn_more.setMenu(menu)

        self.set_fixed(params.get("fixed"))

    def update_params(self):
        # Trigger parameter poll
        self.client.eval(f"{self.devname}.asyncPollVolatileParams()", None)

        # paraminfo contains the name and all the metadata about the parameter.
        # E.g. whether it is a user parameter
        self.paraminfo = self.client.getDeviceParamInfo(self.devname)

        self.param_table.set_params(self.params, self.paraminfo)

    def rmove(self, direction):
        step_size = self.txt_rmove.text()
        if step_size:
            target = self.params["value"] + direction * float(step_size)
            self.exec_command(f"maw({self.devrepr}, {target!r})")

    def move(self):
        target = self.txt_target.text()
        if target:
            self.exec_command(f"move({self.devrepr}, {target!r})")

    def reset(self):
        self.exec_command(f"reset({self.devrepr})")

    def stop(self):
        self.exec_command(f"stop({self.devrepr})", immediate=True)

    @pyqtSlot()
    def on_btn_reset_pressed(self):
        self.reset()

    @pyqtSlot()
    def on_txt_target_returnPressed(self):
        self.move()

    @pyqtSlot()
    def on_btn_move_pressed(self):
        self.move()

    @pyqtSlot()
    def on_btn_rmove_minus_pressed(self):
        self.rmove(-1)

    @pyqtSlot()
    def on_btn_rmove_plus_pressed(self):
        self.rmove(1)

    @pyqtSlot()
    def on_btn_stop_pressed(self):
        self.stop()

    @pyqtSlot()
    def on_btn_set_limits_clicked(self):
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

        hwlimits = self.client.getDeviceParam(self.devname, "hwuserlimits")
        dlg.limitMinAbs.setText(
            convert_limit_to_string(hwlimits[0], self.params.get("fmtstr", "%s"))
        )
        dlg.limitMaxAbs.setText(
            convert_limit_to_string(hwlimits[1], self.params.get("fmtstr", "%s"))
        )

        target = DeviceParamEdit(dlg, dev=self.devname, param="userlimits")
        target.setClient(self.client)

        def callback():
            hwlimits = self.client.getDeviceParam(self.devname, "hwuserlimits")
            self.exec_command(f'set({self.devrepr}, "userlimits", {tuple(hwlimits)})')
            dlg.reject()

        dlg.btn_reset.clicked.connect(callback)
        dlg.targetLayout.addWidget(target)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self.exec_command(f'set({self.devrepr}, "userlimits", {target.getValue()})')

    def _get_new_value(self, window_title, desc):
        dlg = dialogFromUi(
            self, findResource("nicos_ess/gui/panels/ui_files/devices_newpos.ui")
        )
        dlg.setWindowTitle(window_title)
        dlg.descLabel.setText(desc)
        dlg.oldValue.setText(self.txt_value.text())
        target = DeviceValueEdit(dlg, dev=self.devname)
        target.setClient(self.client)
        dlg.targetLayout.addWidget(target)
        target.setFocus()
        res = dlg.exec()
        if res != QDialog.DialogCode.Accepted:
            return None
        return target.getValue()

    @pyqtSlot()
    def on_btn_set_offset_clicked(self):
        val = self._get_new_value(
            "Adjust offset", f"Redefine current position of {self.devname}"
        )
        if val is not None:
            self.exec_command(f"adjust({self.devrepr}, {val!r})")

    @pyqtSlot()
    def on_actionSetPosition_triggered(self):
        val = self._get_new_value(
            "Set hardware position", f"Set hardware position of {self.devname}:"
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
    def on_btn_close_clicked(self):
        self.close()

    def update_units(self, value):
        self.update_value()
        self.txt_target_units.setText(value)
        self.txt_rmove_units.setText(value)
        self.txt_speed_units.setText(f"{value}/s" if value else "")
        self.txt_offset_units.setText(value)
        self.txt_hw_limits_units.setText(value)
        self.txt_user_limits_units.setText(value)

    def update_offset(self, value):
        fmted = self.params.get("fmtstr", "%s") % value
        self.txt_offset.setText(fmted)

    def update_user_limits(self, limits):
        self.txt_user_limits_from.setText(
            convert_limit_to_string(limits[0], self.params.get("fmtstr", "%s"))
        )
        self.txt_user_limits_to.setText(
            convert_limit_to_string(limits[1], self.params.get("fmtstr", "%s"))
        )

    def update_hw_limits(self, limits):
        self.txt_hw_limits_from.setText(
            convert_limit_to_string(limits[0], self.params.get("fmtstr", "%s"))
        )
        self.txt_hw_limits_to.setText(
            convert_limit_to_string(limits[1], self.params.get("fmtstr", "%s"))
        )

    def update_status(self, status, message):
        self.txt_status.setText(message)
        self.statusimage.setPixmap(self.statusIcon[status].pixmap(16, 16))
        setForegroundBrush(self.txt_status, self.fgBrush[status])
        setBackgroundBrush(self.txt_status, self.bgBrush[status])

    def update_value(self):
        self.txt_value.setText(self.format_value())

    @pyqtSlot()
    def on_btn_history_clicked(self):
        self.plot_history()

    def set_fixed(self, fixed):
        self.btn_move.setEnabled(not fixed)
        self.btn_move.setText("(fixed)" if fixed else "Move")
        self.txt_target.setEnabled(not fixed)
        self.btn_rmove_minus.setEnabled(not fixed)
        self.btn_rmove_plus.setEnabled(not fixed)
        self.txt_rmove.setEnabled(not fixed)

    def on_param_changed(self, name, value, timestamp):
        if name in ("value", "fmtstr"):
            self.update_value()
        elif name == "status":
            self.update_status(*value)
        elif name == "fixed":
            self.set_fixed(value)
        elif name == "userlimits":
            self.update_user_limits(value)
        elif name == "hwuserlimits":
            self.update_hw_limits(value)
        elif name == "alias":
            self.read_params()
            self._reinit()
        elif name == "unit":
            self.update_units(value)
        elif name == "speed":
            self.txt_speed.setText(str(value))
        elif name == "offset":
            self.update_offset(value)
