import pytest

from nicos_ess.estia.devices.selene import SeleneRobot
from test.nicos_ess.test_devices.doubles import HarnessLinearAxis
from test.nicos_ess.test_devices.doubles.harness_devices import HarnessReadable


# simple wrapper to streamline device setup
def _create_master(daemon_device_harness, devcls, /, *args, **kwargs):
    return daemon_device_harness.create_master(devcls, *args, **kwargs)


@pytest.fixture
def selene_setup(daemon_device_harness, monkeypatch):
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


class TestSeleneRobot:
    def test_robot_is_created(self, selene_setup):
        devices = selene_setup
        assert devices["sr1"]
