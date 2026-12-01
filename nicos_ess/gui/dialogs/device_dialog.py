"""The base of the dialogs that control one device."""

from nicos.core.status import UNKNOWN
from nicos.guisupport.qt import QDialog
from nicos.protocols.cache import OP_TELL, cache_load
from nicos_ess.gui.panels.utils import attach_status_resources


class DeviceDialog(QDialog):
    """Each device dialog derives from this class and is opened through
    `DeviceControl`.

    The dialog keeps the cache values of its device in `params` and calls
    `on_param_changed` for each new value.
    """

    def __init__(self, control, devname, parent=None):
        QDialog.__init__(self, parent)
        attach_status_resources(self)
        self.control = control
        self.client = control.client
        self.devname = devname
        self.expert = control.mainwindow.expertmode
        self.param_table = None
        self.read_params()
        self.setWindowTitle(f"Control {devname}")
        self.client.cache.connect(self._on_client_cache)

    def read_params(self):
        self.params = dict(self.client.getDeviceParams(self.devname))

    @property
    def devrepr(self):
        """How commands refer to the device. A device outside the namespace
        needs its name in quotes."""
        if "namespace" in self.params.get("visibility", ("namespace",)):
            return self.devname
        return repr(self.devname)

    @property
    def status(self):
        return self.params.get("status") or (UNKNOWN, "?")

    def format_value(self):
        """Return the value of the device with its format and unit."""
        value = self.params.get("value", "-")
        try:
            text = self.params.get("fmtstr", "%s") % value
        except Exception:
            text = str(value)
        return f"{text} {self.params.get('unit', '')}"

    def exec_command(self, command, ask_queue=True, immediate=False):
        self.control.run(command, ask_queue, immediate)

    def plot_history(self):
        self.control.plot_history(self.devname)

    def on_param_changed(self, name, value, timestamp):
        """Called with the new value of a parameter of the device and the
        cache time of the update in seconds since the epoch."""

    def _on_client_cache(self, data):
        timestamp, key, op, value = data
        devname, _, name = key.rpartition("/")
        # An empty value means that the cache key was deleted.
        if devname != self.devname.lower() or op != OP_TELL or not value:
            return
        value = cache_load(value)
        self.params[name] = value
        if self.param_table is not None:
            self.param_table.update_param(name, value)
        self.on_param_changed(name, value, timestamp)
