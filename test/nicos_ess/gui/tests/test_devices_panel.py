"""Tests for the real ESS DevicesPanel driven by the shared fake daemon."""

from __future__ import annotations

import numpy as np
import pytest

from nicos.guisupport.qt import QApplication, QLineEdit, Qt, QTimer
from test.nicos_ess.gui.doubles import DeviceSpec
from test.nicos_ess.gui.helpers import (
    get_panel_by_class,
    single_panel_guiconfig_string,
)

guiconfig_string = single_panel_guiconfig_string(
    "nicos_ess.gui.panels.devices.DevicesPanel"
)

VISIBLE_DEVICE_PARAMS = {
    "value": 1.0,
    "status": (200, ""),
    "visibility": ("namespace", "devlist"),
}
FORMATTED_VALUE_PARAMS = {
    **VISIBLE_DEVICE_PARAMS,
    "fmtstr": "%.1f",
    "unit": "mm",
}


def _tas_device(params):
    return DeviceSpec(name="tas", valuetype=float, params=params)


def _setup_item(panel, name):
    for index in range(panel.tree.topLevelItemCount()):
        item = panel.tree.topLevelItem(index)
        if item.text(panel.col_index["NAME"]) == name:
            return item
    raise AssertionError(f"setup item {name!r} not found")


def _device_item(panel, name):
    for setup_index in range(panel.tree.topLevelItemCount()):
        setup_item = panel.tree.topLevelItem(setup_index)
        for device_index in range(setup_item.childCount()):
            item = setup_item.child(device_index)
            if item.text(panel.col_index["NAME"]) == name:
                return item
    raise AssertionError(f"device item {name!r} not found")


def test_device_appears_after_connect(gui_window_factory, fake_daemon, qtbot):
    """A device registered before connect shows up in the visible tree."""
    fake_daemon.add_device(
        _tas_device(VISIBLE_DEVICE_PARAMS),
        setup="instrument",
        loaded=True,
    )

    window = gui_window_factory(guiconfig_string=guiconfig_string)
    panel = get_panel_by_class(window, "nicos_ess.gui.panels.devices.DevicesPanel")

    qtbot.waitUntil(lambda p=panel: p.tree.topLevelItemCount() == 1, timeout=2000)

    setup_item = _setup_item(panel, "instrument")
    assert setup_item.childCount() == 1
    assert setup_item.child(0).text(panel.col_index["NAME"]) == "tas"


def test_connect_shows_each_device_with_its_own_cache_values(
    gui_window_factory, fake_daemon, qtbot
):
    # sth is a prefix of sth_offset, and Omega has upper case in its name.
    values = {"sth": 1.0, "sth_offset": 2.0, "Omega": 3.0}
    fake_daemon.add_setup("instrument", loaded=True, devices=["broken"])
    fake_daemon.device_failures["broken"] = "could not connect to the controller"
    for name, value in values.items():
        fake_daemon.add_device(
            DeviceSpec(
                name=name,
                valuetype=float,
                params={**FORMATTED_VALUE_PARAMS, "value": value},
            ),
            setup="instrument",
            loaded=True,
        )

    window = gui_window_factory(guiconfig_string=guiconfig_string)
    panel = get_panel_by_class(window, "nicos_ess.gui.panels.devices.DevicesPanel")

    for name, value in values.items():
        qtbot.waitUntil(
            lambda name=name, value=value: (
                _device_item(panel, name).text(panel.col_index["VALUE"])
                == f"{value:.1f} mm"
            ),
            timeout=2000,
        )
    broken = _device_item(panel, "broken")
    assert "could not connect" in broken.text(panel.col_index["STATUS"])
    # The client itself asks for session/mastersetup on connect.
    cache_queries = [
        args[0]
        for command, args in fake_daemon.command_log
        if command == "getcachekeys" and args[0] != "session/mastersetup"
    ]
    assert cache_queries == [""]


@pytest.mark.parametrize("value_type", [float, np.float64], ids=["python", "numpy"])
def test_cache_event_updates_panel(gui_window_factory, fake_daemon, qtbot, value_type):
    """Cache events flow through the real event thread into the visible tree."""
    fake_daemon.add_device(
        _tas_device(FORMATTED_VALUE_PARAMS),
        setup="instrument",
        loaded=True,
    )

    window = gui_window_factory(guiconfig_string=guiconfig_string)
    panel = get_panel_by_class(window, "nicos_ess.gui.panels.devices.DevicesPanel")
    item = _device_item(panel, "tas")

    # These exact strings prove the seeded fmtstr/unit are honored.
    qtbot.waitUntil(
        lambda tree_item=item: tree_item.text(panel.col_index["VALUE"]) == "1.0 mm",
        timeout=2000,
    )

    with np.printoptions(legacy=False):
        fake_daemon.push_cache("tas/value", value_type(7.5), timestamp=100.0)

    # These exact strings prove the seeded fmtstr/unit are honored.
    qtbot.waitUntil(
        lambda tree_item=item: tree_item.text(panel.col_index["VALUE"]) == "7.5 mm",
        timeout=2000,
    )


def test_enter_confirms_the_parameter_dialog(gui_window_factory, fake_daemon, qtbot):
    fake_daemon.add_device(
        DeviceSpec(
            name="channel",
            valuetype=float,
            params={**VISIBLE_DEVICE_PARAMS, "num_bins": 50},
            param_info={
                "num_bins": {
                    "type": int,
                    "settable": True,
                    "userparam": True,
                    "unit": "",
                    "description": "",
                }
            },
        ),
        setup="instrument",
        loaded=True,
    )
    fake_daemon.evals["session.getDevice('channel').classes"] = [
        "nicos.core.device.Readable"
    ]
    window = gui_window_factory(guiconfig_string=guiconfig_string)
    panel = get_panel_by_class(window, "nicos_ess.gui.panels.devices.DevicesPanel")
    qtbot.waitUntil(lambda: "channel" in panel._devinfo, timeout=2000)
    dialog = panel._open_control_dialog("channel")

    def type_and_press_enter():
        field = QApplication.activeModalWidget().findChild(QLineEdit)
        field.clear()
        qtbot.keyClicks(field, "100")
        qtbot.keyClick(field, Qt.Key.Key_Return)

    QTimer.singleShot(0, type_and_press_enter)
    table = dialog.param_table
    table.edit_param(table.paramItems["num_bins"])
    dialog.close()

    qtbot.waitUntil(lambda: bool(fake_daemon.sent_calls()), timeout=2000)
    assert fake_daemon.sent_calls() == [("set", "channel", "num_bins", 100)]
