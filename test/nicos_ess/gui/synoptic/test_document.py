from nicos_ess.gui.synoptic import document


def by_id(drawing, element_id):
    return next(e for e in drawing.elements if e.id == element_id)


def test_parse_annotations():
    assert document.parse_annotations("model=a/value\n section = b\nfoo") == {
        "model": "a/value",
        "section": "b",
    }
    assert document.parse_annotations(None) == {}


def test_aliases_are_not_resolved():
    svg = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">
     <rect id="c" width="5" height="5"><desc>model=$power$</desc></rect></svg>"""
    assert document.load(svg).models == ["$power$"]


def test_symbols_layer_is_ignored():
    svg = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50"
      xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"
      xmlns:xlink="http://www.w3.org/1999/xlink">
     <g inkscape:groupmode="layer" inkscape:label="symbols" id="symbols">
      <rect id="m" width="5" height="5"><desc>model=master</desc></rect>
     </g>
     <use id="pump" xlink:href="#m"><desc>model=pump</desc></use>
    </svg>"""
    drawing = document.load(svg)
    assert drawing.models == ["pump"]
    assert drawing.warnings == []


def test_ignored_annotations_are_reported():
    svg = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50"
      xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape">
     <g inkscape:groupmode="layer" id="L"><desc>section=cave</desc>
      <g id="outer"><desc>model=pump</desc>
       <rect id="inner" width="5" height="5"><desc>model=valve</desc></rect>
      </g>
     </g>
    </svg>"""
    drawing = document.load(svg)
    assert drawing.warnings == [
        "L: annotations on a layer are ignored (section=cave)",
        "inner: annotations inside the annotated outer are ignored (model=valve)",
    ]
    assert drawing.models == ["pump"]


TRACKED = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">
 <line id="rail" x1="20" y1="50" x2="120" y2="50" style="stroke:#000000"/>
 <rect id="arm" x="15" y="45" width="10" height="10"><desc>model=bs/value
track=rail 0 1000</desc></rect>
 <path id="rail2" d="m 150,10 v 80" style="stroke:#000000"/>
 <rect id="blade" x="145" y="5" width="10" height="10"><desc>model=sh/value
track=rail2 Closed:0 Opened:1</desc></rect>
 <rect id="lost" width="5" height="5"><desc>model=x/value
track=nope 0 1</desc></rect>
 <path id="curve" d="M 0,0 C 10,10 20,10 30,0"/>
 <rect id="bent" width="5" height="5"><desc>model=y/value
track=curve 0 1</desc></rect>
</svg>"""


def test_tracks_are_read():
    drawing = document.load(TRACKED)
    arm = by_id(drawing, "arm").track
    assert (arm.rail, arm.low, arm.high, arm.model) == ("rail", 0, 1000, None)
    blade = by_id(drawing, "blade").track
    assert blade.states == {"Closed": 0, "Opened": 1}


def test_unusable_tracks_are_reported():
    drawing = document.load(TRACKED)
    assert by_id(drawing, "lost").track is None
    assert by_id(drawing, "bent").track is None
    assert drawing.warnings == [
        "lost: track rail #nope does not exist",
        "bent: track rail #curve is not a straight line",
    ]


def test_turns():
    svg = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
 <circle id="c" cx="50" cy="40" r="1"/>
 <rect id="r" x="0" y="0" width="1" height="1"/>
 <path id="line" d="M 0,0 L 10,0"/>
 <rect id="ok" x="60" y="40" width="5" height="5"><desc>turn=c -1 tank/value</desc></rect>
 <rect id="square" x="60" y="40" width="5" height="5"><desc>turn=r 1</desc></rect>
 <rect id="nowhere" x="60" y="40" width="5" height="5"><desc>turn=nope 1</desc></rect>
 <rect id="both" x="60" y="40" width="5" height="5"><desc>model=b
track=line 0 1
turn=c 1</desc></rect>
 <rect id="what" x="60" y="40" width="5" height="5"><desc>turn=c fast</desc></rect>
</svg>"""
    drawing = document.load(svg)
    ok = by_id(drawing, "ok").track
    assert (ok.rail, ok.turn, ok.model) == ("c", -1.0, "tank/value")
    assert by_id(drawing, "both").track.turn is None
    assert "square: turn pivot #r is not a circle" in drawing.warnings
    assert "nowhere: turn pivot #nope does not exist" in drawing.warnings
    assert "both: turn= is ignored because track= is set" in drawing.warnings
    assert "what: cannot read turn=c fast" in drawing.warnings
    assert "tank/value" in drawing.models


def test_track_of_another_model():
    svg = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">
     <line id="rail" x1="0" y1="50" x2="100" y2="50"/>
     <rect id="bank" width="5" height="5"><desc>model=hv_bank0
track=rail 10 5010 detector_carriage/value</desc></rect>
    </svg>"""
    drawing = document.load(svg)
    bank = by_id(drawing, "bank")
    assert bank.model == "hv_bank0"
    assert bank.track.model == "detector_carriage/value"
    assert drawing.models == ["detector_carriage/value", "hv_bank0"]


