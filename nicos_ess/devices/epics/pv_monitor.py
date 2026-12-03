"""Read-only access to arbitrary PVs for GUIs, without one device per PV."""

import re
import threading

from nicos import session
from nicos.core import (
    POLLER,
    SIMULATION,
    ConfigurationError,
    Override,
    Param,
    Readable,
    status,
)
from nicos_ess.devices.epics.pva.epics_common import (
    EpicsParameters,
    create_wrapper,
)

_ALIAS = re.compile(r"[a-z][a-z0-9_]*$")
_SUFFIXES = ("_status", "_unit")
# Longer arrays, such as waveforms, are not published.
_MAX_ARRAY = 16


def pv_aliases(value=None):
    """Parameter type for a dict of alias to PV name, where every alias can be
    used as a cache key."""
    value = dict(value or {})
    for alias, pv in value.items():
        if not isinstance(alias, str) or not _ALIAS.match(alias):
            raise ValueError(
                f"alias {alias!r} must start with a letter and contain only "
                "lowercase letters, digits and _"
            )
        if alias.endswith(_SUFFIXES):
            raise ValueError(f"alias {alias!r} must not end in {_SUFFIXES}")
        if not isinstance(pv, str) or not pv:
            raise ValueError(f"the PV name of alias {alias!r} must be a string")
    return value


class EpicsPvMonitor(EpicsParameters, Readable):
    """Publishes PVs into the cache for GUIs such as the synoptic.

    The device never writes to a PV. Only the poller subscribes, and for each
    alias it writes ``<device>/<alias>`` with the value, enums as their choice
    string, ``<device>/<alias>_status`` with the alarm as NICOS status and
    ``<device>/<alias>_unit`` with the unit of the PV. The value of the device
    is the number of connected PVs.

    Setup example::

        synpvs=device("nicos_ess.devices.epics.pv_monitor.EpicsPvMonitor",
            description="PVs for the synoptic",
            pvs={"cryo_t": "YMIR-SEE:Cryo-TC-001:Z1:Temp-RB"},
        )
    """

    parameters = {
        "pvs": Param(
            "PVs to publish, as a dict of alias to PV name",
            type=pv_aliases,
            mandatory=True,
            userparam=False,
        ),
    }

    parameter_overrides = {
        "unit": Override(mandatory=False, default="PVs connected", settable=False),
        "fmtstr": Override(default="%d"),
        "visibility": Override(default=()),
    }

    def doPreinit(self, mode):
        self._lock = threading.Lock()
        self._connected = dict.fromkeys(self.pvs, False)
        self._choices = {}
        self._pv_subscriptions = []
        self._wrapper = None
        clash = sorted(set(self.pvs) & (set(self.parameters) | {"value", "status"}))
        if clash:
            raise ConfigurationError(self, f"the aliases {clash} clash with parameters")

    def doInit(self, mode):
        if mode == SIMULATION or session.sessiontype != POLLER or not self.monitor:
            return
        self._wrapper = create_wrapper(self.epicstimeout, self.pva)
        for alias, pv in self.pvs.items():
            self._cache.put(self, f"{alias}_status", (status.UNKNOWN, "not connected"))
            self._pv_subscriptions.append(
                self._wrapper.subscribe(pv, alias, self._on_value, self._on_connection)
            )
        self._put_own_state()

    def doShutdown(self):
        if self._wrapper is not None:
            for subscription in self._pv_subscriptions:
                self._wrapper.close_subscription(subscription)
            self._pv_subscriptions = []

    def _on_value(self, pv, alias, value, unit, limits, severity, message, **kw):
        state = (severity, message)
        # Numpy scalars and arrays have tolist().
        if hasattr(value, "tolist"):
            value = value.tolist()
        if isinstance(value, list):
            if len(value) > _MAX_ARRAY:
                state = (status.WARN, f"array of {len(value)} values not shown")
                value = None
            else:
                value = tuple(value)
        elif isinstance(value, int) and not isinstance(value, bool):
            choices = self._enum_choices(alias)
            if 0 <= value < len(choices):
                value = choices[value]
        if value is not None:
            self._cache.put(self, alias, value)
        if unit:
            self._cache.put(self, f"{alias}_unit", unit)
        self._cache.put(self, f"{alias}_status", state)

    def _on_connection(self, pv, alias, is_connected, **kw):
        with self._lock:
            self._connected[alias] = is_connected
        if not is_connected:
            self._cache.put(self, f"{alias}_status", (status.ERROR, "disconnected"))
        self._put_own_state()

    def _enum_choices(self, alias):
        """Return the enum strings of the PV, or [] if the PV is no enum.

        A failed lookup, for example a timeout, is tried again with the next
        value.
        """
        if alias not in self._choices:
            try:
                self._choices[alias] = list(
                    self._wrapper.get_value_choices(self.pvs[alias])
                )
            except Exception:
                return []
        return self._choices[alias]

    def _put_own_state(self):
        self._cache.put(self, "value", self.doRead())
        self._cache.put(self, "status", self.doStatus())

    def doRead(self, maxage=0):
        if self._wrapper is None:
            return self._cache.get(self, "value", 0) if self._cache else 0
        with self._lock:
            return sum(self._connected.values())

    def doStatus(self, maxage=0):
        if self._wrapper is None:
            default = (status.UNKNOWN, "no poller")
            return self._cache.get(self, "status", default) if self._cache else default
        with self._lock:
            down = sorted(alias for alias, up in self._connected.items() if not up)
        if not down:
            return status.OK, ""
        shown = ", ".join(down[:5]) + (" ..." if len(down) > 5 else "")
        return status.WARN, f"{len(down)} of {len(self.pvs)} PVs disconnected ({shown})"
