description = "Motion Control for Beam Monitors 4,5,6"

devices = dict(
    bm4_motion=device(
        "nicos_ess.devices.epics.pva.shutter.EpicsShutter",
        description="Beam Monitor 4 Pneumatic Motion",
        readpv="FREIA-InBmM4:MC-Pne-01:ShtAuxBits07",
        writepv="FREIA-InBmM4:MC-Pne-01:ShtOpen",
        statuspv="FREIA-InBmM4:MC-Pne-01:ShtStatusCode",
        msgtxt="FREIA-InBmM4:MC-Pne-01:ShtMsgTxt",
    ),
    bm5_motion=device(
        "nicos_ess.devices.epics.pva.motor.EpicsMotor",
        description="Beam Monitor 5 Linear Motion",
        motorpv="FREIA-InBmM5:MC-LinY-01:Mtr",
    ),
    bm6_motion=device(
        "nicos_ess.devices.epics.pva.shutter.EpicsShutter",
        description="Beam Monitor 6 Pneumatic Motion",
        readpv="FREIA-InBmM6:MC-Pne-01:ShtAuxBits07",
        writepv="FREIA-InBmM6:MC-Pne-01:ShtOpen",
        statuspv="FREIA-InBmM6:MC-Pne-01:ShtStatusCode",
        msgtxt="FREIA-InBmM6:MC-Pne-01:ShtMsgTxt",
    ),
)
