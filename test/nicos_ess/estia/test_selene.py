import numpy as np
import pytest

from nicos import session
from nicos.core.mixins import HasOffset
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
    backend.values[f"{PV_ROOT}MeasState-R.SEVR"] = 0
    backend.values[f"{PV_ROOT}FrontEndSplitter-S"] = "1"
    backend.values[f"{PV_ROOT}FESOption-S"] = "1"
    backend.values[f"{PV_ROOT}MeasStart-S"] = "0"
    backend.values[f"{PV_ROOT}AlignmentStart-S"] = "1"
    backend.values[f"{PV_ROOT}MeasPreshot-S"] = np.array([1, 1, 1, 1, 1, 1, 1, 1])
    backend.values[f"{PV_ROOT}DataLenLength-R"] = np.array(
        [
            1.0,
            1.0,
            1.0,
            1.0,
            1.0,
            1.0,
            1.0,
            1.0,
        ]
    )
    backend.values[f"{PV_ROOT}AlignDataMin-R"] = np.array([0, 0, 0, 0, 0, 0, 0, 0])
    backend.values[f"{PV_ROOT}AlignDataMax-R"] = np.array([0, 0, 0, 0, 0, 0, 0, 0])
    backend.values[f"{PV_ROOT}MeasCounter-R"] = np.array([0, 0, 0, 0, 0, 0, 0, 0])
    backend.values[f"{PV_ROOT}Gains-R"] = np.array(
        [1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0]
    )
    backend.values[f"{PV_ROOT}MeasEnableChannel-S"] = np.array([1, 1, 1, 1, 1, 1, 1, 1])
    backend.values[f"{PV_ROOT}SelectedChannels-R"] = np.array([1, 1, 1, 1, 1, 1, 1, 1])
    backend.values[f"{PV_ROOT}LstVldDataLenLength-R"] = np.array(
        [1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0]
    )

    # errors
    backend.values[f"{PV_ROOT}DataLenAnErr-R"] = np.array([0, 0, 0, 0, 0, 0, 0, 0])
    backend.values[f"{PV_ROOT}DataLenBeamInt-R"] = np.array([0, 0, 0, 0, 0, 0, 0, 0])
    backend.values[f"{PV_ROOT}DataLenTempErr-R"] = np.array([0, 0, 0, 0, 0, 0, 0, 0])
    backend.values[f"{PV_ROOT}DataLenMoveErr-R"] = np.array([0, 0, 0, 0, 0, 0, 0, 0])
    backend.values[f"{PV_ROOT}DataLenIntensErr-R"] = np.array([0, 0, 0, 0, 0, 0, 0, 0])
    backend.values[f"{PV_ROOT}DataLenUSBErr-R"] = np.array([0, 0, 0, 0, 0, 0, 0, 0])
    backend.values[f"{PV_ROOT}DataLenDLLErr-R"] = np.array([0, 0, 0, 0, 0, 0, 0, 0])
    backend.values[f"{PV_ROOT}DataLenLSpeedErr-R"] = np.array([0, 0, 0, 0, 0, 0, 0, 0])
    backend.values[f"{PV_ROOT}DataLenLTempErr-R"] = np.array([0, 0, 0, 0, 0, 0, 0, 0])
    backend.values[f"{PV_ROOT}DataLenDAQErr-R"] = np.array([0, 0, 0, 0, 0, 0, 0, 0])
    backend.value_choices[f"{PV_ROOT}IsGrouped-R"] = ["NO", "GROUPED"]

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


class HarnessMotor(HasOffset, HarnessLinearAxis):
    def doAdjust(self, oldvalue, newvalue):
        diff = oldvalue - newvalue
        self.offset -= diff


