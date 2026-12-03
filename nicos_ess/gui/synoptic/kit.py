"""Build instrument synoptics for nicos_ess.gui.synoptic from a description.

An instrument is a list of areas, such as the monolith and the bunker. Each
area has status boxes along the top, components along the beam and panels
below the beam. The components know how wide their texts are, so the layout
places them and nothing is positioned by hand.

The drawing uses greys only, so that colour always means a state, which the
view adds (ISA-101). Only motions with a documented axis and range move on the
drawing, for example :class:`Mirror`. Everything else is a fixed symbol with
its state as text.

A description looks like this (see nicos_ess/loki/gui/synoptic_drawing.py)::

    LOKI = Instrument("LoKI", "small-angle neutron scattering", [
        Area("Bunker", "bunker",
             status=[Status("Bunker vacuum", "synpvs/bunker_vacuum")],
             beam=[Chopper("bwc1", "BWC 101"), Monitor("M0", "monitor_m0")]),
        ...])
    build(LOKI, source="path/of/this/file.py").write("synoptic.svg")

A new component is a dataclass with ``extents()`` and ``draw()``, as described
in :class:`Component`. :class:`Shutter` is a short example.

``node nicos_ess/gui/synoptic/web/render.mts X.svg scenario.json X.png 4000
1100`` renders a drawing big enough to check the details. The scenario holds
calls such as ``[["zoomToSection", "cave"]]``, or ``[]`` for all of it.
``python -m nicos_ess.gui.synoptic X.svg --check --setups nicos_ess/loki/setups``
checks that the setups define every device of the drawing.
"""

from __future__ import annotations

import re
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

SVG = "http://www.w3.org/2000/svg"
INK = "http://www.inkscape.org/namespaces/inkscape"
SODI = "http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd"
ET.register_namespace("", SVG)
ET.register_namespace("inkscape", INK)
ET.register_namespace("sodipodi", SODI)

FONT = "font-family:'DejaVu Sans',sans-serif"
MONO = "font-family:'DejaVu Sans Mono',monospace"
PAGE = "#e3e6ea"
BAND = "#f3f4f6"  # areas
BAND_LINE = "#c9cfd6"
PANEL = "#ffffff"
PANEL_LINE = "#bfc6ce"
TEXT = "#1d242b"  # values and titles
LABEL = "#4b5661"  # about 7:1 contrast on the band
AREA = "#2f3942"  # area titles
LINE = "#46515c"  # outlines
FILL = "#cfd5db"  # equipment
METAL = "#8a949e"  # blades, arms and carriers
LIGHT = "#e9ecef"  # housings
RAIL = "#9aa4ae"
BEAM_COLOR = "#6d8db0"  # a muted blue that is not a state colour

# The vertical layout is in drawing units.
HEIGHT = 850  # of one row of areas
BEAM = 380  # y of the beam axis
OUT = BEAM - 120  # y of a vertical drive's out-of-beam end
TITLE = BEAM + 74  # y of the titles of the components on the beam
UNDER = BEAM + 186  # y of the titles under the beam, for example of carriers
ROW = 16  # line spacing of detail rows
STATUS_Y = 114
BELOW_Y = 630
GAP = 14  # space between the texts of neighbouring components
TITLE_SIZE = 20
AREA_TITLE_SIZE = 26


def text_width(s, size, bold=False, mono=False):
    """Return about how wide DejaVu draws ``s``. The mono width is exact."""
    em = 0.602 if mono else (0.68 if bold else 0.60)
    return len(s) * size * em


def name_width(s, size):
    """Return about how wide a bold name is. Capitals are wider than the
    average letter of text_width, and instrument names are mostly capitals."""
    narrow = {"I": 0.37, "J": 0.37}
    return sum(size * (narrow.get(c, 0.8) if c.isupper() else 0.68) for c in s)


