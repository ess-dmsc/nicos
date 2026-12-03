import os
from pathlib import Path

import pytest

from nicos_ess.gui.synoptic import document

ROOT = Path(__file__).resolve().parents[3]
SVG = ROOT / "nicos_ess/odin/gui/synoptic.svg"
SETUPS = ROOT / "nicos_ess/odin/setups"
SAMPLE_ENVIRONMENT = ROOT / "nicos_ess/sample_environment/setups"
BUNDLE = os.environ.get("ODIN_NEXUS_CONFIG")
needs_bundle = pytest.mark.skipif(not BUNDLE, reason="ODIN_NEXUS_CONFIG is not set")


@needs_bundle
def test_svg_is_built_from_description(tmp_path):
    from nicos_ess.odin.gui import synoptic_drawing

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
    assert drawing.sections == [
        "source",
        "bunker",
        "guide",
        "optics",
        "sample",
        "detectors",
    ]


def test_choppers_show_whether_they_are_in_phase():
    drawing = SVG.read_text()
    for chopper in (
        "wfmc1",
        "wfmc2",
        "foc1",
        "bpc1",
        "foc2",
        "bpc2",
        "foc3",
        "foc4",
        "foc5",
    ):
        assert f"model={chopper}_chopper_phased/value" in drawing


def test_nothing_moves():
    drawing = document.load(SVG.read_bytes())
    assert [e.id for e in drawing.elements if e.track] == []


@needs_bundle
def test_beam_order_matches_bundle():
    from nicos_ess.gui.synoptic.kit import NexusConfig

    # Monitor 2 and the heavy shutter are left out, because the drawing marks
    # their order as disputed. The beam limiters are left out, because their
    # order is not documented.
    beam_order = [
        "wfm1",
        "wfm2",
        "beam_monitor_1",
        "foc1",
        "bpc1",
        "foc2",
        "bpc2",
        "foc3",
        "foc4",
        "foc5",
        "beam_monitor_3",
        "experiment_shutter",
        "pinhole_1",
        "col_slit_1",
    ]
    names = [*beam_order, "beam_monitor_2", "heavy_shutter", "col_slit_2", "col_slit_3"]
    z = {name: p[2] for name, p in NexusConfig(BUNDLE).positions(names).items()}
    order = [z[name] for name in beam_order]
    assert order == sorted(order)
    # If the bundle changes the order of these two, check it against the SSDD
    # and update the drawing.
    assert z["foc3"] < z["beam_monitor_2"] < z["heavy_shutter"] < z["foc4"]
    assert z["col_slit_1"] == z["col_slit_2"] == z["col_slit_3"]
