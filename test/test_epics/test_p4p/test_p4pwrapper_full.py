from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Generator
from contextlib import suppress
from dataclasses import dataclass
from unittest.mock import patch

import numpy as np
import pytest
from p4p.client.raw import Context as RawContext
from p4p.client.thread import Context
from p4p.server.thread import SharedPV

from nicos.core import CommunicationError, status
from nicos.devices.epics.status import SEVERITY_TO_STATUS
from nicos_ess.devices.epics.pva.p4p import P4pWrapper
from test.test_epics.test_p4p.utils.p4p_doubles import EventSink
from test.test_epics.test_p4p.utils.pva_server import (
    PvaServer,
    make_array_float_pv,
    make_enum_pv,
    make_float_pv,
    make_int_pv,
    make_str_pv,
)

_ENUM_CHOICES = ["Alpha", "Beta", "Gamma", "Delta"]
_TIMEOUT = 5.0  # seconds


def _any_non_ok_alarm_severity() -> tuple[int, int]:
    # Return (epics_sev_int, nicos_status_int)
    for sev, st in SEVERITY_TO_STATUS.items():
        if st in (status.WARN, status.ERROR):
            return sev, st
    # fallback (shouldn't really happen)
    sev = next(iter(SEVERITY_TO_STATUS))
    return sev, SEVERITY_TO_STATUS[sev]


def wait_for(
    predicate,
    *,
    timeout: float = _TIMEOUT,
    interval: float = 0.02,
    message: str = "timeout waiting for condition",
) -> None:
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return
        time.sleep(interval)
    raise AssertionError(message)


@dataclass(frozen=True)
class PvaRig:
    prefix: str
    pvs: dict[str, SharedPV]
    providers: dict[str, SharedPV]
    server: PvaServer
    ctx: Context

    def name(self, suffix: str) -> str:
        return f"{self.prefix}:{suffix}"


@pytest.fixture(scope="function")
def pva_rig() -> Generator[PvaRig, None, None]:
    prefix = f"TEST:P4PWRAP:{uuid.uuid4().hex[:8]}"

    pvs: dict[str, SharedPV] = {
        "Float": make_float_pv(1.25, units="mm"),
        "Int": make_int_pv(7),
        "Str": make_str_pv("hello"),
        "Arr": make_array_float_pv([1.0, 2.0, 3.0]),
        "Enum": make_enum_pv(_ENUM_CHOICES, init_index=1),
    }

    providers = {f"{prefix}:{k}": v for k, v in pvs.items()}
    srv = PvaServer(providers)
    srv.start()

    ctx = Context("pva", conf=srv.client_conf, useenv=False, nt=False)
    rig = PvaRig(
        prefix=prefix,
        pvs=pvs,
        providers=providers,
        server=srv,
        ctx=ctx,
    )

    # Reachability probe: do one get via a temporary wrapper.
    probe = P4pWrapper(timeout=2.0, context=ctx)
    try:
        wait_for(lambda: _can_get(probe, rig.name("Float")), timeout=_TIMEOUT)
    except AssertionError:
        srv.stop()
        pytest.skip("p4p PVA server not reachable in this environment")

    try:
        yield rig
    finally:
        try:
            srv.stop()
        finally:
            with suppress(Exception):
                ctx.close()


@pytest.fixture()
def pva_wrapper(pva_rig: PvaRig) -> P4pWrapper:
    return P4pWrapper(timeout=2.0, context=pva_rig.ctx)


def _can_get(pva_wrapper: P4pWrapper, pvname: str) -> bool:
    try:
        pva_wrapper.get_pv_value(pvname)
        return True
    except Exception:
        return False


def test_get_smoke(pva_rig: PvaRig, pva_wrapper: P4pWrapper):
    assert pva_wrapper.get_pv_value(pva_rig.name("Float")) == pytest.approx(1.25)
    assert pva_wrapper.get_pv_value(pva_rig.name("Int")) == 7
    assert pva_wrapper.get_pv_value(pva_rig.name("Str"), as_string=True) == "hello"

    arr = pva_wrapper.get_pv_value(pva_rig.name("Arr"))
    assert isinstance(arr, np.ndarray)
    assert np.allclose(arr, np.array([1.0, 2.0, 3.0]))

    # Enum: raw index, and as_string() maps via choices
    assert pva_wrapper.get_pv_value(pva_rig.name("Enum")) == 1
    assert pva_wrapper.get_pv_value(pva_rig.name("Enum"), as_string=True) == "Beta"


