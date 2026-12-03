"""This module describes the DREAM synoptic drawing for nicos_ess.gui.synoptic.kit.

The beam order and the distances come from dream-nexus-config at build time,
through the compiler that the bundle pins (``ess-nexus positions``). The build
fails if the order in this description differs from the order of the
positions in the bundle. The order is PSC 102, PSC 101, OC 103, the bunker
monitor, BC 201, T0 101, slit set 1, the cave monitor, slit sets 2 and 3 and
the sample. The chopper order agrees with the Jülich FAT 213-Doc-20240222 and
the installation drawing 213-001446. The detector plan shows the centres of
the installed detector modules from the same bundle, seen from above and to
scale. The devices come from nicos_ess/dream/setups.

The drawing leaves these things open on purpose:

* The bunker wall is not in the bundle, so the drawing does not say whether
  T0 101 (13.04 m from the moderator) is inside the bunker or in its wall. It
  is drawn at the end of the bunker area.
* beam_monitor.py has two high voltage supplies (DREAM-BM:NDet-FEN-001 and
  FEN-002), but which supply feeds which monitor is not documented. Their
  values are in a panel of their own and are not drawn at either monitor.
* thermal_shutter is a ManualSwitch that NICOS does not read from hardware,
  so it is left out. The light shutter, the two heavy shutters, the
  polariser, the boron nose, guide vacuum and detector high voltage have no
  NICOS devices yet and are not drawn.
* The sample stack setup still uses the motor PVs IOC:m1 to IOC:m3, which are
  not the sample area axes of the Table of Motion (ESS-3482344). The stack is
  drawn with its device names, and nothing moves.

The SVG next to this file is generated from this description and the bundle.
Edit this file and rebuild the SVG with::

    python -m nicos_ess.dream.gui.synoptic_drawing \\
        nicos_ess/dream/gui/synoptic.svg path/to/dream-nexus-config
"""

import os
import sys
from dataclasses import dataclass

from nicos_ess.gui.synoptic.kit import (
    BAND,
    BEAM,
    FILL,
    LABEL,
    LINE,
    TEXT,
    TITLE,
    TITLE_SIZE,
    Area,
    Chopper,
    Component,
    Instrument,
    Legend,
    Monitor,
    NexusConfig,
    ReadoutPanel,
    SampleStack,
    SetupPanel,
    Slit,
    Source,
    Status,
    build,
    half,
    text_width,
)

DETECTORS = [
    ("high_resolution_detector", "High resolution"),
    ("endcap_backward_detector", "Endcap backward"),
    ("mantle_detector", "Mantle"),
    ("endcap_forward_detector", "Endcap forward"),
    ("sans_detector", "SANS"),
]


@dataclass
class Geometry:
    """What the drawing takes from dream-nexus-config, in metres."""

    from_moderator: dict  # distance of each bundle component along the beam
    detectors: dict  # (x, y, z) of each bundle detector about the sample
    source: str  # for example "dream-nexus-config 0.4.1"


def read_geometry(config, names):
    """Read the distances of ``names`` from the moderator and the centres of
    the detectors."""
    detector_names = [name for name, _ in DETECTORS]
    at = config.positions(["source", *names, *detector_names])
    moderator = at["source"][2]
    return Geometry(
        from_moderator={name: at[name][2] - moderator for name in names},
        detectors={name: at[name] for name in detector_names},
        source=config.version(),
    )


@dataclass
class Placed(Component):
    """A component with its distance from the moderator written above it."""

    part: Component
    name: str  # the name of the component in the bundle
    metres: float = 0.0

    def _text(self):
        return f"{self.metres:.2f} m"

    def extents(self):
        ext = dict(self.part.extents())
        w = text_width(self._text(), 12) / 2 + 2
        left, right = ext["beam"]
        ext["beam"] = (max(left, w), max(right, w))
        return ext

    def draw(self, d, g, zl, x):
        self.part.draw(d, g, zl, x)
        d.label(g, x, BEAM - 66, self._text(), size=12, anchor="middle")


