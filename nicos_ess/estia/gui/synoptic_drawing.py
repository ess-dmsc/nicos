"""This module describes the ESTIA synoptic drawing for nicos_ess.gui.synoptic.kit.

The areas and what sits in them come from the ESTIA interface description
ESS-0432928 rev 1. The NFBS and the CVCS are in the bunker, the Selene guide 1
starts in the bunker wall and runs on in hall D01, the instrument shutter and
the middle focus stand in hall D01, and the Selene guide 2 ends at the
experimental cave, where the in-cave optics module (sample slit), the sample
stage and the detector arm are. The middle focus manual ESS-5362735 rev 2 says
that the polariser and the mask changer share one vacuum chamber, and that the
spin flipper 1 sits after the chamber exit. Which of the polariser and the mask
changer comes first is not documented, so the drawing shows them together in
one chamber without an order.

The beam order and the distances from the sample come from estia-nexus-config
at build time (``ess-nexus positions``). The build fails if the bundle puts
the components in another order than the drawing. The He-3 beam monitor
design description ESS-5855970 rev 1 puts the monitor at 6.8 m from the
moderator, and the bundle puts it at 10.68 m. Both put it upstream of the
chopper, so only the distance from the bundle is shown. The analyser is on
the detector arm (ESS-0432928), and the bundle has no position for it.

The devices come from nicos_ess/estia/setups. The HV of the monitor is
channel 0 of the beam monitor HV supply, and its amplifier takes both LV
channels. The virtual source is shown by its five axes and not by the
``virtual_source`` device, because the ``slit`` device under it has the top
and bottom blades swapped, so its height reads wrong. A panel lists the three
gate valves and the vacuum gauges, because the mapping of VVS-100, 200 and 300
to the three gate valves of the interface description is not documented.

NICOS has no device for the light shutter in the monolith, the instrument
shutter (PSS), the bunker wall collimators and the spin flipper of the
analyser on the detector arm, so they are not drawn. The bundle places that
flipper 0.4 m before the sample with a placeholder PV, which contradicts
ESS-0432928. Nothing moves in the drawing. The detector arm turns about the
sample from -10 to 145 degrees, but the zero and sign of the arm motor are
not confirmed, so the arm angle is text.

The SVG next to this file is generated from this description and the bundle.
Edit this file and rebuild the SVG with::

    python -m nicos_ess.estia.gui.synoptic_drawing \\
        nicos_ess/estia/gui/synoptic.svg path/to/estia-nexus-config
"""

import os
import sys
from dataclasses import dataclass, field

from nicos_ess.gui.synoptic.kit import (
    BEAM,
    FILL,
    LABEL,
    LIGHT,
    LINE,
    METAL,
    RAIL,
    TEXT,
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
    Slit,
    Source,
    Status,
    build,
    rows_extents,
    text_width,
)

DISTANCE_Y = BEAM - 68  # the distance labels sit above the tallest symbol
MASK = "M3 - Horizontal Slit"  # a long value of the mask changer


@dataclass
class Placed(Component):
    """A component with its distance from the sample written above it."""

    part: Component
    distance: float | None = None

    def text(self):
        return f"{self.distance:+.2f} m".replace("-", "−")

    def extents(self):
        ext = dict(self.part.extents())
        if self.distance is not None:
            w = text_width(self.text(), 12) / 2
            left, right = ext["beam"]
            ext["beam"] = (max(left, w), max(right, w))
        return ext

    def draw(self, d, g, zl, x):
        self.part.draw(d, g, zl, x)
        if self.distance is not None:
            d.label(g, x, DISTANCE_Y, self.text(), size=12, anchor="middle")


@dataclass
class SeleneGuide(Component):
    """A Selene guide half from the side. The curve is its horizontal mirror,
    which is at the bottom in guide 1 and at the top in guide 2 (ESS-5312367
    rev 2). The values come from its Julabo temperature control."""

    title: str
    julabo: str  # device prefix such as julabo_1
    mirror_at_top: bool
    LENGTH = 230

    def _rows(self):
        j = self.julabo
        return [
            ("setpoint", f"{j}_setpoint/value"),
            ("bath", f"{j}_internal_temperature/value"),
            ("pt100", f"{j}_external_temperature/value"),
        ]

    def extents(self):
        return rows_extents(
            self._rows(),
            self.LENGTH + 10,
            text_width(self.title, TITLE_SIZE, bold=True),
        )

    def draw(self, d, g, zl, x):
        half_length = self.LENGTH / 2
        d.rect(g, x - half_length, BEAM - 28, self.LENGTH, 56, LIGHT, RAIL, 1.2, 6)
        sign = -1 if self.mirror_at_top else 1
        ends = x - half_length + 10, x + half_length - 10
        d.el(
            g,
            "path",
            d=f"M {ends[0]},{BEAM + sign * 12} Q {x},{BEAM + sign * 32} "
            f"{ends[1]},{BEAM + sign * 12}",
            style=f"fill:none;stroke:{METAL};stroke-width:3.5",
        )
        d.label(
            g,
            x,
            BEAM - sign * 16,
            "mirror " + ("top and right" if self.mirror_at_top else "bottom and left"),
            size=11,
            anchor="middle",
        )
        d.title(g, x, self.title)
        d.value(zl[0], x, TITLE + 22, f"{self.julabo}_external_temperature/value")
        for n in (1, 2):
            d.rows(zl[n], x, TITLE + 22, self._rows())


