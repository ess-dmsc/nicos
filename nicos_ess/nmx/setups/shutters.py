description = "NMX shutters"

pv_root = "NMX-ExSht:MC-Pne-01:"

devices = dict(
    experiment_shutter=device(
        "nicos_ess.devices.epics.pva.shutter.EpicsShutter",
        description="Experiment Shutter",
        writepv=f"{pv_root}ShtOpen",
        readpv=f"{pv_root}ShtAuxBits07",
        statuspv=f"{pv_root}ShtStatusCode",
        resetpv=f"{pv_root}ShtErrRst",
        msgtxt=f"{pv_root}ShtMsgTxt",
    ),
)
