import gc
import logging
import time
import weakref

import pytest

from nicos.clients.base import ConnectionData
from nicos.core.status import DISABLED, UNKNOWN
from nicos.guisupport.qt import QMenu, QObject, pyqtSignal, sip
from nicos.protocols.cache import OP_TELLOLD
from nicos_ess.gui.panels.synoptic import (
    SynopticBinding,
    SynopticPanel,
    _Binding,
    moves_without_values,
)
from nicos_ess.gui.synoptic import document
from nicos_ess.gui.synoptic.webview import SynopticWebView, _release_all
from test.nicos_ess.gui.doubles import DeviceSpec
from test.nicos_ess.gui.helpers import (
    get_panel_by_class,
    single_panel_guiconfig_string,
)
from test.nicos_ess.gui.synoptic import WEBENGINE_QT_MESSAGES

pytestmark = pytest.mark.qt_log_ignore(*WEBENGINE_QT_MESSAGES)

SYNOPTIC = "nicos_ess.gui.panels.synoptic.SynopticPanel"
DEVICES = "nicos_ess.gui.panels.devices.DevicesPanel"


@pytest.fixture(autouse=True)
def _release_pages():
    # A page that loads later would send messages to a view that is gone.
    yield
    _release_all()


@pytest.fixture(autouse=True)
def _no_cache_server(request, monkeypatch):
    # The fake daemon has no cache server and fails on evals it does not know.
    if "from_server" not in request.fixturenames:
        monkeypatch.setattr(SynopticBinding, "_ask_cache_server", lambda self, k: ())


SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100"
  xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape">
 <g inkscape:groupmode="layer" inkscape:label="main" id="main">
  <rect id="box" x="10" y="10" width="40" height="40"><desc>model=tas</desc></rect>
  <text id="val" x="60" y="40"><tspan>-</tspan><desc>model=tas/value</desc></text>
  <text id="pv" x="60" y="80"><tspan>-</tspan><desc>model=synpvs/cryo_t</desc></text>
  <text id="lab" x="60" y="20"><tspan>x</tspan><desc>model=tas/name</desc></text>
  <text id="typo" x="60" y="95"><tspan>-</tspan><desc>model=tsa/value</desc></text>
  <text id="st" x="130" y="95"><tspan>-</tspan><desc>model=tas/status</desc></text>
  <text id="sp" x="100" y="95"><tspan>-</tspan><desc>model=tas/speed</desc></text>
  <text id="nv" x="160" y="95"><tspan>-</tspan><desc>model=synpvs/never</desc></text>
  <text id="opt" x="190" y="95"><tspan>-</tspan><desc>model=julabo_9/value
optional=yes</desc></text>
  <line id="rail" x1="120" y1="20" x2="170" y2="20" style="stroke:#000000"/>
  <rect id="arm" x="115" y="15" width="10" height="10"><desc>model=tas/value
track=rail 0 10</desc></rect>
 </g>
