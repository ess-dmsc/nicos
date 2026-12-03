import pytest

from nicos.devices.generic import LockedDevice
from nicos_ess.devices.epics.pva import epics_common
from nicos_ess.estia.devices.multiline import MultilineChannel, MultilineController
from nicos_ess.estia.devices.selene import SeleneMetrology, SeleneRobot
from test.nicos_ess.test_devices.doubles import HarnessLinearAxis
from test.nicos_ess.test_devices.doubles.epics_pva_backend import FakeEpicsBackend
from test.nicos_ess.test_devices.doubles.harness_devices import HarnessReadable


# simple wrapper to streamline device setup
def _create_master(daemon_device_harness, devcls, /, *args, **kwargs):
    return daemon_device_harness.create_master(devcls, *args, **kwargs)


PV_ROOT = "SIM:MUL:"


@pytest.fixture
def fake_backend(monkeypatch):
    backend = FakeEpicsBackend()
    monkeypatch.setattr(
        epics_common, "create_wrapper", lambda timeout, use_pva: backend
    )
    backend.value_choices[f"{PV_ROOT}MeasState-R"] = [
        "Idle",
        "Requested",
        "Measuring",
        "Processing",
        "Error",
    ]
    backend.values[f"{PV_ROOT}FrontEndSplitter-S"] = "1"
    backend.values[f"{PV_ROOT}FESOption-S"] = "1"
    backend.values[f"{PV_ROOT}MeasStart-S"] = "1"
    backend.values[f"{PV_ROOT}AlignmentStart-S"] = "1"
    backend.values[f"{PV_ROOT}DataLenLength-R"] = list()
    backend.values[f"{PV_ROOT}AlignDataMin-R"] = list()
    backend.values[f"{PV_ROOT}AlignDataMax-R"] = list()
    backend.values[f"{PV_ROOT}DataLenAnErr-R"] = list()
    backend.values[f"{PV_ROOT}DataLenBeamInt-R"] = list()
    backend.values[f"{PV_ROOT}DataLenTempErr-R"] = list()
    backend.values[f"{PV_ROOT}DataLenMoveErr-R"] = list()
    backend.values[f"{PV_ROOT}DataLenIntensErr-R"] = list()
    backend.values[f"{PV_ROOT}DataLenUSBErr-R"] = list()
    backend.values[f"{PV_ROOT}DataLenDLLErr-R"] = list()
    backend.values[f"{PV_ROOT}DataLenLSpeedErr-R"] = list()
    backend.values[f"{PV_ROOT}DataLenLTempErr-R"] = list()
    backend.values[f"{PV_ROOT}DataLenDAQErr-R"] = list()
    backend.values[f"{PV_ROOT}MeasCounter-R"] = list()
    backend.values[f"{PV_ROOT}Gains-R"] = list()
    backend.values[f"{PV_ROOT}MeasEnableChannel-S"] = list()
    backend.values[f"{PV_ROOT}SelectedChannels-R"] = list()

    return backend


@pytest.fixture
def multiline_setup(daemon_device_harness):
    interferometer = (
        _create_master(
            daemon_device_harness,
            MultilineController,
            name="interferometer",
        ),
    )
    return {"interferometer": interferometer}


def _create_pair(device_harness):
    return device_harness.create_pair(
        MultilineController,
        name="interferometer",
        shared={
            "readpv": PV_ROOT,
            "pvprefix": PV_ROOT,
            "monitor": True,
            "pva": True,
        },
    )