class Drawing:
    """An Inkscape SVG under construction, with the drawing primitives."""

    def __init__(self, width, height=HEIGHT):
        self.width, self.height = width, height
        self._ids = {}
        self.root = ET.Element(
            f"{{{SVG}}}svg",
            {
                "width": str(width),
                "height": str(height),
                "viewBox": f"0 0 {width} {height}",
                "version": "1.1",
            },
        )
        ET.SubElement(self.root, f"{{{SVG}}}desc").text = "zoom=1.5 6 60"
        ET.SubElement(
            self.root, f"{{{SODI}}}namedview", {"id": "namedview", "pagecolor": PAGE}
        )

    def uid(self, prefix):
        self._ids[prefix] = self._ids.get(prefix, 0) + 1
        return f"{prefix}{self._ids[prefix]}"

    def el(self, parent, tag, desc=None, **attrs):
        attrs = {k.rstrip("_").replace("_", "-"): str(v) for k, v in attrs.items()}
        attrs.setdefault("id", self.uid(tag))
        e = ET.SubElement(parent, f"{{{SVG}}}{tag}", attrs)
        if desc:
            ET.SubElement(e, f"{{{SVG}}}desc").text = desc
        return e

    def layer(self, parent, label, layer_id):
        return ET.SubElement(
            parent,
            f"{{{SVG}}}g",
            {"id": layer_id, f"{{{INK}}}groupmode": "layer", f"{{{INK}}}label": label},
        )

    def zooms(self, parent, levels=(0, 1, 2)):
        return {
            n: self.layer(parent, f"zoom{n}", f"{parent.get('id')}_zoom{n}")
            for n in levels
        }

    def text(
        self,
        parent,
        x,
        y,
        s,
        size=16,
        anchor="middle",
        weight="normal",
        color=TEXT,
        mono=False,
        desc=None,
    ):
        t = self.el(
            parent,
            "text",
            desc=desc,
            id=self.uid("t"),
            x=x,
            y=y,
            style=f"{MONO if mono else FONT};font-size:{size}px;"
            f"font-weight:{weight};text-anchor:{anchor};fill:{color}",
        )
        ET.SubElement(t, f"{{{SVG}}}tspan", {"x": str(x), "y": str(y)}).text = s
        return t

    def title(self, parent, x, s, y=TITLE):
        return self.text(parent, x, y, s, size=TITLE_SIZE, weight="bold")

    def value(
        self, parent, x, y, model, size=13, anchor="middle", group=None, optional=False
    ):
        """Add a text that NICOS fills with the value of ``model``.

        ``group`` names the thing that the area counts the value as part of,
        and ``optional`` marks equipment that is not always there.
        """
        return self.text(
            parent,
            x,
            y,
            "–",
            size=size,
            anchor=anchor,
            mono=True,
            weight="bold",
            desc=f"model={model}"
            + (f"\ngroup={group}" if group else "")
            + ("\noptional=yes" if optional else ""),
        )

    def label(self, parent, x, y, s, size=12, anchor="end"):
        return self.text(parent, x, y, s, size=size, anchor=anchor, color=LABEL)

    def devname(self, parent, x, y, device, size=11, anchor="end"):
        """Add the name of a device, bound to the device."""
        return self.text(
            parent,
            x,
            y,
            device,
            size=size,
            anchor=anchor,
            color=LABEL,
            desc=f"model={device}/name",
        )

    def rect(self, parent, x, y, w, h, fill=FILL, stroke=LINE, sw=1.5, rx=0, desc=None):
        return self.el(
            parent,
            "rect",
            desc=desc,
            x=x,
            y=y,
            width=w,
            height=h,
            rx=rx,
            style=f"fill:{fill};stroke:{stroke};stroke-width:{sw}",
        )

    def rail(self, parent, x1, y1, x2, y2, visible=True, desc=None):
        rail_id = self.uid("rail")
        self.el(
            parent,
            "line",
            desc=desc,
            id=rail_id,
            x1=x1,
            y1=y1,
            x2=x2,
            y2=y2,
            style=f"stroke:{RAIL if visible else 'none'};stroke-width:1.6;"
            "stroke-dasharray:4,4;fill:none",
        )
        return rail_id

    def panel(self, g, x, y, w, h, heading=None):
        self.rect(g, x, y, w, h, fill=PANEL, stroke=PANEL_LINE, sw=1.2, rx=6)
        if heading:
            self.text(
                g,
                x + 14,
                y + 26,
                heading,
                size=15,
                weight="bold",
                anchor="start",
                color=AREA,
            )

    def rows(self, z, x, y, rows, size=12, names=False):
        """Add detail rows. The labels, or the bound device names if
        ``names`` is set, end at ``x - 5`` and the values start at ``x``."""
        for k, (label, model) in enumerate(rows):
            yy = y + ROW * k
            if names:
                self.devname(z, x - 5, yy, label)
            else:
                self.label(z, x - 5, yy, label, size=11)
            self.value(z, x, yy, model, size=size, anchor="start")

    def write(self, path):
        # The zoom layers go last in their parents, so that their values are
        # drawn over the panels.
        for parent in self.root.iter(f"{{{SVG}}}g"):
            for child in [
                c for c in parent if (c.get(f"{{{INK}}}label") or "").startswith("zoom")
            ]:
                parent.remove(child)
                parent.append(child)
        with open(path, "wb") as f:
            ET.ElementTree(self.root).write(f, encoding="utf-8", xml_declaration=True)
            f.write(b"\n")


def rows_width(rows):
    """Return how far detail rows reach left and right of their x."""
    left = max(text_width(label, 11) for label, _ in rows) + 5
    right = text_width("0.000 degree/s", 12, mono=True)
    return left, right


def rows_extents(rows, *widths):
    """Return the extents of a symbol with a centred title and detail rows.

    ``widths`` are the widths of the centred parts, such as the symbol and
    the title. Many rows reach down to the row under the beam, and then the
    layout keeps that row free as well.
    """
    left, right = rows_width(rows)
    centred = max(widths) / 2
    ext = {"beam": (max(centred, left), max(centred, right))}
    if TITLE + 22 + ROW * (len(rows) - 1) > UNDER - 24:
        ext["under"] = ext["beam"]
    return ext


def half(*widths):
    """Return the extents of something centred, which reaches half of the
    widest width to each side."""
    w = max(widths) / 2
    return (w, w)


class Component:
    """Something on or under the beam, drawn at ``x``.

    ``extents()`` returns how far the drawing and its texts reach to the left
    and to the right of ``x`` in each row. The row "beam" holds the symbol,
    its title and its detail rows, and the row "under" is the title row under
    the beam. The layout keeps GAP between neighbours in each row.

    ``draw(d, g, zl, x)`` draws into the devices layer ``g``. ``zl[n]`` is
    the layer that shows from zoom level n, so details go into ``zl[1]`` and
    ``zl[2]``.
    """


@dataclass
class Source(Component):
    title: str = "Source"

    def extents(self):
        return {"beam": half(80, text_width(self.title, TITLE_SIZE, bold=True))}

    def draw(self, d, g, zl, x):
        d.el(
            g,
            "path",
            d=f"M {x - 36},{BEAM - 46} l 46,0 l 28,46 l -28,46 l -46,0 l 18,-46 Z",
            style=f"fill:{FILL};stroke:{LINE};stroke-width:2",
        )
        d.title(g, x, self.title)