@dataclass
class MiddleFocus(Component):
    """The middle focus vacuum chamber with the polariser and the mask changer
    in it. The order of the two inside the chamber is not documented."""

    title: str = "Middle focus"
    rows: list = field(
        default_factory=lambda: [
            ("mask", "mask_changer_macro/value"),
            ("mask rotation", "mask_changer_rot/value"),
            ("polariser Y", "polarizer_lin_stage/value"),
            ("polariser angle", "polarizer_angular_adjustment/value"),
        ]
    )

    def extents(self):
        extents = rows_extents(
            self.rows,
            140,
            text_width(self.title, TITLE_SIZE, bold=True),
            text_width(MASK, 14, mono=True),
        )
        left, right = extents["beam"]
        extents["beam"] = (left, max(right, text_width(MASK, 12, mono=True)))
        return extents

    def draw(self, d, g, zl, x):
        d.rect(g, x - 66, BEAM - 46, 132, 92, LIGHT, LINE, 1.6, 6)
        d.label(g, x, BEAM - 14, "polariser", size=13, anchor="middle")
        d.label(g, x, BEAM + 26, "mask changer", size=13, anchor="middle")
        d.title(g, x, self.title)
        d.value(zl[0], x, TITLE + 22, "mask_changer_macro/value", size=14)
        for n in (1, 2):
            d.rows(zl[n], x, TITLE + 22, self.rows)


@dataclass
class Fixed(Component):
    """A fixed symbol on the beam with one value when zoomed out and detail
    rows when zoomed in. ``symbol`` is one of "coil", "plate" or "blades"."""

    title: str
    symbol: str
    model: str  # what colours the symbol and shows when zoomed out
    rows: list

    def extents(self):
        return rows_extents(
            self.rows,
            70,
            text_width(self.title, TITLE_SIZE, bold=True),
            text_width("Lower Limit  ", 14, mono=True),
        )

    def draw(self, d, g, zl, x):
        desc = f"model={self.model.removesuffix('/value')}"
        style = f"fill:{FILL};stroke:{LINE};stroke-width:1.8"
        if self.symbol == "coil":
            d.el(
                g,
                "rect",
                desc=desc,
                x=x - 18,
                y=BEAM - 32,
                width=36,
                height=64,
                rx=4,
                style=style,
            )
            for k in range(4):
                xx = x - 12 + 8 * k
                d.el(
                    g,
                    "line",
                    x1=xx,
                    y1=BEAM - 32,
                    x2=xx,
                    y2=BEAM + 32,
                    style=f"stroke:{LINE};stroke-width:1.2",
                )
        elif self.symbol == "plate":
            d.el(
                g,
                "path",
                desc=desc,
                d=f"M {x - 14},{BEAM + 30} L {x + 6},{BEAM - 34} "
                f"L {x + 14},{BEAM - 30} L {x - 6},{BEAM + 34} Z",
                style=style,
            )
        else:
            d.el(
                g,
                "rect",
                desc=desc,
                x=x - 24,
                y=BEAM - 50,
                width=48,
                height=100,
                rx=4,
                style=style,
            )
            for k in range(5):
                yy = BEAM - 40 + 20 * k
                d.el(
                    g,
                    "line",
                    x1=x - 16,
                    y1=yy + 6,
                    x2=x + 16,
                    y2=yy - 6,
                    style=f"stroke:{LINE};stroke-width:1.4",
                )
        d.title(g, x, self.title)
        d.value(zl[0], x, TITLE + 22, self.model, size=14)
        for n in (1, 2):
            d.rows(zl[n], x, TITLE + 22, self.rows)


