"""AG1017L RF generator: EnableRF-Cmd / DisableRF-Cmd with remote control."""

import pytest

from nicos.core import (
    ADMIN,
    AccessError,
    CommunicationError,
    ConfigurationError,
    InvalidValueError,
    MoveError,
    status,
)
from nicos_ess.devices.epics import ag1017l
from nicos_ess.devices.epics.pva import epics_common
from test.nicos_ess.device_harness import UnitTestSession
from test.nicos_ess.test_devices.doubles import FakeEpicsBackend

ROOT = "SIM:RF:"


class GeneratorBackend(FakeEpicsBackend):
    """The IOC as clients see it: control is granted on request, and a
    command without control is refused (HasControl goes to Read only).
    """

    def __init__(self):
        super().__init__()
        self.grants_control = True

    def put_pv_value(self, pvname, value, wait=False):
        super().put_pv_value(pvname, value, wait)
        name = pvname.removeprefix(ROOT)
        if name == "RequestControl-Cmd" and self.grants_control:
            self.emit_update(f"{ROOT}HasControl", value="Acquired")
        elif name == "ReleaseControl-Cmd" or (
            name in ("EnableRF-Cmd", "DisableRF-Cmd")
            and self.values[f"{ROOT}HasControl"] != "Acquired"
        ):
            self.emit_update(f"{ROOT}HasControl", value="Read only")

    def poll_status(self, word):
        """The IOC's next poll of the status word."""
        self.emit_update(f"{ROOT}Status-Mon", value=float(word))


@pytest.fixture
def backend(monkeypatch):
    backend = GeneratorBackend()
    # Network boundary: replace the PVA wrapper factory with the in-memory backend.
    monkeypatch.setattr(
        epics_common, "create_wrapper", lambda timeout, use_pva: backend
    )
    backend.values.update(
        {
            f"{ROOT}Status-Mon": 0.0,
            f"{ROOT}HasControl": "Read only",
            f"{ROOT}ForwardPower-Mon": 0.0,
            f"{ROOT}ReversePower-Mon": 0.0,
            f"{ROOT}LoadPower-Mon": 0.0,
            f"{ROOT}Temperature-Mon": 25.0,
            f"{ROOT}Alive": "Comms OK",
            f"{ROOT}Frequency-RB": 13_560_000,
            f"{ROOT}OpMode-RB": "Normal",
            f"{ROOT}AgcLevel-RB": 0.0,
            f"{ROOT}MgcLevel-RB": 0.0,
            f"{ROOT}SweepStartFreq-RB": 10_000,
            f"{ROOT}SweepEndFreq-RB": 15_000_000,
            f"{ROOT}SweepTime-RB": 1.0,
            f"{ROOT}SweepMode-RB": "Continuous",
            f"{ROOT}RampStartPower-RB": 10.0,
            f"{ROOT}RampDwellPower-RB": 100.0,
            f"{ROOT}RampPowerRate-RB": 5.0,
            f"{ROOT}RampDwellTime-RB": 60.0,
            f"{ROOT}PulsePower1-RB": 50.0,
            f"{ROOT}PulsePower2-RB": 0.0,
            f"{ROOT}PulseTime1-RB": 200.0,
            f"{ROOT}PulseTime2-RB": 800.0,
            f"{ROOT}PulseCount-RB": 0.0,
        }
    )
    backend.value_choices[f"{ROOT}HasControl"] = ["Read only", "Acquired", "Unknown"]
    backend.value_choices[f"{ROOT}Alive"] = ["Comms offline", "Comms OK"]
    return backend


@pytest.fixture
def pair(device_harness, backend):
    del backend
    return device_harness.create_pair(
        ag1017l.RfGeneratorAG1017L,
        name="rf",
        shared={"pv_root": ROOT, "monitor": True, "pva": True, "epicstimeout": 0.2},
    )


def run(device_harness, func, *args):
    return device_harness.run("daemon", func, *args)


