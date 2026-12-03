description = "PVs for the synoptic that no NICOS device reads"
group = "optional"

devices = dict(
    synpvs=device(
        "nicos_ess.devices.epics.pv_monitor.EpicsPvMonitor",
        description="Read-only PVs for the synoptic",
        pvs={
            # vacuum
            "bunker_vacuum": "LOKI-VacBnkr:Vac-VGP-011:PrsR",
            "collimation_vacuum": "LOKI-VacInstr:Vac-VGP-300:PrsR",
            "tank_vacuum": "LOKI-VacInstr:Vac-VGP-600:PrsR",
            "tank_vented": "LOKI-VacInstr:Vac-VSW-600:PressureSwitchedR",
            "pump_down_count": "LOKI-VacInstr:Vac-PLC-010:AnalogStatus1",
            "pss_mode": "LOKI-PSS:Ctrl-CPU-001:PSSMode",
            "pss_shutter": "LOKI-PSS:Ctrl-CPU-001:Ins_Shut_Closed",
            "cave_door": "LOKI-PSS:PSS-Area-001:SAAD_Closed",
            "roof_hatch": "LOKI-PSS:PSS-Area-001:SARH_Closed",
            "shielding_door": "LOKI-PSS:PSS-Area-002:DVSD_Closed",
            "light_shutter": "Tgt-LSS1172::N7-ShutterState",
        },
    ),
)
