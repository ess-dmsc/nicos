"""This module describes the LoKI synoptic drawing for nicos_ess.gui.synoptic.kit.

The beam order comes from loki-nexus-config, the areas and their contents
from the LoKI status OPI (gui-loki-instrument), and the devices from
nicos_ess/loki/setups. The sizes, order, in-beam and park positions of the
detector banks and beamstops come from the LoKI detector and beamstop
documentation (SCS SSDD, ESS-5767051), which loki-nexus-config also uses.

The SVG next to this file is generated. Edit this file and rebuild the SVG
with::

    python -m nicos_ess.loki.gui.synoptic_drawing nicos_ess/loki/gui/synoptic.svg
"""

import sys

from nicos_ess.gui.synoptic.kit import (
    BEAM,
    FILL,
    LABEL,
    LINE,
    METAL,
    PANEL,
    TEXT,
    Area,
    Carrier,
    ChannelTable,
    Chopper,
    Guard,
    Instrument,
    Legend,
    Mirror,
    Monitor,
    SampleStack,
    SetupPanel,
    Shutter,
    Slit,
    Source,
    Status,
    Valve,
    build,
    text_width,
)


class LokiTank:
    """The detector tank from the side, to scale along the beam.

    The scale above the tank says which sizes are exaggerated. The front and
    middle banks are at their distances. The rear bank and the beamstops ride
    on the carriage, which puts the rear bank at 5 m plus the carriage
    reading. Detector power is in its own panel.
    """

    width = 560
    PER_M = 50.0  # drawing units per metre along the beam
    UP_M = 100.0  # drawing units per metre up, exaggerated two times
    # (arm, plate height in mm) of the beamstop arms from upstream to
    # downstream. Arm 1 carries the monitor M4.
    ARMS = [(1, 35), (2, 25), (3, 60), (4, 75), (5, 105)]

    def draw(self, d, g, zl, x0):
        def zx(z_m):
            return x0 + 14 + z_m * self.PER_M

        up = self.UP_M
        d.rect(g, x0, BEAM - 160, 530, 320, fill="#f8f9fa", stroke=LINE, sw=2.5, rx=16)

        def bar(z_m, y0_m, y1_m, n, depth=9, desc=None):
            top, bottom = BEAM - y1_m * up, BEAM - y0_m * up
            d.el(
                g,
                "rect",
                desc=desc,
                x=zx(z_m) - depth / 2,
                y=top,
                width=depth,
                height=bottom - top,
                rx=2,
                style=f"fill:{FILL};stroke:{LINE};stroke-width:1.6",
            )
            d.text(
                g,
                zx(z_m) + depth / 2 + 4,
                (top + bottom) / 2 + 5,
                str(n),
                size=13,
                anchor="start",
                weight="bold",
                color=LABEL,
                desc=desc,
            )

        def beside(z_m, half_m):  # a side bank, which is beside the beam
            d.el(
                g,
                "rect",
                x=zx(z_m) - 4,
                y=BEAM - half_m * up,
                width=8,
                height=2 * half_m * up,
                rx=2,
                style=f"fill:none;stroke:{LINE};stroke-width:1.3;stroke-dasharray:4,3",
            )

        # The front banks are at 1.34 to 1.75 m and the middle banks at 2.95 to
        # 3.35 m. The heights come from the bank angles.
        bar(1.365, 0.46, 1.26, 5)
        bar(1.34, -1.10, -0.30, 7)
        beside(1.75, 0.60)
        bar(2.95, 0.25, 0.75, 1, depth=8)
        bar(2.95, -0.75, -0.25, 3, depth=8)
        beside(3.35, 0.25)
        d.label(
            g,
            x0 + 14,
            BEAM - 136,
            "dashed: side banks 6, 8 and 2, 4",
            size=11,
            anchor="start",
        )
        sy = BEAM - 176
        d.el(
            g,
            "path",
            d=f"M {zx(0)},{sy - 5} v 5 h {self.PER_M} v -5",
            style=f"fill:none;stroke:{LABEL};stroke-width:1.5",
        )
        d.label(
            g,
            zx(1) + 6,
            sy,
            "1 m along the beam,  heights ×2,  beamstop plates ×3, spacing ×4",
            size=12,
            anchor="start",
        )
        d.label(g, zx(1.5), BEAM + 146, "Front", size=13, anchor="middle")
        d.label(g, zx(3.1), BEAM + 146, "Middle", size=13, anchor="middle")

        # A carriage reading of 10 to 5010 mm puts the rear bank at 5.01 to
        # 10.01 m.
        car = d.rail(g, zx(5.01), BEAM + 128, zx(10.01), BEAM + 128)
        d.rect(
            g,
            zx(5.01) - 16,
            BEAM + 116,
            32,
            16,
            fill=METAL,
            sw=1.5,
            rx=3,
            desc=f"model=detector_carriage/value\ntrack={car} 10 5010",
        )
        ride = f"track={car} 10 5010 detector_carriage/value"
        d.el(
            g,
            "line",
            desc=ride,
            x1=zx(5.01),
            y1=BEAM + 50,
            x2=zx(5.01),
            y2=BEAM + 116,
            style=f"stroke:{METAL};stroke-width:3",
        )
        bar(5.01, -0.5, 0.5, 0, depth=10, desc=ride)
        # Each beamstop plate has its own vertical LinZ drive, which reads
        # 51 mm in the beam and 989 mm parked above it. The plates are drawn
        # parked and move down with their values. Their heights are three
        # times the real ones, and they stand 6 units apart, four times the
        # real 30 mm. The arms reach in end-on from a tower beside the beam,
        # and neither the arms nor the travel of the tower (beamstop_x) are
        # drawn.
        parked = BEAM - 94
        last = len(self.ARMS) - 1
        for k, (arm, h_mm) in enumerate(self.ARMS):
            x = zx(5.01) - 10 - 6 * (last - k)
            h = h_mm / 1000 * up * 3
            drive = d.uid("bsrail")
            d.el(
                g,
                "line",
                desc=ride,
                id=drive,
                x1=x,
                y1=parked,
                x2=x,
                y2=BEAM,
                style="stroke:none;fill:none",
            )
            move = f"track={drive} 989 51 beamstop{arm}/value"
            d.el(
                g,
                "rect",
                desc=f"model=beamstop{arm}/value\ntrack={drive} 989 51",
                x=x - 2.5,
                y=parked - h / 2,
                width=5,
                height=h,
                rx=1,
                style=f"fill:{LINE};stroke:{TEXT};stroke-width:0.8",
            )
            if arm == 1:  # the monitor M4 in the mask of arm 1
                d.el(
                    g,
                    "circle",
                    desc=move,
                    cx=x,
                    cy=parked,
                    r=2.4,
                    style=f"fill:{PANEL};stroke:{TEXT};stroke-width:0.8",
                )
        d.text(
            g,
            zx(5.01) - 22,
            BEAM - 146,
            "Beamstops",
            size=12,
            anchor="middle",
            color=LABEL,
            desc=ride,
        )
        d.text(
            g,
            zx(5.01) - 22,
            BEAM - 132,
            "M4, 2, 3, 4, 5 →",
            size=10,
            anchor="middle",
            color=LABEL,
            desc=ride,
        )
        # The carriage reading goes right of the Front and Middle labels,
        # where a long value still fits inside the frame.
        name_x = x0 + 200
        d.devname(g, name_x, BEAM + 150, "detector_carriage", size=13, anchor="start")
        for n in (0, 1, 2):
            d.value(
                zl[n],
                name_x + text_width("detector_carriage", 13) + 6,
                BEAM + 150,
                "detector_carriage/value",
                size=13,
                anchor="start",
            )
        for n in (1, 2):  # the beamstop drives and the power of M4
            d.rows(
                zl[n],
                x0 + 166,
                BEAM + 178,
                [
                    (f"beamstop{i}_positioner", f"beamstop{i}_positioner/value")
                    for i in range(1, 6)
                ],
                size=11,
                names=True,
            )
            d.rows(
                zl[n],
                x0 + 418,
                BEAM + 178,
                [
                    (device, f"{device}/value")
                    for device in (
                        "beamstop_x",
                        "beamstop_y",
                        "hv_a_monitor_m4",
                        "hv_b_monitor_m4",
                        "lv_monitor_m4",
                    )
                ],
                size=11,
                names=True,
            )
        return zx(10.2)


