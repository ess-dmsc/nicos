from pathlib import Path

import pytest

from nicos_ess.gui.synoptic import document

ROOT = Path(__file__).resolve().parents[3]
SVG = ROOT / "nicos_ess/loki/gui/synoptic.svg"
SETUPS = ROOT / "nicos_ess/loki/setups"
SAMPLE_ENVIRONMENT = ROOT / "nicos_ess/sample_environment/setups"


def test_svg_is_built_from_description(tmp_path):
    from nicos_ess.loki.gui import synoptic_drawing

    fresh = tmp_path / "synoptic.svg"
    synoptic_drawing.main(["build", str(fresh)])
    assert fresh.read_bytes() == SVG.read_bytes(), (
        "rebuild the SVG with the command in the docstring of synoptic_drawing.py"
    )


def test_setups_define_every_device():
    pytest.importorskip("nicos_ess.gui.synoptic.__main__")
    from nicos_ess.gui.synoptic.__main__ import check

    assert check(str(SVG), [str(SAMPLE_ENVIRONMENT), str(SETUPS)]) == []


def test_drawing_loads_without_warnings():
    drawing = document.load(SVG.read_bytes())
    assert drawing.warnings == []
    assert drawing.sections == ["monolith", "bunker", "collimation", "cave", "tank"]


def test_choppers_show_whether_they_are_in_phase():
    drawing = SVG.read_text()
    for chopper in ("bwc1", "bwc2", "foc1", "foc2"):
        assert f"model={chopper}_phased/value" in drawing


def test_drawing_in_two_rows_loads_without_warnings():
    import xml.etree.ElementTree as ET

    from nicos_ess.gui.synoptic.kit import build
    from nicos_ess.loki.gui.synoptic_drawing import LOKI

    drawing = document.load(ET.tostring(build(LOKI, rows=2).root))
    assert drawing.warnings == []
    assert drawing.sections == ["monolith", "bunker", "collimation", "cave", "tank"]


def test_closed_gate_valve_shows_beam_blocked():
    # A closed valve has status OK, so only the sign shows that the beam stops.
    drawing = document.load(SVG.read_bytes())
    signs = [e for e in drawing.elements if e.show]
    assert [(e.model, e.show) for e in signs] == [("gate_valve/value", ("CLOSED",))]
