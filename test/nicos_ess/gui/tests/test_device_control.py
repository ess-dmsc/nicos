"""Device dialogs opened through the main window, in a GUI without a devices panel."""

from __future__ import annotations

import pytest

from nicos.clients.base import ConnectionData
from nicos_ess.gui.device_control import dialog_class
from nicos_ess.gui.dialogs.control import ControlDialog
from nicos_ess.gui.dialogs.motor import MotorDialog
from test.nicos_ess.gui.doubles import DeviceSpec
from test.nicos_ess.gui.helpers import single_panel_guiconfig_string

guiconfig_string = single_panel_guiconfig_string(
    "nicos_ess.gui.panels.empty.EmptyPanel"
)

EPICS_MOTOR = "nicos_ess.devices.epics.pva.motor.EpicsMotor"


@pytest.fixture
def window(gui_window_factory, fake_daemon, qtbot):
    fake_daemon.add_device(
        DeviceSpec(
            name="temp",
            valuetype=float,
            params={"value": 1.5, "unit": "K", "fmtstr": "%.1f", "status": (200, "")},
        ),
        setup="cryo",
        loaded=True,
    )
    fake_daemon.evals["session.getDevice('temp').classes"] = [
        "nicos.core.device.Readable"
    ]
    window = gui_window_factory(guiconfig_string=guiconfig_string)
    qtbot.waitUntil(lambda: window.client.isconnected, timeout=2000)
    yield window
    for dialog in list(window.device_control.dialogs.values()):
        dialog.close()


def test_open_without_devices_panel(window):
    dialog = window.device_control.open_dialog("temp")
    assert isinstance(dialog, ControlDialog)
    assert dialog.valuelabel.text() == "1.5 K"


def test_one_dialog_per_device(window, qtbot):
    control = window.device_control
    first = control.open_dialog("temp")
    assert control.open_dialog("Temp") is first
    first.close()
    qtbot.waitUntil(lambda: "temp" not in control.dialogs)
    assert control.open_dialog("temp") is not first


def test_dialog_greys_out_until_its_device_is_back(window, fake_daemon, qtbot):
    control = window.device_control
    old = control.open_dialog("temp")
    fake_daemon.push("device", ("destroy", ["temp"]))
    qtbot.waitUntil(lambda: not old.isEnabled())
    assert control.dialogs["temp"] is old

    fake_daemon.push("device", ("create", ["temp"]))
    qtbot.waitUntil(lambda: control.dialogs["temp"] is not old)
    assert control.dialogs["temp"].isEnabled()
    assert control.dialogs["temp"].isVisible()


def test_dialog_greys_out_until_the_client_reconnects(window, qtbot):
    control = window.device_control
    old = control.open_dialog("temp")
    window.client.disconnect()
    qtbot.waitUntil(lambda: not old.isEnabled())
    # The event thread of the old connection must be gone, as it is when a
    # real daemon restarts, otherwise it reports a disconnect after the new
    # connect.
    qtbot.waitUntil(lambda: not window.client.event_thread.is_alive())

    window.client.connect(ConnectionData("fake", 0, "test", "test"))
    qtbot.waitUntil(lambda: control.dialogs["temp"] is not old)
    assert control.dialogs["temp"].isEnabled()


@pytest.mark.parametrize(
    "classes, expected",
    [
        ([EPICS_MOTOR, "nicos.core.device.Moveable"], MotorDialog),
        (["some.MotorSubclass", EPICS_MOTOR], ControlDialog),
        ([], ControlDialog),
    ],
)
def test_dialog_class(classes, expected):
    assert dialog_class(classes) is expected