@dataclass
class Shutter(Component):
    """A shutter, drawn as a fixed symbol with its state as text."""

    model: str
    title: str

    def extents(self):
        return {
            "beam": half(
                44,
                text_width(self.title, TITLE_SIZE, bold=True),
                text_width("Opened ", 14, mono=True),
            )
        }

    def draw(self, d, g, zl, x):
        d.el(
            g,
            "rect",
            desc=f"model={self.model}",
            x=x - 8,
            y=BEAM - 40,
            width=16,
            height=80,
            rx=3,
            style=f"fill:{METAL};stroke:{LINE};stroke-width:1.8",
        )
        d.title(g, x, self.title)
        for n in (0, 1, 2):
            d.value(zl[n], x, TITLE + 22, self.model, size=14)


@dataclass
class Chopper(Component):
    """A disc chopper with its speed, phase and state as text. The disc has
    no slot, because a slot drawn at a fixed place would look like a phase."""

    dev: str  # the devices are dev, dev_speed, dev_phase and dev_status
    title: str
    phased: bool = False  # also show dev_phased

    def extents(self):
        return {
            "beam": half(
                80,
                text_width(self.title, TITLE_SIZE, bold=True),
                text_width("142.777 degrees", 11, mono=True) + 4,
            )
        }

    def draw(self, d, g, zl, x):
        dev = self.dev
        d.el(
            g,
            "circle",
            desc=f"model={dev}\ngroup={dev}",
            cx=x,
            cy=BEAM,
            r=40,
            style=f"fill:{FILL};stroke:{LINE};stroke-width:2.2",
        )
        d.el(g, "circle", cx=x, cy=BEAM, r=5, style=f"fill:{LINE};stroke:none")
        d.title(g, x, self.title)
        d.value(zl[0], x, TITLE + 22, f"{dev}_speed/value", size=14, group=dev)
        for n in (1, 2):
            d.value(zl[n], x, TITLE + 22, f"{dev}_speed/value", size=13, group=dev)
            d.value(zl[n], x, TITLE + 39, f"{dev}_phase/value", size=11, group=dev)
            d.value(zl[n], x, TITLE + 56, f"{dev}_status/value", size=11, group=dev)
            if self.phased:
                d.value(zl[n], x, TITLE + 73, f"{dev}_phased/value", size=11, group=dev)


@dataclass
class Monitor(Component):
    """A beam monitor with its power supplies or other values as rows.

    ``power`` is the suffix of the LoKI devices hv_a_<power>, hv_b_<power>
    and lv_<power>, and ``rows`` gives other devices instead. ``drive`` is
    (model, out value, in value) for a monitor on a vertical drive, which is
    drawn above the beam and moved down to the beam by its value. Set
    ``drive_unread`` for a monitor whose drive NICOS does not read. It is
    drawn dotted above the beam with a note, because nobody knows whether it
    is in the beam.
    """

    title: str
    power: str = ""
    drive: tuple | None = None
    drive_unread: bool = False
    rows: list | None = None

    UNREAD = "in/out not read"

    def _rows(self):
        if self.rows:
            return list(self.rows)
        if not self.power:
            raise ValueError(f"Monitor {self.title}: give power= or rows=")
        p = self.power
        return [
            ("HV A", f"hv_a_{p}/value"),
            ("HV B", f"hv_b_{p}/value"),
            ("LV", f"lv_{p}/value"),
        ]

    def extents(self):
        rows = self._rows()
        widths = [28, text_width(self.title, TITLE_SIZE, bold=True)]
        if self.drive_unread:
            widths.append(text_width(self.UNREAD, 11))
        if self.rows:
            return rows_extents(rows, *widths)
        centred = max(widths) / 2
        return {
            "beam": (
                max(centred, text_width("HV A", 11) + 5),
                max(centred, text_width("OFF ", 12, mono=True)),
            )
        }

    def draw(self, d, g, zl, x):
        if self.drive:
            model, out_value, in_value = self.drive
            rail = d.rail(g, x, OUT, x, BEAM, visible=False)
            d.el(
                g,
                "rect",
                desc=f"model={model}\ntrack={rail} {out_value} {in_value}",
                x=x - 12,
                y=OUT - 14,
                width=24,
                height=28,
                rx=4,
                style=f"fill:{FILL};stroke:{LINE};stroke-width:1.8",
            )
        elif self.drive_unread:
            d.el(
                g,
                "rect",
                x=x - 12,
                y=OUT - 14,
                width=24,
                height=28,
                rx=4,
                style=f"fill:none;stroke:{LINE};stroke-width:1.8;stroke-dasharray:2,2",
            )
            d.label(g, x, OUT - 22, self.UNREAD, size=11, anchor="middle")
        else:
            d.rect(g, x - 12, BEAM - 16, 24, 32, rx=4, sw=1.8)
        d.title(g, x, self.title)
        for n in (1, 2):
            d.rows(zl[n], x, TITLE + 22, self._rows())