@pytest.fixture
def robot_setup(daemon_device_harness, monkeypatch):
    sg1_robot_pos = (
        _create_master(
            daemon_device_harness,
            HarnessLinearAxis,
            name="sg1_robot_pos",
            abslimits=(0, 7000),
        ),
    )
    sg1_robot_vert = (
        _create_master(
            daemon_device_harness,
            HarnessLinearAxis,
            name="sg1_robot_vert",
            abslimits=(0, 500),
        ),
    )
    sg1_screwdriver_adjust_1 = (
        _create_master(
            daemon_device_harness,
            HarnessMotor,
            name="sg1_screwdriver_adjust_1",
            abslimits=(-1000000, 1000000),
        ),
    )
    sg1_screwdriver_approach_1 = (
        _create_master(
            daemon_device_harness,
            HarnessLinearAxis,
            name="sg1_screwdriver_approach_1",
            abslimits=(0.00, 27.10),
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
            HarnessMotor,
            name="sg1_screwdriver_adjust_2",
            abslimits=(-1000000, 1000000),
        ),
    )
    sg1_screwdriver_approach_2 = (
        _create_master(
            daemon_device_harness,
            HarnessLinearAxis,
            name="sg1_screwdriver_approach_2",
            abslimits=(0.00, 28.10),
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
            position_data="nicos_ess/estia/devices/selene1_data.yml",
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
    }
    return devices


@pytest.fixture
def metrology_setup(device_harness, daemon_device_harness, fake_backend):
    meas_cart_approach1 = (
        _create_master(
            daemon_device_harness,
            HarnessLinearAxis,
            name="meas_cart_approach1",
            abslimits=(0, 180),
        ),
    )
    meas_cart_position1 = (
        (
            _create_master(
                daemon_device_harness,
                HarnessLinearAxis,
                name="meas_cart_position1",
                abslimits=(0, 7000),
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
            channel=1,
        ),
    )
    ch_u_h2 = (
        _create_master(
            daemon_device_harness,
            MultilineChannel,
            name="ch_u_h2",
            controller=interferometer,
            channel=2,
        ),
    )
    ch_d_h1 = (
        _create_master(
            daemon_device_harness,
            MultilineChannel,
            name="ch_d_h1",
            controller=interferometer,
            channel=3,
        ),
    )
    ch_d_h2 = (
        _create_master(
            daemon_device_harness,
            MultilineChannel,
            name="ch_d_h2",
            controller=interferometer,
            channel=4,
        ),
    )
    ch_u_v1 = (
        _create_master(
            daemon_device_harness,
            MultilineChannel,
            name="ch_u_v1",
            controller=interferometer,
            channel=5,
        ),
    )
    ch_u_v2 = (
        _create_master(
            daemon_device_harness,
            MultilineChannel,
            name="ch_u_v2",
            controller=interferometer,
            channel=6,
        ),
    )
    ch_d_v1 = (
        _create_master(
            daemon_device_harness,
            MultilineChannel,
            name="ch_d_v1",
            controller=interferometer,
            channel=7,
        ),
    )
    ch_d_v2 = (
        _create_master(
            daemon_device_harness,
            MultilineChannel,
            name="ch_d_v2",
            controller=interferometer,
            channel=8,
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


@pytest.fixture
def metrology_setup_one_sg2_channel(
    device_harness, daemon_device_harness, fake_backend, metrology_setup
):
    devices = metrology_setup
    session.devices["ch_d_v1"].shutdown()
    ch_d_v1 = (
        _create_master(
            daemon_device_harness,
            MultilineChannel,
            name="ch_d_v1",
            controller=devices["interferometer"],
            channel=21,
        ),
    )
    sm1_with_one_sm2_channel = (
        _create_master(
            daemon_device_harness,
            SeleneMetrology,
            name="sm1_with_one_sm2_channel",
            m_cart="m_cart",
            interferometer=devices["interferometer"],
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
        "meas_cart_approach1": devices["meas_cart_approach1"],
        "meas_cart_position1": devices["meas_cart_position1"],
        "m_cart": devices["m_cart"],
        "interferometer": devices["interferometer"],
        "ch_u_h1": devices["ch_u_h1"],
        "ch_u_h2": devices["ch_u_h2"],
        "ch_d_h1": devices["ch_d_h1"],
        "ch_d_h2": devices["ch_d_h2"],
        "ch_u_v1": devices["ch_u_v1"],
        "ch_u_v2": devices["ch_u_v2"],
        "ch_d_v1": ch_d_v1,
        "ch_d_v2": devices["ch_d_v2"],
        "sm1": sm1_with_one_sm2_channel,
    }

    return devices


@pytest.fixture
def metrology_setup_one_wrong_channel(
    device_harness, daemon_device_harness, fake_backend, metrology_setup
):
    devices = metrology_setup
    del session.devices["ch_d_v1"]
    ch_d_v1 = (
        _create_master(
            daemon_device_harness,
            MultilineChannel,
            name="ch_d_v1",
            controller=devices["interferometer"],
            channel=56,
        ),
    )
    sm1_with_one_wrong_channel = (
        _create_master(
            daemon_device_harness,
            SeleneMetrology,
            name="sm1_with_one_wrong_channel",
            m_cart="m_cart",
            interferometer=devices["interferometer"],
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
        "meas_cart_approach1": devices["meas_cart_approach1"],
        "meas_cart_position1": devices["meas_cart_position1"],
        "m_cart": devices["m_cart"],
        "interferometer": devices["interferometer"],
        "ch_u_h1": devices["ch_u_h1"],
        "ch_u_h2": devices["ch_u_h2"],
        "ch_d_h1": devices["ch_d_h1"],
        "ch_d_h2": devices["ch_d_h2"],
        "ch_u_v1": devices["ch_u_v1"],
        "ch_u_v2": devices["ch_u_v2"],
        "ch_d_v1": ch_d_v1,
        "ch_d_v2": devices["ch_d_v2"],
        "sm1": sm1_with_one_wrong_channel,
    }

    return devices


class TestSeleneRobot:
    def test_robot_created(self, robot_setup):
        devices = robot_setup
        assert devices["sr1"]

    def test_robot_moves_to_target_screw(self, robot_setup):
        devices = robot_setup
        devices["sr1"][0].start([1, 4])
        devices["sr1"][0].update_position()

        assert (
            devices["sg1_robot_pos"][0].read(),
            devices["sg1_robot_vert"][0].read(),
        ) == devices["sr1"][0].positions[devices["sr1"][0].current_position[0]][
            devices["sr1"][0].current_position[1]
        ]

    def test_find_screw_rotation(self, robot_setup):
        """
        Since, it's never getting a screw inserted signal, it just makes tries
        of 2.5 steps for 60 degrees. So we assert that it rotated by that much minus
        the backlash, which always subtracts in the end.
        """
        devices = robot_setup
        devices["sr1"][0].start([1, 4])
        devices["sr1"][0].update_position()
        devices["sr1"][0].find_screw_rotation()
        assert (
            devices["sr1"][0]._adjust.read()
            == devices["sr1"][0].rotations[1][4] + 60 - 2.5
        )


class TestSeleneMetrology:
    def test_devices_created(self, metrology_setup):
        devices = metrology_setup
        assert devices["sm1"]
        assert devices["interferometer"]

    def test_measure(self, metrology_setup):
        devices = metrology_setup
        devices["sm1"][0].measure()
        assert devices["ch_u_h1"][0].read() == 1.0

    def test_calibrate_sm1(self, metrology_setup):
        devices = metrology_setup
        devices["sm1"][0].calibrate()
        assert devices["sm1"][0].if_offset_d_v2 == 0.0

    def test_calibrate_sm1_with_1_sg2_channel(self, metrology_setup_one_sg2_channel):
        devices = metrology_setup_one_sg2_channel
        devices["sm1"][0].calibrate()
        assert devices["ch_d_v1"][0].channel == 21

    def test_calibrate_sm1_with_1_wrong_channel(
        self, metrology_setup_one_wrong_channel
    ):
        devices = metrology_setup_one_wrong_channel
        with pytest.raises(AssertionError):
            devices["sm1"][0].calibrate()

    def test_move_the_cart(self, metrology_setup):
        """Not testing the device properly yet."""
        devices = metrology_setup
        devices["meas_cart_approach1"][0].maw(30)
        devices["m_cart"][0].move(233)
        devices["sm1"][0].status()
        assert devices["m_cart"][0].read() == 233
        assert devices["meas_cart_position1"][0][0].read() == 233

    def test_read_write_pvs(self, metrology_setup, fake_backend):
        devices = metrology_setup
        assert devices["ch_u_h1"][0].doReadGain() == 1.0

        fake_backend.emit_update(f"{PV_ROOT}FESOption-S", value=2)
        fake_backend.emit_update(f"{PV_ROOT}FrontEndSplitter-S", value=2)
        fake_backend.emit_update(f"{PV_ROOT}MeasStart-S", value=1)
        fake_backend.emit_update(f"{PV_ROOT}AlignmentStart-S", value=2)
        fake_backend.emit_update(f"{PV_ROOT}IsGrouped-R", value=0)

        assert devices["interferometer"].doReadFes_Option() == "2"
        assert devices["interferometer"].doReadFront_End_Splitter() == "2"
        assert devices["interferometer"].doReadStart_Measurement() == "1"
        assert devices["interferometer"].doReadAlignment_Process() == "2"
        assert fake_backend.values[f"{PV_ROOT}IsGrouped-R"] == 0
