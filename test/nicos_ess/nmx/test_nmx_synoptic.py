import os
from pathlib import Path

import pytest

from nicos_ess.gui.synoptic import document

ROOT = Path(__file__).resolve().parents[3]
SVG = ROOT / "nicos_ess/nmx/gui/synoptic.svg"
SETUPS = ROOT / "nicos_ess/nmx/setups"
SAMPLE_ENVIRONMENT = ROOT / "nicos_ess/sample_environment/setups"
BUNDLE = os.environ.get("NMX_NEXUS_CONFIG")
needs_bundle = pytest.mark.skipif(not BUNDLE, reason="NMX_NEXUS_CONFIG is not set")


@needs_bundle
def test_svg_is_built_from_description(tmp_path):
    from nicos_ess.nmx.gui import synoptic_drawing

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
    assert drawing.sections == ["bunker", "guide", "cave", "sample"]


def test_choppers_show_whether_they_are_in_phase():
    drawing = SVG.read_text()
    for chopper in ("wls1", "wls2a", "wls2b"):
        assert f"model={chopper}_chopper_phased/value" in drawing


def test_nothing_moves():
    drawing = document.load(SVG.read_bytes())
    assert [e.id for e in drawing.elements if e.track] == []


@needs_bundle
def test_beam_order_matches_bundle():
    from nicos_ess.gui.synoptic.kit import NexusConfig

    # These are the components whose order the drawing claims.
    names = [
        "beam_monitor_1",
        "WLS-1_chopper",
        "WLS-2A_chopper",
        "slit_1",
        "slit_2",
        "pinhole",
    ]
    at = NexusConfig(BUNDLE).positions(names)
    along = [at[name][2] for name in names]
    assert along == sorted(along)