@dataclass
class HvChannels:
    """Draws the state of the detector HV bank and one cell per channel.
    A cell is hollow while its channel is off, and its tooltip names the
    channel."""

    title: str
    bank: str
    channels: list  # device names, in channel order
    width: int = 470
    height: int = 150

    def draw(self, d, g, zl, x, y):
        d.panel(g, x, y, self.width, self.height, self.title)
        d.el(
            g,
            "circle",
            desc=f"model={self.bank}",
            cx=x + 22,
            cy=y + 56,
            r=7,
            style=f"fill:{FILL};stroke:{LINE};stroke-width:1.2",
        )
        d.devname(g, x + 36, y + 61, self.bank, size=14, anchor="start")
        d.value(
            g, x + self.width - 16, y + 61, f"{self.bank}/value", size=13, anchor="end"
        )
        d.label(g, x + 16, y + 96, "channel", size=11, anchor="start")
        step = (self.width - 100) / len(self.channels)
        for k, dev in enumerate(self.channels):
            cx = x + 84 + step * k
            d.label(g, cx + 9, y + 96, str(k), size=11, anchor="middle")
            d.el(
                g,
                "rect",
                desc=f"model={dev}/value\nhollow=OFF",
                x=cx,
                y=y + 104,
                width=18,
                height=18,
                rx=2,
                style=f"fill:{FILL};stroke:{LINE};stroke-width:1.2",
            )
        d.label(
            g,
            x + 16,
            y + 140,
            "A hollow cell means the channel is off.",
            size=11,
            anchor="start",
        )


@dataclass
class About:
    """What the drawing shows, in plain words."""

    source: str
    width: int = 420
    height: int = 196

    def draw(self, d, g, zl, x, y):
        d.panel(g, x, y, self.width, self.height, "About this drawing")
        lines = [
            "Colours and marks: F1 or the ? button.",
            "Symbols are fixed. Their state is the text",
            "next to them. Numbers above the components",
            "are distances from the sample along the beam,",
            f"from {self.source}.",
            "Blue dashes show the path, with or without beam.",
        ]
        for k, text in enumerate(lines):
            d.text(
                g,
                x + 20,
                y + 56 + 24 * k,
                text,
                size=14,
                anchor="start",
                color=TEXT if k == 0 else LABEL,
                weight="bold" if k == 0 else "normal",
            )


def pressure_panel(title, gauges, width=400):
    return ReadoutPanel(
        title,
        rows=[(name, dev, [("", f"{dev}/value", 14)], []) for name, dev in gauges],
        width=width,
    )


def gate_valve_panel():
    return ReadoutPanel(
        "Gate valves",
        rows=[
            (
                f"Gate valve {n}",
                f"gate_valve_{n}",
                [("", f"gate_valve_{n}/value", 13)],
                [
                    ("open", f"gate_valve_{n}_open/value"),
                    ("closed", f"gate_valve_{n}_closed/value"),
                ],
            )
            for n in (1, 2, 3)
        ],
        width=540,
    )


# The components the drawing places by the bundle, upstream to downstream.
BUNDLE_COMPONENTS = [
    "beam_monitor",
    "bwc",
    "virtual_source_slit",
    "selene_guide_1",
    "middle_focus_changer",
    "spin_flipper_polarizer",
    "selene_guide_2",
    "sample_slit",
    "sample_stage",
    "multiblade_detector",
]


def distances(config):
    """Distance of each component from the sample along the beam, in metres,
    checked to be in the drawing's order."""
    at = config.positions(BUNDLE_COMPONENTS)
    found = {name: round(at[name][2], 3) for name in BUNDLE_COMPONENTS}
    along = [found[name] for name in BUNDLE_COMPONENTS]
    if along != sorted(along):
        raise ValueError(f"{config.bundle}: the beam order differs from the drawing")
    return found


