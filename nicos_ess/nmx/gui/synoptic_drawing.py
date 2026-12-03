"""This module describes the NMX synoptic drawing for nicos_ess.gui.synoptic.kit.

The devices come from nicos_ess/nmx/setups. The beam order comes from
nmx-nexus-config 0.3.1 (instrument.yaml and ``ess-nexus positions``), from
the NMX Table of Motion (ESS-3422555 rev 3) and from the beam transport SDD
(ESS-1179354 rev 4):

* Monitor M1 is 5.9 m from the moderator, after the bridge beam guide in the
  bunker (bundle beam_monitor_1, SDD 4.6.1.6, ESS-5446406 table 7). It is
  fixed in the beam.
* WLS-1 is about 28 m from the moderator (27.975 m in the bundle and NICOS).
* The WLS-2 pair is about 50 m from the moderator, outside the 30 m bunker.
  The bundle and NICOS put WLS-2A 0.1 m upstream of WLS-2B, but which disc is
  installed upstream is not documented, so the guide area says that its order
  is not documented.
* The experiment shutter, the M2 actuator and slit 1 are all at about 145 m
  in the Table of Motion. M2 sits on a pneumatic stage at the upstream top
  end of the beam conditioning enclosure (SDD), and the slits are inside the
  enclosure. The order of the shutter, M2 and slit 1 is not documented, so
  the cave area says so.
* Slit 2 and the pinhole are at about 147 m (Table of Motion), and the bundle
  has slit 1, slit 2 and the pinhole 2.0, 1.0 and 0.7 m before the sample.

The M2 actuator reads open or closed, but nothing says which of the two puts
the monitor in the beam, so M2 is a dashed outline on the beam with the
actuator state as text. The bundle places beam_monitor_2 at the sample, which
contradicts the SDD, so the drawing does not use that position.

The sample stack shows the ARINAX centring axes (arinax setup). The detector
panels sit on robot arms around the sample. The bundle has three of them
(panel_0 to panel_2) with every robot axis as a placeholder stream. NICOS has
no device for a robot axis, so the drawing does not place the panels. It
lists them with their just-bin-it counts and the ARINAX detector positioning
configuration. Nothing in the drawing moves.

NICOS has no device for the instrument safety shutter (31 m), the sample
shutter (147 m), the beamstop, vacuum, personnel safety and detector power,
so they are not drawn.

The SVG next to this file is generated. Edit this file and rebuild the SVG
with::

    python -m nicos_ess.nmx.gui.synoptic_drawing nicos_ess/nmx/gui/synoptic.svg
"""

import sys
from dataclasses import dataclass

from nicos_ess.gui.synoptic.kit import (
    AREA,
    BEAM,
    FILL,
    LINE,
    TITLE,
    Area,
    Carrier,
    Chopper,
    Instrument,
    Legend,
    Monitor,
    ReadoutPanel,
    SampleStack,
    Shutter,
    Slit,
    Source,
    build,
    text_width,
)


@dataclass
class RetractableMonitor(Monitor):
    """A monitor on an actuator whose states are not known to mean in or out
    of the beam. It is a dashed outline on the beam that takes the state
    colour of the actuator, with the state of the actuator as text."""

    actuator: str = ""

    def draw(self, d, g, zl, x):
        d.el(
            g,
            "rect",
            desc=f"model={self.actuator}",
            x=x - 12,
            y=BEAM - 16,
            width=24,
            height=32,
            rx=4,
            style=f"fill:{FILL};stroke:{LINE};stroke-width:1.8;stroke-dasharray:4,3",
        )
        d.title(g, x, self.title)
        d.value(zl[0], x, TITLE + 22, f"{self.actuator}/value", size=14)
        for n in (1, 2):
            d.rows(zl[n], x, TITLE + 22, self._rows())