</svg>"""


@pytest.fixture
def window(gui_window_factory, fake_daemon, tmp_path):
    svg = tmp_path / "s.svg"
    svg.write_bytes(SVG)
    fake_daemon.add_device(
        DeviceSpec(
            name="tas",
            valuetype=float,
            params={"value": 1.0, "status": (200, ""), "fmtstr": "%.1f", "unit": "mm"},
        ),
        setup="instrument",
        loaded=True,
    )
    fake_daemon.add_device(
        DeviceSpec(name="synpvs", valuetype=str, params={"status": (200, "")}),
        setup="instrument",
        loaded=True,
    )
    return gui_window_factory(
        guiconfig_string=single_panel_guiconfig_string(SYNOPTIC, svg=str(svg))
    )


def _panel(window):
    return get_panel_by_class(window, SYNOPTIC)


def _state(panel, model):
    return panel.view.state(model, "nothing")


def _text(panel, model):
    return panel.view.text(model)


class FakeClient(QObject):
    connected = pyqtSignal()
    disconnected = pyqtSignal()
    setup = pyqtSignal(object)
    isconnected = False

    def register(self, widget, key):
        pass

    def eval(self, *args, **kwds):
        return None


def test_status_and_value_follow_cache(window, fake_daemon, qtbot):
    panel = _panel(window)
    qtbot.waitUntil(lambda: _state(panel, "tas") is None, timeout=2000)
    qtbot.waitUntil(lambda: _text(panel, "tas/value") == "1.0 mm", timeout=2000)
    assert _state(panel, "tas/value") is None

    fake_daemon.push_cache("tas/status", (240, "limit"), timestamp=100.0)
    qtbot.waitUntil(lambda: _state(panel, "tas") == "error", timeout=2000)
    assert _state(panel, "tas/value") == "error"
    tip = panel.view.tooltip("tas")
    assert tip.startswith("<b>Fault: limit (since ") and "</b>" in tip


def test_moving_device_shows_target(window, fake_daemon, qtbot):
    panel = _panel(window)
    qtbot.waitUntil(lambda: _text(panel, "tas/value") == "1.0 mm", timeout=2000)
    fake_daemon.push_cache("tas/target", 9.0, timestamp=100.0)
    fake_daemon.push_cache("tas/value", 7.25, timestamp=100.0)
    qtbot.waitUntil(lambda: _text(panel, "tas/value") == "7.2 mm", timeout=2000)
    fake_daemon.push_cache("tas/status", (220, "moving"), timestamp=100.0)
    qtbot.waitUntil(
        lambda: _text(panel, "tas/value") == "7.2 mm → 9.0 mm", timeout=2000
    )
    assert _state(panel, "tas") == "busy"
    fake_daemon.push_cache("tas/status", (200, ""), timestamp=101.0)
    qtbot.waitUntil(lambda: _text(panel, "tas/value") == "7.2 mm", timeout=2000)
    assert _state(panel, "tas") is None


def test_unconnected_pv_reads_no_data(window, fake_daemon, qtbot):
    panel = _panel(window)
    fake_daemon.push_cache(
        "synpvs/cryo_t_status", (UNKNOWN, "not connected"), timestamp=100.0
    )
    qtbot.waitUntil(lambda: _text(panel, "synpvs/cryo_t") == "no data", timeout=2000)
    assert _state(panel, "synpvs/cryo_t") == "unknown"


def test_pv_monitor_keys(window, fake_daemon, qtbot):
    panel = _panel(window)
    fake_daemon.push_cache("synpvs/cryo_t_unit", "K", timestamp=100.0)
    fake_daemon.push_cache("synpvs/cryo_t", 4.123456, timestamp=100.0)
    fake_daemon.push_cache("synpvs/cryo_t_status", (200, ""), timestamp=100.0)
    qtbot.waitUntil(lambda: _text(panel, "synpvs/cryo_t") == "4.123 K", timeout=2000)
    assert _state(panel, "synpvs/cryo_t") is None

    fake_daemon.push_cache(
        "synpvs/cryo_t_status", (240, "disconnected"), timestamp=101.0
    )
    qtbot.waitUntil(lambda: _state(panel, "synpvs/cryo_t") == "error", timeout=2000)
    tip = panel.view.tooltip("synpvs/cryo_t")
    assert tip.startswith("<b>Fault: disconnected (since ")
    assert tip.endswith(
        '</b><br>4.123 K<br><span style="color:#6b747d">synpvs/cryo_t</span>'
    )


def test_click_on_unknown_device(window, monkeypatch):
    panel = _panel(window)
    shown = []
    monkeypatch.setattr(panel, "_say", shown.append)
    # There is no device list in this window.
    panel.view.activated.emit("synpvs/cryo_t")
    assert shown == ["synpvs is not a device of the loaded setups."]


def test_menu(window):
    panel = _panel(window)
    menu = QMenu()
    panel.fill_menu("tas/value", menu)
    assert [a.text() for a in menu.actions()] == [
        "Open tas…",
        "Plot history of tas",
        "What is this?",
    ]
    # There is no device list in this window.
    assert not any(a.isEnabled() for a in menu.actions()[:2])


def test_name_label(window, fake_daemon, qtbot):
    panel = _panel(window)
    assert _text(panel, "tas/name") == "tas"
    assert "tas/name" not in panel.client._reg_keys
    fake_daemon.push_cache("tas/status", (220, "moving"), timestamp=100.0)
    qtbot.waitUntil(lambda: _state(panel, "tas/name") == "busy", timeout=2000)
    assert _text(panel, "tas/name") == "tas"


def test_disconnect_greys_everything(window, qtbot):
    panel = _panel(window)
    qtbot.waitUntil(lambda: _state(panel, "tas") is None, timeout=2000)
    panel.client.disconnect()
    qtbot.waitUntil(lambda: _state(panel, "tas") == "unknown", timeout=2000)
    assert _state(panel, "tas/value") == "unknown"
    assert "no connection" in panel.view.tooltip("tas")
    assert panel.view.banner()
    assert "(read" in panel.view.tooltip("tas/value")

    panel.client.event_thread.join(timeout=1.0)
    panel.client.connect(ConnectionData("fake", 0, "test", "test"))
    qtbot.waitUntil(lambda: _state(panel, "tas") is None, timeout=2000)
    assert _state(panel, "tas/value") is None
    assert not panel.view.banner()


def test_tooltip_text_is_escaped(window, fake_daemon, qtbot):
    panel = _panel(window)
    fake_daemon.push_cache("tas/status", (240, "pos < limit & low"), timestamp=100.0)
    qtbot.waitUntil(
        lambda: "pos &lt; limit &amp; low" in panel.view.tooltip("tas"),
        timeout=2000,
    )


def test_missing_drawing(gui_window_factory, tmp_path):
    missing = tmp_path / "nope.svg"
    window = gui_window_factory(
        guiconfig_string=single_panel_guiconfig_string(SYNOPTIC, svg=str(missing))
    )
    assert str(missing) in _panel(window).error.text()


def test_only_device_and_key_models_are_bound(gui_window_factory, tmp_path, caplog):
    svg = tmp_path / "s.svg"
    svg.write_bytes(
        b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50">
         <rect id="a" width="5" height="5"><desc>model=tas</desc></rect>
         <rect id="b" width="5" height="5"><desc>model=eval:({x}+{y})>1</desc></rect>
        </svg>"""
    )
    window = gui_window_factory(
        guiconfig_string=single_panel_guiconfig_string(SYNOPTIC, svg=str(svg))
    )
    keys = set(_panel(window).client._reg_keys)
    assert "tas/status" in keys
    assert not [k for k in keys if "eval" in k]
    assert "cannot bind model=eval:({x}+{y})>1" in caplog.text
    assert _state(_panel(window), "eval:({x}+{y})>1") == "unknown"


