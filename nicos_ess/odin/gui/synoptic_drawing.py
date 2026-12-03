"""This module describes the ODIN synoptic drawing for nicos_ess.gui.synoptic.kit.

The beam order comes from odin-nexus-config 0.4.1 (instrument.yaml). The
bundle takes the chopper distances from the Airbus FAT report and Schmakat et
al. 2020, the beam monitors from the McStas model, and the shutters, pinhole
and beam limiters from the Table of Motion ESS-3431616 and the beam transport
SSDD ESS-1075646 rev 2. The devices come from nicos_ess/odin/setups. NICOS
monitor_N reads cbmN, which the bundle calls beam_monitor_N. Chopper systems
1 and 2 (bunker vacuum, ODIN-VacBnkr) are in the bunker and FOC 5
(ODIN-VacInstr) is outside it, as the SSDD says.

The bundle puts monitor 2 upstream of the heavy shutter, but the SSDD says
that monitor 2 sits "immediately after the Heavy Shutter", so the drawing
marks the order of the two as disputed. The three beam limiters stand on
sliding plates on the optical bench, and the bundle and the Table of Motion
give all three the same distance, so their order is marked as not
documented. The two slits of the pinhole, the graphite diffuser and the three
filters are one assembly at 50 m. They are one symbol on the beam, and a
panel lists the inserts.

The T0 chopper has no NICOS device and is not drawn. thermal_shutter is a
manual switch whose place on the beam is not documented, so it is not drawn
either. The two sample stages and the ancillary stage all sit at the sample
position, and NICOS does not say which one carries the sample, so they are
shown side by side. The same holds for the two camera boxes and the two
cameras (Timepix3 and Orca). The camera positions in the bundle are
placeholders. Nothing moves on the drawing, because no ODIN axis has a
documented in-beam and out-of-beam position. FOC 1 and BPC 1 share one vacuum
gauge (VGP-102), as do FOC 2 and BPC 2 (VGP-103), so each pair shows one
reading. Motion cabinet 3 has no devices in NICOS.

The SVG next to this file is generated. Edit this file and rebuild the SVG
with::

    python -m nicos_ess.odin.gui.synoptic_drawing nicos_ess/odin/gui/synoptic.svg
"""

import sys
from dataclasses import dataclass

from nicos_ess.gui.synoptic.kit import (
    BEAM,
    FILL,
    GAP,
    LABEL,
    LIGHT,
    LINE,
    PANEL,
    RAIL,
    TITLE,
    TITLE_SIZE,
    Area,
    Chopper,
    Component,
    Instrument,
    Legend,
    Monitor,
    ReadoutPanel,
    Shutter,
    Slit,
    Source,
    Status,
    build,
    half,
    rows_width,
    text_width,
)


@dataclass
class Unordered(Component):
    """Components whose order along the beam is not known, side by side under
    a bracket that says so."""

    parts: list
    note: str

    PAD = 8

    def _layout(self):
        offsets, edge = [], 0
        for k, part in enumerate(self.parts):
            ext = part.extents()
            left = max(lo for lo, _ in ext.values())
            right = max(hi for _, hi in ext.values())
            x = edge + left if k == 0 else edge + GAP + left
            offsets.append(x)
            edge = x + right
        return offsets, max(edge, text_width(self.note, 13))

    def extents(self):
        _, width = self._layout()
        rows = {row for part in self.parts for row in part.extents()}
        return {row: (self.PAD, width + self.PAD) for row in rows}

    def draw(self, d, g, zl, x):
        offsets, width = self._layout()
        for part, dx in zip(self.parts, offsets, strict=True):
            part.draw(d, g, zl, x + dx)
        y = BEAM - 74
        d.el(
            g,
            "path",
            d=f"M {x},{y + 10} V {y} H {x + width} V {y + 10}",
            style=f"fill:none;stroke:{RAIL};stroke-width:1.4",
        )
        d.label(g, x + width / 2, y - 8, self.note, size=13, anchor="middle")


@dataclass
class Stages(Component):
    """Positioning stages at one place on the beam, one column per stage,
    each axis by its device name.  Which stage is in use is not known."""

    title: str
    columns: list  # [(heading, (device, ...))]

    def _column_widths(self):
        widths = []
        for heading, axes in self.columns:
            left, right = rows_width([(a, a) for a in axes])
            widths.append(
                (max(left + right, text_width(heading, 12, bold=True)) + 16, left)
            )
        return widths

    def extents(self):
        total = sum(w for w, _ in self._column_widths())
        return {"beam": half(90, total, text_width(self.title, TITLE_SIZE, bold=True))}

    def draw(self, d, g, zl, x):
        d.rect(g, x - 42, BEAM - 34, 84, 68, fill=LIGHT, stroke=RAIL, sw=1.2, rx=5)
        d.rect(g, x - 12, BEAM - 18, 24, 36, fill=PANEL, stroke=LINE, sw=1.8, rx=3)
        d.title(g, x, self.title)
        widths = self._column_widths()
        cx = x - sum(w for w, _ in widths) / 2
        for (heading, axes), (width, left) in zip(self.columns, widths, strict=True):
            d.text(g, cx + width / 2, TITLE + 22, heading, size=12, weight="bold")
            for n in (1, 2):
                d.rows(
                    zl[n],
                    cx + 8 + left,
                    TITLE + 42,
                    [(a, f"{a}/value") for a in axes],
                    names=True,
                )
            cx += width


