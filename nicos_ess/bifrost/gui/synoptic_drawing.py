"""This module describes the BIFROST synoptic drawing for nicos_ess.gui.synoptic.kit.

The beam order comes from bifrost-nexus-config 0.4.0, from the chain of
inputs and outputs in instrument.yaml. It is PSC 101, PSC 102, the PSC
monitor, FOC 101, FOC 201, the overlap monitor at 27.9 m from the moderator,
BWC 101, BWC 102, the bandwidth monitor, attenuators 1 to 3 at 78 m, the
divergence slits 1 to 3 between the last guide units 3.0 to 1.2 m before the
sample, the mask, the normalisation monitor, the sample jaws, the sample and
the get-lost tube. PSC and FOC are the bunker axes of the chopper SAT
(ESS-4227822). The position of the bunker wall relative to the overlap
monitor is not documented, so the overlap monitor starts the guide area. This
is not confirmed by the team. The devices come from nicos_ess/bifrost/setups.

The secondary spectrometer comes from bifrost-nexus-config at build time,
through the compiler that the bundle pins (``ess-nexus positions``). The
drawing shows the channels, their analysers, the triplets under them and the
elastic monitor from above. They turn about the sample with
detector_tank_rotation, because the bundle turns the tank by the readback of
its motor BIFRO-DtCar:MC-RotZ-01:Mtr. The direction of the turn is measured
in the bundle at build time and has not been checked in the hall. The
analyser energies come from the Bragg angle and d-spacing of each analyser.
One channel is also drawn from the side, where each analyser reflects down to
its triplet.

The walls of the tank, the Be filter and the radial collimator are not
drawn, because the bundle has no size for them. The shutter, the attenuators
and the get-lost tube are fixed symbols with their state as text, because
their motion is not known.

The SVG next to this file is generated from this description and the bundle.
Edit this file and rebuild the SVG with::

    python -m nicos_ess.bifrost.gui.synoptic_drawing \\
        nicos_ess/bifrost/gui/synoptic.svg path/to/bifrost-nexus-config
"""

import math
import os
import re
import sys
from dataclasses import dataclass

from nicos_ess.gui.synoptic.kit import (
    BEAM,
    FILL,
    LABEL,
    LINE,
    METAL,
    TITLE,
    TITLE_SIZE,
    Area,
    Chopper,
    Component,
    Instrument,
    Monitor,
    NexusConfig,
    ReadoutPanel,
    SampleStack,
    SetupPanel,
    Shutter,
    Slit,
    Source,
    Status,
    build,
    half,
    text_width,
)


@dataclass
class InOut(Component):
    """Something that moves into or out of the beam in an unknown way, such
    as an attenuator mask. It is a fixed outline with its state as text."""

    model: str
    title: str

    def extents(self):
        return {
            "beam": half(
                30,
                text_width(self.title, TITLE_SIZE, bold=True),
                text_width("OutOfBeam ", 14, mono=True),
            )
        }

    def draw(self, d, g, zl, x):
        d.el(
            g,
            "rect",
            desc=f"model={self.model}",
            x=x - 7,
            y=BEAM - 28,
            width=14,
            height=56,
            rx=2,
            style=f"fill:{FILL};stroke:{LINE};stroke-width:1.6;stroke-dasharray:5,3",
        )
        d.title(g, x, self.title)
        for n in (0, 1, 2):
            d.value(zl[n], x, TITLE + 22, self.model, size=14)


TANK = "detector_tank_rotation/value"
TANK_READBACK = "BIFRO-DtCar:MC-RotZ-01:Mtr.RBV"  # readback of the tank motor


@dataclass
class TankGeometry:
    """The tank from the NeXus config at tank angle 0. Positions are (x, y, z)
    in metres, where x points to the left of the beam, y up and z along the
    beam."""

    analysers: dict  # analyser positions of each channel, low energy first
    triplets: dict  # positions of the triplet under each analyser
    energies: list  # meV of the analysers, low energy first
    elastic_monitor: tuple
    get_lost_tube: tuple
    turn: float  # degrees turned per degree of reading, clockwise as drawn
    source: str  # for example "bifrost-nexus-config 0.4.0"


def _components(tree):
    """Yield every component of instrument.yaml that has a name."""
    if isinstance(tree, dict):
        if "name" in tree:
            yield tree
        for value in tree.values():
            yield from _components(value)
    elif isinstance(tree, list):
        for value in tree:
            yield from _components(value)