def test_moves_without_values():
    drawing = document.load(
        b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50">
        <line id="rail" x1="0" y1="0" x2="50" y2="0"/>
        <rect id="a" width="5" height="5"><desc>model=bs
track=rail 0 1</desc></rect>
        <rect id="b" width="5" height="5"><desc>model=bs/value
track=rail 0 1</desc></rect>
        <rect id="c" width="5" height="5"><desc>model=ch
hollow=OFF</desc></rect>
        <rect id="d" width="5" height="5"><desc>model=valve
show=CLOSED</desc></rect>
        </svg>"""
    )
    problems = moves_without_values(drawing)
    assert [p.split(":")[0] for p in problems] == ["a", "c", "d"]


def test_format():
    binding = _Binding("gap/value")
    binding.value, binding.unit, binding.fmtstr = [1.234, 5.6], "mm", "%.3f"
    assert binding.text() == "[1.234, 5.6] mm"
    binding.format = "%.1f x %.1f"
    assert binding.text() == "1.2 x 5.6 mm"
    binding.value = 2.0
    binding.format = "%.2f"
    assert binding.text() == "2.00 mm"


def test_drawing_format(gui_window_factory, fake_daemon, tmp_path, qtbot):
    svg = tmp_path / "s.svg"
    svg.write_bytes(
        b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50">
        <text id="val" x="5" y="20"><tspan>-</tspan><desc>model=tas/value
format=%.3f</desc></text></svg>"""
    )
    fake_daemon.add_device(
        DeviceSpec(
            name="tas",
            valuetype=float,
            params={"value": 1.0, "status": (200, ""), "fmtstr": "%.1f", "unit": "mm"},
        ),
        setup="instrument",
        loaded=True,
    )
    window = gui_window_factory(
        guiconfig_string=single_panel_guiconfig_string(SYNOPTIC, svg=str(svg))
    )
    panel = _panel(window)
    qtbot.waitUntil(lambda: panel.view.text("tas/value") == "1.000 mm", timeout=2000)