def test_batch_readings_include_values_enums_and_alarms(
    pva_rig: PvaRig, pva_wrapper: P4pWrapper
):
    pva_rig.pvs["Float"].post(2.5, severity=2, message="voltage alarm")
    float_pv = pva_rig.name("Float")
    enum_pv = pva_rig.name("Enum")

    assert pva_wrapper.get_pv_readings({float_pv: False, enum_pv: True}) == {
        float_pv: (2.5, (status.ERROR, "voltage alarm")),
        enum_pv: ("Beta", (status.OK, "")),
    }
    assert pva_wrapper.get_pv_readings({enum_pv: False}) == {
        enum_pv: (1, (status.OK, "")),
    }


def test_batch_readings_fail_when_one_pv_is_unavailable(pva_rig: PvaRig):
    pva_wrapper = P4pWrapper(timeout=0.1, context=pva_rig.ctx)
    with pytest.raises(CommunicationError, match="Missing"):
        pva_wrapper.get_pv_readings(
            {
                pva_rig.name("Float"): False,
                pva_rig.name("Missing"): False,
            }
        )


def test_put_roundtrip_smoke_using_wrapper_put(
    pva_rig: PvaRig, pva_wrapper: P4pWrapper
):
    pva_wrapper.put_pv_value(pva_rig.name("Float"), 9.5, wait=True)
    wait_for(lambda: abs(pva_wrapper.get_pv_value(pva_rig.name("Float")) - 9.5) < 1e-9)

    pva_wrapper.put_pv_value(pva_rig.name("Int"), 42, wait=True)
    wait_for(lambda: pva_wrapper.get_pv_value(pva_rig.name("Int")) == 42)

    pva_wrapper.put_pv_value(pva_rig.name("Str"), "world", wait=True)
    wait_for(
        lambda: pva_wrapper.get_pv_value(pva_rig.name("Str"), as_string=True) == "world"
    )

    # Enum: put by index
    pva_wrapper.put_pv_value(pva_rig.name("Enum"), 3, wait=True)
    wait_for(lambda: pva_wrapper.get_pv_value(pva_rig.name("Enum")) == 3)
    assert pva_wrapper.get_pv_value(pva_rig.name("Enum"), as_string=True) == "Delta"


def test_metadata_and_alarm_helpers(pva_rig: PvaRig, pva_wrapper: P4pWrapper):
    float_pv = pva_rig.name("Float")
    enum_pv = pva_rig.name("Enum")

    pva_wrapper.connect_pv(float_pv)
    pva_wrapper.connect_pv(enum_pv)

    float_type = pva_wrapper.get_pv_type(float_pv)
    assert float_type in (float, np.float64)
    assert pva_wrapper.get_pv_type(enum_pv) is int

    assert pva_wrapper.get_units(float_pv) == "mm"
    assert pva_wrapper.get_limits(enum_pv) == (0, len(_ENUM_CHOICES) - 1)

    assert pva_wrapper.get_value_choices(enum_pv) == _ENUM_CHOICES

    sev_key, expected_nicos = _any_non_ok_alarm_severity()
    pva_rig.pvs["Float"].post(
        1.5, timestamp=time.time(), severity=sev_key, message="trip"
    )

    wait_for(
        lambda: pva_wrapper.get_alarm_status(float_pv) == (expected_nicos, "trip"),
        timeout=_TIMEOUT,
    )