@dataclass
class Slit(Component):
    """A slit, drawn as a fixed symbol of two jaws that does not show where
    the blades are. When zoomed in, it shows the four blades
    ``<prefix>_<side>_blade`` or the given ``rows``."""

    prefix: str = ""
    title: str = "Slit"
    rows: list | None = None

    def _rows(self):
        if self.rows:
            return list(self.rows)
        if not self.prefix:
            raise ValueError(f"Slit {self.title}: give prefix= or rows=")
        return [
            (side, f"{self.prefix}_{side}_blade/value")
            for side in ("left", "right", "upper", "lower")
        ]

    def extents(self):
        rows = self._rows()
        title = text_width(self.title, TITLE_SIZE, bold=True)
        if self.rows:
            return rows_extents(rows, 60, title)
        return {
            "beam": (
                max(30, title / 2, text_width("upper", 11) + 5),
                max(30, title / 2, text_width("19.994 mm", 12, mono=True)),
            )
        }

    def draw(self, d, g, zl, x):
        d.rect(g, x - 30, BEAM - 54, 60, 108, fill=LIGHT, stroke=RAIL, sw=1.2, rx=4)
        for y0, h in ((BEAM - 50, 38), (BEAM + 12, 38)):
            d.rect(g, x - 11, y0, 22, h, fill=METAL, sw=1.2)
        d.title(g, x, self.title)
        for n in (1, 2):
            d.rows(zl[n], x, TITLE + 22, self._rows())


@dataclass
class Carrier(Component):
    """An insert carrier such as a collimator changer. The carrier moves
    across the beam, which a side view cannot show, so it is a fixed symbol
    with its position as text in the row under the beam."""

    model: str  # the position
    title: str
    named: str | None = None  # the named position, from a mapped controller

    def extents(self):
        under = (
            max(
                text_width(self.title, TITLE_SIZE, bold=True),
                text_width("collimation_position", 12, mono=True),
            )
            / 2
        )
        return {"beam": (22, 22), "under": (under, under)}

    def draw(self, d, g, zl, x):
        d.el(
            g,
            "rect",
            desc=f"model={self.model}",
            x=x - 14,
            y=BEAM - 24,
            width=28,
            height=48,
            rx=4,
            style=f"fill:{FILL};stroke:{LINE};stroke-width:1.8",
        )
        for yy in (BEAM - 8, BEAM + 8):
            d.el(
                g,
                "line",
                x1=x - 14,
                y1=yy,
                x2=x + 14,
                y2=yy,
                style=f"stroke:{LINE};stroke-width:1.2",
            )
        # A leader line joins the symbol and the title under the beam.
        d.el(
            g,
            "line",
            x1=x,
            y1=BEAM + 30,
            x2=x,
            y2=UNDER - 24,
            style=f"stroke:{RAIL};stroke-width:1;fill:none",
        )
        d.title(g, x, self.title, y=UNDER)
        if self.named:
            d.value(zl[0], x, UNDER + 22, self.named, size=13)
        for n in (1, 2):
            if self.named:
                d.value(zl[n], x, UNDER + 22, self.named, size=12)
            d.value(
                zl[n], x, UNDER + 39 if self.named else UNDER + 22, self.model, size=12
            )


@dataclass
class Mirror(Component):
    """A mirror on a vertical drive. It is drawn above the beam and moved down
    to the beam by its value, from ``out_value`` to ``in_value``."""

    model: str
    title: str
    in_value: float
    out_value: float
    named: str | None = None

    def extents(self):
        return {
            "beam": half(
                30,
                text_width(self.title, TITLE_SIZE, bold=True),
                text_width("out-of-beam", 14, mono=True) + 6,
            )
        }

    def draw(self, d, g, zl, x):
        rail = d.rail(g, x, OUT, x, BEAM, visible=False)
        d.el(
            g,
            "path",
            desc=f"model={self.model}\ntrack={rail} {self.out_value} {self.in_value}",
            d=f"M {x - 11},{OUT + 16} L {x + 11},{OUT - 16} "
            f"L {x + 16},{OUT - 12} L {x - 6},{OUT + 20} Z",
            style=f"fill:{FILL};stroke:{LINE};stroke-width:1.8",
        )
        d.title(g, x, self.title)
        for n in (0, 1, 2):
            d.value(zl[n], x, TITLE + 22, self.named or self.model, size=14)
        if self.named:
            for n in (1, 2):
                d.value(zl[n], x, TITLE + 39, self.model, size=12)


@dataclass
class SampleStack(Component):
    """The sample position. It shows the named position when zoomed out and
    the axes by device name when zoomed in. A sample changer that moves
    across the beam shows its position under the beam."""

    positioner: str | None  # the device for named positions, if there is one
    axes: tuple  # device names
    changer: str | None = None
    title: str = "Sample"

    def extents(self):
        left = max((text_width(a, 11) for a in self.axes), default=0) + 21
        right = text_width("197.995 mm  ", 12, mono=True) - 12
        ext = {"beam": (max(44, left), max(44, right))}
        if self.changer:
            w = text_width("Sample changer", TITLE_SIZE, bold=True) / 2
            ext["under"] = (w, w)
        return ext

    def draw(self, d, g, zl, x):
        d.rect(g, x - 42, BEAM - 34, 84, 68, fill=LIGHT, stroke=RAIL, sw=1.2, rx=5)
        d.el(
            g,
            "rect",
            desc=f"model={self.positioner}" if self.positioner else None,
            x=x - 12,
            y=BEAM - 18,
            width=24,
            height=36,
            rx=3,
            style=f"fill:{PANEL};stroke:{LINE};stroke-width:1.8",
        )
        d.title(g, x, self.title)
        if self.positioner:
            d.value(zl[0], x, TITLE + 22, f"{self.positioner}/value", size=14)
        for n in (1, 2):
            d.rows(
                zl[n],
                x - 12,
                TITLE + 22,
                [(a, f"{a}/value") for a in self.axes],
                names=True,
            )
        if self.changer:
            d.title(g, x, "Sample changer", y=UNDER)
            for n in (0, 1, 2):
                d.value(zl[n], x, UNDER + 22, self.changer, size=13)


BLOCKED = "Beam blocked"


