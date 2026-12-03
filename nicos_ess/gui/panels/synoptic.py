"""NICOS panel that shows an instrument drawing with live device states.

The drawing is shown by :mod:`nicos_ess.gui.synoptic`, which knows nothing
about NICOS.  The ``model=`` of an element in the drawing can be

* ``dev``, which colours the element by the device status,
* ``dev/value``, which writes the formatted value with its unit, and
  ``value → target`` while the device moves,
* ``dev/name``, which writes the name of the device,
* ``dev/status``, which writes the status text of the device,
* ``dev/key``, which writes any other cache key of the device, for example
  a parameter or a PV of an ``EpicsPvMonitor`` (``model=synpvs/cryo_t``).
  The unit comes from ``dev/key_unit`` and the colour from ``dev/key_status``.

Elements keep the colours of the drawing while their status is OK.  An
element without data is greyed out.  A value that expired in the cache keeps
its last reading but is greyed out.  A device that NICOS has not loaded
reads "not loaded" and is logged once.

Values come from the daemon's copy of the cache.  NICOS drops values from
that copy on stop(), so the panel reads missing values from the cache server.

A ``setups=julabo_* rheometer`` region lists the loaded setups of these names
with the devices that their setups show in the device list.

A left click opens the control dialog of the device, or the history of a PV
that has no dialog.  A right click offers the same and the tooltip in a menu.

guiconfig::

    panel("nicos_ess.gui.panels.synoptic.SynopticPanel",
          svg="/path/to/instrument.svg",
          palette={"warn": "#e65100"},
          start="cave")

``palette`` and ``start`` are optional.  ``palette`` sets state colours,
where "ok" colours what is well.  ``start`` is the area the panel opens on.

Drawings, layers, zoom sublayers, sections, clones and the symbols layer of
svgsynoptic work here.  ``$alias$`` models, Tango models and ``eval:``
expressions do not, and ``--check`` lists them.  svgsynoptic colours "OK" by
CSS, so placeholder fills such as ``#010000`` need their real colour here.
"""

import fnmatch
import html
import os
import re
import time
from contextlib import suppress

from nicos.clients.gui.panels import Panel
from nicos.core.status import OK, statuses
from nicos.guisupport.qt import (
    QCursor,
    QLabel,
    QToolTip,
    QVBoxLayout,
)
from nicos.utils import currenttime
from nicos_ess.gui.panels.devices import DevicesPanel
from nicos_ess.gui.synoptic.webview import SynopticWebView

# A model is a device name, optionally with one cache key of the device.
_BINDABLE = re.compile(r"[A-Za-z_]\w*(/\w+)?$")