@dataclass
class LastOnBeam:
    """An area whose one component ends the beam, so the beam line stops at
    the component and not at the edge of its texts."""

    component: Component

    @property
    def width(self):
        left, right = self.component.extents()["beam"]
        return left + right + 16

    def draw(self, d, g, zl, x0):
        x = x0 + 8 + self.component.extents()["beam"][0]
        self.component.draw(d, g, zl, x)
        return x


@dataclass
class StatusDots:
    """A panel of labelled dots, each coloured by the status of a device. The
    tooltip of a dot gives the status text."""

    title: str
    dots: list  # [(label, device)]
    note: str = ""
    width: int = 300
    height: int = 196

    def draw(self, d, g, zl, x, y):
        d.panel(g, x, y, self.width, self.height, self.title)
        step = (self.width - 32) / len(self.dots)
        for k, (label, device) in enumerate(self.dots):
            cx = x + 16 + step * (k + 0.5)
            d.el(
                g,
                "circle",
                desc=f"model={device}",
                cx=cx,
                cy=y + 74,
                r=11,
                style=f"fill:{FILL};stroke:{LINE};stroke-width:1.4",
            )
            d.text(g, cx, y + 108, label, size=13, color=LABEL)
        if self.note:
            d.label(g, x + 16, y + self.height - 20, self.note, size=12, anchor="start")


def chopper(disc, title):
    return Chopper(f"{disc}_chopper", title, phased=True)


def monitor(n):
    p = f"monitor_{n}"
    return Monitor(
        f"Monitor {n}",
        rows=[
            ("HV", f"{p}_high_voltage/value"),
            ("HV state", f"{p}_high_voltage_status/value"),
            ("counts", f"{p}/value"),
        ],
    )


def slit(title, prefix):
    return Slit(
        title=title,
        rows=[
            ("H gap", f"{prefix}_hori_gap/value"),
            ("V gap", f"{prefix}_vert_gap/value"),
            ("H centre", f"{prefix}_hori_centre/value"),
            ("V centre", f"{prefix}_vert_centre/value"),
        ],
    )


def vacuum_cell(label, device):
    return (label, device, f"{device}/value")