@pytest.fixture
def with_device_list(gui_window_factory, fake_daemon, tmp_path, qtbot):
    svg = tmp_path / "s.svg"
    svg.write_bytes(SVG)
    fake_daemon.add_device(
        DeviceSpec(
            name="tas",
            valuetype=float,
            params={
                "value": 1.0,
                "status": (200, ""),
                "unit": "mm",
                "visibility": ("namespace", "devlist"),
            },
        ),
        setup="instrument",
        loaded=True,
    )
    fake_daemon.evals["session.getDevice('tas').classes"] = [
        "nicos.core.device.Moveable"
    ]
    window = gui_window_factory(
        guiconfig_string=(
            f"main_window = hsplit(\n"
            f"    panel({SYNOPTIC!r}, svg={str(svg)!r}),\n"
            f"    panel({DEVICES!r}),\n"
            ")\n"
            "windows = []\n"
            "tools = []\n"
            'options = {"facility": "ess",'
            ' "mainwindow_class": "nicos_ess.gui.mainwindow.MainWindow"}\n'
        )
    )
    devices = get_panel_by_class(window, DEVICES)
    qtbot.waitUntil(lambda: "tas" in devices._devinfo, timeout=2000)
    return get_panel_by_class(window, SYNOPTIC), devices


def test_click_opens_the_control_dialog(with_device_list):
    panel, devices = with_device_list
    panel.view.activated.emit("tas")
    dialog = devices._control_dialogs["tas"]
    assert dialog.isVisible()
    panel.view.activated.emit("tas")
    assert devices._control_dialogs["tas"] is dialog
    dialog.close()


def test_click_on_a_failed_device(with_device_list, monkeypatch):
    panel, devices = with_device_list
    devices._devinfo["tas"].failure = "no IOC"
    asked = []
    monkeypatch.setattr(devices, "askQuestion", lambda text: asked.append(text))
    panel.view.activated.emit("tas")
    assert "no IOC" in asked[0]
    assert "tas" not in devices._control_dialogs


def test_values_move_tracks(window, fake_daemon, qtbot):
    panel = _panel(window)
    qtbot.waitUntil(lambda: panel.view.position("tas/value") == 1.0, timeout=2000)
    fake_daemon.push_cache("tas/value", 5.0, timestamp=100.0)
    qtbot.waitUntil(lambda: panel.view.position("tas/value") == 5.0, timeout=2000)


def test_device_not_loaded(window, qtbot):
    panel = _panel(window)
    qtbot.waitUntil(lambda: _text(panel, "tsa/value") == "not loaded", timeout=2000)
    assert _state(panel, "tsa/value") == "unknown"
    qtbot.waitUntil(lambda: _state(panel, "julabo_9/value") == "absent", timeout=2000)
    assert _text(panel, "julabo_9/value") == "not loaded"
    assert "Not loaded: tsa" in panel.view.tooltip("tsa/value")
    assert _state(panel, "tas/value") is None