def tank_geometry(config):
    """Read the tank from a NexusConfig of bifrost-nexus-config."""
    by_name = {c["name"]: c for c in _components(config.instrument())}
    pairs = sorted(
        (int(m[1]), int(m[2]))
        for name in by_name
        if (m := re.fullmatch(r"channel_(\d+)_(\d+)_analyzer_point", name))
    )
    names = [
        f"channel_{c}_{a}_{k}" for c, a in pairs for k in ("analyzer_point", "triplet")
    ]
    at = config.positions([*names, "elastic_monitor", "get_lost_tube"])
    analysers, triplets = {}, {}
    for c, a in pairs:
        analysers.setdefault(c, []).append(at[f"channel_{c}_{a}_analyzer_point"])
        triplets.setdefault(c, []).append(at[f"channel_{c}_{a}_triplet"])
    # A channel at tank angles 0 and 10 degrees gives the direction of turn.
    probe = f"channel_{pairs[-1][0]}_{pairs[-1][1]}_analyzer_point"
    x0, _, z0 = at[probe]
    x1, _, z1 = config.positions([probe], {TANK_READBACK: 10})[probe]
    turned = math.degrees(math.atan2(x1, z1) - math.atan2(x0, z0))
    # An analyser reflects lambda = 2 d sin(theta), and E = 81.804 / lambda^2.
    first = pairs[0][0]
    energies = []
    for c, a in pairs:
        if c != first:
            continue
        crystal = by_name[f"channel_{c}_{a}_monochromator"]
        theta = math.radians(abs(next(iter(_angles(crystal["position"])))))
        d = crystal["datasets"]["d_spacing"]["value"]
        energies.append(81.804 / (2 * d * math.sin(theta)) ** 2)
    return TankGeometry(
        analysers,
        triplets,
        energies,
        at["elastic_monitor"],
        at["get_lost_tube"],
        turn=round(-turned / 10, 6),  # negative is counter-clockwise from above
        source=config.version(),
    )


def _angles(position):
    for step in position if isinstance(position, list) else [position]:
        for key in ("rx", "ry", "rz"):
            if key in step:
                yield step[key]


@dataclass
class TankPlan:
    """The tank from above, to scale, about the sample on the beam.

    Everything in the tank turns with its rotation. The fan of channels is
    drawn as big as fits on the side of the beam where it is, and the names
    and the key go on the other side, where nothing turns.
    """

    geometry: TankGeometry
    REACH = 186  # drawing units from the beam to the status boxes
    width = 600

    def draw(self, d, g, zl, x0):
        geo = self.geometry
        parts = [
            p for ps in (*geo.analysers.values(), *geo.triplets.values()) for p in ps
        ]
        reach = max(math.hypot(p[0], p[2]) for p in [*parts, geo.elastic_monitor])
        per_m = self.REACH / reach  # keeps the fan inside REACH at any angle
        sx = x0 + 16 + self.REACH  # the sample, with room to turn either way
        up = sum(p[0] for p in parts) > 0  # the left of the beam is drawn up
        away = 1 if up else -1  # the direction of the free side

        def at(x, _y, z):  # from the lab frame in metres, seen from above
            return sx + z * per_m, BEAM - x * per_m

        pivot = d.uid("tank_pivot")
        d.el(g, "circle", id=pivot, cx=sx, cy=BEAM, r=4.5, style=f"fill:{LINE}")
        turn = f"turn={pivot} {geo.turn:g} {TANK}"
        fan = d.el(g, "g", desc=turn)
        for c, analysers in geo.analysers.items():
            for p in geo.triplets[c]:
                px, py = at(*p)
                d.el(
                    fan,
                    "rect",
                    x=px - 2.5,
                    y=py - 2.5,
                    width=5,
                    height=5,
                    style=f"fill:none;stroke:{METAL};stroke-width:1",
                )
            for p in analysers:
                px, py = at(*p)
                d.el(fan, "circle", cx=px, cy=py, r=2.6, style=f"fill:{LINE}")
            if c in (min(geo.analysers), max(geo.analysers)):
                x, y, z = analysers[-1]
                px, py = at(x * 1.13, y, z * 1.13)
                d.text(fan, px, py + 4, str(c), size=12, weight="bold", color=LABEL)
        ex, ey = at(*geo.elastic_monitor)
        d.el(
            g,
            "circle",
            desc=f"model=elastic_monitor\n{turn}",
            cx=ex,
            cy=ey,
            r=5,
            style=f"fill:{FILL};stroke:{LINE};stroke-width:1.4",
        )
        # The get-lost tube is on the direct beam after the sample and does not
        # turn with the tank. It is pneumatic and moves out by itself when the
        # tank turns far enough to hit it. Where it moves to is not known.
        tx, ty = at(*geo.get_lost_tube)
        d.el(
            g,
            "rect",
            desc="model=get_lost_tube/value\nhollow=OutOfBeam",
            x=tx - 5,
            y=ty - 15,
            width=10,
            height=30,
            rx=2,
            style=f"fill:{FILL};stroke:{LINE};stroke-width:1.4;stroke-dasharray:4,2",
        )
        ny = ty + away * 34 + (6 if up else 0)
        d.text(g, tx, ny, "Get-lost tube", size=12, weight="bold")
        for n in (0, 1, 2):
            d.value(zl[n], tx, ny + 15, "get_lost_tube/value", size=11)
        # The tank angle and the key go on the free side.
        cx = x0 + 16
        top = BEAM + 80 if up else BEAM - 190
        d.text(
            g, cx, top, "Detector tank", size=TITLE_SIZE, weight="bold", anchor="start"
        )
        d.devname(g, cx, top + 20, "detector_tank_rotation", anchor="start")
        for n in (0, 1, 2):
            d.value(zl[n], cx, top + 42, TANK, size=15, anchor="start")
        lx, y = x0 + 330, top - 14
        d.el(
            g,
            "path",
            d=f"M {lx},{y - 5} v 5 h {per_m} v -5",
            style=f"fill:none;stroke:{LABEL};stroke-width:1.5",
        )
        d.label(g, lx + per_m + 6, y, "1 m, seen from above", anchor="start")
        d.el(g, "circle", cx=lx + 5, cy=y + 21, r=2.6, style=f"fill:{LINE}")
        d.label(g, lx + 16, y + 25, "analysers", anchor="start")
        d.el(
            g,
            "rect",
            x=lx + 2.5,
            y=y + 39.5,
            width=5,
            height=5,
            style=f"fill:none;stroke:{METAL};stroke-width:1",
        )
        depths = [-p[1] for t in geo.triplets.values() for p in t]
        d.label(
            g,
            lx + 16,
            y + 46,
            f"triplets, {min(depths):.1f}-{max(depths):.1f} m below",
            anchor="start",
        )
        d.el(
            g,
            "circle",
            cx=lx + 5,
            cy=y + 63,
            r=5,
            style=f"fill:{FILL};stroke:{LINE};stroke-width:1.4",
        )
        d.label(g, lx + 16, y + 67, "elastic monitor", anchor="start")
        side = "counter-clockwise" if geo.turn < 0 else "clockwise"
        for k, line in enumerate(
            [
                f"turns with the tank: + is {side} from above",
                f"from {geo.source}",
                "get-lost tube: moves out by itself when",
                "the tank turns far enough",
            ]
        ):
            d.label(
                g,
                lx,
                y + 92 + 14 * k + (8 if k > 1 else 0),
                line,
                size=11,
                anchor="start",
            )
        return sx + geo.get_lost_tube[2] * per_m  # the beam ends at the tube


