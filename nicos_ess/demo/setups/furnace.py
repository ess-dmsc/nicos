# ruff: noqa: F821
description = "A furnace for heating samples"

devices = dict(
    furnace_temp=device(
        "nicos.devices.generic.VirtualTemperature",
        description="Temperature of the furnace",
        abslimits=(200, 600),
        warnlimits=(200, 600),
        speed=6,
        unit="K",
    ),
)