def test_check(tmp_path):
    from nicos_ess.gui.synoptic.__main__ import check, main

    setups = tmp_path / "setups"
    setups.mkdir()
    (setups / "inst.py").write_text(
        "description = 'test'\n"
        "devices = dict(\n"
        "    tas=device('nicos.devices.generic.VirtualMotor', unit='mm',"
        " abslimits=(0, 1)),\n"
        "    synpvs=device('nicos_ess.devices.epics.pv_monitor.EpicsPvMonitor',"
        " pvs={'cryo_t': 'X:T'}),\n"
        ")\n"
    )
    svg = tmp_path / "s.svg"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
        "<rect id='a' width='1' height='1'><desc>model=tas/value</desc></rect>"
        "<rect id='b' width='1' height='1'><desc>model=tsa/value</desc></rect>"
        "<rect id='c' width='1' height='1'><desc>model=synpvs/cryo_t</desc></rect>"
        "<rect id='d' width='1' height='1'><desc>model=synpvs/cryo_x</desc></rect>"
        "</svg>"
    )
    assert check(str(svg), [str(setups)]) == [
        "model=synpvs/cryo_x names no PV alias of synpvs",
        "model=tsa/value names no device of the setups",
    ]
    assert main([str(svg), "--check", "--setups", str(setups)]) == 1


SVGSYNOPTIC = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 200"
 xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape">
 <g inkscape:groupmode="layer" inkscape:label="main" id="main">
  <g id="area"><desc>section=detector Detector</desc>
   <rect id="det" x="20" y="20" width="30" height="30"><desc>model=det</desc></rect>
  </g>
  <text id="t" x="10" y="190"><desc>model=t/value
alarm=t/alarm</desc>v2</text>
  <path id="rail" d="m 50,150 400,0"/>
  <rect id="arm" x="45" y="145" width="10" height="10"><desc>model=arm/value
track=rail 0 1</desc></rect>
 </g>
</svg>"""


def test_svgsynoptic_drawing():
    drawing = document.load(SVGSYNOPTIC)
    assert drawing.models == ["arm/value", "det", "t/value"]
    area = by_id(drawing, "area")
    assert (area.section, area.title) == ("detector", "Detector")
    assert drawing.warnings == ["t: alarm= is not supported and is ignored"]
    assert by_id(drawing, "arm").track is not None


def test_xml_declaration_and_foreign_namespaces():
    svg = (
        b'<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n'
        b"<!-- Generator: Adobe Illustrator -->\n"
        b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:i="http://ns.adobe.com/AdobeIllustrator/10.0/"'
        b' viewBox="0 0 10 10"><g i:extraneous="self">'
        b'<rect id="r" width="1" height="1"><desc>model=r</desc></rect></g></svg>'
    )
    assert document.load(svg).models == ["r"]


# web/renderer.test.mts has the same drawing, because the page has to name
# unnamed elements like this module does.
UNNAMED = b"""<svg xmlns="http://www.w3.org/2000/svg"
 xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" viewBox="0 0 200 100">
 <g inkscape:groupmode="layer" inkscape:label="L"><desc>model=x</desc>
  <line id="r" x1="60" y1="50" x2="90" y2="50" style="stroke:#000"/>
  <rect x="5" y="5" width="190" height="90" style="fill:#eee"><desc>section=a  Spaced Title </desc></rect>
  <rect x="20" y="20" width="10" height="10"><desc>model=v
optional=true</desc></rect>
  <rect id="named" x="40" y="20" width="10" height="10"><desc>model=w</desc></rect>
  <rect x="60" y="45" width="10" height="10"><desc>track=r 0 10</desc></rect>
  <rect x="10" y="60" width="30" height="20" style="fill:#fff"><desc>setups=julabo_*</desc></rect>
 </g></svg>"""


def test_unnamed_elements():
    drawing = document.load(UNNAMED)
    ids = {e.id: e for e in drawing.elements}
    assert sorted(ids) == ["_note1", "_note2", "_note4", "_note5", "named"]
    assert ids["_note1"].title == "Spaced Title"
    assert drawing.is_optional("v")
    assert drawing.setup_regions() == [("_note5", ("julabo_*",))]
    assert "_note4: track= or turn= is ignored because no model moves it" in (
        drawing.warnings
    )
    assert ids["_note4"].track is None


SIGNS_AND_FORMATS = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100"
  xmlns:xlink="http://www.w3.org/1999/xlink">
 <rect id="cave" width="100" height="100"><desc>section=cave Sample cave</desc></rect>
 <text id="gap"><desc>model=slit/value
format=%.1f x %.1f</desc></text>
 <text id="gap2"><desc>model=slit/value
format=%.2f x %.2f</desc></text>
 <text id="bad"><desc>model=t/value
format=%.1f %q</desc></text>
 <text id="none"><desc>model=u/value
format=mm</desc></text>
 <g id="blocked"><desc>model=valve/value
show=CLOSED TRIPPED</desc><text>Beam blocked</text></g>
 <a id="to_cave" xlink:href="#cave"><rect width="5" height="5"/></a>
 <a id="away" href="https://example.org/"><rect width="5" height="5"/></a>
 <a id="lost" href="#tank"><rect width="5" height="5"/></a>
</svg>"""


def test_signs_and_formats_are_read():
    drawing = document.load(SIGNS_AND_FORMATS)
    assert by_id(drawing, "blocked").show == ("CLOSED", "TRIPPED")
    assert drawing.formats() == {"slit/value": "%.1f x %.1f"}


def test_unusable_formats_and_links_are_reported():
    drawing = document.load(SIGNS_AND_FORMATS)
    assert [w.split(":")[0] for w in drawing.warnings] == [
        "gap2",
        "bad",
        "none",
        "away",
        "lost",
    ]
    assert "unsupported format character 'q'" in drawing.warnings[1]
    assert drawing.warnings[2].endswith("(it has no %)")
    assert "https://example.org/" in drawing.warnings[3]
    assert by_id(drawing, "bad").format is None
