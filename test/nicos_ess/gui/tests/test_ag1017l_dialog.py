"""The AG1017L opens the generic control dialog of the DevicesPanel."""

from __future__ import annotations

import pytest

from nicos.core.params import oneof
from nicos.guisupport.qt import QPushButton
from nicos_ess.devices.epics.ag1017l import RfGeneratorAG1017L
from nicos_ess.gui.panels.devices import ControlDialog
from test.nicos_ess.gui.doubles import DeviceSpec
from test.nicos_ess.gui.helpers import (
    get_panel_by_class,
    single_panel_guiconfig_string,
)

PANEL = "nicos_ess.gui.panels.devices.DevicesPanel"
# what the daemon reports for the device's own parameters
DEVICE_PARAMS = {
    "auto_control": True,
    "has_control": "Read only",
    "comms": "Comms OK",
    "status_word": 0,
    "forward_power": 0.0,
    "reflected_power": 0.0,
    "load_power": 0.0,
    "temperature": 25.0,
    "frequency": 13_560_000,
    "op_mode": "Normal",
    "gain_mode": "AGC",
    "agc_level": 0.0,
    "mgc_level": 0.0,
    "sweep_start_freq": 10_000,
    "sweep_end_freq": 15_000_000,
    "sweep_time": 1.0,
    "sweep_mode": "Continuous",
    "ramp_start_power": 1.0,
    "ramp_dwell_power": 1.0,
    "ramp_rate": 1.0,
    "ramp_time": 1.0,
    "pulse_power1": 0.0,
    "pulse_power2": 0.0,
    "pulse_time1": 1,
    "pulse_time2": 1,
    "pulse_count": 0,
}
guiconfig_string = single_panel_guiconfig_string(PANEL)


@pytest.fixture
def dialog(gui_window_factory, fake_daemon, qtbot):
    fake_daemon.add_device(
        DeviceSpec(
            name="ag1017l",
            valuetype=oneof("off", "on"),
            params={
                "value": "off",
                "target": "off",
                "unit": "",
                "fmtstr": "%s",
                "status": (200, "RF off, read only"),
                "visibility": ("namespace", "devlist"),
                "description": "AG1017L RF generator",
                **DEVICE_PARAMS,
            },
            param_info={
                pn: p.serialize() for pn, p in RfGeneratorAG1017L.parameters.items()
            },
        ),
        setup="spin_flipper",
        loaded=True,
    )
    fake_daemon.evals["session.getDevice('ag1017l').classes"] = [
        "nicos_ess.devices.epics.ag1017l.RfGeneratorAG1017L",
        "nicos.devices.abstract.MappedMoveable",
        "nicos.core.device.Moveable",
    ]
    window = gui_window_factory(guiconfig_string=guiconfig_string)
    panel = get_panel_by_class(window, PANEL)
    qtbot.waitUntil(lambda: "ag1017l" in panel._devinfo, timeout=2000)
    dialog = panel._open_control_dialog("ag1017l")
    yield dialog
    dialog.close()


def target_buttons(dialog):
    return {b.text(): b for b in dialog.target.findChildren(QPushButton)}


def test_uses_the_generic_dialog(dialog):
    assert isinstance(dialog, ControlDialog)
    assert set(target_buttons(dialog)) == {"off", "on"}


def test_the_buttons_switch_rf(dialog, fake_daemon):
    target_buttons(dialog)["on"].click()
    target_buttons(dialog)["off"].click()
    assert "move(ag1017l, 'on')" in fake_daemon.sent_scripts()
    assert "move(ag1017l, 'off')" in fake_daemon.sent_scripts()


def test_all_parameters_are_listed_and_settings_editable(dialog):
    items = dialog.param_table.paramItems
    info = dialog.param_table.param_info
    assert set(DEVICE_PARAMS) <= set(items)
    settable = {name for name in DEVICE_PARAMS if info[name]["settable"]}
    assert settable == {
        "auto_control",
        "has_control",
        "frequency",
        "op_mode",
        "gain_mode",
        "agc_level",
        "mgc_level",
        "sweep_start_freq",
        "sweep_end_freq",
        "sweep_time",
        "sweep_mode",
        "ramp_start_power",
        "ramp_dwell_power",
        "ramp_rate",
        "ramp_time",
        "pulse_power1",
        "pulse_power2",
        "pulse_time1",
        "pulse_time2",
        "pulse_count",
    }
