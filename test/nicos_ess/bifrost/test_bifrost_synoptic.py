import os
from pathlib import Path

import pytest

from nicos_ess.gui.synoptic import document

ROOT = Path(__file__).resolve().parents[3]
SVG = ROOT / "nicos_ess/bifrost/gui/synoptic.svg"
SETUPS = ROOT / "nicos_ess/bifrost/setups"
SAMPLE_ENVIRONMENT = ROOT / "nicos_ess/sample_environment/setups"
BUNDLE = os.environ.get("BIFROST_NEXUS_CONFIG")
needs_bundle = pytest.mark.skipif(not BUNDLE, reason="BIFROST_NEXUS_CONFIG is not set")


@needs_bundle
def test_svg_is_built_from_description(tmp_path):
    from nicos_ess.bifrost.gui import synoptic_drawing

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
    assert drawing.sections == ["bunker", "guide", "sample", "secondary"]


def test_choppers_show_whether_they_are_in_phase():
    drawing = SVG.read_text()
    for chopper in ("psc1", "psc2", "foc1", "foc2", "bwc1", "bwc2"):
        assert f"model={chopper}_chopper_phased/value" in drawing


@needs_bundle
def test_tank_geometry_comes_from_bundle():
    from nicos_ess.bifrost.gui.synoptic_drawing import tank_geometry
    from nicos_ess.gui.synoptic.kit import NexusConfig

    tank = tank_geometry(NexusConfig(BUNDLE))
    assert sorted(tank.analysers) == list(range(1, 10))
    assert all(len(a) == 5 for a in tank.analysers.values())
    assert [round(e, 1) for e in tank.energies] == [2.7, 3.2, 3.8, 4.4, 5.0]
    assert tank.turn == pytest.approx(-1)
    assert all(t[1] < -1 for ts in tank.triplets.values() for t in ts)


def test_tank_turns_with_its_rotation():
    drawing = document.load(SVG.read_bytes())
    turns = [e for e in drawing.elements if e.track and e.track.turn]
    assert {e.model for e in turns} == {None, "elastic_monitor"}
    assert {e.track.model for e in turns} == {"detector_tank_rotation/value"}
    assert {e.track.turn for e in turns} == {-1.0}


def test_tank_readback_belongs_to_tank_rotation():
    from nicos_ess.bifrost.gui.synoptic_drawing import TANK_READBACK

    setup = (SETUPS / "motion_cabinet_3.py").read_text()
    pv = TANK_READBACK.removesuffix(".RBV")
    assert f'motorpv="{pv}"' in setup
    assert "detector_tank_rotation=device(" in setup
