"""The synoptic page in a QWebEngineView.

The page in ``web/dist`` draws the drawing.  It is built by ``web/build.mts``
and committed, so no node is needed at run time.  The view and the page
exchange JSON messages, see ``web/page.mts``.

The view keeps the latest call per model and kind, so that a page that loads
or reloads later gets all of it, and so that Python can tell what the page
shows.
"""

import atexit
import importlib
import json
import weakref
from pathlib import Path

from nicos.guisupport.qt import (
    QT_VER,
    QApplication,
    QMenu,
    QObject,
    QPoint,
    Qt,
    QTimer,
    QUrl,
    QVBoxLayout,
    QWebEngineView,
    QWidget,
    pyqtSignal,
    pyqtSlot,
    sip,
)
from nicos_ess.gui.synoptic import document

if QWebEngineView is None:
    raise ImportError("the synoptic needs QtWebEngine")
QWebChannel = importlib.import_module(f"PyQt{QT_VER}.QtWebChannel").QWebChannel
PAGE = Path(__file__).parent / "web" / "dist" / "synoptic.html"

_VIEWS = weakref.WeakSet()


def _release_all():
    """Delete every web page while Qt still runs.

    QtWebEngine wants its pages deleted before its profile, otherwise it
    warns and Qt 6 crashes.  This runs when the application quits, and at
    exit at the latest.
    """
    for view in list(_VIEWS):
        view.release()
    app = QApplication.instance()
    for widget in app.allWidgets() if app is not None else ():
        if isinstance(widget, QWebEngineView) and not sip.isdeleted(widget):
            sip.delete(widget)


atexit.register(_release_all)


class _Host(QObject):
    """Receives the messages of the page.

    The object belongs to the web channel, which lives as long as the page.
    A message that the page sends while the view closes still finds it, and
    is dropped once the view is gone.
    """

    def __init__(self, view, channel):
        super().__init__(channel)
        self._view = view

    @pyqtSlot(str)
    def receive(self, text):
        view = self._view
        if view is not None and not sip.isdeleted(view):
            view._received(json.loads(text))


class SynopticWebView(QWidget):
    """A synoptic drawing drawn by the page and fed with the ``set_*`` methods."""

    activated = pyqtSignal(str)
    menu_requested = pyqtSignal(str, object)
    shown = pyqtSignal()
    warned = pyqtSignal(list)

    def __init__(self, parent=None, palette=None, animation_ms=200):
        super().__init__(parent)
        # These colours replace the colours of the page for the given states.
        self.palette = dict(palette or {})
        self.animation_ms = animation_ms
        self.web = QWebEngineView(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.web)
        self._channel = QWebChannel(self.web.page())
        self._host = _Host(self, self._channel)
        self._channel.registerObject("host", self._host)
        self.web.page().setWebChannel(self._channel)
        self.drawing = None
        self.start = None
        self._ready = False
        # Each (call name, key) maps to the arguments of the latest such call.
        self._told = {}
        self._pending = []
        self._menu = None
        self.web.setUrl(QUrl.fromLocalFile(str(PAGE)))
        _VIEWS.add(self)
        app = QApplication.instance()
        if app is not None and not getattr(app, "_synoptic_release", False):
            app.aboutToQuit.connect(_release_all)
            app._synoptic_release = True

    def release(self):
        """Delete the page now.  The view shows nothing after this."""
        self._ready = False
        self._pending = []
        if not sip.isdeleted(self._host):
            self._host._view = None
            if not sip.isdeleted(self._channel):
                self._channel.deregisterObject(self._host)
        if not sip.isdeleted(self.web):
            sip.delete(self.web)

    def closeEvent(self, event):
        # Qt would tear down the page after the host, and a last message
        # would reach a half destroyed host.
        self.release()
        super().closeEvent(event)

    def load(self, path_or_bytes, start=None):
        """Show a drawing from a file name or SVG bytes, opened on the area
        ``start`` if given, and return the :class:`document.Drawing`."""
        if isinstance(path_or_bytes, bytes):
            data = path_or_bytes
        else:
            with open(path_or_bytes, "rb") as f:
                data = f.read()
        self.drawing = document.load(data)
        self.start = start
        self._told, self._pending = {}, []
        if self._ready:
            self._show()
        return self.drawing

    @property
    def models(self):
        return self.drawing.models if self.drawing else []

    def _show(self):
        load = {
            "svg": self.drawing.svg,
            "palette": self.palette,
            "start": self.start,
            "animationMs": self.animation_ms,
        }
        self._send({"load": load})
        self._pending = [[name, *args] for (name, _key), args in self._told.items()]
        self._flush()
        self.shown.emit()

    def _received(self, message):
        event = message.get("event")
        if event == "ready":
            # The page also says ready after a reload and then needs everything.
            self._ready = True
            if self.drawing is not None:
                self._show()
        elif event == "activate":
            self.activated.emit(message["model"])
        elif event == "menu":
            self._show_menu(message["model"], message["x"], message["y"])
        elif event == "warnings":
            self.warned.emit(list(message["warnings"]))

    def _send(self, message):
        if self._ready and not sip.isdeleted(self.web):
            self.web.page().runJavaScript(f"receive({json.dumps(message)})")

    def _call(self, name, *args, key=None):
        """Call ``name`` on the drawing of the page.  With a ``key``, the
        latest call per name and key is kept for a page that loads later."""
        args = list(args)
        if key is not None:
            self._told.pop((name, key), None)
            self._told[(name, key)] = args
        if self._ready and self.drawing is not None:
            self._pending.append([name, *args])
            if len(self._pending) == 1:
                QTimer.singleShot(0, self._flush)

    def _flush(self):
        if self._pending:
            calls, self._pending = self._pending, []
            self._send({"run": calls})

    def _told_arg(self, name, key, default=None):
        args = self._told.get((name, key))
        return args[-1] if args is not None else default

    def set_state(self, model, state):
        """Set the state of a model.  None means that all is well."""
        self._call("setState", model, state, key=model)

    def set_text(self, model, text):
        self._call("setText", model, text, key=model)

    def set_position(self, model, value):
        self._call("setPosition", model, value, key=model)

    def set_tooltip(self, model, html):
        self._call("setTooltip", model, html, key=model)

    def set_banner(self, text):
        self._call("setBanner", text or None, key="")

    def set_setup_blocks(self, region, blocks):
        """Fill a ``setups=`` region with [(heading, [(model, label), ...])]."""
        blocks = [[heading, [list(d) for d in devices]] for heading, devices in blocks]
        self._call("setSetupBlocks", region, blocks, key=region)

    def state(self, model, default=None):
        return self._told_arg("setState", model, default)

    def text(self, model, default=None):
        return self._told_arg("setText", model, default)

    def position(self, model, default=None):
        return self._told_arg("setPosition", model, default)

    def tooltip(self, model):
        return self._told_arg("setTooltip", model, "")

    def banner(self):
        return self._told_arg("setBanner", "")

    def setup_blocks(self, region):
        return self._told_arg("setSetupBlocks", region, [])

    def _show_menu(self, model, x, y):
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        title = menu.addAction(model)
        title.setEnabled(False)
        menu.addSeparator()
        self.menu_requested.emit(model, menu)
        menu.addSeparator()
        menu.addAction("Copy name", lambda: QApplication.clipboard().setText(model))
        self._menu = menu
        menu.popup(self.web.mapToGlobal(QPoint(int(x), int(y))))

    def run_js(self, script, callback=None):
        if callback is None:
            self.web.page().runJavaScript(script)
        else:
            self.web.page().runJavaScript(script, callback)
