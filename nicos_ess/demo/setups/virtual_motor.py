# ruff: noqa: F821
description = "A sample stack"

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
    rotation_stage=device(
        "nicos.devices.generic.VirtualMotor",
        description="Sample rotation stage",
        unit="degrees",
        fmtstr="%.2f",
        abslimits=(-180, 180),
        speed=5,
    ),
)
