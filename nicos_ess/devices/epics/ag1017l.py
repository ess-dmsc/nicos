"""T&C Power Conversion AG1017L RF generator/amplifier (ESS ``rfps_tnc`` IOC)."""

import functools
import time
from dataclasses import replace

from nicos import session
from nicos.core import (
    ADMIN,
    AccessError,
    Moveable,
    MoveError,
    Override,
    Param,
    floatrange,
    intrange,
    oneof,
    pvname,
    status,
    usermethod,
)
from nicos.core.mixins import HasTimeout
from nicos.devices.abstract import MappedMoveable
from nicos_ess.devices.epics.pva.epics_common import (
    EpicsDeviceBase,
    command_channel,
    enum_readback_channel,
    readback_channel,
    setpoint_channel,
    worst_status,
)


def admin_only(func):
    """Only an ADMIN may call ``func``: a USER may only switch RF on and off."""

    @functools.wraps(func)
    def wrapper(self, *args):
        try:
            session.checkAccess({"level": ADMIN})
        except AccessError as err:
            name = func.__name__
            what = f"set {name[7:].lower()}" if name.startswith("doWrite") else name
            raise AccessError(self, f"cannot {what}: {err}") from None
        return func(self, *args)

    return wrapper


ACQUIRED = "Acquired"
READ_ONLY = "Read only"
COMMS_OK = "Comms OK"

# OpMode-SP / GainControlMode-SP choices; index 0 is the records' empty state
OP_MODES = ("Normal", "Sweep", "Pulse", "Ramp")
GAIN_MODES = ("AGC", "MGC")
SWEEP_MODES = ("Continuous", "Single")

# Status-Mon bits (rfps_tnc records/status.db)
RF_ON_BIT = 0
MGC_BIT = 6
FORWARD_LIMIT_BIT, REVERSE_LIMIT_BIT = 8, 9
OVER_TEMPERATURE_BIT, INTERLOCK_BIT = 10, 11
FAULT_BITS = {INTERLOCK_BIT: "interlock open", OVER_TEMPERATURE_BIT: "over temperature"}
LIMIT_BITS = {
    FORWARD_LIMIT_BIT: "forward power limit",
    REVERSE_LIMIT_BIT: "reverse power limit",
}


def rf_bit(word):
    """Whether the status word says RF is on: 1 or 0."""
    return int(word) >> RF_ON_BIT & 1


def gain_mode(word):
    """The gain control mode the status word reports."""
    return GAIN_MODES[int(word) >> MGC_BIT & 1]


def _write_channel(pv_suffix):
    """A setter record: written, never monitored (its readback is)."""
    return setpoint_channel(
        pv_suffix, cache_key=None, subscribe=False, connect_on_startup=False
    )


