description = "T&C AG1017L RF generator/amplifier driving the spin flipper"

group = "optional"

# $(P)$(R) of the rfps_tnc IOC. For now the generator is simulated by pv4u:
#   uv run pv4u-serve ag1017l=TNC-RFPS:RFS-AG-001: --local
# Change this to the real IOC's prefix once it is deployed.
pv_root = "MAGIC:BMD-GenAmp-001:"

devices = dict(
    spin_flipper_rf=device(
        "nicos_ess.devices.epics.ag1017l.RfGeneratorAG1017L",
        description="Spin flipper RF output (AG1017L)",
        pv_root=pv_root,
        auto_control=True,
        timeout=10.0,
    ),
)
