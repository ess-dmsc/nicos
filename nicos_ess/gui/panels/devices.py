"""NICOS GUI panel with a list of all devices."""

from logging import WARNING

from nicos.clients.gui.dialogs.error import ErrorDialog
from nicos.clients.gui.panels import Panel, showPanel
from nicos.clients.gui.utils import ScriptExecQuestion, loadUi
from nicos.core.status import BUSY, ERROR, OK, UNKNOWN, WARN
from nicos.guisupport.qt import (
    QByteArray,
    QIcon,
    QInputDialog,
    QMenu,
    QMessageBox,
    Qt,
    QTreeWidgetItem,
    pyqtSlot,
)
from nicos.protocols.cache import OP_TELL, cache_dump, cache_load
from nicos.utils import AttrDict, findResource
from nicos_ess.gui.dialogs.cetoni_pump import CetoniLinkedDialog
from nicos_ess.gui.dialogs.chopper import ChopperDialog
from nicos_ess.gui.dialogs.control import ControlDialog
from nicos_ess.gui.dialogs.motor import MotorDialog
from nicos_ess.gui.dialogs.sample import SampleDialog
from nicos_ess.gui.panels.utils import (
    attach_status_resources,
)
from nicos_ess.gui.utils import get_icon

# QTreeWidgetItem types
SETUP_TYPE = QTreeWidgetItem.ItemType.UserType
DEVICE_TYPE = SETUP_TYPE + 1
PARAM_TYPE = SETUP_TYPE + 2


class SetupTreeWidgetItem(QTreeWidgetItem):
    def __init__(self, setupname, display_order, representative):
        QTreeWidgetItem.__init__(self, [setupname, "", ""], SETUP_TYPE)
        self.sortkey = (display_order, setupname)
        self.representative = representative

    def __lt__(self, other):
        return self.sortkey < other.sortkey


class DevInfo(AttrDict):
    """Collects device info."""

    def __init__(
        self,
        name,
        value="-",
        target="-",
        status=(OK, ""),
        fmtstr="%s",
        unit="",
        expired=False,
        fixed=False,
        classes=None,
        valtime=0,
        stattime=0,
        failure=None,
    ):
        AttrDict.__init__(
            self,
            {
                "name": name,
                "value": value,
                "target": target,
                "status": status,
                "fmtstr": fmtstr,
                "unit": unit,
                "expired": expired,
                "fixed": fixed,
                "classes": classes or [],
                "valtime": valtime,
                "stattime": stattime,
                "params": {},
                "failure": failure,
            },
        )

    def fmtValUnit(self):
        try:
            fmted = self.fmtstr % self.value
        except Exception:
            fmted = str(self.value)
        return fmted + " " + self.unit

    def fmtTargetUnit(self):
        try:
            fmted = self.fmtstr % self.target
        except Exception:
            fmted = str(self.target)
        return fmted + " " + self.unit

    def fmtParam(self, param, value, unit=True):
        info = self.params.get(param)
        if info:
            fmtstr = info["fmtstr"]
            if fmtstr == "%r":
                fmtstr = "%s"
            try:
                fmtvalue = fmtstr % value
            except Exception:
                fmtvalue = str(value)
            if not unit:
                return fmtvalue
            return f"{fmtvalue} {(info['unit'] or '').replace('main', self.unit)}"
        return str(value)