@pytest.fixture
def selene_setup(device_harness, daemon_device_harness, fake_backend, monkeypatch):
    monkeypatch.setattr(SeleneRobot, "load_data", lambda file: "dummy")
    sg1_robot_pos = (
        _create_master(
            daemon_device_harness,
            HarnessLinearAxis,
            name="sg1_robot_pos",
        ),
    )
    sg1_robot_vert = (
        _create_master(
            daemon_device_harness,
            HarnessLinearAxis,
            name="sg1_robot_vert",
        ),
    )
    sg1_screwdriver_adjust_1 = (
        _create_master(
            daemon_device_harness,
            HarnessLinearAxis,
            name="sg1_screwdriver_adjust_1",
        ),
    )
    sg1_screwdriver_approach_1 = (
        _create_master(
            daemon_device_harness,
            HarnessLinearAxis,
            name="sg1_screwdriver_approach_1",
        ),
    )
    sg1_screwdriver_hex_state_1 = (
        _create_master(
            daemon_device_harness,
            HarnessReadable,
            name="sg1_screwdriver_hex_state_1",
        ),
    )
    sg1_screwdriver_adjust_2 = (
        _create_master(
            daemon_device_harness,
            HarnessLinearAxis,
            name="sg1_screwdriver_adjust_2",
        ),
    )
    sg1_screwdriver_approach_2 = (
        _create_master(
            daemon_device_harness,
            HarnessLinearAxis,
            name="sg1_screwdriver_approach_2",
        ),
    )
    sg1_screwdriver_hex_state_2 = (
        _create_master(
            daemon_device_harness,
            HarnessReadable,
            name="sg1_screwdriver_hex_state_2",
        ),
    )

    sr1 = (
        _create_master(
            daemon_device_harness,
            SeleneRobot,
            description="Selene 1 Robot",
            position_data="dummy",
            engaged1=0.00,
            retracted1=27.10,
            engaged2=0.00,
            retracted2=28.10,
            delta12=358.7,
            move_x="sg1_robot_pos",
            move_z="sg1_robot_vert",
            adjust1="sg1_screwdriver_adjust_1",
            approach1="sg1_screwdriver_approach_1",
            hex_state1="sg1_screwdriver_hex_state_1",
            adjust2="sg1_screwdriver_adjust_2",
            approach2="sg1_screwdriver_approach_2",
            hex_state2="sg1_screwdriver_hex_state_2",
            vertical_screws=(1, 2, 4),
            unit="Item/Group",
        ),
    )
    meas_cart_approach1 = (
        _create_master(
            daemon_device_harness,
            HarnessLinearAxis,
            name="meas_cart_approach1",
        ),
    )
    meas_cart_position1 = (
        (
            _create_master(
                daemon_device_harness,
                HarnessLinearAxis,
                name="meas_cart_position1",
            ),
        ),
    )
    m_cart = (
        _create_master(
            daemon_device_harness,
            LockedDevice,
            name="m_cart",
            device="meas_cart_position1",
            lock="meas_cart_approach1",
            unlockvalue=30.0,
            lockvalue=180.0,
        ),
    )
    interferometer, _ = _create_pair(device_harness)
    ch_u_h1 = (
        _create_master(
            daemon_device_harness,
            MultilineChannel,
            name="ch_u_h1",
            controller=interferometer,
        ),
    )
    ch_u_h2 = (
        _create_master(
            daemon_device_harness,
            MultilineChannel,
            name="ch_u_h2",
            controller=interferometer,
        ),
    )
    ch_d_h1 = (
        _create_master(
            daemon_device_harness,
            MultilineChannel,
            name="ch_d_h1",
            controller=interferometer,
        ),
    )
    ch_d_h2 = (
        _create_master(
            daemon_device_harness,
            MultilineChannel,
            name="ch_d_h2",
            controller=interferometer,
        ),
    )
    ch_u_v1 = (
        _create_master(
            daemon_device_harness,
            MultilineChannel,
            name="ch_u_v1",
            controller=interferometer,
        ),
    )
    ch_u_v2 = (
        _create_master(
            daemon_device_harness,
            MultilineChannel,
            name="ch_u_v2",
            controller=interferometer,
        ),
    )
    ch_d_v1 = (
        _create_master(
            daemon_device_harness,
            MultilineChannel,
            name="ch_d_v1",
            controller=interferometer,
        ),
    )
    ch_d_v2 = (
        _create_master(
            daemon_device_harness,
            MultilineChannel,
            name="ch_d_v2",
            controller=interferometer,
        ),
    )
    sm1 = (
        _create_master(
            daemon_device_harness,
            SeleneMetrology,
            name="sm1",
            m_cart="m_cart",
            interferometer=interferometer,
            ch_u_h1="ch_u_h1",
            ch_u_h2="ch_u_h2",
            ch_d_h1="ch_d_h1",
            ch_d_h2="ch_d_h2",
            ch_u_v1="ch_u_v1",
            ch_u_v2="ch_u_v2",
            ch_d_v1="ch_d_v1",
            ch_d_v2="ch_d_v2",
        ),
    )

    devices = {
        "sg1_robot_pos": sg1_robot_pos,
        "sg1_robot_vert": sg1_robot_vert,
        "sg1_screwdriver_adjust_1": sg1_screwdriver_adjust_1,
        "sg1_screwdriver_approach_1": sg1_screwdriver_approach_1,
        "sg1_screwdriver_hex_state_1": sg1_screwdriver_hex_state_1,
        "sg1_screwdriver_adjust_2": sg1_screwdriver_adjust_2,
        "sg1_screwdriver_approach_2": sg1_screwdriver_approach_2,
        "sg1_screwdriver_hex_state_2": sg1_screwdriver_hex_state_2,
        "sr1": sr1,
        "meas_cart_approach1": meas_cart_approach1,
        "meas_cart_position1": meas_cart_position1,
        "m_cart": m_cart,
        "interferometer": interferometer,
        "ch_u_h1": ch_u_h1,
        "ch_u_h2": ch_u_h2,
        "ch_d_h1": ch_d_h1,
        "ch_d_h2": ch_d_h2,
        "ch_u_v1": ch_u_v1,
        "ch_u_v2": ch_u_v2,
        "ch_d_v1": ch_d_v1,
        "ch_d_v2": ch_d_v2,
        "sm1": sm1,
    }

    return devices


class TestSeleneRobot:
    def test_devices_created(self, selene_setup):
        devices = selene_setup
        assert devices["sr1"]
        assert devices["sm1"]
        assert devices["interferometer"]
