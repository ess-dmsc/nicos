import os
from pathlib import Path

import pytest

from nicos_ess.gui.synoptic import document

ROOT = Path(__file__).resolve().parents[3]
SVG = ROOT / "nicos_ess/estia/gui/synoptic.svg"
SETUPS = ROOT / "nicos_ess/estia/setups"
SAMPLE_ENVIRONMENT = ROOT / "nicos_ess/sample_environment/setups"
BUNDLE = os.environ.get("ESTIA_NEXUS_CONFIG")
needs_bundle = pytest.mark.skipif(not BUNDLE, reason="ESTIA_NEXUS_CONFIG is not set")


@needs_bundle
def test_svg_is_built_from_description(tmp_path):
    from nicos_ess.estia.gui import synoptic_drawing

    fresh = tmp_path / "synoptic.svg"
    synoptic_drawing.main(["build", str(fresh), BUNDLE])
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
    assert drawing.sections == ["monolith", "bunker", "hall", "cave"]


def test_choppers_show_whether_they_are_in_phase():
    drawing = SVG.read_text()
    for chopper in ("bwc",):
        assert f"model={chopper}_phased/value" in drawing


def test_nothing_moves():
    drawing = document.load(SVG.read_bytes())
    assert [e.id for e in drawing.elements if e.track] == []