def test_monitor_change_and_connection_callbacks(
    pva_rig: PvaRig, pva_wrapper: P4pWrapper
):
    pvname = pva_rig.name("Float")
    pv = pva_rig.pvs["Float"]

    change = EventSink()
    conn = EventSink()

    sub = pva_wrapper.subscribe(pvname, "value", change, conn)

    try:
        # Wait for connection notification before asserting monitor updates.
        conn.wait_calls(1, timeout=_TIMEOUT)
        assert conn.calls[0][0] == (pvname, "value", True)

        # Trigger a value update from server side (monitor path).
        update_value = 2.5
        before_change_calls = len(change.calls)
        pv.post(update_value, timestamp=time.time())
        wait_for(
            lambda: (
                len(change.calls) > before_change_calls
                and change.calls[-1][0][2] == pytest.approx(update_value)
            ),
            timeout=_TIMEOUT,
        )

        args, _ = change.calls[-1]
        assert args[0] == pvname
        assert args[1] == "value"
        assert args[2] == pytest.approx(update_value)

        # Alarm-only-ish update: post same value but with alarm severity/message.
        sev_key, expected_nicos = _any_non_ok_alarm_severity()
        before_alarm_calls = len(change.calls)
        pv.post(
            update_value,
            timestamp=time.time(),
            severity=sev_key,
            message="test alarm",
        )
        wait_for(
            lambda: (
                len(change.calls) > before_alarm_calls
                and change.calls[-1][0][2] == pytest.approx(update_value)
                and change.calls[-1][0][5] == expected_nicos
                and change.calls[-1][0][6] == "test alarm"
            ),
            timeout=_TIMEOUT,
        )
    finally:
        pva_wrapper.close_subscription(sub)


def test_monitor_replays_initial_wakeup_before_raw_monitor_returns(
    pva_rig: PvaRig, pva_wrapper: P4pWrapper
):
    pvname = pva_rig.name("Float")
    pv = pva_rig.pvs["Float"]
    change = EventSink()
    conn = EventSink()
    subscription = None
    raw_monitor = RawContext.monitor

    def monitor_with_queued_update(context, name, wakeup, request):
        raw_subscription = raw_monitor(context, name, wakeup, request)
        end = time.time() + _TIMEOUT
        initial_update = None
        while initial_update is None and time.time() < end:
            initial_update = raw_subscription.pop()
            if initial_update is None:
                time.sleep(0.01)
        if initial_update is None:
            raise AssertionError("raw monitor delivered no initial update")

        class BufferedRawSubscription:
            def __init__(self):
                self.initial_update = initial_update

            def pop(self):
                if self.initial_update is not None:
                    update = self.initial_update
                    self.initial_update = None
                    return update
                return raw_subscription.pop()

            def close(self):
                raw_subscription.close()

            def done(self):
                return raw_subscription.done()

        wakeup()
        return BufferedRawSubscription()

    try:
        # Patching p4p's raw boundary is necessary to place a real SharedPV
        # update in the exact callback-before-assignment construction window.
        with patch.object(RawContext, "monitor", monitor_with_queued_update):
            subscription = pva_wrapper.subscribe(pvname, "value", change, conn)

        change.wait_calls(1, timeout=_TIMEOUT)
        conn.wait_calls(1, timeout=_TIMEOUT)
        assert change.calls[-1][0][2] == pytest.approx(1.25)

        before = len(change.calls)
        pv.post(6.25, timestamp=time.time())
        wait_for(
            lambda: (
                len(change.calls) > before
                and change.calls[-1][0][2] == pytest.approx(6.25)
            ),
            timeout=_TIMEOUT,
        )
    finally:
        if subscription is not None:
            pva_wrapper.close_subscription(subscription)


def test_monitor_connection_only_subscription(pva_rig: PvaRig, pva_wrapper: P4pWrapper):
    pvname = pva_rig.name("Int")
    pv = pva_rig.pvs["Int"]

    conn = EventSink()
    sub = pva_wrapper.subscribe(pvname, "status", None, conn)

    try:
        pv.post(101, timestamp=time.time())
        conn.wait_calls(1, timeout=_TIMEOUT)
        assert conn.calls[0][0] == (pvname, "status", True)
    finally:
        pva_wrapper.close_subscription(sub)


def test_multiple_subscriptions_single_conn_up(
    pva_rig: PvaRig, pva_wrapper: P4pWrapper
):
    pvname = pva_rig.name("Int")
    pv = pva_rig.pvs["Int"]

    conn = EventSink()
    ch1 = EventSink()
    ch2 = EventSink()

    sub1 = pva_wrapper.subscribe(pvname, "status", ch1, conn)
    sub2 = pva_wrapper.subscribe(pvname, "status", ch2, conn)

    try:
        pv.post(100, timestamp=time.time())
        ch1.wait_calls(1, timeout=_TIMEOUT)
        ch2.wait_calls(1, timeout=_TIMEOUT)

        # Still only one "connected" for (pvname, pvparam)
        conn.wait_calls(1, timeout=_TIMEOUT)
        assert len(conn.calls) == 1
        assert conn.calls[0][0] == (pvname, "status", True)
    finally:
        pva_wrapper.close_subscription(sub1)
        pva_wrapper.close_subscription(sub2)