def test_value_is_bit_0_of_the_status_word(device_harness, backend, pair):
    daemon, _poller = pair
    assert run(device_harness, daemon.read, 0) == "off"
    backend.poll_status(1 | 1 << 5)
    assert run(device_harness, daemon.read) == "on"
    assert run(device_harness, daemon.read, 0) == "on"


def test_switching_on_takes_control_then_enables(device_harness, backend, pair):
    daemon, _poller = pair
    run(device_harness, daemon.start, "on")

    puts = [name for name, _value, _wait in backend.put_calls]
    assert puts == [f"{ROOT}RequestControl-Cmd", f"{ROOT}EnableRF-Cmd"]
    assert run(device_harness, daemon.status, 0)[0] == status.BUSY
    assert run(device_harness, daemon.isCompleted) is False

    backend.poll_status(1)
    assert run(device_harness, daemon.isCompleted) is True
    assert run(device_harness, daemon.status, 0) == (status.OK, "RF on")


def test_switching_off_with_control_sends_only_disable(device_harness, backend, pair):
    daemon, _poller = pair
    backend.emit_update(f"{ROOT}HasControl", value="Acquired")
    backend.poll_status(1)
    run(device_harness, daemon.start, "off")
    assert [name for name, _v, _w in backend.put_calls] == [f"{ROOT}DisableRF-Cmd"]


def test_no_control_granted_fails_the_move(device_harness, backend, pair):
    daemon, _poller = pair
    backend.grants_control = False
    with pytest.raises(CommunicationError, match="has_control"):
        run(device_harness, daemon.start, "on")
    assert f"{ROOT}EnableRF-Cmd" not in [n for n, _v, _w in backend.put_calls]


def test_without_auto_control_a_move_needs_control(device_harness, backend, pair):
    daemon, _poller = pair
    run(device_harness, lambda: setattr(daemon, "auto_control", False))
    with pytest.raises(MoveError, match="no remote control"):
        run(device_harness, daemon.start, "on")
    run(device_harness, daemon.request_control)
    run(device_harness, daemon.start, "on")
    assert backend.put_calls[-1][0] == f"{ROOT}EnableRF-Cmd"


def test_stop_switches_rf_off(device_harness, backend, pair):
    daemon, _poller = pair
    run(device_harness, daemon.start, "on")
    backend.poll_status(1)
    backend.put_calls.clear()

    run(device_harness, daemon.stop)

    assert [name for name, _v, _w in backend.put_calls] == [f"{ROOT}DisableRF-Cmd"]
    assert run(device_harness, lambda: daemon.target) == "off"
    backend.poll_status(0)
    assert run(device_harness, daemon.isCompleted) is True
    assert run(device_harness, daemon.status, 0)[0] == status.OK


def test_stop_takes_control_even_without_auto_control(device_harness, backend, pair):
    daemon, _poller = pair
    run(device_harness, lambda: setattr(daemon, "auto_control", False))

    run(device_harness, daemon.stop)

    assert [name for name, _v, _w in backend.put_calls] == [
        f"{ROOT}RequestControl-Cmd",
        f"{ROOT}DisableRF-Cmd",
    ]


def test_refused_command_is_an_error(device_harness, backend, pair):
    daemon, _poller = pair
    backend.emit_update(f"{ROOT}HasControl", value="Acquired")
    run(device_harness, daemon.start, "on")
    # the device dropped control meanwhile and refused EnableRF
    backend.emit_update(f"{ROOT}HasControl", value="Read only")
    backend.poll_status(0)
    code, message = run(device_harness, daemon.status, 0)
    assert code == status.ERROR
    assert "no remote control" in message


def test_faults_and_limits_in_status(device_harness, backend, pair):
    daemon, _poller = pair
    backend.emit_update(f"{ROOT}HasControl", value="Acquired")
    backend.poll_status(1 << 11)
    assert run(device_harness, daemon.status, 0) == (status.ERROR, "interlock open")
    backend.poll_status(1 | 1 << 8)
    assert run(device_harness, daemon.status, 0) == (
        status.WARN,
        "forward power limit",
    )
    backend.poll_status(1)
    assert run(device_harness, daemon.status, 0) == (status.OK, "RF on")
    backend.emit_update(f"{ROOT}HasControl", value="Read only")
    assert run(device_harness, daemon.status, 0) == (status.OK, "RF on, read only")