def test_device_loaded_again(window, fake_daemon, qtbot):
    panel = _panel(window)
    qtbot.waitUntil(lambda: _text(panel, "tsa/value") == "not loaded", timeout=2000)
    # NICOS drops the status from the cache on stop(), so none comes here.
    fake_daemon.add_device(
        DeviceSpec(
            name="tsa",
            valuetype=float,
            params={"value": 3.0, "fmtstr": "%.1f", "unit": "mm"},
        ),
        setup="optional",
        loaded=True,
    )
    fake_daemon.push_setup()
    qtbot.waitUntil(lambda: _text(panel, "tsa/value") == "3.0 mm", timeout=2000)
    assert "not loaded" not in panel.view.tooltip("tsa/value")
    assert _state(panel, "tsa/value") == "unknown"
    fake_daemon.push_cache("tsa/status", (200, ""), timestamp=100.0)
    qtbot.waitUntil(lambda: _state(panel, "tsa/value") is None, timeout=2000)


def test_device_loaded_again_forgets_the_old_device(window, monkeypatch):
    panel = _panel(window)
    binding = panel.binding._bindings["tas/value"][0]
    binding.unit, binding.fmtstr, binding.target = "deg", "%.3f", 7.0
    binding.description, binding.pv = "the old one", "OLD:PV"
    devices = [["other"]]
    monkeypatch.setattr(panel.client, "getDeviceList", lambda **kwds: list(devices[0]))
    panel.binding.check_devices()
    assert not binding.loaded
    devices[0] = ["other", "tas"]
    panel.binding.check_devices()
    assert binding.loaded
    assert (binding.unit, binding.fmtstr, binding.target) == (None, None, None)
    assert (binding.description, binding.pv) == ("", None)


def test_status_text(window, fake_daemon, qtbot):
    panel = _panel(window)
    qtbot.waitUntil(lambda: _text(panel, "tas/status") == "OK", timeout=2000)
    fake_daemon.push_cache("tas/status", (220, "3 of 4 channels are ON"), timestamp=1)
    qtbot.waitUntil(
        lambda: _text(panel, "tas/status") == "3 of 4 channels are ON", timeout=2000
    )
    assert _state(panel, "tas/status") == "busy"


def test_disabled_device(window, fake_daemon, qtbot):
    panel = _panel(window)
    qtbot.waitUntil(lambda: _text(panel, "tas/value") == "1.0 mm", timeout=2000)
    fake_daemon.push_cache("tas/status", (DISABLED, "off"), timestamp=100.0)
    qtbot.waitUntil(
        lambda: _text(panel, "tas/value") == "1.0 mm (disabled)", timeout=2000
    )
    fake_daemon.push_cache("tas/status", (200, ""), timestamp=101.0)
    qtbot.waitUntil(lambda: _text(panel, "tas/value") == "1.0 mm", timeout=2000)


def test_expired_value(window, fake_daemon, qtbot):
    panel = _panel(window)
    qtbot.waitUntil(lambda: _text(panel, "tas/value") == "1.0 mm", timeout=2000)
    fake_daemon.push_cache("tas/value", 1.0, timestamp=100.0, op=OP_TELLOLD)
    qtbot.waitUntil(lambda: _state(panel, "tas/value") == "unknown", timeout=2000)
    assert _text(panel, "tas/value") == "1.0 mm"
    assert "Old value" in panel.view.tooltip("tas/value")
    assert _state(panel, "tas") is None
    fake_daemon.push_cache("tas/value", None, timestamp=100.5, op=OP_TELLOLD)
    qtbot.wait(100)
    assert _text(panel, "tas/value") == "1.0 mm"
    fake_daemon.push_cache("tas/value", 2.0, timestamp=101.0)
    qtbot.waitUntil(lambda: _state(panel, "tas/value") is None, timeout=2000)
    assert _text(panel, "tas/value") == "2.0 mm"


def test_value_missing_from_cache(window, qtbot):
    panel = _panel(window)
    qtbot.waitUntil(lambda: _text(panel, "synpvs/never") == "no data", timeout=2000)
    assert _state(panel, "synpvs/never") == "unknown"


@pytest.mark.parametrize(
    "model, key",
    [
        ("tas", "tas"),
        ("tas/value", "tas"),
        ("tas/name", "tas"),
        ("synpvs/cryo_t", "synpvs.cryo_t"),
    ],
)
def test_history_key(model, key):
    assert SynopticPanel.history_key(model) == key