class _Binding:
    """The cache keys of one model of the drawing and what is known of them.

    The shown state follows the first of these that applies.  A device that
    is not loaded is "absent" if the element is optional, and "unknown"
    otherwise.  A value that never came or that expired is "unknown".
    Otherwise the state follows the status of the device, where None means
    OK.  ``since`` is the time of the last state change, but only of changes
    this GUI saw happen.
    """

    _WORDS = {
        None: "OK",
        "busy": "Moving",
        "warn": "Warning",
        "error": "Fault",
        "notreached": "Fault",
        "disabled": "Disabled",
        "unknown": "No data",
        "absent": "Not loaded",
    }

    def __init__(self, model):
        self.model = model
        name, _, key = model.partition("/")
        dev, key = name.lower(), key.lower()
        self.device = dev
        self.value = self.unit = self.fmtstr = self.format = None
        if key == "name":
            self.value = name
            key = ""
        self.status_text = key == "status"
        if not key or self.status_text:
            self.text_key = None
            self.status_key = f"{dev}/status"
            self.unit_key = self.fmtstr_key = None
        elif key == "value":
            self.text_key = f"{dev}/value"
            self.status_key = f"{dev}/status"
            self.unit_key, self.fmtstr_key = f"{dev}/unit", f"{dev}/fmtstr"
        else:
            self.text_key = f"{dev}/{key}"
            self.status_key = f"{dev}/{key}_status"
            self.unit_key, self.fmtstr_key = f"{dev}/{key}_unit", None
        self.target_key = f"{dev}/target" if key == "value" else None
        self.description_key = f"{dev}/description"
        # A PV of a monitor has its own <key>_status, a parameter has none.
        self.own_status = bool(key) and key not in ("value", "status")
        self.pvs_key = f"{dev}/pvs" if self.own_status else None
        self.description = ""
        self.target = None
        self.moving = False
        self.status = ""
        self.state = None
        self.loaded = True
        self.stale = False
        self.value_time = None
        self.since = None
        self.pv = None
        self.missing = False

    def cache_keys(self):
        keys = (
            self.text_key,
            self.status_key,
            self.unit_key,
            self.fmtstr_key,
            self.target_key,
            self.description_key,
            self.pvs_key,
        )
        return [k for k in keys if k]

    def _format(self, value):
        fmt = self.format or self.fmtstr
        if fmt:
            with suppress(TypeError, ValueError):
                value = fmt % (tuple(value) if isinstance(value, list) else value)
        elif isinstance(value, float):
            value = f"{value:.4g}"
        return f"{value} {self.unit or ''}".strip()

    def text(self):
        text = self._format(self.value)
        if self.moving and self.target is not None and self.target != self.value:
            text += f" → {self._format(self.target)}"
        if self.state == "disabled" and not self.status_text:
            text += " (disabled)"
        return text

    def headline(self):
        """The state in words, followed by the reason NICOS gives."""
        if not self.loaded:
            return f"Not loaded: {self.device} is not in the setups NICOS runs"
        if self.missing:
            return "No data: this GUI has received no value"
        word = self._WORDS.get(self.state, self.state or "OK")
        if self.stale:
            return f"Old value: NICOS has not renewed it (status: {word})"
        if self.state == "busy" and self.target is not None:
            word = f"Moving to {self._format(self.target)}"
        same = self.status and self.status.lower() == word.lower()
        reason = self.status if self.status and not same else ""
        if self.state == "busy" and reason.lower().startswith("moving"):
            reason = ""
        line = f"{word}: {reason}" if reason else word
        if self.state is not None and self.since:
            line += time.strftime(" (since %H:%M)", time.localtime(self.since))
        return line

    def tooltip(self):
        lines = [f"<b>{html.escape(self.headline())}</b>"]
        if self.description:
            lines.append(f"<i>{html.escape(self.description)}</i>")
        if self.loaded and self.value is not None and not self.status_text:
            value = html.escape(self.text())
            if self.stale or self.state == "unknown":
                since = ""
                if self.value_time:
                    since = time.strftime(
                        " from %H:%M", time.localtime(self.value_time)
                    )
                value += f" (read{since})"
            lines.append(value)
        lines.append(f'<span style="color:#6b747d">{html.escape(self.model)}</span>')
        return "<br>".join(lines)