ODIN = Instrument(
    "ODIN",
    "neutron imaging",
    [
        Area("Source", "source", beam=[Source()]),
        Area(
            "Bunker",
            "bunker",
            status=[
                Status("Chopper system 1 (CHIC)", "chpsy1_chopper_chic/value"),
                Status("Chopper system 2 (CHIC)", "chpsy2_chopper_chic/value"),
            ],
            beam=[
                chopper("wfmc1", "WFMC 1"),
                chopper("wfmc2", "WFMC 2"),
                monitor(1),
                chopper("foc1", "FOC 1"),
                chopper("bpc1", "BPC 1"),
                chopper("foc2", "FOC 2"),
                chopper("bpc2", "BPC 2"),
                chopper("foc3", "FOC 3"),
                Unordered(
                    [monitor(2), Shutter("heavy_shutter/value", "Heavy shutter")],
                    "documents disagree on this order",
                ),
                chopper("foc4", "FOC 4"),
            ],
            below=[
                ReadoutPanel(
                    "Chopper housings",
                    rows=[
                        (
                            "WFM pair",
                            "wfmc_translation",
                            [("translation", "wfmc_translation/value", 15)],
                            [],
                        )
                    ],
                    cells=(
                        "Vacuum",
                        [
                            vacuum_cell("WFMC 1", "wfmc1_vacuum"),
                            vacuum_cell("WFMC 2", "wfmc2_vacuum"),
                            vacuum_cell("FOC 1, BPC 1", "foc1_vacuum"),
                            vacuum_cell("FOC 2, BPC 2", "foc2_vacuum"),
                            vacuum_cell("FOC 3", "foc3_vacuum"),
                            vacuum_cell("FOC 4", "foc4_vacuum"),
                        ],
                    ),
                    width=900,
                    height=150,
                )
            ],
        ),
        Area(
            "Guide",
            "guide",
            status=[Status("Chopper system 4 (CHIC)", "chpsy4_chopper_chic/value")],
            beam=[chopper("foc5", "FOC 5")],
            below=[
                ReadoutPanel(
                    "FOC 5 housing",
                    cells=("Vacuum", [vacuum_cell("FOC 5", "foc5_vacuum")]),
                    width=330,
                    height=110,
                )
            ],
        ),
        Area(
            "Cave optics",
            "optics",
            beam=[
                monitor(3),
                Shutter("experiment_shutter/value", "Experiment shutter"),
                Slit(
                    title="Pinhole",
                    rows=[
                        ("1 H gap", "pinhole_1_hori_gap/value"),
                        ("1 V gap", "pinhole_1_vert_gap/value"),
                        ("2 H gap", "pinhole_2_hori_gap/value"),
                        ("2 V gap", "pinhole_2_vert_gap/value"),
                    ],
                ),
                Unordered(
                    [
                        slit("Beam limiter 1", "col_slit_1"),
                        slit("Beam limiter 2", "col_slit_2"),
                        slit("Beam limiter 3", "col_slit_3"),
                    ],
                    "order along the beam not documented",
                ),
            ],
            below=[
                ReadoutPanel(
                    "Pinhole inserts",
                    cells=(
                        "In or out",
                        [
                            ("diffuser", "pinhole_diffuser", "pinhole_diffuser/value"),
                            ("filter 1", "pinhole_filter_1", "pinhole_filter_1/value"),
                            ("filter 2", "pinhole_filter_2", "pinhole_filter_2/value"),
                            ("filter 3", "pinhole_filter_3", "pinhole_filter_3/value"),
                        ],
                    ),
                    width=660,
                    height=110,
                )
            ],
        ),
        Area(
            "Sample",
            "sample",
            beam=[
                Stages(
                    "Sample",
                    [
                        (
                            "large stage",
                            (
                                "spst1_lin_x",
                                "spst1_lin_y",
                                "spst1_lin_z",
                                "spst1_rot_x",
                                "spst1_rot_y",
                                "spst1_rot_z",
                            ),
                        ),
                        (
                            "small stage",
                            (
                                "spst2_lin_x",
                                "spst2_lin_y",
                                "spst2_lin_z",
                                "spst2_rot_x",
                                "spst2_rot_y",
                                "spst2_rot_z",
                            ),
                        ),
                        (
                            "ancillary stage",
                            (
                                "anc_linear_1",
                                "anc_linear_2",
                                "anc_goniometer",
                                "anc_rotary",
                            ),
                        ),
                    ],
                )
            ],
            below=[Legend()],
        ),
        Area(
            "Detectors",
            "detectors",
            custom=LastOnBeam(
                Stages(
                    "Camera boxes",
                    [
                        ("small box", ("camera1_distance", "camera1_focus")),
                        ("large box", ("camera2_distance", "camera2_focus")),
                    ],
                )
            ),
            below=[
                [
                    ReadoutPanel(
                        "Timepix3 camera",
                        rows=[
                            (
                                "Timepix3",
                                "timepix",
                                [("event rate", "timepix_event_counter/value", 13)],
                                [],
                            ),
                            (
                                "Intensifier gain",
                                "photonis_intensifier_gain",
                                [("", "photonis_intensifier_gain/value", 13)],
                                [],
                            ),
                            (
                                "Intensifier bias",
                                "photonis_intensifier_bias",
                                [("", "photonis_intensifier_bias/value", 13)],
                                [],
                            ),
                        ],
                        width=420,
                        optional=True,
                    ),
                    ReadoutPanel(
                        "Orca camera",
                        rows=[
                            (
                                "Orca",
                                "orca_camera",
                                [
                                    ("chip", "orca_chip_temperature/value", 13),
                                    ("image", "orca_image_type/value", 13),
                                ],
                                [],
                            ),
                            (
                                "Intensifier",
                                "hama_pmt",
                                [("value", "hama_pmt_value/value", 13)],
                                [],
                            ),
                            (
                                "Gate width",
                                "gate_width",
                                [("", "gate_width/value", 13)],
                                [],
                            ),
                        ],
                        width=500,
                        optional=True,
                    ),
                    StatusDots(
                        "Motion cabinets",
                        [
                            ("MCS 1", "cabinet_1_status"),
                            ("MCS 2", "cabinet_2_status"),
                            ("MCS 4", "cabinet_4_status"),
                            ("MCS 5", "cabinet_5_status"),
                        ],
                        note="Hover over a dot to read the cabinet alarms.",
                    ),
                ]
            ],
        ),
    ],
)


def main(argv):
    build(ODIN, source="nicos_ess/odin/gui/synoptic_drawing.py", rows=2).write(argv[1])
    print("wrote", argv[1])


if __name__ == "__main__":
    main(sys.argv)
