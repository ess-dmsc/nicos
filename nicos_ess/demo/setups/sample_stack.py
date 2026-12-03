# ruff: noqa: F821
description = "A virtual motor"

devices = dict(
    motor_x=device(
        "nicos.devices.generic.VirtualMotor",
        description="Sample stack motor in x (horizontal perpendicular to beam)",
        unit="mm",
        fmtstr="%.2f",
        abslimits=(-100, 100),
        speed=5,
    ),
    motor_y=device(
        "nicos.devices.generic.VirtualMotor",
        description="Sample stack motor in y (horizontal in direction of beam)",
        unit="mm",
        fmtstr="%.2f",
        abslimits=(-100, 100),
        speed=5,
    ),
    motor_z=device(
        "nicos.devices.generic.VirtualMotor",
        description="Sample stack motor in z (vertical)",
        unit="mm",
        fmtstr="%.2f",
        abslimits=(-100, 100),
        speed=5,
    ),
)