@dataclass
class Valve(Component):
    """A valve, drawn as a fixed symbol with its state and interlock as text.

    ``model`` is the device or its value key. ``blocks_beam`` lists the
    values in which the valve stops the beam, for example ``("CLOSED",)``.
    A "Beam blocked" sign shows above the valve while it has one of these
    values, because a closed valve has status OK and would look fine.
    """

    model: str
    title: str
    interlock: str | None = None
    blocks_beam: tuple = ()

    def __post_init__(self):
        # Only "/value" is removed, because a PV monitor key such as
        # "synpvs/gate" has a slash too.
        self.model = self.model.removesuffix("/value")
        if self.interlock:
            self.interlock = self.interlock.removesuffix("/value")

    def extents(self):
        return {
            "beam": half(
                24,
                text_width(self.title, TITLE_SIZE, bold=True),
                text_width("TRIPPED", 14, mono=True),
                text_width(BLOCKED, 13, bold=True) + 16 if self.blocks_beam else 0,
            )
        }

    def draw(self, d, g, zl, x):
        if self.blocks_beam:
            w = text_width(BLOCKED, 13, bold=True) + 16
            sign = d.el(
                g,
                "g",
                desc=f"model={self.model}/value\nshow={' '.join(self.blocks_beam)}",
            )
            d.el(
                sign,
                "rect",
                x=x - w / 2,
                y=BEAM - 66,
                width=w,
                height=22,
                rx=4,
                style=f"fill:{TEXT};stroke:none",
            )
            d.text(sign, x, BEAM - 50, BLOCKED, size=13, weight="bold", color=PANEL)
        d.el(
            g,
            "path",
            desc=f"model={self.model}",
            d=f"M {x - 12},{BEAM - 24} "
            f"L {x + 12},{BEAM + 24} L {x + 12},{BEAM - 24} L {x - 12},{BEAM + 24} Z",
            style=f"fill:{FILL};stroke:{LINE};stroke-width:2",
        )
        d.title(g, x, self.title)
        for n in (0, 1, 2):
            d.value(zl[n], x, TITLE + 22, f"{self.model}/value", size=14)
        if self.interlock:
            for n in (1, 2):
                d.value(zl[n], x, TITLE + 39, f"{self.interlock}/value", size=12)


@dataclass
class Guard(Component):
    """A guard at the beam, drawn as a fixed symbol with its title and state
    above it."""

    model: str
    title: str

    def extents(self):
        return {"beam": (8, 8)}

    def draw(self, d, g, zl, x):
        d.el(
            g,
            "rect",
            desc=f"model={self.model}",
            x=x - 6,
            y=BEAM - 32,
            width=12,
            height=64,
            rx=3,
            style=f"fill:{METAL};stroke:{LINE};stroke-width:1.5",
        )
        d.label(g, x + 10, BEAM - 146, self.title, size=12, anchor="end")
        for n in (0, 1, 2):
            d.value(zl[n], x + 10, BEAM - 128, self.model, size=12, anchor="end")


@dataclass
class Status:
    """A status box along the top of an area, for example for vacuum."""

    title: str
    model: str
    width: int | None = None  # None fits the title and a long value
    note: str = ""  # small text at the top right

    def __post_init__(self):
        if self.width is None:
            self.width = int(
                max(
                    200,
                    text_width(self.title, 14) + text_width(self.note, 10) + 36,
                    text_width("0000.000000 mbar", 19, mono=True) + 40,
                )
            )


@dataclass
class ReadoutPanel:
    """A panel under the beamline with rows of a state dot, a name and values.

    Each row is (name, state model, [(label, model, size)], [(label, model)]),
    and the second list shows from zoom level 1. ``cells`` is (name, [(label,
    state model, value model)]) and adds a row of small squares with values,
    for example for a temperature box.
    """

    title: str
    rows: list = field(default_factory=list)
    cells: tuple | None = None
    width: int = 728
    height: int = 196
    optional: bool = False  # for equipment that is not always there

    def _optional(self):
        return "\noptional=yes" if self.optional else ""

    def _columns(self, x):
        """Return the x of the first value column and the step between the
        columns. Raise ValueError if the texts do not fit the panel."""
        names = [name for name, *_ in self.rows]
        name_w = max((text_width(n, 15, bold=True) for n in names), default=0)
        labels = [lab for *_, values, more in self.rows for lab, *_ in [*values, *more]]
        label_w = max((text_width(lab or "", 12) for lab in labels), default=0)
        size = max(
            (v[2] for *_, values, _more in self.rows for v in values), default=15
        )
        value_w = text_width("0000.000 mbar", size, mono=True)
        first = x + 36 + name_w + 18 + label_w + 6
        step = label_w + 6 + value_w + 24
        columns = max(
            (max(len(values), len(more)) for *_, values, more in self.rows), default=0
        )
        if columns and first - x + step * (columns - 1) + value_w > self.width - 16:
            raise ValueError(
                f"{self.title}: the rows do not fit {self.width} wide. Make the"
                " panel wider or the names shorter."
            )
        if self.cells:
            name, items = self.cells
            if text_width(name, 15, bold=True) > 200 - 36 - 8:
                raise ValueError(f"{self.title}: the name of the cells is too long")
            cell_w = text_width("0000.000 mbar", 12, mono=True) + 8
            if not items or len(items) * cell_w > self.width - 216:
                raise ValueError(
                    f"{self.title}: {len(items)} cells do not fit {self.width} wide"
                )
        rows_h = 62 + 36 * len(self.rows) + (36 if self.cells else 0)
        if rows_h > self.height:
            raise ValueError(
                f"{self.title}: {len(self.rows)} rows do not fit {self.height} high"
            )
        return first, step

    def draw(self, d, g, zl, x, y):
        first, step = self._columns(x)
        d.panel(g, x, y, self.width, self.height, self.title)
        for i, (name, state, values, more) in enumerate(self.rows):
            yy = y + 62 + 36 * i
            d.el(
                g,
                "circle",
                desc=f"model={state}" + self._optional(),
                cx=x + 22,
                cy=yy - 6,
                r=7,
                style=f"fill:{FILL};stroke:{LINE};stroke-width:1.2",
            )
            d.text(g, x + 36, yy, name, size=15, weight="bold", anchor="start")
            for k, (label, model, size) in enumerate(values):
                vx = first + step * k
                if label:
                    d.label(g, vx - 6, yy, label, size=12)
                    d.value(
                        g,
                        vx,
                        yy,
                        model,
                        size=size,
                        anchor="start",
                        optional=self.optional,
                    )
                else:  # a state text without a label goes to the right edge
                    d.value(
                        g,
                        x + self.width - 16,
                        yy,
                        model,
                        size=size,
                        anchor="end",
                        optional=self.optional,
                    )
            for n in (1, 2):
                for k, (label, model) in enumerate(more):
                    vx = first + step * k
                    d.label(zl[n], vx - 6, yy + 15, label, size=11)
                    d.value(
                        zl[n],
                        vx,
                        yy + 15,
                        model,
                        size=11,
                        anchor="start",
                        optional=self.optional,
                    )
        if self.cells:
            name, items = self.cells
            yy = y + self.height - 36
            d.text(g, x + 36, yy, name, size=15, weight="bold", anchor="start")
            step = (self.width - 216) / len(items)
            for k, (label, state, model) in enumerate(items):
                tx = x + 200 + step * k
                d.label(g, tx + 16, yy - 22, label, size=11, anchor="start")
                d.el(
                    g,
                    "rect",
                    desc=f"model={state}" + self._optional(),
                    x=tx,
                    y=yy - 32,
                    width=12,
                    height=12,
                    rx=2,
                    style=f"fill:{FILL};stroke:{LINE};stroke-width:1.2",
                )
                for n in (0, 1, 2):
                    d.value(
                        zl[n],
                        tx,
                        yy,
                        model,
                        size=12,
                        anchor="start",
                        optional=self.optional,
                    )


