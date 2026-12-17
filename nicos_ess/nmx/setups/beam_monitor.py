description = "NMX beam monitor actuator"

pv_root = "NMX-BM2:MC-Pne-01:"

devices = dict(
    beam_monitor=device(
        "nicos_ess.devices.epics.pva.shutter.EpicsShutter",
        description="Beam monitor actuator (Closed: Out-of-beam, Opened: In-beam)",
        writepv=f"{pv_root}ShtOpen",
        readpv=f"{pv_root}ShtAuxBits07",
        statuspv=f"{pv_root}ShtStatusCode",
        resetpv=f"{pv_root}ShtErrRst",
        msgtxt=f"{pv_root}ShtMsgTxt",
    ),
)