class SynopticBinding:
    """Feeds a :class:`SynopticWebView` from the NICOS cache through a GUI
    client."""

    def __init__(self, view, client, log, source=""):
        self.view = view
        self.client = client
        self.log = log
        # Each cache key maps to the bindings that listen to it.
        self._bindings = {}
        self.not_loaded = set()
        self._bound = set()
        self._registered = set()
        self._listed = set()
        # Values that come before the first fetch are not changes we saw.
        self._fetching = True
        for warning in view.drawing.warnings:
            log.warning("%s: %s", source, warning)
        for model in view.models:
            if not _BINDABLE.match(model):
                log.warning("%s: cannot bind model=%s", source, model)
                view.set_state(model, "unknown")
                view.set_tooltip(
                    model,
                    "<b>No data: this model is not a NICOS device or key</b>"
                    f"<br>model={html.escape(model)}",
                )
                continue
            binding = self._bind(model)
            if binding.value is not None:
                view.set_text(model, binding.text())
        for warning in moves_without_values(view.drawing):
            log.warning("%s: %s", source, warning)
        # The client outlives a closed panel, so the binding has to let go of
        # its signals together with the view.
        self._slots = [
            (client.disconnected, self.on_client_disconnected),
            (client.connected, self.on_connected),
            (client.setup, self.on_client_setup),
        ]
        for signal, slot in self._slots:
            signal.connect(slot)
        self._detached = False
        view.destroyed.connect(self._detach)
        if client.isconnected:
            self.on_connected()
        else:
            self.on_client_disconnected(
                "Not connected to NICOS yet: nothing shown is live"
            )

    def _detach(self, *_):
        # The registrations of the client are weak and go away with us.
        self._detached = True
        for signal, slot in self._slots:
            with suppress(TypeError, RuntimeError):
                signal.disconnect(slot)
        self._slots = []

    def _all_bindings(self):
        return {id(b): b for bs in self._bindings.values() for b in bs}.values()

    def _bind(self, model):
        binding = _Binding(model)
        binding.format = self.view.drawing.formats().get(model)
        for key in binding.cache_keys():
            # A client cannot unregister, and registering a key twice would
            # deliver every event twice.
            if key.lower() not in self._registered:
                self.client.register(self, key)
                self._registered.add(key.lower())
            self._bindings.setdefault(key.lower(), []).append(binding)
        self._bound.add(model)
        return binding

    def fill_setup_regions(self):
        """Fill the ``setups=`` regions of the drawing.

        Each loaded setup whose name matches gets its description and the
        devices that it shows in the device list.  Devices that leave every
        region are unbound.
        """
        regions = self.view.drawing.setup_regions()
        if not regions:
            return
        info = self.client.eval("session.getSetupInfo()", None)
        loaded = self.client.eval("session.loaded_setups", None)
        visible = self.client.eval(
            "{n: list(d.visibility) for n, d in session.devices.items()}", None
        )
        if (
            not isinstance(info, dict)
            or loaded is None
            or not isinstance(visible, dict)
        ):
            return
        listed = set()
        for region, patterns in regions:
            blocks = []
            names = sorted(
                n for n in loaded if any(fnmatch.fnmatch(n, p) for p in patterns)
            )
            for name in names:
                setup = info.get(name) or {}
                devices = []
                for dev in setup.get("devices") or ():
                    if "devlist" not in visible.get(dev, ("devlist",)):
                        continue
                    model = f"{dev}/value"
                    if model not in self._bound:
                        self._bind(model)
                    listed.add(model)
                    devices.append((model, dev))
                blocks.append((setup.get("description") or name, _short(devices)))
            self.view.set_setup_blocks(region, blocks)
        for model in self._listed - listed - set(self.view.models):
            self._unbind(model)
        self._listed = listed

    def _unbind(self, model):
        for key, bindings in list(self._bindings.items()):
            bindings[:] = [b for b in bindings if b.model != model]
            if not bindings:
                del self._bindings[key]
        self._bound.discard(model)

    def on_connected(self):
        self.view.set_banner(None)
        self.fill_setup_regions()
        self.check_devices()
        self.fetch()

    def on_client_setup(self, _setuplists):
        self.fill_setup_regions()
        self.check_devices()
        self.fetch()

    def check_devices(self):
        """Grey out and log the devices that NICOS has not loaded.

        Nothing would ever come for them, and a placeholder dash would look
        normal.
        """
        loaded = {
            name.lower()
            for name in self.client.getDeviceList(only_explicit=False) or ()
        }
        if not loaded:
            return
        missing = set()
        for binding in self._all_bindings():
            was, binding.loaded = binding.loaded, binding.device in loaded
            if binding.loaded:
                if not was:
                    # A setup may bring back another device of the same name,
                    # so nothing of the old device may stay.
                    binding.state = None
                    binding.stale = binding.missing = False
                    if binding.text_key or binding.status_text:
                        binding.value = None
                    binding.unit = binding.fmtstr = binding.target = None
                    binding.description, binding.pv = "", None
                    self.view.set_state(binding.model, "unknown")
                continue
            missing.add(binding.device)
            # Optional equipment is quiet when it is away.  Everything else,
            # including a typo, counts as missing data.
            away = (
                "absent" if self.view.drawing.is_optional(binding.model) else "unknown"
            )
            self.view.set_state(binding.model, away)
            binding.state = away
            if binding.text_key or binding.status_text:
                self.view.set_text(binding.model, "not loaded")
            self.view.set_tooltip(binding.model, binding.tooltip())
        for device in sorted(missing - self.not_loaded):
            self.log.warning("synoptic: %s is not loaded in NICOS", device)
        self.not_loaded = missing

    def _mark_missing(self):
        # Otherwise the placeholder of the drawing would look like a value.
        for binding in self._all_bindings():
            if binding.loaded and binding.text_key and binding.value is None:
                binding.missing = True
                self.view.set_text(binding.model, "no data")
                self._apply_state(binding)
                self.view.set_tooltip(binding.model, binding.tooltip())

    def _apply_state(self, binding):
        old = binding.text_key and (binding.stale or binding.missing)
        self.view.set_state(binding.model, "unknown" if old else binding.state)

    def fetch(self):
        """Read the current values of our keys.

        What NICOS no longer has after a reconnect or a setup change is not
        shown as live.  An old reading is greyed out, and a missing status
        reads "no data".
        """
        current = self.client.ask(
            "getcachekeys", ",".join(self._bindings), quiet=True, default=None
        )
        if current is None:
            self._fetching = False
            return
        came = set()
        self._fetching = True
        try:
            for key, value in current:
                came.add(key)
                self.on_keyChange(key, value, currenttime(), False)
            wanted = {
                key
                for b in self._all_bindings()
                if b.loaded
                for key in (b.text_key, b.status_key)
                if key and key not in came
            }
            for key, value, stamp, expired in self._ask_cache_server(wanted):
                came.add(key)
                self.on_keyChange(key, value, stamp, expired)
        finally:
            self._fetching = False
        for binding in self._all_bindings():
            if not binding.loaded:
                continue
            if binding.status_key not in came:
                if binding.own_status and binding.text_key in came:
                    # A parameter has no status of its own, and its value is fresh.
                    self._show_status(binding, (OK, ""), False)
                else:
                    self._show_status(binding, None, False)
            gone = binding.text_key and binding.text_key not in came
            if gone and binding.value is not None and not binding.stale:
                binding.stale = True
                self._apply_state(binding)
                self.view.set_tooltip(binding.model, binding.tooltip())
        self._mark_missing()

    def _ask_cache_server(self, keys):
        """Read ``keys`` from the cache server and yield (key, value, time,
        expired).

        NICOS drops the value of a device from the daemon's copy of the cache
        on stop() or start, and only gets it back when the value changes.
        Reading the server never touches hardware.
        """
        keys = sorted(k for k in keys if "/" in k)
        if not keys:
            return
        answer = self.client.eval(
            "(__import__('time').time(), [(k, session.cache.get_explicit(None, k))"
            f" for k in {keys!r}])",
            None,
        )
        try:
            now, found = answer
        except (TypeError, ValueError):
            return
        for key, (stamp, ttl, value) in found:
            if value is not None:
                stamp = stamp or now
                yield key, value, stamp, bool(ttl and stamp + ttl < now)

    def on_keyChange(self, key, value, timestamp, expired):
        if self._detached:
            return
        for binding in self._bindings.get(key, ()):
            if not binding.loaded:
                continue
            if key == binding.status_key:
                self._show_status(binding, value, expired, timestamp)
                continue
            if key == binding.text_key:
                if value is not None or not expired:
                    binding.value = value
                    binding.value_time = timestamp
                was = binding.stale or binding.missing
                binding.stale, binding.missing = bool(expired), False
                if was != binding.stale:
                    self._apply_state(binding)
                self.view.set_position(binding.model, binding.value)
            elif key == binding.target_key:
                binding.target = value
            elif key == binding.unit_key:
                binding.unit = value
            elif key == binding.fmtstr_key:
                binding.fmtstr = value
            elif key == binding.description_key:
                # The PV name says more than the description of its monitor.
                if not binding.pv:
                    binding.description = value if isinstance(value, str) else ""
                self.view.set_tooltip(binding.model, binding.tooltip())
            elif key == binding.pvs_key:
                alias = binding.model.partition("/")[2]
                pv = value.get(alias) if isinstance(value, dict) else None
                if pv:
                    binding.pv = pv
                    binding.description = f"PV {pv}"
                self.view.set_tooltip(binding.model, binding.tooltip())
            if binding.value is not None:
                self.view.set_text(binding.model, binding.text())
                self.view.set_tooltip(binding.model, binding.tooltip())

    def _show_status(self, binding, value, expired, timestamp=None):
        code, text = value if value and not expired else (None, "no data")
        name = None if code == OK else statuses.get(code, "unknown")
        binding.status = text or ("" if code == OK else name)
        was_moving, binding.moving = binding.moving, name == "busy"
        was_state, binding.state = binding.state, name
        if name != was_state:
            binding.since = None if self._fetching or timestamp is None else timestamp
        self._apply_state(binding)
        if binding.status_text:
            binding.value = binding.status or "OK"
            self.view.set_text(binding.model, binding.text())
        elif binding.text_key and binding.value is None and name == "unknown":
            self.view.set_text(binding.model, "no data")
        elif binding.value is not None and (
            binding.moving != was_moving
            or (name == "disabled") != (was_state == "disabled")
        ):
            self.view.set_text(binding.model, binding.text())
        self.view.set_tooltip(binding.model, binding.tooltip())

    def on_client_disconnected(
        self, banner="No connection to NICOS: nothing shown is live"
    ):
        self.view.set_banner(banner)
        # The client sends every key again on connect, and those are not
        # changes we saw.
        self._fetching = True
        for binding in self._all_bindings():
            self._show_status(binding, (None, "no connection"), False)