@dataclass
class SetupPanel:
    """A panel that the NICOS panel fills at runtime with the loaded setups
    whose names match ``setups``, for example sample environment. It shows
    the description of each setup and the devices of the setup that appear
    in the device list."""

    title: str
    setups: list  # setup names, which may contain wildcards
    width: int = 728
    height: int = 196

    def draw(self, d, g, zl, x, y):
        d.panel(g, x, y, self.width, self.height, self.title)
        d.label(g, x + self.width - 14, y + 26, "follows the loaded setups", size=11)
        d.el(
            g,
            "rect",
            desc="setups=" + " ".join(self.setups),
            x=x + 16,
            y=y + 38,
            width=self.width - 32,
            height=self.height - 46,
            style="fill:none;stroke:none",
        )


@dataclass
class ChannelTable:
    """Detector power with a row per bank and a cell per HV and LV channel.

    A cell is hollow while its channel is off, and its tooltip gives the
    voltage and current. NICOS does not say which part of a bank a channel
    supplies, so the channels are not drawn onto a picture of the bank.
    """

    title: str
    banks: list  # [(label, bank number)]
    channels: dict  # number of channels of each bank, the same for HV and LV
    bank: str = "hv_bank{b}"  # the device whose status colours the row label
    hv: str = "hv_bank{b}_module{m:02d}"
    lv: str = "lv_bank{b}_module{m:02d}"
    width: int = 528
    height: int = 196
    cell: int = 13

    def draw(self, d, g, zl, x, y):
        d.panel(g, x, y, self.width, self.height, self.title)
        most = max(self.channels.values())
        hv_x = x + 104
        lv_x = hv_x + most * self.cell + 18
        d.label(g, hv_x, y + 46, "HV channels", size=11, anchor="start")
        d.label(g, lv_x, y + 46, "LV channels", size=11, anchor="start")
        for i, (name, b) in enumerate(self.banks):
            yy = y + 62 + 15 * i
            d.text(
                g,
                hv_x - 8,
                yy,
                name,
                size=11,
                anchor="end",
                color=LABEL,
                desc=f"model={self.bank.format(b=b)}",
            )
            for x0, pattern in ((hv_x, self.hv), (lv_x, self.lv)):
                for m in range(self.channels[b]):
                    model = pattern.format(b=b, m=m + 1)
                    d.el(
                        g,
                        "rect",
                        desc=f"model={model}/value\nhollow=OFF",
                        x=x0 + self.cell * m,
                        y=yy - 10,
                        width=self.cell - 3,
                        height=11,
                        rx=1.5,
                        style=f"fill:{FILL};stroke:{LINE};stroke-width:1",
                    )