@dataclass
class GuideGap(Component):
    """A break in the beam for the long guide, which has no NICOS devices."""

    metres: float
    between: str

    def _title(self):
        return f"{self.metres:.1f} m of guide"

    def extents(self):
        return {
            "beam": half(
                40,
                text_width(self._title(), TITLE_SIZE, bold=True),
                text_width(self.between, 13),
            )
        }

    def draw(self, d, g, zl, x):
        d.rect(g, x - 9, BEAM - 20, 18, 40, fill=BAND, stroke="none", sw=0)
        for dx in (-9, 9):
            d.el(
                g,
                "line",
                x1=x + dx - 6,
                y1=BEAM + 20,
                x2=x + dx + 6,
                y2=BEAM - 20,
                style=f"stroke:{LINE};stroke-width:2",
            )
        d.title(g, x, self._title())
        d.label(g, x, TITLE + 22, self.between, size=13, anchor="middle")


@dataclass
class DetectorPlan:
    """The detector banks from above, to scale, about the sample. A mark at
    the centre of the installed modules of each bank takes the colour of its
    counts channel and has the counts under it."""

    geometry: Geometry
    PER_M = 100.0
    MARGIN = 70
    width = 0

    def __post_init__(self):
        reach = max(abs(p[2]) for p in self.geometry.detectors.values())
        self.width = int(2 * (reach * self.PER_M + self.MARGIN))

    def draw(self, d, g, zl, x0):
        geo = self.geometry
        sx = x0 + self.width / 2

        def at(x, _y, z):  # the left of the beam is up, seen from above
            return sx + z * self.PER_M, BEAM - x * self.PER_M

        d.el(g, "circle", cx=sx, cy=BEAM, r=5, style=f"fill:{LINE}")
        d.label(g, sx, BEAM + 24, "sample", size=12, anchor="middle")
        for name, title in DETECTORS:
            dev = name.removesuffix("_detector") + "_detector_counts_total"
            px, py = at(*geo.detectors[name])
            on_beam = abs(py - BEAM) < 1
            d.el(
                g,
                "rect",
                desc=f"model={dev}\ngroup={dev}",
                x=px - 6,
                y=py - 14,
                width=12,
                height=28,
                rx=2,
                style=f"fill:{FILL};stroke:{LINE};stroke-width:1.6",
            )
            if on_beam:
                ty, vy = BEAM + 36, BEAM + 54
            else:
                ty, vy = py - 22, py + 32
            d.text(g, px, ty, title, size=14, weight="bold", color=TEXT)
            for n in (0, 1, 2):
                d.value(zl[n], px, vy, f"{dev}/value", size=12, group=dev)
        lx, y = x0 + 20, BEAM + 104
        d.el(
            g,
            "path",
            d=f"M {lx},{y - 5} v 5 h {self.PER_M} v -5",
            style=f"fill:none;stroke:{LABEL};stroke-width:1.5",
        )
        d.label(g, lx + self.PER_M + 8, y, "1 m, seen from above", anchor="start")
        for k, line in enumerate(
            [
                "Marks are the centres of the installed detector modules,",
                f"from {geo.source}. Values are counts from livedata.",
            ]
        ):
            d.label(g, lx, y + 22 + 16 * k, line, size=12, anchor="start")
        return sx + max(p[2] for p in geo.detectors.values()) * self.PER_M + 30


@dataclass
class NotedPanel(ReadoutPanel):
    """A readout panel with a small note at the top right."""

    note: str = ""

    def draw(self, d, g, zl, x, y):
        super().draw(d, g, zl, x, y)
        d.label(g, x + self.width - 14, y + 26, self.note, size=11)


@dataclass
class SourcedLegend(Legend):
    """The kit legend with a line that says where the distances come from."""

    source: str = ""

    def draw(self, d, g, zl, x, y):
        super().draw(d, g, zl, x, y)
        d.text(
            g,
            x + 20,
            y + 128,
            f"Numbers above the beam are metres from the moderator ({self.source}).",
            size=14,
            anchor="start",
            color=LABEL,
        )


def chopper(dev, title, name):
    return Placed(Chopper(dev, title, phased=True), name)


def monitor(title, dev, name):
    return Placed(Monitor(title, rows=[("counts", f"{dev}/value")]), name)


def slit(n):
    dev = f"slit_set_{n}"
    rows = [
        (side, f"{dev}_{side}/value") for side in ("left", "right", "upper", "lower")
    ]
    return Placed(Slit(title=f"Slit set {n}", rows=rows), dev)