def test_click_on_a_pv_plots_its_history(window, monkeypatch):
    panel = _panel(window)
    plotted = []
    monkeypatch.setattr(panel, "_can_plot", lambda: True)
    monkeypatch.setattr(panel, "plot_history", plotted.append)
    panel.view.activated.emit("synpvs/cryo_t")
    assert plotted == ["synpvs/cryo_t"]


def test_tooltip_has_the_description(window, fake_daemon, qtbot):
    panel = _panel(window)
    fake_daemon.push_cache("tas/description", "Sample table rotation", timestamp=1)
    qtbot.waitUntil(
        lambda: "<i>Sample table rotation</i>" in panel.view.tooltip("tas"),
        timeout=2000,
    )


def _reconnect(panel, qtbot, while_away):
    panel.client.disconnect()
    qtbot.waitUntil(lambda: bool(panel.view.banner()), timeout=2000)
    while_away()
    panel.client.event_thread.join(timeout=1.0)
    panel.client.connect(ConnectionData("fake", 0, "test", "test"))
    qtbot.waitUntil(lambda: not panel.view.banner(), timeout=2000)


def test_value_dropped_while_disconnected(window, fake_daemon, qtbot):
    panel = _panel(window)
    qtbot.waitUntil(lambda: _text(panel, "tas/value") == "1.0 mm", timeout=2000)
    _reconnect(panel, qtbot, lambda: fake_daemon.cache.pop("tas/value"))
    qtbot.waitUntil(lambda: _state(panel, "tas/value") == "unknown", timeout=2000)
    assert _text(panel, "tas/value") == "1.0 mm"
    assert "Old value" in panel.view.tooltip("tas/value")


def test_status_dropped_while_disconnected(window, fake_daemon, qtbot):
    panel = _panel(window)
    qtbot.waitUntil(lambda: _state(panel, "tas") is None, timeout=2000)
    _reconnect(panel, qtbot, lambda: fake_daemon.cache.pop("tas/status"))
    qtbot.waitUntil(
        lambda: "no data" in panel.view.tooltip("tas").lower(), timeout=2000
    )
    assert "no connection" not in panel.view.tooltip("tas").lower()


def test_tooltip_starts_with_the_state(window, fake_daemon, qtbot):
    panel = _panel(window)
    qtbot.waitUntil(lambda: _text(panel, "tas/value") == "1.0 mm", timeout=2000)
    assert panel.view.tooltip("tas/value").startswith("<b>OK</b>")
    fake_daemon.push_cache("tas/target", 9.0, timestamp=100.0)
    fake_daemon.push_cache("tas/status", (220, "moving"), timestamp=100.0)
    qtbot.waitUntil(
        lambda: panel.view.tooltip("tas/value").startswith(
            "<b>Moving to 9.0 mm (since "
        ),
        timeout=2000,
    )


def test_parameter_without_status(window, fake_daemon):
    panel = _panel(window)
    fake_daemon.set_cache("tas/speed", 2.5)
    panel.binding.fetch()
    assert _state(panel, "tas/speed") is None
    assert _text(panel, "tas/speed") == "2.5"


def test_since_only_for_changes_seen(window, fake_daemon, qtbot):
    panel = _panel(window)
    fake_daemon.push_cache("tas/status", (240, "limit"), timestamp=time.time())
    qtbot.waitUntil(lambda: "(since" in panel.view.tooltip("tas"), timeout=2000)
    panel.binding.fetch()
    assert "(since" in panel.view.tooltip("tas")
    fake_daemon.set_cache("tas/status", (220, "moving"))
    panel.binding.fetch()
    assert "(since" not in panel.view.tooltip("tas")


