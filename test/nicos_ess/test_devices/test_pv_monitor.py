import numpy as np
import pytest

from nicos.core import ConfigurationError, status
from nicos_ess.devices.epics import pv_monitor

TEMP, VALVE, WAVE = "SIM:TEMP", "SIM:VALVE", "SIM:WAVE"
PVS = {"temp": TEMP, "valve": VALVE, "wave": WAVE}


@pytest.fixture
def backend(fake_epics_backend_factory):
    backend = fake_epics_backend_factory(pv_monitor)
    backend.value_choices[VALVE] = ["Closed", "Open"]
    return backend


def make(harness, role="poller", **config):
    config.setdefault("pvs", PVS)
    return harness.create(role, pv_monitor.EpicsPvMonitor, name="synpvs", **config)


@pytest.fixture
def monitor(device_harness, backend):
    return make(device_harness)


def cached(harness, dev, key):
    return harness.run("poller", dev._cache.get, dev, key)


def test_poller_subscribes_every_pv(backend, monitor):
    assert sorted(sub[0] for sub in backend.subscriptions) == sorted(PVS.values())


def test_unanswered_pv_is_not_connected(device_harness, monitor):
    assert cached(device_harness, monitor, "temp_status") == (
        status.UNKNOWN,
        "not connected",
    )
    assert cached(device_harness, monitor, "temp") is None


def test_daemon_does_not_subscribe(device_harness, backend):
    make(device_harness, role="daemon")
    assert backend.subscriptions == []


def test_value_status_and_unit_are_published(device_harness, backend, monitor):
    backend.emit_update(
        TEMP, value=4.2, units="K", severity=status.WARN, message="HIGH"
    )
    assert cached(device_harness, monitor, "temp") == 4.2
    assert cached(device_harness, monitor, "temp_unit") == "K"
    assert cached(device_harness, monitor, "temp_status") == (status.WARN, "HIGH")


def test_enum_shows_choice(device_harness, backend, monitor):
    backend.emit_update(VALVE, value=1)
    assert cached(device_harness, monitor, "valve") == "Open"


def test_plain_integer_stays_a_number(device_harness, backend, monitor):
    backend.emit_update(TEMP, value=7)
    assert cached(device_harness, monitor, "temp") == 7


def test_numpy_values(device_harness, backend, monitor):
    backend.emit_update(TEMP, value=np.float64(1.5))
    backend.emit_update(WAVE, value=np.arange(3))
    assert type(cached(device_harness, monitor, "temp")) is float
    assert cached(device_harness, monitor, "wave") == (0, 1, 2)


def test_long_array_is_not_published(device_harness, backend, monitor):
    backend.emit_update(WAVE, value=np.zeros(1000))
    assert cached(device_harness, monitor, "wave") is None
    assert cached(device_harness, monitor, "wave_status") == (
        status.WARN,
        "array of 1000 values not shown",
    )


def test_connection_count_and_disconnect(device_harness, backend, monitor):
    for pv in PVS.values():
        backend.emit_connection(pv, True)
    assert cached(device_harness, monitor, "value") == 3
    assert cached(device_harness, monitor, "status") == (status.OK, "")

    backend.emit_update(TEMP, value=4.2)
    backend.emit_connection(TEMP, False)
    assert cached(device_harness, monitor, "value") == 2
    assert cached(device_harness, monitor, "status") == (
        status.WARN,
        "1 of 3 PVs disconnected (temp)",
    )
    assert cached(device_harness, monitor, "temp_status") == (
        status.ERROR,
        "disconnected",
    )
    assert cached(device_harness, monitor, "temp") == 4.2

    backend.emit_connection(TEMP, True)
    assert cached(device_harness, monitor, "value") == 3


def test_daemon_reads_the_pollers_count(device_harness, backend, monitor):
    backend.emit_connection(TEMP, True)
    daemon_dev = make(device_harness, role="daemon")
    assert device_harness.run("daemon", daemon_dev.doRead) == 1
    assert device_harness.run("daemon", daemon_dev.doStatus)[0] == status.WARN


def test_never_writes_to_a_pv(device_harness, backend, monitor):
    backend.emit_update(TEMP, value=1.0)
    device_harness.run("poller", monitor.shutdown)
    assert backend.put_calls == []


def test_shutdown_closes_subscriptions(device_harness, backend, monitor):
    device_harness.run("poller", monitor.shutdown)
    assert backend.subscriptions == []


@pytest.mark.parametrize(
    "pvs",
    [
        {"Temp": TEMP},
        {"1temp": TEMP},
        {"temp:x": TEMP},
        {"temp_status": TEMP},
        {"temp": ""},
    ],
)
def test_bad_aliases(pvs):
    with pytest.raises(ValueError):
        pv_monitor.pv_aliases(pvs)


@pytest.mark.parametrize("alias", ["value", "status", "unit", "pvs"])
def test_alias_must_not_shadow_a_parameter(device_harness, backend, alias):
    with pytest.raises(ConfigurationError):
        make(device_harness, pvs={alias: TEMP})


def test_hidden_by_default(monitor):
    assert not monitor.visibility


def test_enum_choices_are_retried(device_harness, backend, monitor, monkeypatch):
    real = backend.get_value_choices
    calls = []

    def first_one_times_out(pv):
        calls.append(pv)
        if len(calls) == 1:
            raise TimeoutError(pv)
        return real(pv)

    monkeypatch.setattr(backend, "get_value_choices", first_one_times_out)
    backend.emit_update(VALVE, value=1)
    assert cached(device_harness, monitor, "valve") == 1
    backend.emit_update(VALVE, value=1)
    assert cached(device_harness, monitor, "valve") == "Open"
