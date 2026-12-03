description = "positioner device"

group = "optional"

devices = dict(
    positioner=device(
        "nicos.devices.generic.ManualSwitch",
        description="Virtual positioner with 5 positions",
        states=[i for i in range(1, 6)],
        fmtstr="%d",
    ),
)