def _short(devices):
    """Drop the name prefix that all devices of a setup share from their
    labels, for example "julabo_1_"."""
    names = [label for _, label in devices]
    if len(names) < 2:
        return devices
    prefix = os.path.commonprefix(names)
    prefix = prefix[: prefix.rfind("_") + 1]
    return [(model, label[len(prefix) :] or label) for model, label in devices]


def moves_without_values(drawing):
    """Warn about track=, hollow= and show= on a model without a value,
    because nothing would ever change them."""
    problems = []
    for element in drawing.elements:
        track = element.track
        model = (track.model if track else None) or element.model or ""
        if (track or element.hollow or element.show) and "/" not in model:
            what = "track=" if track else "hollow=" if element.hollow else "show="
            problems.append(
                f"{element.id}: {what} needs a value, so use model={model}/value "
                f"instead of model={model}"
            )
    return problems


class SynopticPanel(Panel):
    panelName = "Synoptic"

    def __init__(self, parent, client, options):
        Panel.__init__(self, parent, client, options)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.view = SynopticWebView(self, palette=options.get("palette"))
        self.error = QLabel(self)
        self.error.setWordWrap(True)
        self.error.hide()
        layout.addWidget(self.error)
        layout.addWidget(self.view, 1)

        svg = self.svg = options.get("svg", "")
        start = options.get("start")
        try:
            drawing = self.view.load(svg, start)
        except (OSError, SyntaxError, ValueError) as err:
            self.log.error("cannot show the synoptic %s (%s)", svg, err)
            self.error.setText(f"Cannot show the synoptic {svg}:\n{err}")
            self.error.show()
            self.view.hide()
            return
        if start and start not in drawing.sections:
            self.log.warning("synoptic: %s has no area start=%r", svg, start)
        self.binding = SynopticBinding(self.view, client, self.log, svg)
        self.view.warned.connect(self._log_warnings)
        self.view.activated.connect(self.open_dialog)
        self.view.menu_requested.connect(self.fill_menu)

    def _log_warnings(self, warnings):
        for warning in warnings:
            self.log.warning("%s: %s", self.svg, warning)

    def _devices_panel(self):
        return next(
            (p for p in self.mainwindow.panels if isinstance(p, DevicesPanel)), None
        )

    def _device_item(self, device):
        panel = self._devices_panel()
        return panel._devitems.get(device.lower()) if panel else None

    @staticmethod
    def history_key(model):
        """Return what the history plots for ``model``, which is the device
        or the key itself, for example ``synpvs.cryo_t``."""
        device, _, key = model.partition("/")
        if key in ("", "value", "name", "status", "target"):
            return device
        return f"{device}.{key}"

    def _can_plot(self):
        panel = self._devices_panel()
        return panel is not None and self.mainwindow.history_wintype is not None

    def plot_history(self, model):
        self._devices_panel().plot_history(self.history_key(model))

    def _say(self, text):
        QToolTip.showText(QCursor.pos(), text, self.view)

    def open_dialog(self, model):
        """Do what a double click on the device in the device list does.

        That opens or raises the control dialog of the device, or offers to
        create a failed device again.  A PV of a hidden monitor has no
        dialog, so its history opens instead.
        """
        device = model.split("/", 1)[0]
        item = self._device_item(device)
        if item is not None:
            self._devices_panel().on_tree_itemActivated(item, 0)
        elif self._can_plot() and device.lower() not in self.binding.not_loaded:
            self.plot_history(model)
        else:
            self._say(f"{device} is not a device of the loaded setups.")

    def fill_menu(self, model, menu):
        device = model.split("/", 1)[0]
        known = self._device_item(device) is not None
        open_action = menu.addAction(f"Open {device}…", lambda: self.open_dialog(model))
        open_action.setEnabled(known)
        if known:
            menu.setDefaultAction(open_action)
        history = menu.addAction(
            f"Plot history of {self.history_key(model)}",
            lambda: self.plot_history(model),
        )
        history.setEnabled(self._can_plot())
        if not known and self._can_plot():
            menu.setDefaultAction(history)
        menu.addAction("What is this?", lambda: self._say(self.view.tooltip(model)))