def estia(at, source):
    """Return the instrument with the distances ``at`` from :func:`distances`."""
    return Instrument(
        "ESTIA",
        "reflectometer with a Selene guide",
        [
            Area("Monolith", "monolith", beam=[Source()]),
            Area(
                "Bunker",
                "bunker",
                status=[Status("Bunker vacuum pump", "bnkr_vacuum_status/value")],
                beam=[
                    Placed(
                        Monitor(
                            "Beam monitor",
                            rows=[
                                ("counts", "cbm1_counts_total/value"),
                                ("HV", "hv_channel_0_voltage_monitor/value"),
                                ("HV I", "hv_channel_0_current_monitor/value"),
                                ("LV 1", "lv_channel_1_monitor_voltage/value"),
                                ("LV 2", "lv_channel_2_monitor_voltage/value"),
                            ],
                        ),
                        at["beam_monitor"],
                    ),
                    Placed(Chopper("bwc", "BWC 101", phased=True), at["bwc"]),
                    Placed(
                        Slit(
                            title="Virtual source",
                            rows=[
                                ("top-right X", "right_top_blade_horizontal/value"),
                                ("top-right Z", "right_top_blade_vertical/value"),
                                ("bottom-left X", "left_bottom_blade_horizontal/value"),
                                ("bottom-left Z", "left_bottom_blade_vertical/value"),
                                ("rotation", "vs_slit_rotation/value"),
                            ],
                        ),
                        at["virtual_source_slit"],
                    ),
                ],
                below=[
                    [
                        pressure_panel(
                            "Bunker pressure",
                            [
                                ("Pirani 100", "bnkr_pirani_100"),
                                ("Pirani 101", "bnkr_pirani_101"),
                                ("Pirani 200", "bnkr_pirani_200"),
                            ],
                            width=340,
                        ),
                        About(source),
                    ]
                ],
            ),
            Area(
                "Guide hall D01",
                "hall",
                status=[
                    Status(f"Vacuum pump {n}", f"vacuum_{n}_status/value")
                    for n in (11, 12, 21, 31)
                ],
                beam=[
                    Placed(
                        SeleneGuide("Selene guide 1", "julabo_1", False),
                        at["selene_guide_1"],
                    ),
                    Placed(MiddleFocus(), at["middle_focus_changer"]),
                    Placed(
                        Fixed(
                            "Spin flipper 1",
                            "coil",
                            "output_switch/value",
                            [
                                ("output", "output_switch/value"),
                                ("frequency", "frequency/value"),
                                ("power", "power/value"),
                            ],
                        ),
                        at["spin_flipper_polarizer"],
                    ),
                    Placed(
                        SeleneGuide("Selene guide 2", "julabo_2", True),
                        at["selene_guide_2"],
                    ),
                ],
                below=[
                    [
                        gate_valve_panel(),
                        pressure_panel(
                            "Instrument pressure",
                            [
                                ("Pirani 100", "pirani_100"),
                                ("Pirani 200", "pirani_200"),
                                ("Pirani 300", "pirani_300"),
                            ],
                            width=340,
                        ),
                    ]
                ],
            ),
            Area(
                "Experimental cave",
                "cave",
                beam=[
                    Placed(
                        Slit(
                            title="Sample slit",
                            rows=[
                                ("slit", "sample_slit/value"),
                                ("left", "blade_l/value"),
                                ("right", "blade_r/value"),
                                ("top", "blade_t/value"),
                                ("bottom", "blade_b/value"),
                            ],
                        ),
                        at["sample_slit"],
                    ),
                    Placed(
                        SampleStack(
                            "goniometer",
                            (
                                "goniometer",
                                "sample_changer_horizontal",
                                "tx",
                                "ty",
                                "tz",
                                "rx",
                                "ry",
                                "rz",
                            ),
                        ),
                        at["sample_stage"],
                    ),
                    Fixed(
                        "Analyser",
                        "plate",
                        "analyzer_lift_macro/value",
                        [
                            ("position", "analyzer_lift_macro/value"),
                            ("lift", "analyzer_lift/value"),
                            ("angle", "analyzer_angular_adjustment/value"),
                        ],
                    ),
                    Placed(
                        Fixed(
                            "Detector",
                            "blades",
                            "detector_rotation/value",
                            [
                                ("arm angle", "detector_rotation/value"),
                                ("air pads", "pneumatic_coupling_ctrl/value"),
                                ("clutch", "detector_arm_clutch/value"),
                                ("counts", "multiblade_detector_counts_total/value"),
                            ],
                        ),
                        at["multiblade_detector"],
                    ),
                ],
                below=[
                    [
                        SetupPanel(
                            "Sample environment",
                            setups=["slsc_*", "sample_env_axis_*"],
                            width=560,
                        ),
                        HvChannels(
                            "Detector HV",
                            "HV_Bank_0",
                            [f"M{m + 1:02d}_HV_100_Ch{m:02d}" for m in range(12)],
                            height=196,
                        ),
                    ]
                ],
            ),
        ],
    )


def main(argv):
    """Write the SVG to argv[1]. The bundle is argv[2] or ESTIA_NEXUS_CONFIG."""
    bundle = argv[2] if len(argv) > 2 else os.environ.get("ESTIA_NEXUS_CONFIG")
    if not bundle:
        sys.exit("give the estia-nexus-config bundle or set ESTIA_NEXUS_CONFIG")
    config = NexusConfig(bundle)
    source = config.version()
    inst = estia(distances(config), source)
    drawing = build(inst, source="nicos_ess/estia/gui/synoptic_drawing.py")
    drawing.write(argv[1])
    print("wrote", argv[1], "from", source)


if __name__ == "__main__":
    main(sys.argv)
