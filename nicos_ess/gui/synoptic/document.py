"""Read the annotations of a synoptic drawing.

The browser draws the drawing.  This module only reads what NICOS has to
feed and reports annotations that cannot be used.  It needs neither Qt nor
NICOS.

The annotations follow the MAX IV svgsynoptic.  The ``<desc>`` of an element
holds ``key=value`` lines:

* ``model=<key>`` names what the element shows.
* ``section=<name> [title]`` makes the element an area of the instrument.
* ``track=RAIL LOW HIGH [MODEL]`` or ``track=RAIL STATE:FRACTION ... [MODEL]``
  slides the element along the straight line RAIL by the value.  MODEL
  gives the value of something else, for example a carriage the element is
  mounted on.
* ``turn=PIVOT DEGREES [MODEL]`` turns the element about the centre of the
  circle PIVOT by DEGREES per unit of the value.
* ``hollow=OFF ...`` draws the element as an outline while the value is one
  of these words.
* ``show=CLOSED TRIPPED`` draws a sign only while the value is one of these
  words.
* ``format=%.1f`` writes the value with this printf format instead of the
  device's fmtstr.  A list value fills several, as in ``%.1f x %.1f``.
* ``group=<name>`` makes elements of one thing count once in their area.
* ``optional=yes`` marks equipment that is not always there.
* ``setups=julabo_* rheometer`` makes a region that lists the loaded setups
  of these names and their devices.

The ``<desc>`` of the drawing itself may set ``zoom=1.6 8 100``.  A link to
``#<section name>`` shows that area, and other links are not followed.
Inkscape layers can be switched on and off, sublayers labelled ``zoomN``
appear by zoom level, and a layer labelled ``symbols`` is never drawn.

An annotated element inside another annotated element is ignored, except
inside a ``section=`` group around devices, which is how svgsynoptic draws
areas.  An annotated element without an id gets the id ``_note<k>``, where k
counts the annotated elements in document order.  The page uses the same
rule.
"""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

INKSCAPE = "http://www.inkscape.org/namespaces/inkscape"
XLINK = "http://www.w3.org/1999/xlink"
KEYS = (
    "model",
    "section",
    "track",
    "turn",
    "hollow",
    "show",
    "format",
    "group",
    "optional",
    "setups",
)
_GROUPMODE = f"{{{INKSCAPE}}}groupmode"
_LABEL = f"{{{INKSCAPE}}}label"
_CONTAINERS = {"svg", "g", "a", "switch"}


def _tag(el):
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""


@dataclass
class Track:
    """How an element moves with a value.

    The element slides along the straight line ``rail`` from ``low`` to
    ``high``, or by the fraction that ``states`` gives for a named value.
    With ``turn`` set, ``rail`` is a circle and the element turns by ``turn``
    degrees per unit.  ``model`` is the value that moves the element if it
    is not the element's own.
    """

    rail: str
    low: float = 0.0
    high: float = 1.0
    states: dict = field(default_factory=dict)
    model: str | None = None
    turn: float | None = None


@dataclass
class Element:
    id: str
    model: str | None = None
    section: str | None = None
    title: str | None = None
    track: Track | None = None
    hollow: tuple = ()
    show: tuple = ()
    format: str | None = None
    group: str | None = None
    optional: bool = False
    setups: tuple = ()


@dataclass
class Drawing:
    svg: str
    elements: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    @property
    def models(self):
        """Every model the drawing uses, including the models that move tracks."""
        models = {e.model for e in self.elements if e.model}
        models |= {e.track.model for e in self.elements if e.track and e.track.model}
        return sorted(models)

    @property
    def sections(self):
        return [e.section for e in self.elements if e.section]

    def formats(self):
        """Map each model to its format.  The first element of a model wins."""
        formats = {}
        for e in self.elements:
            if e.model and e.format:
                formats.setdefault(e.model, e.format)
        return formats

    def setup_regions(self):
        return [(e.id, e.setups) for e in self.elements if e.setups]

    def is_optional(self, model):
        return any(e.optional for e in self.elements if e.model == model)


def parse_annotations(text):
    result = {}
    for line in (text or "").splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() in KEYS:
            result[key.strip()] = value.strip()
    return result


def load(data):
    """Read SVG bytes or text into a :class:`Drawing`."""
    text = data.decode("utf-8") if isinstance(data, bytes) else data
    root = ET.fromstring(text)
    parents = {child: el for el in root.iter() for child in el}
    notes = {}
    annotated = 0
    warnings = []
    for el in root.iter():
        desc = next((c for c in el if _tag(c) == "desc"), None)
        if desc is None:
            continue
        ann = parse_annotations(desc.text)
        if ann and el is not root:
            if not el.get("id"):
                el.set("id", f"_note{annotated}")
            notes[el] = ann
        annotated += bool(ann)
        for line in (desc.text or "").splitlines():
            key = line.partition("=")[0].strip()
            if key in ("alarm", "url", "plugin"):
                warnings.append(f"{_name(el)}: {key}= is not supported and is ignored")
    warnings += _check_annotations(notes, parents)
    by_id = {el.get("id"): el for el in root.iter() if el.get("id")}
    tracks = _tracks(notes, by_id, warnings)
    drawing = Drawing(svg=text, warnings=warnings)
    for el, ann in notes.items():
        section, _, title = ann.get("section", "").partition(" ")
        drawing.elements.append(
            Element(
                id=el.get("id"),
                model=ann.get("model") or None,
                section=section or None,
                title=title.strip() or None,
                track=tracks.get(el),
                hollow=tuple(ann.get("hollow", "").split()),
                show=tuple(ann.get("show", "").split()),
                format=ann.get("format") or None,
                group=ann.get("group") or None,
                optional=ann.get("optional", "").lower() in ("yes", "true", "1"),
                setups=tuple(ann.get("setups", "").split()),
            )
        )
    drawing.warnings += _check_formats(drawing) + _check_links(root, drawing)
    return drawing


