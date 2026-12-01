"""Device dialogs that any part of the GUI can open by device name."""

from logging import WARNING

from nicos.clients.gui.dialogs.error import ErrorDialog
from nicos.clients.gui.panels import showPanel
from nicos.clients.gui.utils import ScriptExecQuestion
from nicos.guisupport.qt import QMessageBox
from nicos.utils import importString

DEFAULT_DIALOG = "nicos_ess.gui.dialogs.control.ControlDialog"

MOTOR_DIALOG = "nicos_ess.gui.dialogs.motor.MotorDialog"
CHOPPER_DIALOG = "nicos_ess.gui.dialogs.chopper.ChopperDialog"

# The dialog for each device class, given as import paths so that the dialog
# modules are only imported when a dialog of their kind opens. Only the exact
# class counts, so a subclass of a listed class gets the default dialog until
# it is listed here too.
DIALOGS = {
    "nicos_ess.devices.epics.pva.motor.EpicsMotor": MOTOR_DIALOG,
    "nicos_ess.devices.epics.pva.motor.SmaractPiezoMotor": MOTOR_DIALOG,
    "nicos_ess.loki.devices.detector_motion.LOKIDetectorMotion": MOTOR_DIALOG,
    "nicos_ess.devices.epics.chopper.EssChopper": CHOPPER_DIALOG,
    "nicos_ess.devices.epics.chopper.EssT0Chopper": CHOPPER_DIALOG,
    "nicos_ess.loki.devices.cetoni_pump.CetoniPumpLinkedMode": "nicos_ess.gui.dialogs.cetoni_pump.CetoniLinkedDialog",
    "nicos_ess.devices.sample.EssSample": "nicos_ess.gui.dialogs.sample.SampleDialog",
}


def dialog_class(classes):
    """Return the dialog class for a device with the given device classes.

    The first entry of the classes is the class of the device itself.
    """
    own_class = classes[0] if classes else None
    return importString(DIALOGS.get(own_class, DEFAULT_DIALOG))


class DeviceControl:
    """Opens the device dialogs of a main window and runs their commands.

    The devices panel, the dialogs and other panels all share the one object of
    the main window, so a device never has two dialogs open.

    When the client disconnects or a device is removed, for example by a setup
    reload, the dialog of the device stays open but is greyed out. When the
    device is back, a new dialog replaces the greyed one at the same place,
    because the device can come back with another class or configuration.
    """

    def __init__(self, mainwindow):
        self.mainwindow = mainwindow
        self.client = mainwindow.client
        self.dialogs = {}
        # The lower case names of the devices whose dialogs are greyed out.
        self._gone = set()
        # The daemon request ID of the last queued command, so that its
        # warnings and errors can be shown.
        self._exec_reqid = None
        self._error_window = None
        self.client.message.connect(self.on_client_message)
        self.client.connected.connect(self.on_client_connected)
        self.client.disconnected.connect(self.on_client_disconnected)
        self.client.device.connect(self.on_client_device)

    def open_dialog(self, devname):
        """Show the dialog of the device, or raise it if it is already open."""
        dialog = self.dialogs.get(devname.lower()) or self._make_dialog(devname)
        dialog.show()
        dialog.activateWindow()
        return dialog

    def _make_dialog(self, devname):
        classes = self.client.eval(f"session.getDevice({devname!r}).classes", [])
        dialog = dialog_class(classes)(self, devname, self.mainwindow)
        # QDialog emits finished for close() and for reject(), and reject()
        # only hides the dialog.
        dialog.finished.connect(lambda _result: self._forget(dialog))
        self.dialogs[devname.lower()] = dialog
        return dialog

    def _forget(self, dialog):
        key = dialog.devname.lower()
        # A greyed out dialog that was replaced is no longer in the dict.
        if self.dialogs.get(key) is dialog:
            del self.dialogs[key]
            self._gone.discard(key)
        dialog.deleteLater()

    def _grey_out(self, keys, reason):
        for key in set(keys) & self.dialogs.keys() - self._gone:
            dialog = self.dialogs[key]
            dialog.setEnabled(False)
            dialog.setWindowTitle(f"{dialog.windowTitle()} ({reason})")
            self._gone.add(key)

    def _renew(self, keys):
        for key in set(keys) & self._gone:
            old = self.dialogs.pop(key)
            self._gone.discard(key)
            new = self._make_dialog(old.devname)
            new.restoreGeometry(old.saveGeometry())
            new.show()
            old.close()

    def on_client_disconnected(self):
        self._grey_out(self.dialogs, "disconnected")

    def on_client_connected(self):
        if not self._gone:
            return
        devices = self.client.getDeviceList(only_explicit=False)
        self._renew(name.lower() for name in devices)

    def on_client_device(self, data):
        action, devnames = data
        keys = [name.lower() for name in devnames]
        if action == "destroy":
            self._grey_out(keys, "device removed")
        elif action == "create":
            self._renew(keys)

    def run(self, command, ask_queue=True, immediate=False):
        """Run a command, and ask first whether to queue it if a script runs."""
        if ask_queue and not immediate and self.mainwindow.current_status != "idle":
            result = ScriptExecQuestion().exec()
            if result == QMessageBox.StandardButton.Cancel:
                return
            if result == QMessageBox.StandardButton.Apply:
                immediate = True
        if immediate:
            self.client.tell("exec", command)
            self._exec_reqid = None
        else:
            self._exec_reqid = self.client.run(command)

    def plot_history(self, devname):
        window = self.mainwindow
        if window.history_wintype is None:
            return
        history = window.createWindow(window.history_wintype)
        if history:
            panel = history.getPanel("History viewer")
            panel.newView(devname)
            showPanel(panel)

    def on_client_message(self, message):
        if message[5] != self._exec_reqid or message[2] < WARNING:
            return
        text = f"{message[0]}: {message[3].strip()}"
        if self._error_window is None:
            self._error_window = ErrorDialog(self.mainwindow)
            self._error_window.accepted.connect(self._forget_error_window)
            self._error_window.addMessage(text)
            self._error_window.show()
        else:
            self._error_window.addMessage(text)
            self._error_window.activateWindow()

    def _forget_error_window(self):
        self._error_window = None