# The synoptic is not the safety system, so it shows personnel safety for
# information only.
INFO = "information only"

LOKI = Instrument(
    "LoKI",
    "small-angle neutron scattering",
    [
        Area(
            "Monolith",
            "monolith",
            status=[Status("PSS mode", "synpvs/pss_mode", note=INFO)],
            beam=[Source(), Shutter("synpvs/light_shutter", "Light shutter")],
        ),
        Area(
            "Bunker",
            "bunker",
            status=[
                Status("Instrument shutter", "synpvs/pss_shutter", note=INFO),
                Status("Bunker vacuum", "synpvs/bunker_vacuum"),
            ],
            beam=[
                # BWC 102 is the upstream disc in the NeXus config.
                Chopper("bwc2", "BWC 102", phased=True),
                Chopper("bwc1", "BWC 101", phased=True),
                Monitor("M0", "monitor_m0"),
                Shutter("heavy_shutter/value", "Heavy shutter"),
            ],
        ),
        Area(
            "Collimation",
            "collimation",
            status=[Status("Collimation vacuum", "synpvs/collimation_vacuum")],
            beam=[
                Chopper("foc1", "FOC 101", phased=True),
                Chopper("foc2", "FOC 102", phased=True),
                Monitor("M1", "monitor_m1"),
                Slit("slit_set_1", "Slit 8 m"),
                Carrier(
                    "collimator_selector_1/value",
                    "Selector 1",
                    named="collimator_selector_1_controller/value",
                ),
                Slit("slit_set_2", "Slit 5 m"),
                Carrier(
                    "collimator_selector_2/value",
                    "Selector 2",
                    named="collimator_selector_2_controller/value",
                ),
                Slit("slit_set_3", "Slit 3 m"),
            ],
            below=[
                Legend(moving="M2, laser mirror, beamstops (height only), carriage")
            ],
        ),
        Area(
            "Sample cave",
            "cave",
            # The gate valve has no position in the NeXus config, and the
            # order on the status screen is not reliable because it swaps
            # FOC 101 and FOC 102.
            order_known=False,
            status=[
                Status("Cave door", "synpvs/cave_door", note=INFO),
                Status("Roof hatch", "synpvs/roof_hatch", note=INFO),
                Status("Sample area vacuum", "vacuum_gauge/value"),
            ],
            # M2 and the laser mirror are on vertical LinZ drives.
            beam=[
                Monitor("M2", "monitor_m2", drive=("m2_beam_monitor/value", 70, 1)),
                Shutter("experiment_shutter/value", "Fast shutter"),
                Mirror(
                    "alignment_laser_mirror/value",
                    "Laser mirror",
                    in_value=2,
                    out_value=96,
                    named="alignment_laser_mirror_positioner/value",
                ),
                SampleStack(
                    "sample_stack_positioner",
                    (
                        "sample_stack_x",
                        "sample_stack_y",
                        "sample_stack_z",
                        "sample_rotation",
                    ),
                    changer="linear_sample_changer/value",
                ),
                # The drive of M3 is commented out in beam_monitors.py, and
                # the NeXus notes say that M3 is not installed, so the drawing
                # never puts M3 in the beam.
                Monitor("M3", "monitor_m3", drive_unread=True),
                Valve(
                    "gate_valve",
                    "Gate valve",
                    interlock="gate_valve_interlock",
                    blocks_beam=("CLOSED",),
                ),
                Guard("window_guard/value", "Window guard"),
            ],
            below=[
                SetupPanel(
                    "Sample environment",
                    setups=[
                        "julabo_magio_*",
                        "thermometer_box",
                        "rheometer*",
                        "knauer_valve*",
                    ],
                )
            ],
        ),
        Area(
            "Detector tank",
            "tank",
            status=[
                Status("Shielding door", "synpvs/shielding_door", note=INFO),
                Status("Tank vacuum", "synpvs/tank_vacuum"),
            ],
            custom=LokiTank(),
            below=[
                ChannelTable(
                    "Detector power",
                    banks=[
                        ("0 rear", 0),
                        ("1 middle top", 1),
                        ("2 middle left", 2),
                        ("3 middle bottom", 3),
                        ("4 middle right", 4),
                        ("5 front top", 5),
                        ("6 front left", 6),
                        ("7 front bottom", 7),
                        ("8 front right", 8),
                    ],
                    channels={0: 14, 1: 4, 2: 3, 3: 4, 4: 3, 5: 7, 6: 8, 7: 5, 8: 8},
                )
            ],
        ),
    ],
)


def main(argv):
    build(LOKI, source="nicos_ess/loki/gui/synoptic_drawing.py").write(argv[1])
    print("wrote", argv[1])


if __name__ == "__main__":
    main(sys.argv)