class DevicesPanel(Panel):
    """Provides a graphical list of NICOS devices and their current values.

    The user can operate basic device functions (move, stop, reset) by
    selecting an item from the list, which opens a control dialog.

    Options:

    * ``useicons`` (default True) -- if set to False, the list widget does not
      display status icons for the devices.

    * ``show_target`` (default False) -- if set to True, show the device
      targets in a separate column.

    * ``param_display`` (default {}) -- a dictionary containing the device name
      as key and a parameter name or a list of the parameter names which should
      be displayed in the device tree as subitems of the device item, for
      example::

         param_display = {
             'tas': 'scanmode',
             'Exp': ['lastpoint', 'lastscan']
         }
    """

    panelName = "Devices"

    @property
    def groupIcon(self):
        return get_icon("group_work-24px.svg")

    def __init__(self, parent, client, options):
        Panel.__init__(self, parent, client, options)
        attach_status_resources(self)
        loadUi(self, findResource("nicos_ess/gui/panels/ui_files/devices.ui"))
        self.useicons = bool(options.get("icons", True))
        self.param_display = {}
        param_display = options.get("param_display", {})
        for key, value in param_display.items():
            value = [value] if isinstance(value, str) else list(value)
            self.param_display[key.lower()] = value

        self.col_index = {
            "NAME": 0,
            "VALUE": 1,
            "TARGET": 2,
            "STATUS": 3,
        }

        if not bool(options.get("show_target")):
            self.tree.header().hideSection(self.col_index["TARGET"])

        self.tree.header().restoreState(self._headerstate)
        self.clear()

        self.devmenu = QMenu(self)
        self.devmenu.addAction(self.actionMove)
        self.devmenu.addAction(self.actionStop)
        self.devmenu.addAction(self.actionReset)
        self.devmenu.addSeparator()
        self.devmenu.addAction(self.actionFix)
        self.devmenu.addAction(self.actionRelease)
        self.devmenu.addSeparator()
        if self.mainwindow.history_wintype is not None:
            self.devmenu.addAction(self.actionPlotHistory)
            self.devmenu.addSeparator()
        self.devmenu.addAction(self.actionShutDown)
        self.devmenu.addAction(self.actionHelp)

        self.devmenu_ro = QMenu(self)
        self.devmenu_ro.addAction(self.actionMove)
        self.devmenu_ro.addAction(self.actionReset)
        self.devmenu_ro.addSeparator()
        if self.mainwindow.history_wintype is not None:
            self.devmenu_ro.addAction(self.actionPlotHistory)
            self.devmenu_ro.addSeparator()
        self.devmenu_ro.addAction(self.actionShutDown)
        self.devmenu_ro.addAction(self.actionHelp)

        self.devmenu_failed = QMenu(self)
        self.devmenu_failed.addAction(self.actionRetryCreate)
        self.devmenu_failed.addAction(self.actionShutDown)

        self._menu_dev = None  # device for which context menu is shown
        self._dev2setup = {}
        self._setupinfo = {}

        self._control_dialogs = {}
        self._show_lowlevel = self.mainwindow.expertmode

        # daemon request ID of last command executed from this panel
        # (used to display messages from this command)
        self._current_status = "idle"
        self._exec_reqid = None
        self._error_window = None

        client.connected.connect(self.on_client_connected)
        client.disconnected.connect(self.on_client_disconnected)
        client.cache.connect(self.on_client_cache)
        client.device.connect(self.on_client_device)
        client.setup.connect(self.on_client_setup)
        client.message.connect(self.on_client_message)

    def updateStatus(self, status, exception=False):
        self._current_status = status

    def saveSettings(self, settings):
        settings.setValue("headers", self.tree.header().saveState())

    def loadSettings(self, settings):
        self._headerstate = settings.value("headers", "", QByteArray)

    def _update_view(self):
        with self.sgroup as settings:
            for i in range(self.tree.topLevelItemCount()):
                v = settings.value(
                    "{}/expanded".format(
                        self.tree.topLevelItem(i).text(self.col_index["NAME"])
                    ),
                    True,
                    bool,
                )
                self.tree.topLevelItem(i).setExpanded(v)

    def _store_view(self):
        with self.sgroup as settings:
            for i in range(self.tree.topLevelItemCount()):
                settings.setValue(
                    "{}/expanded".format(
                        self.tree.topLevelItem(i).text(self.col_index["NAME"])
                    ),
                    self.tree.topLevelItem(i).isExpanded(),
                )

    def hideTitle(self):
        self.titleLbl.setVisible(False)

    def setExpertMode(self, expert):
        self._show_lowlevel = expert
        if self.client.isconnected:
            self.on_client_connected()

    def clear(self):
        if self.tree:
            self._store_view()
        self._catitems = {}
        # map lowercased devname -> tree widget item
        self._devitems = {}
        self._devparamitems = {}
        # map lowercased devname -> DevInfo instance
        self._devinfo = {}
        self.tree.clear()

    def on_client_connected(self):
        self.clear()

        state = self.client.ask("getstatus")
        if not state:
            return
        devlist = state["devices"]
        faildevdict = state.get("devicefailures", {})
        self._read_setup_info(state["setups"])

        for devname in devlist:
            self._create_device_item(devname)
        for devname, error in faildevdict.items():
            self._create_device_item(devname, failure=error)

        # close all control dialogs for now nonexisting devices
        for ldevname in list(self._control_dialogs):
            if ldevname not in self._devitems:
                self._control_dialogs[ldevname].close()

        # add all toplevel items to the tree, sorted
        for citem in self._catitems.values():
            citem.setExpanded(True)
            self.tree.addTopLevelItem(citem)
        for devitem in self._devitems.values():
            devitem.setExpanded(True)
        self.tree.sortItems(0, Qt.SortOrder.AscendingOrder)
        self._update_view()

    def on_client_disconnected(self):
        self.clear()

    def on_client_message(self, message):
        # show warnings and errors emitted by the current command in a window
        if message[5] != self._exec_reqid or message[2] < WARNING:
            return
        msg = f"{message[0]}: {message[3].strip()}"
        if self._error_window is None:

            def reset_errorwindow():
                self._error_window = None

            self._error_window = ErrorDialog(self)
            self._error_window.accepted.connect(reset_errorwindow)
            self._error_window.addMessage(msg)
            self._error_window.show()
        else:
            self._error_window.addMessage(msg)
            self._error_window.activateWindow()

    def _read_setup_info(self, setuplists=None):
        if setuplists is None:
            allstatus = self.client.ask("getstatus")
            if allstatus is None:
                return
            setuplists = allstatus["setups"]
        loaded_setups = set(setuplists[0])
        self._dev2setup = {}
        self._setupinfo = self.client.eval("session.getSetupInfo()", {})
        if self._setupinfo is None:
            self.log.warning("session.getSetupInfo() returned None instead of {}")
            return
        for setupname, info in self._setupinfo.items():
            if info is None:
                continue
            if setupname not in loaded_setups:
                continue
            for devname in info["devices"]:
                self._dev2setup[devname] = setupname

    def _create_device_item(self, devname, add_cat=False, failure=None):
        ldevname = devname.lower()
        # get all cache keys pertaining to the device
        params = self.client.getDeviceParams(devname)
        if not params and not failure:
            return
        lowlevel_device = "devlist" not in params.get("visibility", {"devlist"})
        if lowlevel_device and not self._show_lowlevel:
            return
        if (
            "nicos.core.data.sink.DataSink" in params.get("classes", [])
            and not self._show_lowlevel
        ):
            return

        # remove still-existing previous item for the same device name
        if ldevname in self._devitems:
            self.on_client_device(("destroy", [devname]))

        cat = self._dev2setup.get(devname)
        if cat is None:  # device is not in any setup? reread setup info
            self._read_setup_info()
            cat = self._dev2setup.get(devname)
            if cat is None:  # still not there -> give up
                return

        if cat not in self._catitems:
            display_order = self._setupinfo[cat].get("display_order", 50)
            representative = (
                self._setupinfo[cat]
                .get("extended", {})
                .get("representative", "")
                .lower()
            )
            catitem = SetupTreeWidgetItem(cat, display_order, representative)
            catitem.setToolTip(
                self.col_index["NAME"], self._setupinfo[cat].get("description", "")
            )
            f = catitem.font(0)
            f.setBold(True)
            catitem.setFont(self.col_index["NAME"], f)
            catitem.setIcon(self.col_index["NAME"], self.groupIcon)
            self._catitems[cat] = catitem
            if add_cat:
                self.tree.addTopLevelItem(catitem)
                catitem.setExpanded(True)
        else:
            catitem = self._catitems[cat]

        # create a tree node for the device
        devitem = QTreeWidgetItem(catitem, [devname, "", "", ""], DEVICE_TYPE)

        devitem.setForeground(
            self.col_index["NAME"], self.lowlevelBrush[lowlevel_device]
        )
        devitem.setFont(self.col_index["NAME"], self.lowlevelFont[lowlevel_device])

        if failure:
            short_failure = failure.split("\n")[0]
            devitem.setText(
                self.col_index["STATUS"], f"creating device failed: {short_failure}"
            )
            if self.useicons:
                devitem.setIcon(self.col_index["NAME"], self.statusIcon[ERROR])
        else:
            if self.useicons:
                devitem.setIcon(self.col_index["NAME"], self.statusIcon[OK])

        devitem.setToolTip(self.col_index["NAME"], params.get("description", ""))
        self._devitems[ldevname] = devitem
        # fill the device info with dummy values, will be populated below
        self._devinfo[ldevname] = DevInfo(devname, failure=failure)

        # let the cache handler process all properties
        for key, value in params.items():
            self.on_client_cache((0, ldevname + "/" + key, OP_TELL, cache_dump(value)))

    def on_client_setup(self, setuplists):
        # update setup tooltips
        self._read_setup_info(setuplists)
        for i in range(self.tree.topLevelItemCount()):
            catitem = self.tree.topLevelItem(i)
            cat = catitem.text(self.col_index["NAME"])
            catitem.setToolTip(
                self.col_index["NAME"], self._setupinfo[cat].get("description", "")
            )

    def on_client_device(self, data):
        (action, devlist) = data
        if not devlist:
            return
        if action == "create":
            for devname in devlist:
                self._create_device_item(devname, add_cat=True)
            self.tree.sortItems(self.col_index["NAME"], Qt.SortOrder.AscendingOrder)
            self._update_view()
        elif action == "failed":
            for devname, error in devlist.items():
                self._create_device_item(devname, add_cat=True, failure=error)
            self.tree.sortItems(self.col_index["NAME"], Qt.SortOrder.AscendingOrder)
            self._update_view()
        elif action == "destroy":
            self._store_view()
            for devname in devlist:
                ldevname = devname.lower()
                if ldevname in self._devitems:
                    # remove device item and cached info...
                    item = self._devitems[ldevname]
                    del self._devitems[ldevname]
                    del self._devinfo[ldevname]
                    self._devparamitems.pop(ldevname, None)
                    try:
                        catitem = item.parent()
                    except RuntimeError:
                        # Qt object has already been destroyed
                        pass
                    else:
                        catitem.removeChild(item)
                        # remove category item if it has no further children
                        if catitem.childCount() == 0:
                            self.tree.takeTopLevelItem(
                                self.tree.indexOfTopLevelItem(catitem)
                            )
                            del self._catitems[catitem.text(0)]
            self._update_view()

    def on_client_cache(self, data):
        (time, key, op, value) = data
        if "/" not in key:
            return
        ldevname, subkey = key.rsplit("/", 1)
        if ldevname not in self._devinfo:
            return
        if ldevname in self._control_dialogs:
            self._control_dialogs[ldevname].on_cache_params(subkey, value)
        devitem = self._devitems[ldevname]
        devinfo = self._devinfo[ldevname]
        if devinfo.failure:
            # do not present any info for nonexisting devices
            return
        if subkey == "value":
            if time < devinfo.valtime:
                return
            if not value:
                fvalue = ""
            else:
                fvalue = cache_load(value)
                if isinstance(fvalue, list):
                    fvalue = tuple(fvalue)
            devinfo.value = fvalue
            devinfo.expired = op != OP_TELL
            devinfo.valtime = time
            fmted = devinfo.fmtValUnit()
            devitem.setText(1, fmted)
            devitem.setForeground(
                self.col_index["VALUE"], self.valueBrush[devinfo.expired, devinfo.fixed]
            )
            if (
                not devitem.parent().isExpanded()
                and ldevname == devitem.parent().representative
            ):
                devitem.parent().setText(self.col_index["VALUE"], fmted)
        elif subkey == "target":
            if time < devinfo.valtime:
                return
            if not value:
                fvalue = ""
            else:
                fvalue = cache_load(value)
                if isinstance(fvalue, list):
                    fvalue = tuple(fvalue)
            devinfo.target = fvalue
            fmted = devinfo.fmtTargetUnit()
            devitem.setText(self.col_index["TARGET"], fmted)
        elif subkey == "status":
            if time < devinfo.stattime:
                return
            status = (UNKNOWN, "?") if not value else cache_load(value)
            devinfo.status = status
            devinfo.stattime = time
            devitem.setText(3, str(status[1]))
            if status[0] not in self.statusIcon:
                # old or wrong status constant
                return
            if self.useicons:
                devitem.setIcon(0, self.statusIcon[status[0]])
                devitem.setForeground(3, self.fgBrush[status[0]])
                devitem.setBackground(3, self.bgBrush[status[0]])
            else:
                devitem.setForeground(0, self.fgBrush[BUSY])
                devitem.setBackground(0, self.bgBrush[status[0]])
            if not devitem.parent().isExpanded():
                item = devitem.parent()
                item.setBackground(0, self.bgBrush[self._getHighestStatus(item)])
            else:
                devitem.parent().setBackground(0, self.bgBrush[OK])
        elif subkey == "fmtstr":
            if not value:
                return
            devinfo.fmtstr = cache_load(value)
            devitem.setText(self.col_index["VALUE"], devinfo.fmtValUnit())
            devitem.setText(self.col_index["TARGET"], devinfo.fmtTargetUnit())
        elif subkey == "unit":
            if not value:
                value = "''"
            devinfo.unit = cache_load(value)
            devitem.setText(self.col_index["VALUE"], devinfo.fmtValUnit())
            devitem.setText(self.col_index["TARGET"], devinfo.fmtTargetUnit())
        elif subkey == "fixed":
            if not value:
                value = "''"
            devinfo.fixed = bool(cache_load(value))
            devitem.setForeground(
                self.col_index["VALUE"], self.valueBrush[devinfo.expired, devinfo.fixed]
            )
        elif subkey == "classes":
            if not value:
                value = "[]"
            devinfo.classes = set(cache_load(value))
        elif subkey == "description":
            devitem.setToolTip(self.col_index["NAME"], cache_load(value or "''"))

        if (
            "nicos_ess.devices.sample.EssSample" in devinfo.classes
            and subkey == "value"
        ):
            no_sample = not str(devinfo.value or "").strip()
            value_column = self.col_index["VALUE"]
            devitem.setIcon(
                value_column, self.statusIcon[WARN] if no_sample else QIcon()
            )
            devitem.setToolTip(value_column, "No sample selected" if no_sample else "")
            devitem.setText(
                value_column,
                "No sample selected" if no_sample else devinfo.fmtValUnit(),
            )

        if subkey in self.param_display.get(ldevname, ()):
            if not devinfo.params:
                devinfo.params = self.client.getDeviceParamInfo(devinfo.name)
            value = devinfo.fmtParam(subkey, cache_load(value))
            if subkey not in self._devparamitems.setdefault(ldevname, {}):
                devitem = self._devitems[ldevname]
                self._devparamitems[ldevname][subkey] = QTreeWidgetItem(
                    devitem, [subkey, value, ""], PARAM_TYPE
                )
                devitem.setExpanded(True)
            else:
                self._devparamitems[ldevname][subkey].setText(
                    self.col_index["VALUE"], value
                )

        # If a dialog is open pass the changes to it.
        if ldevname in self._control_dialogs:
            self._control_dialogs[ldevname].on_cache(time, subkey, op, value)

    def on_tree_itemExpanded(self, item):
        if item.type() == SETUP_TYPE:
            item.setText(self.col_index["VALUE"], "")
        item.setBackground(self.col_index["NAME"], self.bgBrush[OK])

    def _getHighestStatus(self, item):
        retval = OK
        for i in range(item.childCount()):
            lstatus = self._devinfo[
                item.child(i).text(self.col_index["NAME"]).lower()
            ].status[0]
            retval = max(retval, lstatus)
        return retval

    def on_tree_itemCollapsed(self, item):
        if item.type() == SETUP_TYPE:
            item.setBackground(
                self.col_index["NAME"], self.bgBrush[self._getHighestStatus(item)]
            )
            if item.representative:
                item.setText(
                    self.col_index["VALUE"],
                    self._devitems[item.representative].text(self.col_index["VALUE"]),
                )

    def on_tree_customContextMenuRequested(self, point):
        item = self.tree.itemAt(point)
        if item is None:
            return
        if item.type() == DEVICE_TYPE:
            self._menu_dev = item.text(self.col_index["NAME"])
            ldevname = self._menu_dev.lower()
            devinfo = self._devinfo[ldevname]
            point = self.tree.viewport().mapToGlobal(point)
            if devinfo.failure:
                self.devmenu_failed.popup(point)
            elif (
                "nicos.core.device.Moveable" in devinfo.classes
                and not self.client.viewonly
            ):
                self.devmenu.popup(point)
            elif "nicos.core.device.Readable" in devinfo.classes:
                self.devmenu_ro.popup(point)

    @pyqtSlot()
    def on_actionRetryCreate_triggered(self):
        if self._menu_dev:
            self.exec_command(f"CreateDevice({self._menu_dev!r})")

    @pyqtSlot()
    def on_actionShutDown_triggered(self):
        if self._menu_dev:
            if self._devinfo[self._menu_dev.lower()].failure:
                # it doesn't need to be shut down, just remove the tree item
                self.on_client_device(("destroy", [self._menu_dev]))
                return
            if self.askQuestion(
                "This will unload the device until the setup is loaded again. Proceed?"
            ):
                self.exec_command(f"RemoveDevice({self._menu_dev!r})", ask_queue=False)

    @pyqtSlot()
    def on_actionReset_triggered(self):
        if self._menu_dev:
            self.exec_command(f"reset({self._menu_dev!r})")

    @pyqtSlot()
    def on_actionFix_triggered(self):
        if self._menu_dev:
            reason, ok = QInputDialog.getText(
                self, "Fix", f"Please enter the reason for fixing {self._menu_dev}:"
            )
            if not ok:
                return
            self.exec_command(f"fix({self._menu_dev!r}, {reason!r})")

    @pyqtSlot()
    def on_actionRelease_triggered(self):
        if self._menu_dev:
            self.exec_command(f"release({self._menu_dev!r})")

    @pyqtSlot()
    def on_actionStop_triggered(self):
        if self._menu_dev:
            self.exec_command(f"stop({self._menu_dev!r})", immediate=True)

    @pyqtSlot()
    def on_actionMove_triggered(self):
        if self._menu_dev:
            self._open_control_dialog(self._menu_dev)

    @pyqtSlot()
    def on_actionHelp_triggered(self):
        if self._menu_dev:
            self.client.eval(f"session.showHelp(session.devices[{self._menu_dev!r}])")

    @pyqtSlot()
    def on_actionPlotHistory_triggered(self):
        if self._menu_dev:
            self.plot_history(self._menu_dev)

    def on_tree_itemActivated(self, item, column):
        if item.type() == DEVICE_TYPE:
            devname = item.text(self.col_index["NAME"])
            failure = self._devinfo[devname.lower()].failure
            if failure:
                if self.askQuestion(
                    "This device could not be created due to "
                    f"the following error:\n\n{failure}\n\nDo you "
                    "want to retry creating it?"
                ):
                    self.exec_command(f"CreateDevice({devname!r})")
            else:
                self._open_control_dialog(devname)
        elif item.type() == PARAM_TYPE:
            devname = item.parent().text(self.col_index["NAME"])
            dlg = self._open_control_dialog(devname)
            dlg.editParam(item.text(self.col_index["NAME"]))

    def _open_control_dialog(self, devname):
        ldevname = devname.lower()
        if ldevname in self._control_dialogs:
            dlg = self._control_dialogs[ldevname]
            if dlg.isVisible():
                dlg.activateWindow()
                return dlg
        devinfo = self._devinfo[ldevname]
        item = self._devitems[ldevname]

        classes = self.client.eval(f"session.getDevice({devname!r}).classes", [])

        if (
            "nicos_ess.devices.epics.pva.motor.EpicsMotor" in classes
            and "nicos_ess.devices.epics.pva.motor.EpicsJogMotor" not in classes
        ):
            dlg = MotorDialog(
                self, devname, devinfo, item, self.log, self._show_lowlevel
            )
        elif classes and classes[0] in (
            "nicos_ess.devices.epics.chopper.EssChopper",
            "nicos_ess.devices.epics.chopper.EssT0Chopper",
        ):
            dlg = ChopperDialog(
                self, devname, devinfo, item, self.log, self._show_lowlevel
            )
        elif (
            classes
            and classes[0] == "nicos_ess.loki.devices.cetoni_pump.CetoniPumpLinkedMode"
        ):
            dlg = CetoniLinkedDialog(
                self, devname, devinfo, item, self.log, self._show_lowlevel
            )
        elif classes and classes[0] == "nicos_ess.devices.sample.EssSample":
            dlg = SampleDialog(
                self, devname, devinfo, item, self.log, self._show_lowlevel
            )
        else:
            dlg = ControlDialog(
                self, devname, devinfo, item, self.log, self._show_lowlevel
            )
        dlg.closed.connect(self._control_dialog_closed)
        dlg.rejected.connect(dlg.close)
        self._control_dialogs[ldevname] = dlg
        dlg.show()
        return dlg

    def _control_dialog_closed(self, ldevname):
        dlg = self._control_dialogs.pop(ldevname, None)
        if dlg:
            dlg.deleteLater()

    # API shared with ControlDialog
    def exec_command(self, command, ask_queue=True, immediate=False):
        if ask_queue and not immediate and self._current_status != "idle":
            qwindow = ScriptExecQuestion()
            result = qwindow.exec()
            if result == QMessageBox.StandardButton.Cancel:
                return
            elif result == QMessageBox.StandardButton.Apply:
                immediate = True
        if immediate:
            self.client.tell("exec", command)
            self._exec_reqid = None  # no request assigned to this command
        else:
            self._exec_reqid = self.client.run(command)

    def plot_history(self, dev):
        if self.mainwindow.history_wintype is not None:
            win = self.mainwindow.createWindow(self.mainwindow.history_wintype)
            if win:
                panel = win.getPanel("History viewer")
                panel.newView(dev)
                showPanel(panel)