def _format_problem(fmt):
    wanted = len(re.findall(r"%[^%]", fmt.replace("%%", "")))
    if not wanted:
        return "it has no %"
    try:
        fmt % ((1.0,) * wanted)
    except (TypeError, ValueError) as err:
        return str(err)
    return None


def _check_formats(drawing):
    warnings = []
    seen = {}
    for e in drawing.elements:
        if not e.format:
            continue
        problem = _format_problem(e.format)
        if problem:
            warnings.append(f"{e.id}: format={e.format} cannot be used ({problem})")
            e.format = None
        elif e.model and seen.setdefault(e.model, e.format) != e.format:
            warnings.append(
                f"{e.id}: format={e.format} differs from another element of "
                f"{e.model}, so format={seen[e.model]} is used"
            )
    return warnings


def _check_links(root, drawing):
    sections = set(drawing.sections)
    warnings = []
    for el in root.iter():
        if _tag(el) != "a":
            continue
        href = el.get(f"{{{XLINK}}}href") or el.get("href") or ""
        if not (href.startswith("#") and href[1:] in sections):
            warnings.append(
                f"{_name(el)}: the link to {href or 'nothing'} is not followed "
                "because only links to an area (#<section name>) are"
            )
    return warnings


def _name(el):
    return el.get("id") or f"<{_tag(el)}>"


def _is_area_group(el, notes):
    """Tell whether ``el`` is a section group around annotated elements.

    svgsynoptic draws areas so, and the elements inside stay devices of
    their own.
    """
    return (
        _tag(el) in _CONTAINERS
        and set(notes[el]) == {"section"}
        and any(sub in notes for sub in el.iter() if sub is not el)
    )


def _in_symbols(el, parents):
    parent = parents.get(el)
    while parent is not None:
        if (
            parent.get(_GROUPMODE) == "layer"
            and parent.get(_LABEL, "").lower() == "symbols"
        ):
            return True
        parent = parents.get(parent)
    return False


def _check_annotations(notes, parents):
    """Remove the annotations that cannot be used from ``notes`` and return
    the warnings about them."""
    warnings = []
    for el, ann in list(notes.items()):
        described = ", ".join(f"{k}={v}" for k, v in ann.items())
        if _in_symbols(el, parents):
            del notes[el]
            continue
        if el.get(_GROUPMODE) == "layer":
            warnings.append(
                f"{_name(el)}: annotations on a layer are ignored ({described})"
            )
            del notes[el]
            continue
        parent = parents.get(el)
        while parent is not None and (
            parent not in notes or _is_area_group(parent, notes)
        ):
            parent = parents.get(parent)
        if parent is not None:
            warnings.append(
                f"{_name(el)}: annotations inside the annotated {_name(parent)} "
                f"are ignored ({described})"
            )
            del notes[el]
    return warnings


_NUMBER = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
_STRAIGHT = re.compile(
    rf"^\s*[Mm]\s*{_NUMBER}[\s,]*{_NUMBER}\s*"
    rf"(?:[Ll]?\s*{_NUMBER}[\s,]*{_NUMBER}|[HhVv]\s*{_NUMBER})\s*$"
)


def _is_straight(el):
    """Tell whether ``el`` is a line or a path of one straight segment, as
    Inkscape writes it."""
    return _tag(el) == "line" or (
        _tag(el) == "path" and bool(_STRAIGHT.match(el.get("d", "")))
    )


def _tracks(notes, by_id, warnings):
    tracks = {}
    for el, ann in notes.items():
        spec = ann.get("track", "").split()
        if not spec:
            continue
        rail = by_id.get(spec[0])
        if rail is None:
            warnings.append(f"{_name(el)}: track rail #{spec[0]} does not exist")
            continue
        if not _is_straight(rail):
            warnings.append(
                f"{_name(el)}: track rail #{spec[0]} is not a straight line"
            )
            continue
        try:
            if any(":" in token for token in spec[1:]):
                states, model = {}, None
                for token in spec[1:]:
                    if ":" not in token:
                        model = token
                        continue
                    state, _, fraction = token.rpartition(":")
                    states[state] = float(fraction)
                tracks[el] = Track(spec[0], states=states, model=model)
            else:
                model = spec[3] if len(spec) > 3 else None
                tracks[el] = Track(spec[0], float(spec[1]), float(spec[2]), model=model)
        except (ValueError, IndexError):
            warnings.append(f"{_name(el)}: cannot read track={ann['track']}")
    for el, ann in notes.items():
        spec = ann.get("turn", "").split()
        if not spec:
            continue
        if el in tracks:
            warnings.append(f"{_name(el)}: turn= is ignored because track= is set")
            continue
        pivot = by_id.get(spec[0])
        if pivot is None:
            warnings.append(f"{_name(el)}: turn pivot #{spec[0]} does not exist")
            continue
        if _tag(pivot) not in ("circle", "ellipse"):
            warnings.append(f"{_name(el)}: turn pivot #{spec[0]} is not a circle")
            continue
        try:
            model = spec[2] if len(spec) > 2 else None
            tracks[el] = Track(spec[0], turn=float(spec[1]), model=model)
        except (ValueError, IndexError):
            warnings.append(f"{_name(el)}: cannot read turn={ann['turn']}")
    for el in list(tracks):
        if not (tracks[el].model or notes[el].get("model")):
            warnings.append(
                f"{_name(el)}: track= or turn= is ignored because no model moves it"
            )
            del tracks[el]
    return tracks