def test_two_subscriptions_slow_connection_callback_ends_connected(
    pva_rig: PvaRig, pva_wrapper: P4pWrapper
):
    """
    Regression for: notify_disconnect=True + multiple subs + slow connection callback
    could leave final device state "disconnected" during startup.
    """
    pvname = pva_rig.name("Float")
    pvparam = "readpv.cache_key"  # same key, like devices do
    pv = pva_rig.pvs["Float"]

    ch1 = EventSink()
    ch2 = EventSink()

    conn_calls_lock = threading.Lock()
    conn_calls = []  # list of tuples: (ts, is_connected, kwargs)

    def slow_conn_cb(_pvname, _pvparam, is_connected, **kwargs):
        with conn_calls_lock:
            conn_calls.append((time.time(), is_connected, dict(kwargs)))
        time.sleep(0.5)

    def has_up():
        with conn_calls_lock:
            return any(call[1] is True for call in conn_calls)

    def is_connected_refcnt_positive():
        return pva_wrapper._conn_refcnt.get((pvname, pvparam), 0) > 0

    sub1 = pva_wrapper.subscribe(pvname, pvparam, ch1, slow_conn_cb)
    sub2 = pva_wrapper.subscribe(pvname, pvparam, ch2, slow_conn_cb)

    try:
        pv.post(1.26, timestamp=time.time())
        pv.post(1.27, timestamp=time.time())

        ch1.wait_calls(1, timeout=_TIMEOUT)
        ch2.wait_calls(1, timeout=_TIMEOUT)

        wait_for(
            has_up,
            timeout=_TIMEOUT,
            interval=0.02,
        )

        with conn_calls_lock:
            first_up_idx = next(i for i, c in enumerate(conn_calls) if c[1] is True)
            assert not any(c[1] is False for c in conn_calls[first_up_idx + 1 :])

        wait_for(
            is_connected_refcnt_positive,
            timeout=_TIMEOUT,
            interval=0.02,
        )

        # Let callback queue settle before asserting event ordering.
        time.sleep(0.1)
        wait_for(
            is_connected_refcnt_positive,
            timeout=_TIMEOUT,
            interval=0.02,
        )

        with conn_calls_lock:
            first_up_idx = next(i for i, c in enumerate(conn_calls) if c[1] is True)
            assert not any(c[1] is False for c in conn_calls[first_up_idx + 1 :])
    finally:
        pva_wrapper.close_subscription(sub1)
        pva_wrapper.close_subscription(sub2)


def test_two_subscriptions_fast_connection_callback_ends_connected(
    pva_rig: PvaRig, pva_wrapper: P4pWrapper
):
    """
    Regression for: notify_disconnect=True + multiple subs + fast connection callback
    could leave final device state "disconnected" during startup.
    """
    pvname = pva_rig.name("Float")
    pvparam = "readpv.cache_key"  # same key, like devices do
    pv = pva_rig.pvs["Float"]

    ch1 = EventSink()
    ch2 = EventSink()

    conn_calls_lock = threading.Lock()
    conn_calls = []  # list of tuples: (ts, is_connected, kwargs)

    def fast_conn_cb(_pvname, _pvparam, is_connected, **kwargs):
        with conn_calls_lock:
            conn_calls.append((time.time(), is_connected, dict(kwargs)))

    def has_up():
        with conn_calls_lock:
            return any(call[1] is True for call in conn_calls)

    def is_connected_refcnt_positive():
        return pva_wrapper._conn_refcnt.get((pvname, pvparam), 0) > 0

    sub1 = pva_wrapper.subscribe(pvname, pvparam, ch1, fast_conn_cb)
    sub2 = pva_wrapper.subscribe(pvname, pvparam, ch2, fast_conn_cb)

    try:
        # Kick the PV so both monitors definitely get a non-exception update.
        pv.post(1.26, timestamp=time.time())
        pv.post(1.27, timestamp=time.time())

        # Each subscription should see at least one value callback.
        ch1.wait_calls(1, timeout=_TIMEOUT)
        ch2.wait_calls(1, timeout=_TIMEOUT)

        # We should have seen an "up" connection notification
        # (aggregated at pvparam level).
        wait_for(
            has_up,
            timeout=_TIMEOUT,
            interval=0.02,
        )

        with conn_calls_lock:
            # After the first "up", there must be no "down" during this startup phase.
            first_up_idx = next(i for i, c in enumerate(conn_calls) if c[1] is True)
            assert not any(c[1] is False for c in conn_calls[first_up_idx + 1 :])

        # Group should end connected and stay that way after queue settles.
        wait_for(
            is_connected_refcnt_positive,
            timeout=_TIMEOUT,
            interval=0.02,
        )

        time.sleep(0.1)
        wait_for(
            is_connected_refcnt_positive,
            timeout=_TIMEOUT,
            interval=0.02,
        )

        with conn_calls_lock:
            first_up_idx = next(i for i, c in enumerate(conn_calls) if c[1] is True)
            assert not any(c[1] is False for c in conn_calls[first_up_idx + 1 :])
    finally:
        pva_wrapper.close_subscription(sub1)
        pva_wrapper.close_subscription(sub2)


