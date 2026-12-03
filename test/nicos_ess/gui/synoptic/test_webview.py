import json
import shutil
import subprocess
from pathlib import Path

import pytest

from nicos.core.status import ERROR
from nicos_ess.gui.panels.synoptic import SynopticBinding
from nicos_ess.gui.synoptic.webview import PAGE, SynopticWebView, _release_all
from test.nicos_ess.gui.doubles import DeviceSpec

from ..helpers import single_panel_guiconfig_string
from . import WEBENGINE_QT_MESSAGES
from .test_document import UNNAMED

ROOT = Path(__file__).resolve().parents[4]
LOKI = ROOT / "nicos_ess/loki/gui/synoptic.svg"
WEB = ROOT / "nicos_ess/gui/synoptic/web"
pytestmark = pytest.mark.qt_log_ignore(*WEBENGINE_QT_MESSAGES)
NODE = shutil.which("node")


@pytest.fixture(autouse=True, scope="module")
def _release_pages():
    # A page that is still rendering would warn in a later test.
    yield
    _release_all()


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_page_is_built_from_sources():
    script = (
        f"import {{ bundle, PAGE }} from {json.dumps(str(WEB / 'build.mts'))};"
        "process.stdout.write(JSON.stringify([bundle(), PAGE]));"
    )
    out = subprocess.run(
        [NODE, "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    ).stdout
    bundle, page = json.loads(out)
    assert (WEB / "dist/synoptic.js").read_text() == bundle, (
        "rebuild: node nicos_ess/gui/synoptic/web/build.mts"
    )
    assert PAGE.read_text() == page


@pytest.mark.skipif(NODE is None, reason="node is not installed")
@pytest.mark.parametrize("tests", ["cases", "renderer", "page"])
def test_page(tests):
    # The browser tests skip themselves without Chrome.
    result = subprocess.run(
        [NODE, "--test", str(WEB / f"{tests}.test.mts")],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    failed = [ln for ln in result.stdout.splitlines() if "not ok" in ln]
    assert result.returncode == 0, "\n".join(failed) or result.stdout[-3000:]


def page(qtbot, view, script):
    got = []
    view.run_js(script, got.append)
    qtbot.waitUntil(lambda: bool(got), timeout=10000)
    return got[0]


def drawn(qtbot, view, script, expected, timeout=30000):
    """Wait until ``script`` evaluates to ``expected``.  The script sees the
    drawing of the page as ``s``."""
    probe = f"(() => {{ const s = window.page && page.synoptic; return s ? ({script}) : null; }})()"
    qtbot.waitUntil(lambda: page(qtbot, view, probe) == expected, timeout=timeout)


@pytest.fixture
def web(qtbot):
    view = SynopticWebView(animation_ms=0)
    qtbot.addWidget(view)
    view.resize(1446, 800)
    view.show()
    return view


def test_calls_before_and_after_the_page_loads(qtbot, web):
    web.load(str(LOKI))
    web.set_state("bwc1_speed/value", "error")
    web.set_text("bwc1_speed/value", "13.2 Hz")
    with qtbot.waitSignal(web.shown, timeout=30000):
        pass
    web.set_state("foc1", "warn")
    drawn(qtbot, web, "document.querySelectorAll('[data-mark]').length", 2)
    drawn(
        qtbot,
        web,
        "getComputedStyle(document.getElementById(s.core.groupShapes.get('bwc1')[0])).fill",
        "rgb(211, 47, 47)",
    )
    tiles = page(
        qtbot,
        web,
        "[...document.querySelectorAll('[data-area]')].map((t) => t.dataset.area + ':' + t.textContent)",
    )
    assert any(t.startswith("bunker:") and t.endswith(" 1 ") for t in tiles), tiles
    texts = page(
        qtbot,
        web,
        "page.synoptic.core.byModel.get('bwc1_speed/value').map((i) => "
        "[...document.getElementById(i).childNodes].filter((n) => n.nodeName !== 'desc')"
        ".map((n) => n.textContent).join('').trim())",
    )
    assert texts == ["13.2 Hz"] * 3
    assert web.state("bwc1_speed/value") == "error"
    assert web.text("bwc1_speed/value") == "13.2 Hz"


def test_click_and_menu(qtbot, web):
    web.load(str(LOKI))
    drawn(qtbot, web, "true", True)
    with qtbot.waitSignal(web.activated, timeout=5000) as clicked:
        web.run_js(
            "page.synoptic.dispatchEvent(new CustomEvent('activate', {detail: 'bwc1'}))"
        )
    assert clicked.args == ["bwc1"]
    actions = []
    web.menu_requested.connect(lambda model, menu: actions.append((model, menu)))
    web.run_js(
        "page.synoptic.dispatchEvent(new CustomEvent('menu', "
        "{detail: {model: 'bwc1', x: 10, y: 10}}))"
    )
    qtbot.waitUntil(lambda: bool(actions), timeout=5000)
    assert actions[0][0] == "bwc1"
    web._menu.close()


def test_reloaded_page_gets_everything_again(qtbot, web):
    web.load(str(LOKI))
    web.set_state("bwc1_speed/value", "error")
    drawn(qtbot, web, "s.core.states.get('bwc1_speed/value')", "error")
    with qtbot.waitSignal(web.shown, timeout=30000):
        web.web.reload()
    drawn(qtbot, web, "s.core.states.get('bwc1_speed/value')", "error")


def test_setups_region_without_an_id(qtbot, web, tmp_path):
    # The page ignores the first state because the region does not list the
    # model yet.  The calls are replayed in the order of the latest call.
    svg = tmp_path / "unnamed.svg"
    svg.write_bytes(UNNAMED)
    web.load(str(svg))
    web.set_state("j_t/value", "warn")
    web.set_setup_blocks("_note5", [("Julabo", [("j_t/value", "T")])])
    web.set_state("j_t/value", "error")
    drawn(qtbot, web, "s.core.areaCounts()", [["a", "Spaced Title", {"error": 1}]])


def test_panel_draws_device_state(
    gui_window_factory, fake_daemon, tmp_path, qtbot, monkeypatch
):
    monkeypatch.setattr(SynopticBinding, "_ask_cache_server", lambda self, k: ())
    # LoKI has a setups= region, so the panel asks for the device visibility.
    fake_daemon.evals[
        "{n: list(d.visibility) for n, d in session.devices.items()}"
    ] = {}
    svg = tmp_path / "s.svg"
    svg.write_bytes(LOKI.read_bytes())
    fake_daemon.add_device(
        DeviceSpec(
            name="heavy_shutter",
            valuetype=str,
            params={
                "value": "Closed",
                "status": (ERROR, "stuck"),
                "fmtstr": "%s",
                "unit": "",
            },
        ),
        setup="instrument",
        loaded=True,
    )
    window = gui_window_factory(
        guiconfig_string=single_panel_guiconfig_string(
            "nicos_ess.gui.panels.synoptic.SynopticPanel", svg=str(svg)
        )
    )
    (view,) = window.findChildren(SynopticWebView)
    qtbot.waitUntil(lambda: view.state("heavy_shutter/value") == "error", timeout=10000)
    drawn(
        qtbot,
        view,
        "getComputedStyle(document.getElementById(s.core.byModel.get('heavy_shutter/value')[0])).fill",
        "rgb(211, 47, 47)",
    )
    # Closing the window deletes the view without a close event.
    view.release()


def test_page_warnings(qtbot, web, tmp_path):
    # Only the page knows the geometry, so only the page can tell that a
    # device lies outside every area.
    svg = tmp_path / "outside.svg"
    svg.write_bytes(
        b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">
         <rect id="a" x="0" y="0" width="90" height="90"><desc>section=a</desc></rect>
         <rect id="pump" x="120" y="10" width="20" height="20"><desc>model=pump</desc></rect>
        </svg>"""
    )
    with qtbot.waitSignal(web.warned, timeout=30000) as warned:
        web.load(str(svg))
    assert warned.args == [
        ["model=pump is drawn in no area (section): its faults are not counted"]
    ]