@dataclass
class ChannelSide:
    """The middle channel from the side, to scale, where each analyser
    reflects down to the triplet under it."""

    geometry: TankGeometry
    width: int = 500
    height: int = 200
    PER_M = 72.0

    def draw(self, d, g, zl, x, y):
        geo = self.geometry
        channels = sorted(geo.analysers)
        c = channels[len(channels) // 2]
        d.panel(g, x, y, self.width, self.height, "One channel from the side")
        ox, oy = x + 26, y + 58  # the sample

        def at(p):  # along the channel and down from the sample
            along = math.hypot(p[0], p[2])
            return ox + along * self.PER_M, oy - p[1] * self.PER_M

        d.el(g, "circle", cx=ox, cy=oy, r=4, style=f"fill:{LINE}")
        d.label(g, ox - 8, oy - 9, "sample", size=11, anchor="start")
        pairs = list(zip(geo.analysers[c], geo.triplets[c], strict=True))
        for k in (0, len(pairs) - 1):  # the lowest and highest energy paths
            (ax, ay), (tx, ty) = at(pairs[k][0]), at(pairs[k][1])
            d.el(
                g,
                "path",
                d=f"M {ox},{oy} L {ax},{ay} L {tx},{ty}",
                style=f"fill:none;stroke:{METAL};stroke-width:1;stroke-dasharray:4,3",
            )
        for k, (a, t) in enumerate(pairs):
            ax, ay = at(a)
            d.el(g, "circle", cx=ax, cy=ay, r=3, style=f"fill:{LINE}")
            tx, ty = at(t)
            d.el(
                g,
                "rect",
                x=tx - 3.5,
                y=ty - 3.5,
                width=7,
                height=7,
                style=f"fill:none;stroke:{LINE};stroke-width:1.2",
            )
            text = f"{geo.energies[k]:.1f} meV"
            if k == 0:  # the next triplet sits close below this one
                d.label(g, tx - 8, ty + 4, text, size=11, anchor="end")
            elif k == len(pairs) - 1:
                d.label(g, tx, ty + 20, text, size=11, anchor="middle")
        energies = ", ".join(f"{e:.1f}" for e in geo.energies)
        n = sum(len(t) for t in geo.triplets.values())
        tx = x + 210
        for i, line in enumerate(
            [
                f"{len(pairs)} analysers per channel:",
                f"{energies} meV",
                "each reflects down to a triplet",
                f"of 3He tubes. {len(channels)} channels have",
                f"{n} triplets.",
                f"(channel {c}, to scale)",
            ]
        ):
            d.label(g, tx, y + 64 + 20 * i, line, size=12, anchor="start")


def chopper_monitor(title, dev):
    # These monitors are Kafka data channels from just-bin-it or livedata.
    return Monitor(title, rows=[("counts", f"{dev}/value")])


def divergence_slit(n):
    # The slit device reads both blades as one list, so the rows show the
    # blade devices.
    dev = f"divergence_slit_{n}"
    return Slit(
        title=f"Divergence slit {n}",
        rows=[("+", f"{dev}_p/value"), ("-", f"{dev}_m/value")],
    )


def hv_panel(*channels):
    return ReadoutPanel(
        f"Detector HV {channels[0]}-{channels[-1]}",
        rows=[
            (
                f"Channel {i}",
                f"status_{i}",
                [("", f"status_{i}/value", 13)],
                [("U", f"voltage_{i}/value"), ("I", f"current_{i}/value")],
            )
            for i in channels
        ],
        width=420,
        height=150,
    )


def bifrost(tank):
    return Instrument(
        "BIFROST",
        "indirect-geometry spectrometer",
        [
            Area(
                "Bunker",
                "bunker",
                beam=[
                    Source(),
                    # The thermal shutter is upstream of the PSC enclosure
                    # (CDR ESS-3444533). EPICS does not command it, and it has
                    # no position feedback.
                    Shutter("thermal_shutter/value", "Thermal shutter"),
                    Chopper("psc1_chopper", "PSC 101", phased=True),
                    Chopper("psc2_chopper", "PSC 102", phased=True),
                    chopper_monitor("PSC monitor", "psc_monitor"),
                    Chopper("foc1_chopper", "FOC 101", phased=True),
                    Chopper("foc2_chopper", "FOC 201", phased=True),
                ],
            ),
            Area(
                "Guide",
                "guide",
                beam=[
                    chopper_monitor("Overlap monitor", "overlap_monitor"),
                    Chopper("bwc1_chopper", "BWC 101", phased=True),
                    Chopper("bwc2_chopper", "BWC 102", phased=True),
                    chopper_monitor("Bandwidth monitor", "bandwidth_monitor"),
                    InOut("attenuator_1/value", "Attenuator 1"),
                    InOut("attenuator_2/value", "Attenuator 2"),
                    InOut("attenuator_3/value", "Attenuator 3"),
                    divergence_slit(1),
                    divergence_slit(2),
                    divergence_slit(3),
                ],
            ),
            Area(
                "Sample",
                "sample",
                beam=[
                    chopper_monitor("Normalisation monitor", "normalization_monitor"),
                    Slit(
                        title="Sample slit",
                        rows=[
                            ("y+", "sample_slit_y_p/value"),
                            ("y-", "sample_slit_y_m/value"),
                            ("z+", "sample_slit_z_p/value"),
                            ("z-", "sample_slit_z_m/value"),
                        ],
                    ),
                    SampleStack(
                        None, ("sample_stack_rotation", "goniometer_x", "goniometer_y")
                    ),
                ],
                below=[
                    SetupPanel(
                        "Sample environment", setups=["magnet_*", "pumping_cart_*"]
                    )
                ],
            ),
            Area(
                "Secondary spectrometer",
                "secondary",
                status=[
                    Status("Tank vacuum", "tank_pressure/value"),
                    Status("Be filter vacuum", "be_filter_pressure/value"),
                    Status("Be filter", "average_beryllium_filter_temperature/value"),
                ],
                custom=TankPlan(tank),
                below=[[ChannelSide(tank), hv_panel(0, 1), hv_panel(2, 3)]],
            ),
        ],
    )


def main(argv):
    """Write the SVG to argv[1]. The bundle is argv[2] or BIFROST_NEXUS_CONFIG."""
    bundle = argv[2] if len(argv) > 2 else os.environ.get("BIFROST_NEXUS_CONFIG")
    if not bundle:
        sys.exit("give the bifrost-nexus-config bundle or set BIFROST_NEXUS_CONFIG")
    tank = tank_geometry(NexusConfig(bundle))
    drawing = build(bifrost(tank), source="nicos_ess/bifrost/gui/synoptic_drawing.py")
    drawing.write(argv[1])
    print("wrote", argv[1], "from", tank.source)


if __name__ == "__main__":
    main(sys.argv)