def test_release_control(device_harness, backend, pair):
    daemon, _poller = pair
    run(device_harness, daemon.request_control)
    run(device_harness, daemon.release_control)
    assert backend.put_calls[-1][0] == f"{ROOT}ReleaseControl-Cmd"
    assert run(device_harness, lambda: daemon.has_control) == "Read only"


def test_readings_are_parameters(device_harness, backend, pair):
    daemon, _poller = pair
    backend.emit_update(f"{ROOT}ForwardPower-Mon", value=300.0)
    backend.emit_update(f"{ROOT}ReversePower-Mon", value=6.0)
    backend.emit_update(f"{ROOT}Temperature-Mon", value=31.5)
    backend.values[f"{ROOT}ForwardPower-Mon"] = 300.0
    backend.values[f"{ROOT}ReversePower-Mon"] = 6.0
    backend.values[f"{ROOT}Temperature-Mon"] = 31.5
    assert run(device_harness, lambda: daemon.forward_power) == 300.0
    assert run(device_harness, lambda: daemon.reflected_power) == 6.0
    assert run(device_harness, lambda: daemon.temperature) == 31.5


def test_invalid_target(device_harness, pair):
    daemon, _poller = pair
    with pytest.raises(InvalidValueError):
        run(device_harness, daemon.start, "maybe")


def test_lost_comms_is_an_error(device_harness, backend, pair):
    daemon, _poller = pair
    backend.emit_update(f"{ROOT}HasControl", value="Acquired")
    backend.emit_update(f"{ROOT}Alive", value="Comms offline")
    assert run(device_harness, daemon.status, 0) == (status.ERROR, "comms offline")


def test_setting_the_output_takes_control_first(device_harness, backend, pair):
    daemon, _poller = pair
    run(device_harness, lambda: setattr(daemon, "agc_level", 100))
    run(device_harness, lambda: setattr(daemon, "frequency", 1_000_000))
    run(device_harness, lambda: setattr(daemon, "mgc_level", 12.5))
    assert backend.put_calls == [
        (f"{ROOT}RequestControl-Cmd", 1, False),
        (f"{ROOT}AgcLevel-SP", 100, False),
        (f"{ROOT}Frequency-SP", 1_000_000, False),
        (f"{ROOT}MgcLevel-SP", 12.5, False),
    ]


def test_modes_are_written_as_record_indices(device_harness, backend, pair):
    daemon, _poller = pair
    backend.emit_update(f"{ROOT}HasControl", value="Acquired")
    run(device_harness, lambda: setattr(daemon, "op_mode", "Pulse"))
    run(device_harness, lambda: setattr(daemon, "gain_mode", "MGC"))
    assert backend.put_calls == [
        (f"{ROOT}OpMode-SP", 3, False),
        (f"{ROOT}GainControlMode-SP", 2, False),
    ]
    with pytest.raises(ConfigurationError, match="invalid value for parameter op_mode"):
        run(device_harness, lambda: setattr(daemon, "op_mode", "Burst"))


def test_without_auto_control_a_setting_needs_control(device_harness, backend, pair):
    daemon, _poller = pair
    run(device_harness, lambda: setattr(daemon, "auto_control", False))
    with pytest.raises(MoveError, match="no remote control"):
        run(device_harness, lambda: setattr(daemon, "agc_level", 50))
    assert f"{ROOT}AgcLevel-SP" not in [n for n, _v, _w in backend.put_calls]


def test_gain_mode_is_bit_6_of_the_status_word(device_harness, backend, pair):
    daemon, _poller = pair
    assert run(device_harness, lambda: daemon.gain_mode) == "AGC"
    backend.poll_status(1 << 6)
    assert run(device_harness, lambda: daemon.gain_mode) == "MGC"