class RfGeneratorAG1017L(HasTimeout, EpicsDeviceBase, MappedMoveable):
    """T&C AG1017L RF generator/amplifier; its value is the RF output (on/off).

    The IOC has no single on/off PV: RF is switched with ``EnableRF-Cmd`` and
    ``DisableRF-Cmd``, and is on while bit 0 of ``Status-Mon`` is set. The
    device only takes these commands while the IOC holds remote control
    (``HasControl``), so with ``auto_control`` a move first writes
    ``RequestControl-Cmd`` and waits for control::

        maw(rf, "on")
        maw(rf, "off")
        rf.request_control()     # take control without switching
        rf.release_control()     # give control back to the front panel
        rf.has_control = "Acquired"   # the same, as a parameter
        rf.has_control = "Read only"

    A move completes when the IOC's next poll of ``Status-Mon`` shows the new
    state, a second or two. A command the device refuses (no control) fails
    the move. Pulse and ramp mode switch RF off by themselves when done.
    ``stop(rf)``, and so the Stop button and an emergency stop, always switch
    RF off, taking control even without ``auto_control``.

    The output is set with parameters; like a move, writing one takes control
    first with ``auto_control``. In Normal mode the forward power is the AGC
    level (W) with gain mode AGC, or the MGC level (% of the rated power) with
    gain mode MGC::

        rf.frequency = 13560000  # Hz
        rf.gain_mode = "AGC"
        rf.agc_level = 100       # W
        maw(rf, "on")

    The other operating modes have their own parameters: ``sweep_*`` (start
    and end frequency, time, continuous or single), ``ramp_*`` (start and
    dwell power, rate, dwell time) and ``pulse_*`` (two powers and times, the
    count). Ramp and pulse mode switch RF off when done::

        rf.op_mode = "Pulse"
        rf.pulse_power1 = 50     # % of the rated power
        rf.pulse_time1 = 200     # ms
        rf.pulse_count = 10
        maw(rf, "on")
    """

    parameters = {
        "pv_root": Param(
            "PV prefix of the generator, $(P)$(R) of the IOC",
            type=pvname,
            mandatory=True,
            userparam=False,
        ),
        "auto_control": Param(
            "Request remote control before switching RF",
            type=bool,
            default=True,
            settable=True,
        ),
        "has_control": Param(
            "Remote control authority, as the IOC last saw it; set to "
            "'Acquired' to take control, 'Read only' to give it back",
            type=oneof(ACQUIRED, READ_ONLY),
            volatile=True,
            settable=True,
        ),
        "status_word": Param(
            "Status-Mon: bit 0 RF on, 8/9 forward/reverse power limit, "
            "10 over temperature, 11 interlock open",
            type=int,
            volatile=True,
        ),
        "forward_power": Param(
            "Forward power", type=float, unit="W", volatile=True, fmtstr="%.1f"
        ),
        "reflected_power": Param(
            "Reverse (reflected) power",
            type=float,
            unit="W",
            volatile=True,
            fmtstr="%.1f",
        ),
        "load_power": Param(
            "Load power (forward minus reverse)",
            type=float,
            unit="W",
            volatile=True,
            fmtstr="%.1f",
        ),
        "temperature": Param(
            "Heat sink temperature",
            type=float,
            unit="degC",
            volatile=True,
            fmtstr="%.1f",
        ),
        "comms": Param(
            "Communication between the IOC and the device",
            type=str,
            volatile=True,
        ),
        "frequency": Param(
            "RF frequency",
            type=intrange(10_000, 15_000_000),
            unit="Hz",
            volatile=True,
            settable=True,
            fmtstr="%d",
        ),
        "op_mode": Param(
            "Operating mode; sweep, ramp and pulse use the sweep_*, ramp_* "
            "and pulse_* parameters",
            type=oneof(*OP_MODES),
            volatile=True,
            settable=True,
        ),
        "gain_mode": Param(
            "Gain control: AGC levels the power at agc_level, "
            "MGC sets the gain to mgc_level",
            type=oneof(*GAIN_MODES),
            volatile=True,
            settable=True,
        ),
        "agc_level": Param(
            "Power setpoint in AGC mode",
            type=floatrange(0, 4000),
            unit="W",
            volatile=True,
            settable=True,
            fmtstr="%.1f",
        ),
        "mgc_level": Param(
            "Power setpoint in MGC mode, in % of the rated power",
            type=floatrange(0, 100),
            unit="%",
            volatile=True,
            settable=True,
            fmtstr="%.1f",
        ),
        # sweep mode: the frequency runs from start to end in sweep_time,
        # at the AGC level
        "sweep_start_freq": Param(
            "Sweep: start frequency",
            type=intrange(10_000, 15_000_000),
            unit="Hz",
            volatile=True,
            settable=True,
            fmtstr="%d",
        ),
        "sweep_end_freq": Param(
            "Sweep: end frequency",
            type=intrange(10_000, 15_000_000),
            unit="Hz",
            volatile=True,
            settable=True,
            fmtstr="%d",
        ),
        "sweep_time": Param(
            "Sweep: time from start to end frequency",
            type=floatrange(0.5, 99.9),
            unit="s",
            volatile=True,
            settable=True,
            fmtstr="%.1f",
        ),
        "sweep_mode": Param(
            "Sweep: repeat continuously or sweep once",
            type=oneof(*SWEEP_MODES),
            volatile=True,
            settable=True,
        ),
        # ramp mode: from ramp_start_power at ramp_rate up to
        # ramp_dwell_power, held for ramp_time, then RF goes off
        "ramp_start_power": Param(
            "Ramp: start power",
            type=floatrange(1, 4000),
            unit="W",
            volatile=True,
            settable=True,
            fmtstr="%.0f",
        ),
        "ramp_dwell_power": Param(
            "Ramp: power the ramp ends at and holds",
            type=floatrange(1, 4000),
            unit="W",
            volatile=True,
            settable=True,
            fmtstr="%.0f",
        ),
        "ramp_rate": Param(
            "Ramp: power rate",
            type=floatrange(1, 99),
            unit="W/s",
            volatile=True,
            settable=True,
            fmtstr="%.0f",
        ),
        "ramp_time": Param(
            "Ramp: time the dwell power is held",
            type=floatrange(1, 6000),
            unit="s",
            volatile=True,
            settable=True,
            fmtstr="%.0f",
        ),
        # pulse mode: pulse_power1 for pulse_time1, then pulse_power2 for
        # pulse_time2, pulse_count times; RF goes off after the last pulse
        "pulse_power1": Param(
            "Pulse: first power, in % of the rated power",
            type=floatrange(0, 100),
            unit="%",
            volatile=True,
            settable=True,
            fmtstr="%.1f",
        ),
        "pulse_power2": Param(
            "Pulse: second power, in % of the rated power",
            type=floatrange(0, 100),
            unit="%",
            volatile=True,
            settable=True,
            fmtstr="%.1f",
        ),
        "pulse_time1": Param(
            "Pulse: time at the first power",
            type=intrange(1, 9999),
            unit="ms",
            volatile=True,
            settable=True,
            fmtstr="%d",
        ),
        "pulse_time2": Param(
            "Pulse: time at the second power",
            type=intrange(1, 9999),
            unit="ms",
            volatile=True,
            settable=True,
            fmtstr="%d",
        ),
        "pulse_count": Param(
            "Pulse: number of pulses, 0 for ever",
            type=intrange(0, 99),
            volatile=True,
            settable=True,
            fmtstr="%d",
        ),
    }

    parameter_overrides = {
        "mapping": Override(
            default={"off": 0, "on": 1},
            mandatory=False,
            settable=False,
            userparam=False,
        ),
        "unit": Override(mandatory=False, settable=False, volatile=False, default=""),
        "timeout": Override(default=10.0),
    }

    errorstates = {**Moveable.errorstates, status.UNKNOWN: MoveError}

    _default_pv_prefix_attr = "pv_root"
    _primary_channel = "status_word"

    _epics_channels = {
        "status_word": readback_channel(
            "Status-Mon", cache_key="status_word", primary=True
        ),
        "has_control": enum_readback_channel(
            "HasControl",
            cache_key="has_control",
            as_string=True,
            affects_status=True,
            refresh_status=True,
        ),
        "forward_power": readback_channel(
            "ForwardPower-Mon", cache_key="forward_power"
        ),
        "reflected_power": readback_channel(
            "ReversePower-Mon", cache_key="reflected_power"
        ),
        "load_power": readback_channel("LoadPower-Mon", cache_key="load_power"),
        "temperature": readback_channel("Temperature-Mon", cache_key="temperature"),
        "comms": enum_readback_channel(
            "Alive",
            cache_key="comms",
            as_string=True,
            affects_status=True,
            refresh_status=True,
        ),
        "frequency": readback_channel("Frequency-RB", cache_key="frequency"),
        "op_mode": enum_readback_channel(
            "OpMode-RB", cache_key="op_mode", as_string=True
        ),
        "agc_level": readback_channel("AgcLevel-RB", cache_key="agc_level"),
        "mgc_level": readback_channel("MgcLevel-RB", cache_key="mgc_level"),
        "frequency_sp": _write_channel("Frequency-SP"),
        "op_mode_sp": _write_channel("OpMode-SP"),
        "gain_mode_sp": _write_channel("GainControlMode-SP"),
        "agc_level_sp": _write_channel("AgcLevel-SP"),
        "mgc_level_sp": _write_channel("MgcLevel-SP"),
        # sweep
        "sweep_start_freq": readback_channel(
            "SweepStartFreq-RB", cache_key="sweep_start_freq"
        ),
        "sweep_end_freq": readback_channel(
            "SweepEndFreq-RB", cache_key="sweep_end_freq"
        ),
        "sweep_time": readback_channel("SweepTime-RB", cache_key="sweep_time"),
        "sweep_mode": enum_readback_channel(
            "SweepMode-RB", cache_key="sweep_mode", as_string=True
        ),
        "sweep_start_freq_sp": _write_channel("SweepStartFreq-SP"),
        "sweep_end_freq_sp": _write_channel("SweepEndFreq-SP"),
        "sweep_time_sp": _write_channel("SweepTime-SP"),
        "sweep_mode_sp": _write_channel("SweepMode-SP"),
        # ramp
        "ramp_start_power": readback_channel(
            "RampStartPower-RB", cache_key="ramp_start_power"
        ),
        "ramp_dwell_power": readback_channel(
            "RampDwellPower-RB", cache_key="ramp_dwell_power"
        ),
        "ramp_rate": readback_channel("RampPowerRate-RB", cache_key="ramp_rate"),
        "ramp_time": readback_channel("RampDwellTime-RB", cache_key="ramp_time"),
        "ramp_start_power_sp": _write_channel("RampStartPower-SP"),
        "ramp_dwell_power_sp": _write_channel("RampDwellPower-SP"),
        "set_ramp_power": command_channel("SetRampPower-Cmd"),
        "ramp_rate_sp": _write_channel("RampRate-SP"),
        "ramp_time_sp": _write_channel("RampTime-SP"),
        # pulse
        "pulse_power1": readback_channel("PulsePower1-RB", cache_key="pulse_power1"),
        "pulse_power2": readback_channel("PulsePower2-RB", cache_key="pulse_power2"),
        "pulse_time1": readback_channel("PulseTime1-RB", cache_key="pulse_time1"),
        "pulse_time2": readback_channel("PulseTime2-RB", cache_key="pulse_time2"),
        "pulse_count": readback_channel("PulseCount-RB", cache_key="pulse_count"),
        "pulse_power1_sp": _write_channel("PulsePower1-SP"),
        "pulse_power2_sp": _write_channel("PulsePower2-SP"),
        "set_pulse_power": command_channel("SetPulsePower-Cmd"),
        "pulse_time1_sp": _write_channel("PulseTime1-SP"),
        "pulse_time2_sp": _write_channel("PulseTime2-SP"),
        "set_pulse_time": command_channel("SetPulseTime-Cmd"),
        "pulse_count_sp": _write_channel("PulseCount-SP"),
        "request_control": command_channel("RequestControl-Cmd"),
        "release_control": command_channel("ReleaseControl-Cmd"),
        "enable": command_channel("EnableRF-Cmd"),
        "disable": command_channel("DisableRF-Cmd"),
    }

    def _after_subscribe(self, mode):
        MappedMoveable.doInit(self, mode)

    def _on_channel_update(self, update):
        if update.channel == "status_word":
            update = replace(update, value=int(update.value))
        super()._on_channel_update(update)
        if update.channel == "status_word":
            ts = time.time()
            self._cache.put(
                self._name, "value", self._mapReadValue(rf_bit(update.value)), ts
            )
            self._cache.put(self._name, "gain_mode", gain_mode(update.value), ts)

    def _readRaw(self, maxage=0):
        return rf_bit(self._read_channel_cached("status_word", maxage=maxage))

    def doRead(self, maxage=0):
        return self._mapReadValue(self._readRaw(maxage))

    def _control(self, maxage=0):
        return str(self._read_channel_cached("has_control", maxage=maxage))

    def _compute_status(self, maxage=0):
        word = int(self._read_channel_cached("status_word", maxage=maxage))
        candidates = [self._read_primary_alarm(maxage=maxage)]
        comms = str(self._read_channel_cached("comms", maxage=maxage))
        if comms != COMMS_OK:
            candidates.append((status.ERROR, comms.lower()))
        candidates += [
            (status.ERROR, text) for bit, text in FAULT_BITS.items() if word >> bit & 1
        ]
        candidates += [
            (status.WARN, text) for bit, text in LIMIT_BITS.items() if word >> bit & 1
        ]
        control = self._control(maxage)
        moving = self._timeoutTime is not None and self.target in self.mapping
        if (
            moving
            and control == READ_ONLY
            and self.mapping[self.target] != rf_bit(word)
        ):
            candidates.append(
                (status.ERROR, "the device refused the command: no remote control")
            )
        code, message = worst_status(*candidates)
        if code == status.OK:
            message = f"RF {'on' if rf_bit(word) else 'off'}"
            if control != ACQUIRED:
                message += f", {control.lower()}"
        return code, message

    def _take_control(self):
        if self._epics.get_channel_value("has_control", as_string=True) == ACQUIRED:
            return
        self._epics.put_channel_value("request_control", 1)
        self._epics.wait_for(
            "has_control",
            lambda value: str(value) == ACQUIRED,
            timeout=self.epicstimeout,
        )

    def _ensure_control(self):
        if self.auto_control:
            self._take_control()
        elif self._epics.get_channel_value("has_control", as_string=True) != ACQUIRED:
            raise MoveError(
                self,
                "no remote control: call request_control() first, "
                "or set auto_control to True",
            )

    def _send(self, channel, value):
        """Write a setter record, which the device takes only with control."""
        self._ensure_control()
        self._epics.put_channel_value(channel, value)

    def _send_pair(self, name, value, partner, command):
        """Set one value of a pair the device only takes together.

        Writing ``command`` sends both setpoint records in one message, e.g.
        ``SetRampPower-Cmd`` in the IOC's protocol file::

            out "C\\x00RP%(\\$1RampStartPower-SP).2r%(\\$1RampDwellPower-SP).2r..."

        After an IOC restart the partner's record holds 0, so it is first
        written with its readback (the device's value). Setting the start
        power to 20 W with the device at 10 / 200 W writes
        ``RampDwellPower-SP=200``, ``RampStartPower-SP=20``, then the command.
        """
        self._ensure_control()
        partner_value = self._epics.get_channel_value(partner)
        self._epics.put_channel_value(f"{partner}_sp", partner_value)
        self._epics.put_channel_value(f"{name}_sp", value)
        self._epics.put_channel_value(command, 1)

    def _startRaw(self, target):
        self._send("enable" if target else "disable", 1)

    def doStop(self):
        """Switch RF off, whatever the state: also an emergency stop.

        Control is taken even without ``auto_control``: stopping must not
        depend on it.
        """
        self._take_control()
        self._epics.put_channel_value("disable", 1)
        self._setROParam("target", self._inverse_mapping[0])

    @usermethod
    @admin_only
    def request_control(self):
        """Take remote control of the generator."""
        self._take_control()

    @usermethod
    @admin_only
    def release_control(self):
        """Give remote control back (the front panel takes over)."""
        self._epics.put_channel_value("release_control", 1)

    def doReadHas_Control(self):
        return self._epics.get_channel_value("has_control", as_string=True)

    @admin_only
    def doWriteHas_Control(self, value):
        if value == ACQUIRED:
            self.request_control()
        else:
            self.release_control()

    @admin_only
    def doWriteAuto_Control(self, value):
        pass

    def doReadStatus_Word(self):
        return int(self._epics.get_channel_value("status_word"))

    def doReadForward_Power(self):
        return self._epics.get_channel_value("forward_power")

    def doReadReflected_Power(self):
        return self._epics.get_channel_value("reflected_power")

    def doReadLoad_Power(self):
        return self._epics.get_channel_value("load_power")

    def doReadTemperature(self):
        return self._epics.get_channel_value("temperature")

    def doReadComms(self):
        return self._epics.get_channel_value("comms", as_string=True)

    def doReadFrequency(self):
        return int(self._epics.get_channel_value("frequency"))

    @admin_only
    def doWriteFrequency(self, value):
        self._send("frequency_sp", int(value))

    def doReadOp_Mode(self):
        return self._epics.get_channel_value("op_mode", as_string=True)

    @admin_only
    def doWriteOp_Mode(self, value):
        # the mbbo's choices start with an empty state at index 0
        self._send("op_mode_sp", OP_MODES.index(value) + 1)

    def doReadGain_Mode(self):
        return gain_mode(self._epics.get_channel_value("status_word"))

    @admin_only
    def doWriteGain_Mode(self, value):
        self._send("gain_mode_sp", GAIN_MODES.index(value) + 1)

    def doReadAgc_Level(self):
        return self._epics.get_channel_value("agc_level")

    @admin_only
    def doWriteAgc_Level(self, value):
        self._send("agc_level_sp", value)

    def doReadMgc_Level(self):
        return self._epics.get_channel_value("mgc_level")

    @admin_only
    def doWriteMgc_Level(self, value):
        self._send("mgc_level_sp", value)

    # sweep

    def doReadSweep_Start_Freq(self):
        return int(self._epics.get_channel_value("sweep_start_freq"))

    @admin_only
    def doWriteSweep_Start_Freq(self, value):
        self._send("sweep_start_freq_sp", int(value))

    def doReadSweep_End_Freq(self):
        return int(self._epics.get_channel_value("sweep_end_freq"))

    @admin_only
    def doWriteSweep_End_Freq(self, value):
        self._send("sweep_end_freq_sp", int(value))

    def doReadSweep_Time(self):
        return self._epics.get_channel_value("sweep_time")

    @admin_only
    def doWriteSweep_Time(self, value):
        self._send("sweep_time_sp", value)

    def doReadSweep_Mode(self):
        return self._epics.get_channel_value("sweep_mode", as_string=True)

    @admin_only
    def doWriteSweep_Mode(self, value):
        # the mbbo's choices start with an empty state at index 0
        self._send("sweep_mode_sp", SWEEP_MODES.index(value) + 1)

    # ramp

    def doReadRamp_Start_Power(self):
        return self._epics.get_channel_value("ramp_start_power")

    @admin_only
    def doWriteRamp_Start_Power(self, value):
        self._send_pair("ramp_start_power", value, "ramp_dwell_power", "set_ramp_power")

    def doReadRamp_Dwell_Power(self):
        return self._epics.get_channel_value("ramp_dwell_power")

    @admin_only
    def doWriteRamp_Dwell_Power(self, value):
        self._send_pair("ramp_dwell_power", value, "ramp_start_power", "set_ramp_power")

    def doReadRamp_Rate(self):
        return self._epics.get_channel_value("ramp_rate")

    @admin_only
    def doWriteRamp_Rate(self, value):
        self._send("ramp_rate_sp", value)

    def doReadRamp_Time(self):
        return self._epics.get_channel_value("ramp_time")

    @admin_only
    def doWriteRamp_Time(self, value):
        self._send("ramp_time_sp", value)

    # pulse

    def doReadPulse_Power1(self):
        return self._epics.get_channel_value("pulse_power1")

    @admin_only
    def doWritePulse_Power1(self, value):
        self._send_pair("pulse_power1", value, "pulse_power2", "set_pulse_power")

    def doReadPulse_Power2(self):
        return self._epics.get_channel_value("pulse_power2")

    @admin_only
    def doWritePulse_Power2(self, value):
        self._send_pair("pulse_power2", value, "pulse_power1", "set_pulse_power")

    def doReadPulse_Time1(self):
        return int(self._epics.get_channel_value("pulse_time1"))

    @admin_only
    def doWritePulse_Time1(self, value):
        self._send_pair("pulse_time1", int(value), "pulse_time2", "set_pulse_time")

    def doReadPulse_Time2(self):
        return int(self._epics.get_channel_value("pulse_time2"))

    @admin_only
    def doWritePulse_Time2(self, value):
        self._send_pair("pulse_time2", int(value), "pulse_time1", "set_pulse_time")

    def doReadPulse_Count(self):
        return int(self._epics.get_channel_value("pulse_count"))

    @admin_only
    def doWritePulse_Count(self, value):
        self._send("pulse_count_sp", int(value))
