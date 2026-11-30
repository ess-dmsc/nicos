description = "The wbc choppers for FREIA"

pv_root_1 = "FREIA-ChpSy1:Chop-WBC-101:"
pv_root_2 = "FREIA-ChpSy1:Chop-WBC-201:"
chic_root = "FREIA-ChpSy1:Chop-CHIC-001:"


devices = dict(
    wbc1_chopper_status=device(
        "nicos_ess.devices.epics.pva.EpicsMappedReadable",
        description="The chopper status.",
        readpv=f"{pv_root_1}ChopState_R",
        visibility=(),
    ),
    wbc1_chopper_control=device(
        "nicos_ess.devices.epics.pva.EpicsMappedMoveable",
        description="Used to start and stop the chopper.",
        readpv=f"{pv_root_1}C_ExecuteUser",
        writepv=f"{pv_root_1}C_ExecuteUser",
        requires={"level": "admin"},
        visibility=(),
    ),
    wbc1_chopper_speed=device(
        "nicos_ess.devices.epics.chopper.EssChopperSpeed",
        description="The current speed.",
        readpv=f"{pv_root_1}Spd_R",
        writepv=f"{pv_root_1}Spd_S",
        precision=0.1,
        mapping={"0": 0, "7": 7, "14": 14},
        in_phase="wbc1_chopper_phased",
        state="wbc1_chopper_status",
    ),
    wbc1_chopper_delay=device(
        "nicos_ess.devices.epics.pva.EpicsAnalogMoveable",
        description="The current delay.",
        readpv=f"{pv_root_1}ChopDly-S",
        writepv=f"{pv_root_1}ChopDly-S",
    ),
    wbc1_chopper_total_delay=device(
        "nicos_ess.devices.epics.pva.EpicsReadable",
        description=(
            "The total delay (MechDly-S + BeamPosDly-S + ChopDly-S). "
            "The full delay that is applied on proton on target event for "
            "the driving signal of the chopper."
        ),
        readpv=f"{pv_root_1}TotDly",
        visibility=("metadata", "namespace"),
    ),
    wbc1_chopper_phase=device(
        "nicos_ess.devices.transformer_devices.ChopperPhase",
        description="The phase of the chopper.",
        phase_ns_dev="wbc1_chopper_delay",
        mapped_speed_dev="wbc1_chopper_speed",
        offset=0,
        unit="degrees",
    ),
    wbc1_chopper_delay_errors=device(
        "nicos_ess.devices.epics.chopper_delay_error.ChopperDelayError",
        description="The current delay.",
        readpv=f"{pv_root_1}DiffTSSamples",
        visibility=(
            "metadata",
            "namespace",
        ),
    ),
    wbc1_chopper_phased=device(
        "nicos_ess.devices.epics.pva.EpicsMappedReadable",
        description="The chopper is in phase.",
        readpv=f"{pv_root_1}InPhaseTS-R",
    ),
    wbc1_chopper_park_angle=device(
        "nicos_ess.devices.epics.pva.EpicsAnalogMoveable",
        description="Park angle: rotor position (Pos_R), park setpoint (Park_S).",
        readpv=f"{pv_root_1}Pos_R",
        writepv=f"{pv_root_1}Park_S",
        precision=0.5,
        visibility=(),
    ),
    wbc1_chopper_park_status=device(
        "nicos_ess.devices.epics.pva.EpicsMappedReadable",
        description="The park status for the chopper.",
        readpv=f"{pv_root_1}ParkStatus_R",
    ),
    wbc1_chopper_park_control=device(
        "nicos_ess.devices.epics.pva.EpicsMappedMoveable",
        description="The park control for the chopper.",
        readpv=f"{pv_root_1}C_Park",
        writepv=f"{pv_root_1}C_Park",
    ),
    wbc1_chopper_chic=device(
        "nicos_ess.devices.epics.pva.EpicsMappedReadable",
        description="The status of the CHIC connection.",
        readpv=f"{chic_root}ConnectedR",
        visibility=(),
        pva=True,
    ),
    wbc1_chopper_alarms=device(
        "nicos_ess.devices.epics.chopper.NewChopperAlarms",
        description="The chopper alarms",
        pv_root=pv_root_1,
        visibility=(),
    ),
    wbc1_chopper=device(
        "nicos_ess.devices.epics.chopper.NewEssChopperController",
        description="The chopper controller",
        pollinterval=0.5,
        maxage=None,
        state="wbc1_chopper_status",
        command="wbc1_chopper_control",
        speed="wbc1_chopper_speed",
        total_delay="wbc1_chopper_total_delay",
        park_angle="wbc1_chopper_park_angle",
        delay_errors="wbc1_chopper_delay_errors",
        chic_conn="wbc1_chopper_chic",
        alarms="wbc1_chopper_alarms",
        slit_edges=[[0.0, 81.66]],
        beam_position=180,
        resolver_sign=1,
        tdc_resolver_position=0,
        distance=6.3,
        legacy_spd_sign=True,
    ),
    wbc2_chopper_status=device(
        "nicos_ess.devices.epics.pva.EpicsMappedReadable",
        description="The chopper status.",
        readpv=f"{pv_root_2}ChopState_R",
        visibility=(),
    ),
    wbc2_chopper_control=device(
        "nicos_ess.devices.epics.pva.EpicsMappedMoveable",
        description="Used to start and stop the chopper.",
        readpv=f"{pv_root_2}C_ExecuteUser",
        writepv=f"{pv_root_2}C_ExecuteUser",
        requires={"level": "admin"},
        visibility=(),
    ),
    wbc2_chopper_speed=device(
        "nicos_ess.devices.epics.chopper.EssChopperSpeed",
        description="The current speed.",
        readpv=f"{pv_root_2}Spd_R",
        writepv=f"{pv_root_2}Spd_S",
        precision=0.1,
        mapping={"0": 0, "7": 7, "14": 14},
        in_phase="wbc2_chopper_phased",
        state="wbc2_chopper_status",
    ),
    wbc2_chopper_delay=device(
        "nicos_ess.devices.epics.pva.EpicsAnalogMoveable",
        description="The current delay.",
        readpv=f"{pv_root_2}ChopDly-S",
        writepv=f"{pv_root_2}ChopDly-S",
    ),
    wbc2_chopper_total_delay=device(
        "nicos_ess.devices.epics.pva.EpicsReadable",
        description=(
            "The total delay (MechDly-S + BeamPosDly-S + ChopDly-S). "
            "The full delay that is applied on proton on target event for "
            "the driving signal of the chopper."
        ),
        readpv=f"{pv_root_2}TotDly",
        visibility=("metadata", "namespace"),
    ),
    wbc2_chopper_phase=device(
        "nicos_ess.devices.transformer_devices.ChopperPhase",
        description="The phase of the chopper.",
        phase_ns_dev="wbc2_chopper_delay",
        mapped_speed_dev="wbc2_chopper_speed",
        offset=0,
        unit="degrees",
    ),
    wbc2_chopper_delay_errors=device(
        "nicos_ess.devices.epics.chopper_delay_error.ChopperDelayError",
        description="The current delay.",
        readpv=f"{pv_root_2}DiffTSSamples",
        visibility=(
            "metadata",
            "namespace",
        ),
    ),
    wbc2_chopper_phased=device(
        "nicos_ess.devices.epics.pva.EpicsMappedReadable",
        description="The chopper is in phase.",
        readpv=f"{pv_root_2}InPhaseTS-R",
    ),
    wbc2_chopper_park_angle=device(
        "nicos_ess.devices.epics.pva.EpicsAnalogMoveable",
        description="Park angle: rotor position (Pos_R), park setpoint (Park_S).",
        readpv=f"{pv_root_2}Pos_R",
        writepv=f"{pv_root_2}Park_S",
        precision=0.5,
        visibility=(),
    ),
    wbc2_chopper_park_status=device(
        "nicos_ess.devices.epics.pva.EpicsMappedReadable",
        description="The park status for the chopper.",
        readpv=f"{pv_root_2}ParkStatus_R",
    ),
    wbc2_chopper_park_control=device(
        "nicos_ess.devices.epics.pva.EpicsMappedMoveable",
        description="The park control for the chopper.",
        readpv=f"{pv_root_2}C_Park",
        writepv=f"{pv_root_2}C_Park",
    ),
    wbc2_chopper_chic=device(
        "nicos_ess.devices.epics.pva.EpicsMappedReadable",
        description="The status of the CHIC connection.",
        readpv=f"{chic_root}ConnectedR",
        visibility=(),
        pva=True,
    ),
    wbc2_chopper_alarms=device(
        "nicos_ess.devices.epics.chopper.NewChopperAlarms",
        description="The chopper alarms",
        pv_root=pv_root_2,
        visibility=(),
    ),
    wbc2_chopper=device(
        "nicos_ess.devices.epics.chopper.NewEssChopperController",
        description="The chopper controller",
        pollinterval=0.5,
        maxage=None,
        state="wbc2_chopper_status",
        command="wbc2_chopper_control",
        speed="wbc2_chopper_speed",
        total_delay="wbc2_chopper_total_delay",
        park_angle="wbc2_chopper_park_angle",
        delay_errors="wbc2_chopper_delay_errors",
        chic_conn="wbc2_chopper_chic",
        alarms="wbc2_chopper_alarms",
        slit_edges=[[0.0, 112.93]],
        beam_position=180,
        resolver_sign=1,
        tdc_resolver_position=0,
        distance=9.225,
        legacy_spd_sign=True,
    ),
)