def test_output_readbacks(device_harness, backend, pair):
    daemon, _poller = pair
    backend.emit_update(f"{ROOT}AgcLevel-RB", value=100.0)
    backend.values[f"{ROOT}LoadPower-Mon"] = 98.0
    assert run(device_harness, lambda: daemon.frequency) == 13_560_000
    assert run(device_harness, lambda: daemon.op_mode) == "Normal"
    assert run(device_harness, lambda: daemon.agc_level) == 100.0
    assert run(device_harness, lambda: daemon.load_power) == 98.0
    assert run(device_harness, lambda: daemon.comms) == "Comms OK"


def test_control_is_a_settable_parameter(device_harness, backend, pair):
    daemon, _poller = pair
    run(device_harness, lambda: setattr(daemon, "has_control", "Acquired"))
    assert run(device_harness, lambda: daemon.has_control) == "Acquired"
    run(device_harness, lambda: setattr(daemon, "has_control", "Read only"))
    assert [name for name, _v, _w in backend.put_calls] == [
        f"{ROOT}RequestControl-Cmd",
        f"{ROOT}ReleaseControl-Cmd",
    ]
    assert run(device_harness, lambda: daemon.has_control) == "Read only"


def test_sweep_ramp_and_pulse_readbacks(device_harness, backend, pair):
    daemon, _poller = pair
    assert run(device_harness, lambda: daemon.sweep_end_freq) == 15_000_000
    assert run(device_harness, lambda: daemon.sweep_mode) == "Continuous"
    assert run(device_harness, lambda: daemon.ramp_dwell_power) == 100.0
    assert run(device_harness, lambda: daemon.ramp_time) == 60.0
    assert run(device_harness, lambda: daemon.pulse_time2) == 800
    assert run(device_harness, lambda: daemon.pulse_count) == 0


def test_direct_mode_setpoints(device_harness, backend, pair):
    daemon, _poller = pair
    backend.emit_update(f"{ROOT}HasControl", value="Acquired")
    run(device_harness, lambda: setattr(daemon, "sweep_start_freq", 100_000))
    run(device_harness, lambda: setattr(daemon, "sweep_time", 2.5))
    run(device_harness, lambda: setattr(daemon, "sweep_mode", "Single"))
    run(device_harness, lambda: setattr(daemon, "ramp_rate", 20))
    run(device_harness, lambda: setattr(daemon, "ramp_time", 30))
    run(device_harness, lambda: setattr(daemon, "pulse_count", 10))
    assert backend.put_calls == [
        (f"{ROOT}SweepStartFreq-SP", 100_000, False),
        (f"{ROOT}SweepTime-SP", 2.5, False),
        (f"{ROOT}SweepMode-SP", 2, False),
        (f"{ROOT}RampRate-SP", 20, False),
        (f"{ROOT}RampTime-SP", 30, False),
        (f"{ROOT}PulseCount-SP", 10, False),
    ]


def test_paired_setpoints_are_sent_together(device_harness, backend, pair):
    daemon, _poller = pair
    backend.emit_update(f"{ROOT}HasControl", value="Acquired")
    run(device_harness, lambda: setattr(daemon, "ramp_dwell_power", 200))
    run(device_harness, lambda: setattr(daemon, "pulse_time1", 100))
    # the partner keeps the device's value, then the command sends both
    assert backend.put_calls == [
        (f"{ROOT}RampStartPower-SP", 10.0, False),
        (f"{ROOT}RampDwellPower-SP", 200, False),
        (f"{ROOT}SetRampPower-Cmd", 1, False),
        (f"{ROOT}PulseTime2-SP", 800.0, False),
        (f"{ROOT}PulseTime1-SP", 100, False),
        (f"{ROOT}SetPulseTime-Cmd", 1, False),
    ]