@dataclass
class Legend:
    """A panel about the drawing. It points to the key of colours and marks
    that the view draws itself, and it says what the drawing shows.
    ``moving`` lists the parts that are drawn where they are."""

    moving: str = ""
    width: int = 600
    height: int = 150

    def draw(self, d, g, zl, x, y):
        d.panel(g, x, y, self.width, self.height, "About this drawing")
        lines = ["Colours and marks: press F1 or the ? button (bottom right)."]
        if self.moving:
            lines.append(f"Drawn where they are: {self.moving}.")
        lines += [
            "Other symbols are fixed. The text next to them is their state.",
            "Blue dashes show the beam path, with or without beam.",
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


@dataclass
class Area:
    """A column of the drawing, such as the bunker or the sample cave.

    ``beam`` lists the components from upstream to downstream. ``below``
    lists the panels under the beam, one under the other, and a list inside
    it puts panels side by side, as in ``[[a, b], c]``. ``custom`` replaces
    the components with an object that has a ``width`` and a method
    ``draw(d, g, zl, x0)``, which returns where the beam ends. An area with
    ``order_known=False`` says that the order along the beam is not
    documented.
    """

    title: str
    section: str  # the name of the area in the view
    status: list = field(default_factory=list)
    beam: list = field(default_factory=list)
    below: list = field(default_factory=list)
    custom: object = None
    order_known: bool = True


@dataclass
class Instrument:
    name: str
    subtitle: str
    areas: list


def _place(components, x0):
    """Return the x of each component and where the last texts end. Each
    component sits as close to the previous ones as the texts in each row
    allow, so a carrier under the beam can sit between two wide slits."""
    edges, xs = {}, []
    for comp in components:
        ext = comp.extents()
        x = x0 + max(ext["beam"][0], 0)
        for row, (left, _right) in ext.items():
            if row in edges:
                x = max(x, edges[row] + GAP + left)
        for row, (_left, right) in ext.items():
            edges[row] = x + right
        xs.append(x)
    end = max(edges.values()) if edges else x0
    return xs, end


_ORDER_NOTE = "order along the beam not documented"


def _split(widths, rows):
    """Cut ``widths`` in order into ``rows`` runs, so that the widest run is
    as narrow as possible."""
    n = len(widths)
    if rows <= 1 or n <= 1:
        return [list(range(n))]
    best = None

    def cuts(start, left):
        if left == 1:
            yield [list(range(start, n))]
            return
        for end in range(start + 1, n - left + 2):
            for rest in cuts(end, left - 1):
                yield [list(range(start, end)), *rest]

    for split in cuts(0, min(rows, n)):
        widest = max(sum(widths[k] for k in run) for run in split)
        if best is None or widest < best[0]:
            best = (widest, split)
    return best[1]


def _side_by_side(entry):
    """Return the panels of an entry of ``Area.below`` as a list."""
    return list(entry) if isinstance(entry, (list, tuple)) else [entry]


def _row_width(entry):
    row = _side_by_side(entry)
    return sum(p.width for p in row) + 12 * (len(row) - 1)


class NexusConfig:
    """An ESS NeXus config bundle such as bifrost-nexus-config.

    It gives the positions of the components through the compiler that the
    bundle pins (``ess-nexus positions``), so a drawing takes its geometry
    from the config and does not copy it. The bundle's own
    ``.venv/bin/ess-nexus`` runs if it exists, otherwise the one on PATH.
    """

    def __init__(self, bundle):
        self.bundle = Path(bundle)
        if not (self.bundle / "instrument.yaml").is_file():
            raise ValueError(
                f"{bundle} is not a NeXus config bundle, it has no instrument.yaml"
            )
        own = self.bundle / ".venv" / "bin" / "ess-nexus"
        self.command = str(own) if own.exists() else "ess-nexus"

    def positions(self, components, readings=None):
        """Return ``{name: (x, y, z)}`` in metres in the lab frame, where x
        points to the left of the beam, y up and z along the beam.

        ``readings`` maps stream sources or positioners to the values for
        the streamed transforms, which are 0 otherwise.
        """
        command = [self.command, "positions", str(self.bundle)]
        for key, value in (readings or {}).items():
            command += ["--set", f"{key}={value}"]
        for name in components:
            command += ["--component", name]
        out = subprocess.run(
            command, check=True, capture_output=True, text=True, timeout=120
        ).stdout
        found = {}
        for line in out.splitlines():
            m = re.match(r"\S*/(\S+)\s+x=(\S+) y=(\S+) z=(\S+) m\b", line)
            if m:
                found[m[1]] = tuple(float(v) for v in m.groups()[1:])
        missing = [c for c in components if c not in found]
        if missing:
            raise ValueError(f"{self.bundle}: no position for {', '.join(missing)}")
        return found

    def instrument(self):
        """Return the parsed instrument.yaml of the bundle."""
        import yaml

        return yaml.safe_load((self.bundle / "instrument.yaml").read_text())

    def version(self):
        """Return the name of the bundle with its git tag and commit, for
        example "bifrost-nexus-config 0.4.0"."""
        try:
            tag = subprocess.run(
                ["git", "-C", str(self.bundle), "describe", "--tags", "--always"],
                check=True,
                capture_output=True,
                text=True,
                timeout=10,
            ).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            tag = "unknown version"
        return f"{self.bundle.name} {tag}"


def build(inst, source=None, rows=1):
    """Lay out the drawing of ``inst`` and return it.

    The areas stand side by side, each as wide as its contents need, in
    ``rows`` rows. More rows suit tall screens, and the beam goes on from the
    end of one row to the start of the next. ``source`` names the file of the
    description in a comment of the SVG.
    """
    widths = []
    for area in inst.areas:
        if area.custom is not None:
            beam_w = area.custom.width
        else:
            _xs, end = _place(area.beam, 0)
            beam_w = end + 30
        status_w = sum(s.width + 10 for s in area.status) + 10
        below_w = max((_row_width(entry) + 32 for entry in area.below), default=0)
        title_w = text_width(area.title.upper(), AREA_TITLE_SIZE, bold=True) + 128
        note_w = 0 if area.order_known else text_width(_ORDER_NOTE, 13) + 36
        widths.append(max(beam_w + 24, status_w, below_w, title_w, note_w, 220))
    runs = _split(widths, rows)
    row_h = HEIGHT - 70  # each further row starts this far below the previous
    plans, right = [], 0  # (area, x0, width, row) of each area
    for r, run in enumerate(runs):
        x = 16
        for k in run:
            plans.append((inst.areas[k], x, widths[k], r))
            x += widths[k]
        right = max(right, x)
    d = Drawing(right + 16, height=HEIGHT + row_h * (len(runs) - 1))
    if source:
        d.root.insert(
            0,
            ET.Comment(
                f" This file is generated by {source} with"
                " nicos_ess.gui.synoptic.kit. Edit that file and rebuild,"
                " because a rebuild replaces this one. "
            ),
        )
    main = d.layer(d.root, inst.name, "main")

    def row_of(parent, r):
        if r == 0:
            return parent
        return d.el(parent, "g", transform=f"translate(0,{row_h * r})")

    areas = d.layer(main, "Areas", "areas")
    d.text(areas, 24, 48, inst.name, size=38, weight="bold", anchor="start", color=AREA)
    d.text(
        areas,
        40 + name_width(inst.name, 38),
        48,
        inst.subtitle,
        size=18,
        anchor="start",
        color=LABEL,
    )
    d.text(
        areas,
        right - 24,
        48,
        "Schematic, not to scale: components in beam order"
        + ("" if all(a.order_known for a in inst.areas) else " where it is known"),
        size=16,
        anchor="end",
        color=LABEL,
    )
    for area, x0, w, r in plans:
        g = row_of(areas, r)
        d.el(
            g,
            "rect",
            id=f"column_{area.section}",
            x=x0 + 3,
            y=70,
            width=w - 6,
            height=HEIGHT - 86,
            rx=8,
            style=f"fill:{BAND};stroke:{BAND_LINE};stroke-width:1.2",
        )
        d.text(
            g,
            x0 + 18,
            101,
            area.title.upper(),
            size=AREA_TITLE_SIZE,
            weight="bold",
            anchor="start",
            color=AREA,
        )
    # A section covers the whole column, so that everything drawn in it
    # counts and a click on it shows all of it.
    for area, x0, w, r in plans:
        d.el(
            areas,
            "rect",
            desc=f"section={area.section} {area.title}",
            id=f"area_{area.section}",
            x=x0 + 3,
            y=70 + row_h * r,
            width=w - 6,
            height=HEIGHT - 86,
            rx=8,
            style="fill:#ffffff;fill-opacity:0;stroke:none",
        )

    beam = d.layer(main, "Beam path", "beam")
    status = d.layer(main, "Safety and vacuum", "status")
    status_zoom = d.zooms(status, levels=(1, 2))
    devices = d.layer(main, "Devices", "devices")
    zl = d.zooms(devices)
    panels = d.layer(main, "Panels", "panels")
    panels_zoom = d.zooms(panels)
    ends = {}  # first and last x of the beam in each row
    for area, x0, _w, r in plans:
        status_row = row_of(status, r)
        devices_row = row_of(devices, r)
        panels_row = row_of(panels, r)
        zl_row = {n: row_of(zl[n], r) for n in zl}
        panels_zoom_row = {n: row_of(panels_zoom[n], r) for n in panels_zoom}
        sx = x0 + 10
        for s in area.status:
            d.panel(status_row, sx, STATUS_Y, s.width, 62)
            d.label(
                status_row, sx + 12, STATUS_Y + 22, s.title, size=14, anchor="start"
            )
            if s.note:  # too small to read before zooming in
                for n in (1, 2):
                    d.label(
                        row_of(status_zoom[n], r),
                        sx + s.width - 10,
                        STATUS_Y + 20,
                        s.note,
                        size=11,
                    )
            d.value(
                status_row, sx + 12, STATUS_Y + 50, s.model, size=19, anchor="start"
            )
            sx += s.width + 10
        if area.custom is not None:
            end = area.custom.draw(d, devices_row, zl_row, x0 + 16)
        else:
            xs, end = _place(area.beam, x0 + 24)
            for comp, cx in zip(area.beam, xs, strict=True):
                comp.draw(d, devices_row, zl_row, cx)
        if not area.order_known:
            d.text(
                devices_row,
                x0 + 18,
                BEAM - 90,
                _ORDER_NOTE,
                size=13,
                anchor="start",
                color=LABEL,
            )
        first, last = ends.get(r, (x0 + 40 if r == 0 else x0 + 8, 0))
        ends[r] = (first, max(last, end))
        py = BELOW_Y
        for entry in area.below:
            row = _side_by_side(entry)
            height = max(q.height for q in row)
            if py + height > HEIGHT - 16:
                raise ValueError(
                    f"{area.title}: the panels below the beam do not fit the"
                    f" height of the drawing ({py + height} > {HEIGHT - 16})."
                    " Put some side by side with below=[[a, b]] or make them lower."
                )
            px = x0 + 16
            for q in row:
                q.draw(d, panels_row, panels_zoom_row, px, py)
                px += q.width + 12
            py += height + 12
    for r, (first, last) in sorted(ends.items()):
        g = row_of(beam, r)
        d.el(
            g,
            "line",
            x1=first,
            y1=BEAM,
            x2=last,
            y2=BEAM,
            style=f"stroke:{BEAM_COLOR};stroke-width:3;stroke-dasharray:14,8;fill:none",
        )
        if r + 1 < len(ends):
            d.text(
                g,
                last,
                BEAM - 70,
                "beam continues below ↓",
                size=13,
                anchor="end",
                color=BEAM_COLOR,
            )
        if r > 0:
            d.text(
                g,
                first,
                BEAM - 70,
                "↓ beam from above",
                size=13,
                anchor="start",
                color=BEAM_COLOR,
            )
    return d