def test_since_is_not_the_reconnect_time(window, fake_daemon, qtbot):
    panel = _panel(window)
    fake_daemon.set_cache("tas/status", (240, "limit"))
    panel.client.disconnect()
    qtbot.waitUntil(lambda: bool(panel.view.banner()), timeout=2000)
    panel.client.event_thread.join(timeout=1.0)
    panel.client.connect(ConnectionData("fake", 0, "test", "test"))
    qtbot.waitUntil(lambda: _state(panel, "tas") == "error", timeout=2000)
    qtbot.wait(200)
    assert "(since" not in panel.view.tooltip("tas")


VISIBILITY = "{n: list(d.visibility) for n, d in session.devices.items()}"
SE_SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 300">
 <rect id="se" x="20" y="20" width="560" height="260" style="fill:none">
  <desc>setups=julabo_*</desc></rect>
</svg>"""


@pytest.fixture
def julabo(gui_window_factory, fake_daemon, tmp_path):
    svg = tmp_path / "se.svg"
    svg.write_bytes(SE_SVG)
    fake_daemon.add_device(
        DeviceSpec(name="julabo_1_setpoint", valuetype=float, params={"value": 1.0}),
        setup="julabo_magio_1",
        loaded=True,
    )
    fake_daemon.evals[VISIBILITY] = {"julabo_1_setpoint": ["devlist"]}
    window = gui_window_factory(
        guiconfig_string=single_panel_guiconfig_string(SYNOPTIC, svg=str(svg))
    )
    return _panel(window)


def test_setups_region(gui_window_factory, fake_daemon, tmp_path, qtbot):
    svg = tmp_path / "se.svg"
    svg.write_bytes(SE_SVG)
    fake_daemon.add_device(
        DeviceSpec(
            name="julabo_1_setpoint",
            valuetype=float,
            params={"value": 30.0, "status": (200, ""), "fmtstr": "%.1f", "unit": "C"},
        ),
        setup="julabo_magio_1",
        loaded=True,
    )
    fake_daemon.add_device(
        DeviceSpec(
            name="julabo_1_version",
            valuetype=str,
            params={"value": "1.0", "status": (200, ""), "visibility": ()},
        ),
        setup="julabo_magio_1",
        loaded=True,
    )
    fake_daemon.evals[VISIBILITY] = {
        "julabo_1_setpoint": ["devlist", "namespace"],
        "julabo_1_version": [],
    }
    window = gui_window_factory(
        guiconfig_string=single_panel_guiconfig_string(SYNOPTIC, svg=str(svg))
    )
    view = _panel(window).view
    qtbot.waitUntil(lambda: bool(view.text("julabo_1_setpoint/value")), timeout=3000)
    ((_, devices),) = view.setup_blocks("se")
    assert [m for m, _ in devices] == ["julabo_1_setpoint/value"]
    assert view.text("julabo_1_setpoint/value") == "30.0 C"
    fake_daemon.push_setup(loaded=[])
    qtbot.waitUntil(lambda: view.setup_blocks("se") == [], timeout=3000)


def test_unloaded_setup_is_dropped_quietly(julabo, fake_daemon, qtbot, caplog):
    model = "julabo_1_setpoint/value"
    qtbot.waitUntil(lambda: model in julabo.binding._bound, timeout=3000)
    fake_daemon.push_setup(loaded=[])
    qtbot.waitUntil(lambda: model not in julabo.binding._bound, timeout=3000)
    fake_daemon.push_setup(loaded=[])
    qtbot.wait(200)
    assert "julabo_1_setpoint is not loaded" not in caplog.text


def test_reloaded_setup_registers_once(julabo, fake_daemon, qtbot):
    model = "julabo_1_setpoint/value"
    qtbot.waitUntil(lambda: model in julabo.binding._bound, timeout=3000)
    for _ in range(3):
        fake_daemon.push_setup(loaded=[])
        qtbot.waitUntil(lambda: model not in julabo.binding._bound, timeout=3000)
        fake_daemon.push_setup(loaded=["julabo_magio_1"])
        qtbot.waitUntil(lambda: model in julabo.binding._bound, timeout=3000)
    assert len(julabo.client._reg_keys[model]) == 1


def _server_query(keys):
    return (
        "(__import__('time').time(), [(k, session.cache.get_explicit(None, k))"
        f" for k in {keys!r}])"
    )


@pytest.fixture
def from_server(gui_window_factory, fake_daemon, tmp_path):
    """Open a drawing of tas/value whose value only the cache server has."""
    svg = tmp_path / "s.svg"
    svg.write_bytes(
        b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">
        <text id="v" x="10" y="40"><tspan>-</tspan><desc>model=tas/value</desc></text>
        </svg>"""
    )
    fake_daemon.add_device(
        DeviceSpec(name="tas", valuetype=float, params={"status": (200, "")}),
        setup="instrument",
        loaded=True,
    )

    def window(reply):
        fake_daemon.evals[_server_query(["tas/value"])] = (1000.0, reply)
        return gui_window_factory(
            guiconfig_string=single_panel_guiconfig_string(SYNOPTIC, svg=str(svg))
        )

    return window