@pytest.mark.parametrize(
    "param, value, puts",
    [
        ("sweep_end_freq", 200_000, [("SweepEndFreq-SP", 200_000)]),
        (
            "ramp_start_power",
            20,
            [
                ("RampDwellPower-SP", 100.0),
                ("RampStartPower-SP", 20),
                ("SetRampPower-Cmd", 1),
            ],
        ),
        (
            "pulse_power2",
            10,
            [
                ("PulsePower1-SP", 50.0),
                ("PulsePower2-SP", 10),
                ("SetPulsePower-Cmd", 1),
            ],
        ),
        (
            "pulse_time2",
            50,
            [
                ("PulseTime1-SP", 200.0),
                ("PulseTime2-SP", 50),
                ("SetPulseTime-Cmd", 1),
            ],
        ),
    ],
)
def test_other_setpoints(device_harness, backend, pair, param, value, puts):
    daemon, _poller = pair
    backend.emit_update(f"{ROOT}HasControl", value="Acquired")
    run(device_harness, setattr, daemon, param, value)
    assert backend.put_calls == [(ROOT + name, v, False) for name, v in puts]


def test_mode_setpoints_take_control_first(device_harness, backend, pair):
    daemon, _poller = pair
    run(device_harness, lambda: setattr(daemon, "pulse_power1", 75))
    assert [name for name, _v, _w in backend.put_calls] == [
        f"{ROOT}RequestControl-Cmd",
        f"{ROOT}PulsePower2-SP",
        f"{ROOT}PulsePower1-SP",
        f"{ROOT}SetPulsePower-Cmd",
    ]


def test_a_setting_shows_the_new_value_before_its_readback(
    device_harness, backend, pair
):
    daemon, _poller = pair
    run(device_harness, setattr, daemon, "frequency", 52_000)
    assert backend.values[f"{ROOT}Frequency-RB"] == 13_560_000
    assert run(device_harness, lambda: daemon.frequency) == 52_000


def test_the_readback_monitor_corrects_a_setting(device_harness, backend, pair):
    daemon, _poller = pair
    run(device_harness, setattr, daemon, "frequency", 20_000_000)
    backend.emit_update(f"{ROOT}Frequency-RB", value=15_000_000)  # clamped
    assert run(device_harness, lambda: daemon.frequency) == 15_000_000


def test_both_values_of_a_pair_can_be_set_in_a_row(device_harness, backend, pair):
    daemon, _poller = pair
    run(device_harness, setattr, daemon, "ramp_start_power", 20)
    run(device_harness, setattr, daemon, "ramp_dwell_power", 200)
    assert backend.values[f"{ROOT}RampStartPower-SP"] == 20
    assert backend.values[f"{ROOT}RampDwellPower-SP"] == 200


@pytest.fixture
def as_user(monkeypatch):
    """The script runs as a USER: ADMIN access is refused."""

    def check_access(_session, required):
        if required.get("level") == ADMIN:
            raise AccessError("user access is not sufficient, admin access is required")

    monkeypatch.setattr(UnitTestSession, "checkAccess", check_access)


def test_a_user_can_switch_rf_and_stop(device_harness, backend, pair, as_user):
    daemon, _poller = pair
    run(device_harness, daemon.start, "on")
    run(device_harness, daemon.stop)
    assert [name for name, _v, _w in backend.put_calls] == [
        f"{ROOT}RequestControl-Cmd",
        f"{ROOT}EnableRF-Cmd",
        f"{ROOT}DisableRF-Cmd",
    ]


@pytest.mark.parametrize(
    "param, value",
    [
        ("frequency", 1_000_000),
        ("op_mode", "Pulse"),
        ("agc_level", 100.0),
        ("ramp_start_power", 20.0),
        ("pulse_time1", 5),
        ("has_control", "Acquired"),
        ("auto_control", False),
    ],
)
def test_a_user_cannot_change_settings(
    device_harness, backend, pair, as_user, param, value
):
    daemon, _poller = pair
    with pytest.raises(AccessError, match=f"cannot set {param}: .*admin"):
        run(device_harness, setattr, daemon, param, value)
    assert backend.put_calls == []


@pytest.mark.parametrize("method", ["request_control", "release_control"])
def test_a_user_cannot_take_or_release_control(
    device_harness, backend, pair, as_user, method
):
    daemon, _poller = pair
    with pytest.raises(AccessError, match=f"cannot {method}"):
        run(device_harness, getattr(daemon, method))
    assert backend.put_calls == []
