import xml.etree.ElementTree as ET

import pytest

from nicos_ess.gui.synoptic import document
from nicos_ess.gui.synoptic.kit import (
    Area,
    Instrument,
    Monitor,
    ReadoutPanel,
    SampleStack,
    SetupPanel,
    Slit,
    Valve,
    build,
)


def build_with_panel(panel):
    return build(Instrument("I", "test", [Area("One", "one", below=[panel])]))


def test_panels_in_a_list_go_side_by_side():
    a = SetupPanel("A", ["x"], width=300, height=190)
    b = SetupPanel("B", ["y"], width=300, height=190)
    root = build(Instrument("I", "test", [Area("One", "one", below=[[a, b]])])).root
    regions = sorted(
        (el for el in root.iter() if "setups=" in (el.findtext("{*}desc") or "")),
        key=lambda el: el.findtext("{*}desc"),
    )
    xs = [float(el.get("x")) for el in regions]
    assert xs[1] >= xs[0] + 300
    assert not document.load(ET.tostring(root)).warnings
    with pytest.raises(ValueError, match="side by side"):
        build(Instrument("I", "test", [Area("One", "one", below=[a, b])]))


def test_components_take_any_device_names():
    area = Area(
        "Pinhole",
        "pinhole",
        beam=[
            Monitor("M1", rows=[("HV", "monitor_1_high_voltage/value")]),
            Slit(title="Slit 1", rows=[("gap", "slit_1_hori_gap/value")]),
            SampleStack(None, ("sample_x",)),
            Valve("gv/value", "Gate valve"),
        ],
    )
    svg = ET.tostring(build(Instrument("ODIN", "imaging", [area])).root)
    assert {
        "monitor_1_high_voltage/value",
        "slit_1_hori_gap/value",
        "sample_x/value",
        "gv",
        "gv/value",
    } <= set(document.load(svg).models)


def test_area_with_unknown_order_says_so():
    area = Area("Pinhole", "pinhole", beam=[Slit("s")], order_known=False)
    svg = ET.tostring(build(Instrument("ODIN", "imaging", [area])).root)
    assert b"order along the beam not documented" in svg
    assert b"in beam order where it is known" in svg


def test_valve_keeps_pv_monitor_keys():
    valve = Valve("synpvs/gate", "Gate", interlock="ilk/value")
    assert (valve.model, valve.interlock) == ("synpvs/gate", "ilk")


def test_many_monitor_rows_keep_the_row_under_the_beam_free():
    rows = [(f"r{k}", f"d{k}/value") for k in range(8)]
    assert "under" in Monitor("M", rows=rows).extents()
    assert "under" not in Monitor("M", rows=rows[:3]).extents()


def test_monitor_needs_power_or_rows():
    with pytest.raises(ValueError, match="power= or rows="):
        Monitor("M", rows=[]).extents()


def test_readout_panel_reports_contents_that_do_not_fit():
    many_rows = [(f"n{k}", "s", [("a", "m/value", 13)], []) for k in range(6)]
    with pytest.raises(ValueError, match="high"):
        build_with_panel(ReadoutPanel("P", many_rows))
    wide = [("n", "s", [("a", "m/value", 13)], [(f"x{k}", "m") for k in range(6)])]
    with pytest.raises(ValueError, match="wide"):
        build_with_panel(ReadoutPanel("P", wide, width=400))
    cells = [(f"T{k}", f"t{k}", f"t{k}/value") for k in range(8)]
    with pytest.raises(ValueError, match="cells do not fit"):
        build_with_panel(ReadoutPanel("P", [], ("Box", cells), width=500))
    with pytest.raises(ValueError, match="cells do not fit"):
        build_with_panel(ReadoutPanel("P", [], ("Box", [])))