def test_value_from_the_cache_server(from_server, qtbot):
    panel = _panel(from_server([("tas/value", (990.0, None, 7.5))]))
    qtbot.waitUntil(lambda: _text(panel, "tas/value") == "7.5", timeout=3000)
    assert _state(panel, "tas/value") is None


def test_expired_value_from_the_cache_server(from_server, qtbot):
    # The ttl has passed by the clock of the daemon.
    panel = _panel(from_server([("tas/value", (100.0, 60.0, 7.5))]))
    qtbot.waitUntil(lambda: _text(panel, "tas/value") == "7.5", timeout=3000)
    assert _state(panel, "tas/value") == "unknown"
    tip = panel.view.tooltip("tas/value")
    assert "Old value" in tip and "(read from " in tip
    assert panel.binding._bindings["tas/value"][0].value_time == 100.0


def test_pv_tooltip_names_the_pv(window, fake_daemon, qtbot):
    panel = _panel(window)
    fake_daemon.push_cache("synpvs/description", "Read-only PVs", timestamp=1)
    fake_daemon.push_cache("synpvs/pvs", {"cryo_t": "YMIR:Cryo:Temp"}, timestamp=1)
    qtbot.waitUntil(
        lambda: "PV YMIR:Cryo:Temp" in panel.view.tooltip("synpvs/cryo_t"),
        timeout=2000,
    )
    assert "Read-only PVs" not in panel.view.tooltip("synpvs/cryo_t")


def test_misspelt_start_area(gui_window_factory, tmp_path, caplog):
    svg = tmp_path / "s.svg"
    svg.write_bytes(
        b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 100">
        <rect id="a" x="0" y="0" width="300" height="100"><desc>section=a</desc></rect>
        </svg>"""
    )
    gui_window_factory(
        guiconfig_string=single_panel_guiconfig_string(
            SYNOPTIC, svg=str(svg), start="z"
        )
    )
    assert "has no area start='z'" in caplog.text


def test_closed_view_lets_go_of_the_client(qtbot):
    client = FakeClient()
    view = SynopticWebView()
    view.load(
        b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">
         <rect id="a" width="5" height="5"><desc>model=tas/value</desc></rect>
        </svg>"""
    )
    binding = weakref.ref(SynopticBinding(view, client, logging.getLogger("t")))
    view.release()
    sip.delete(view)
    del view
    gc.collect()
    assert binding() is None
    # These signals reached the deleted view before.
    client.connected.emit()
    client.disconnected.emit()


def test_nothing_looks_live_before_connecting(qtbot):
    view = SynopticWebView()
    qtbot.addWidget(view)
    view.load(
        b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50">
         <line id="rail" x1="0" y1="40" x2="100" y2="40"/>
         <rect id="car" width="5" height="5"><desc>model=car/value
track=rail 0 10</desc></rect>
        </svg>"""
    )
    binding = SynopticBinding(view, FakeClient(), logging.getLogger("t"))
    assert view.banner().startswith("Not connected to NICOS yet")
    assert view.state("car/value") == "unknown"
    assert view.position("car/value") is None
    del binding
    view.release()