def test_restart_two_subscriptions_finally_connected_even_with_slow_conn_cb(
    pva_rig: PvaRig, pva_wrapper: P4pWrapper
):
    pvname = pva_rig.name("Float")
    pv = pva_rig.pvs["Float"]

    conn = EventSink()
    ch1 = EventSink()
    ch2 = EventSink()

    def slow_conn_cb(name, param, is_connected, **kwargs):
        conn(name, param, is_connected, **kwargs)
        time.sleep(0.5)

    # Same pvparam for both subs (this is what NICOS devices do)
    try:
        sub1 = pva_wrapper.subscribe(pvname, "value", ch1, slow_conn_cb)
        sub2 = pva_wrapper.subscribe(pvname, "value", ch2, slow_conn_cb)

        # Force initial activity so both monitors definitely see something.
        pv.post(1.26, timestamp=time.time())
        ch1.wait_calls(1, timeout=_TIMEOUT)
        ch2.wait_calls(1, timeout=_TIMEOUT)

        # Both subs should be connected in wrapper bookkeeping
        wait_for(
            lambda: pva_wrapper._conn_refcnt.get((pvname, "value"), 0) == 2,
            timeout=_TIMEOUT,
            message="one or both subscriptions did not connect initially",
        )
        assert pva_wrapper._sub_connected[pva_wrapper._sub_to_key.get(id(sub1))] is True
        assert pva_wrapper._sub_connected[pva_wrapper._sub_to_key.get(id(sub2))] is True

        # Stop the server (simulate IOC restart)
        pva_rig.server.stop()

        # After stop/start, p4p may deliver Cancelled or other Exception to monitors.
        # Your wrapper updates bookkeeping either way; rely on that.
        wait_for(
            lambda: pva_wrapper._conn_refcnt.get((pvname, "value"), 0) == 0,
            timeout=_TIMEOUT,
            message="one or both subscriptions did not disconnect after server stop",
        )
        assert (
            pva_wrapper._sub_connected[pva_wrapper._sub_to_key.get(id(sub1))] is False
        )
        assert (
            pva_wrapper._sub_connected[pva_wrapper._sub_to_key.get(id(sub2))] is False
        )

        pva_rig.server.start()

        # Now make the restarted server emit an update so monitors reconnect and deliver.
        pv.post(1.27, timestamp=time.time())

        wait_for(
            lambda: pva_wrapper._conn_refcnt.get((pvname, "value"), 0) == 2,
            timeout=_TIMEOUT,
            message="one or both subscriptions did not reconnect after server restart",
        )
        assert pva_wrapper._sub_connected[pva_wrapper._sub_to_key.get(id(sub1))] is True
        assert pva_wrapper._sub_connected[pva_wrapper._sub_to_key.get(id(sub2))] is True

        # Connection callback should end in connected state.
        # We *expect* at least two "up" events: one initial, one after restart.
        wait_for(
            lambda: sum(1 for c in conn.calls if c[0][2] is True) >= 2,
            timeout=_TIMEOUT,
            message="recovery connection notification was not received",
        )

        # no "down" after the last "up"
        last_up_idx = max(i for i, c in enumerate(conn.calls) if c[0][2] is True)
        assert not any(c[0][2] is False for c in conn.calls[last_up_idx + 1 :])

    finally:
        with suppress(Exception):
            pva_wrapper.close_subscription(sub1)
        with suppress(Exception):
            pva_wrapper.close_subscription(sub2)