@dataclass
class DetectorPanels:
    """A list of the detector panels with their counts and the robot
    configuration. NICOS does not read where the panels are, so the drawing
    does not place them."""

    panels: list  # [(title, just-bin-it image channel)]
    configuration: str
    width: int = 430
    height: int = 196

    def draw(self, d, g, zl, x, y):
        d.panel(g, x, y, self.width, self.height, "Detector panels")
        d.label(g, x + self.width - 14, y + 26, "on robot arms", size=11)
        value_x = x + 36 + text_width("Panel 0", 15, bold=True) + 70
        for i, (title, channel) in enumerate(self.panels):
            yy = y + 62 + 30 * i
            d.el(
                g,
                "circle",
                desc=f"model={channel}\noptional=yes",
                cx=x + 22,
                cy=yy - 6,
                r=7,
                style=f"fill:{FILL};stroke:{LINE};stroke-width:1.2",
            )
            d.text(g, x + 36, yy, title, size=15, weight="bold", anchor="start")
            d.label(g, value_x - 6, yy, "counts", size=12)
            d.text(
                g,
                value_x,
                yy,
                "–",
                size=13,
                anchor="start",
                mono=True,
                weight="bold",
                desc=f"model={channel}/value\nformat=%d\noptional=yes",
            )
        yy = y + 62 + 30 * len(self.panels) + 8
        d.label(g, x + 16, yy, "Detector robots", size=12, anchor="start")
        d.value(
            g,
            x + 16 + text_width("Detector robots", 12) + 8,
            yy,
            f"{self.configuration}/value",
            size=13,
            anchor="start",
            optional=True,
        )
        d.text(
            g,
            x + 16,
            yy + 22,
            "NICOS does not read where the panels are.",
            size=12,
            anchor="start",
            color=AREA,
        )


def chopper(dev, title):
    return Chopper(dev, title, phased=True)


def monitor_power(n):
    return [
        ("HV", f"monitor_{n}_high_voltage/value"),
        ("HV status", f"monitor_{n}_high_voltage_status/value"),
    ]


def slit(n):
    dev = f"slit_set_{n}"
    return Slit(
        title=f"Slit {n}",
        rows=[
            ("h gap", f"{dev}_horizontal_gap/value"),
            ("h centre", f"{dev}_horizontal_center/value"),
            ("v gap", f"{dev}_vertical_gap/value"),
            ("v centre", f"{dev}_vertical_center/value"),
        ],
    )


ARINAX = ReadoutPanel(
    "Sample exposure system (ARINAX)",
    rows=[
        (
            "System",
            "arinax_state",
            [("", "arinax_state/value", 13)],
            [("status", "arinax_status/value")],
        ),
        (
            "Sample",
            "sample_is_loaded",
            [
                ("loaded", "sample_is_loaded/value", 13),
                ("tool", "tool_currently_mounted/value", 13),
            ],
            [],
        ),
        (
            "Sample holder",
            "config_sample_holder_position",
            [("configuration", "config_sample_holder_position/value", 13)],
            [],
        ),
    ],
    width=640,
    optional=True,
)

NMX = Instrument(
    "NMX",
    "macromolecular diffractometer",
    [
        Area(
            "Bunker",
            "bunker",
            beam=[
                Source(),
                Monitor("M1", rows=monitor_power(1)),
                chopper("wls1_chopper", "WLS-1"),
            ],
        ),
        Area(
            "Guide",
            "guide",
            beam=[
                chopper("wls2a_chopper", "WLS-2A"),
                chopper("wls2b_chopper", "WLS-2B"),
            ],
            order_known=False,
        ),
        Area(
            "Cave",
            "cave",
            beam=[
                Shutter("experiment_shutter/value", "Experiment shutter"),
                RetractableMonitor(
                    "M2",
                    rows=[("actuator", "beam_monitor/value"), *monitor_power(2)],
                    actuator="beam_monitor",
                ),
                slit(1),
            ],
            below=[Legend()],
            order_known=False,
        ),
        Area(
            "Sample",
            "sample",
            beam=[
                slit(2),
                Carrier("mount_pinhole/value", "Pinhole"),
                SampleStack(
                    None,
                    (
                        "sample_centring_1_phi",
                        "sample_centring_2_chi",
                        "sample_centring_3_theta",
                    ),
                ),
            ],
            below=[
                [
                    ARINAX,
                    DetectorPanels(
                        [(f"Panel {i}", f"det_p{i}_data") for i in range(3)],
                        configuration="config_detector_position",
                    ),
                ]
            ],
        ),
    ],
)


def main(argv):
    build(NMX, source="nicos_ess/nmx/gui/synoptic_drawing.py").write(argv[1])
    print("wrote", argv[1])


if __name__ == "__main__":
    main(sys.argv)
