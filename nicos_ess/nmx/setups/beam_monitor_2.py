description = "The monitor detector."

pv_root = "NMX-BM:NDet-FEN-002:"
pv_root_actuator = "NMX-BM2:MC-Pne-01:"

devices = dict(
    monitor_2_actuator=device(
        "nicos_ess.devices.epics.pva.shutter.EpicsShutter",
        description="Beam monitor actuator (Closed: Out-of-beam, Opened: In-beam)",
        writepv=f"{pv_root_actuator}ShtOpen",
        readpv=f"{pv_root_actuator}ShtAuxBits07",
        statuspv=f"{pv_root_actuator}ShtStatusCode",
        resetpv=f"{pv_root_actuator}ShtErrRst",
        msgtxt=f"{pv_root_actuator}ShtMsgTxt",
    ),
    monitor_2_high_voltage=device(
        "nicos_ess.devices.epics.pva.EpicsAnalogMoveable",
        description="The high voltage of the monitor detector",
        readpv=f"{pv_root}HighVoltage-R",
        writepv=f"{pv_root}HighVoltage-S",
        userlimits=(0, 800),
    ),
    monitor_2_high_voltage_status=device(
        "nicos_ess.devices.epics.pva.EpicsMappedReadable",
        description="The high voltage status of the monitor detector",
        readpv=f"{pv_root}HighVoltageStatus-R",
    ),
    monitor_2_high_voltage_start_ramp=device(
        "nicos_ess.devices.epics.pva.EpicsManualMappedAnalogMoveable",
        description="Start ramping the high voltage of the monitor",
        readpv=f"{pv_root}HighVoltTask-S",
        writepv=f"{pv_root}HighVoltTask-S",
        mapping={"StartRamp": 1, "StopRamp": 0},
    ),
)