def monitor_power(n):
    dev = f"monitor{n}_high_voltage"
    return (
        f"Monitor {n}",
        f"{dev}_status",
        [("HV", f"{dev}/value", 15), ("", f"{dev}_status/value", 13)],
        [],
    )


BUNKER = [
    chopper("pulse_shaping_chopper_2", "PSC 102", "pulse_shaping_chopper2"),
    chopper("pulse_shaping_chopper_1", "PSC 101", "pulse_shaping_chopper1"),
    chopper("overlap_chopper", "OC 103", "overlap_chopper"),
    monitor("Bunker monitor", "monitor_bunker_counts_total", "monitor_bunker"),
    chopper("band_chopper", "BC 201", "band_chopper"),
    chopper("t0_chopper", "T0 101", "T0_chopper"),
]
COLLIMATION = [
    slit(1),
    monitor("Cave monitor", "monitor_cave_counts_total", "monitor_cave"),
    slit(2),
    slit(3),
]
SAMPLE = Placed(SampleStack(None, ("pos_x", "pos_y", "pos_z")), "sample")


def dream(geometry):
    placed = [*BUNKER, *COLLIMATION, SAMPLE]
    for part in placed:
        part.metres = geometry.from_moderator[part.name]
    order = [p.name for p in sorted(placed, key=lambda p: p.metres)]
    if order != [p.name for p in placed]:
        raise ValueError(
            f"the beam order of {geometry.source} is {', '.join(order)},"
            " which differs from the description"
        )
    guide = COLLIMATION[0].metres - BUNKER[-1].metres
    return Instrument(
        "DREAM",
        "powder diffractometer",
        [
            Area("Monolith", "monolith", beam=[Source("Moderator")]),
            Area(
                "Bunker",
                "bunker",
                beam=BUNKER,
                below=[SourcedLegend(source=geometry.source, width=700)],
            ),
            Area(
                "Guide",
                "guide",
                beam=[GuideGap(guide, "from T0 101 to slit set 1")],
            ),
            Area(
                "Collimation",
                "collimation",
                beam=COLLIMATION,
                below=[
                    NotedPanel(
                        "Beam monitor high voltage",
                        rows=[monitor_power(1), monitor_power(2)],
                        note="which monitor each supply feeds is not documented",
                        width=640,
                        height=140,
                    )
                ],
            ),
            Area(
                "Sample",
                "sample",
                beam=[SAMPLE],
                below=[
                    SetupPanel(
                        "Sample environment",
                        setups=["lakeshore224*", "vinci_pump"],
                        width=520,
                    )
                ],
            ),
            Area(
                "Detector",
                "detector",
                status=[
                    Status("Gas, left bundle", "bundle_left_pressure/value"),
                    Status("Gas, right bundle", "bundle_right_pressure/value"),
                    Status("Gas, detector cave", "cave_pressure/value"),
                ],
                custom=DetectorPlan(geometry),
                below=[
                    ReadoutPanel(
                        "Detector readout (RMM 1)",
                        rows=[
                            (
                                "Ring",
                                "rmm1_ring_status",
                                [("", "rmm1_ring_status/value", 14)],
                                [],
                            ),
                            (
                                "Reference clock",
                                "rmm1_ref_clock_freq_ok",
                                [("", "rmm1_ref_clock_freq_ok/value", 14)],
                                [],
                            ),
                            (
                                "Temperature",
                                "rmm1_temperature",
                                [("hottest FPGA", "rmm1_temperature/value", 14)],
                                [],
                            ),
                        ],
                        width=600,
                    )
                ],
            ),
        ],
    )


def main(argv):
    """Write the SVG to argv[1]. The bundle is argv[2] or DREAM_NEXUS_CONFIG."""
    bundle = argv[2] if len(argv) > 2 else os.environ.get("DREAM_NEXUS_CONFIG")
    if not bundle:
        sys.exit("give the dream-nexus-config bundle or set DREAM_NEXUS_CONFIG")
    names = [p.name for p in [*BUNKER, *COLLIMATION, SAMPLE]]
    geometry = read_geometry(NexusConfig(bundle), names)
    drawing = build(dream(geometry), source="nicos_ess/dream/gui/synoptic_drawing.py")
    drawing.write(argv[1])
    print("wrote", argv[1], "from", geometry.source)


if __name__ == "__main__":
    main(sys.argv)
