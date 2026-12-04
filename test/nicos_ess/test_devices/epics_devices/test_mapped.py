# *****************************************************************************
# NICOS, the Networked Instrument Control System of the MLZ
# Copyright (c) 2009-2024 by the NICOS contributors (see AUTHORS)
#
# This program is free software; you can redistribute it and/or modify it under
# the terms of the GNU General Public License as published by the Free Software
# Foundation; either version 2 of the License, or (at your option) any later
# version.
#
# This program is distributed in the hope that it will be useful, but WITHOUT
# ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
# FOR A PARTICULAR PURPOSE.  See the GNU General Public License for more
# details.
#
# You should have received a copy of the GNU General Public License along with
# this program; if not, write to the Free Software Foundation, Inc.,
# 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
#
# Module authors:
#
#   Jonas Petersson <jonas.petersson@ess.eu>
#
# *****************************************************************************

"""Harness tests for EpicsMappedReadable, EpicsMappedMoveable, and
EpicsManualMappedAnalogMoveable."""

import pytest

from nicos.core import ConfigurationError, InvalidValueError, status
from nicos_ess.devices.epics.pva.epics_devices import (
    EpicsManualMappedAnalogMoveable,
    EpicsMappedMoveable,
    EpicsMappedReadable,
)
from test.nicos_ess.test_devices.doubles.epics_pva_backend import (
    analog_moveable_config,
    mapped_config,
)

from .conftest import manual_moveable_config


@pytest.fixture
def mapped_moveable(device_harness, fake_backend):
    config = mapped_config()
    fake_backend.value_choices[config["readpv"]] = ["OFF", "ON"]
    fake_backend.values[config["readpv"]] = 0
    fake_backend.values[config["writepv"]] = 0
    return device_harness.create(
        "daemon",
        EpicsMappedMoveable,
        name="mapped_moveable",
        monitor=False,
        **config,
    )


@pytest.fixture
def manual_mapped_moveable(device_harness, fake_backend):
    config = manual_moveable_config()
    fake_backend.values[config["readpv"]] = 14
    fake_backend.values[config["writepv"]] = 14
    device = device_harness.create(
        "daemon",
        EpicsManualMappedAnalogMoveable,
        name="manual_mapped",
        monitor=False,
        **config,
    )
    return device, config


@pytest.mark.parametrize(
    ("device_cls", "device_config"),
    [
        pytest.param(
            EpicsMappedReadable,
            {"readpv": "SIM:MAP"},
            id="readable",
        ),
        pytest.param(
            EpicsMappedMoveable,
            {
                "readpv": "SIM:MAP",
                "writepv": "SIM:MAP",
            },
            id="moveable",
        ),
    ],
)
class TestEpicsMappedValueContract:
    """Common value contract shared by mapped readable and moveable classes."""

    def test_daemon_initializes_mapping_from_choices(
        self, device_harness, fake_backend, device_cls, device_config
    ):
        config = dict(device_config)
        fake_backend.value_choices[config["readpv"]] = ["OFF", "ON"]
        fake_backend.values[config["readpv"]] = 1

        device = device_harness.create(
            "daemon",
            device_cls,
            name="mapped_device",
            monitor=False,
            **config,
        )

        assert device_harness.run("daemon", lambda: device.mapping) == {
            "OFF": 0,
            "ON": 1,
        }
        assert device_harness.run("daemon", device.read, 0) == "ON"

    def test_poller_initializes_mapping_from_choices(
        self, device_harness, fake_backend, device_cls, device_config
    ):
        config = dict(device_config)
        fake_backend.value_choices[config["readpv"]] = ["OFF", "ON"]
        fake_backend.values[config["readpv"]] = 0

        device = device_harness.create(
            "poller",
            device_cls,
            name="mapped_device",
            **config,
        )

        assert device_harness.run("poller", lambda: device.mapping) == {
            "OFF": 0,
            "ON": 1,
        }
        fake_backend.emit_update(config["readpv"], value=1, units="")
        assert device_harness.run("poller", device._cache.get, device, "value") == "ON"

    def test_daemon_prefers_cached_value_when_monitor_enabled(
        self, device_harness, fake_backend, device_cls, device_config
    ):
        config = dict(device_config)
        fake_backend.value_choices[config["readpv"]] = ["OFF", "ON"]
        fake_backend.values[config["readpv"]] = 0

        daemon_device = device_harness.create(
            "daemon",
            device_cls,
            name="mapped_device",
            **config,
        )
        device_harness.create(
            "poller",
            device_cls,
            name="mapped_device",
            **config,
        )
        fake_backend.emit_update(config["readpv"], value=1, units="")
        fake_backend.values[config["readpv"]] = 0
        get_calls_before = len(fake_backend.get_calls)

        assert device_harness.run("daemon", daemon_device.read) == "ON"
        assert len(fake_backend.get_calls) == get_calls_before

    def test_daemon_rejects_pv_without_choices(
        self, device_harness, fake_backend, device_cls, device_config
    ):
        config = dict(device_config)
        fake_backend.values[config["readpv"]] = 0

        with pytest.raises(ConfigurationError):
            device_harness.create(
                "daemon",
                device_cls,
                name="mapped_device",
                monitor=False,
                **config,
            )

    def test_daemon_rejects_configured_mapping_without_choices(
        self, device_harness, fake_backend, device_cls, device_config
    ):
        config = dict(device_config)
        fake_backend.values[config["readpv"]] = 1

        with pytest.raises(ConfigurationError):
            device_harness.create(
                "daemon",
                device_cls,
                name="mapped_device",
                mapping={"OFF": 0, "ON": 1},
                monitor=False,
                **config,
            )

    def test_poller_rejects_pv_without_choices_at_init(
        self, device_harness, fake_backend, device_cls, device_config
    ):
        config = dict(device_config)
        fake_backend.values[config["readpv"]] = 0

        with pytest.raises(ConfigurationError):
            device_harness.create(
                "poller",
                device_cls,
                name="mapped_device",
                **config,
            )

    def test_poller_rejects_configured_mapping_without_choices_at_init(
        self, device_harness, fake_backend, device_cls, device_config
    ):
        config = dict(device_config)
        fake_backend.values[config["readpv"]] = 0

        with pytest.raises(ConfigurationError):
            device_harness.create(
                "poller",
                device_cls,
                name="mapped_device",
                mapping={"OFF": 0, "ON": 1},
                **config,
            )

    def test_poller_callback_caches_undefined_index_with_warning(
        self, device_harness, fake_backend, device_cls, device_config
    ):
        config = dict(device_config)
        fake_backend.value_choices[config["readpv"]] = ["OFF", "ON"]
        fake_backend.values[config["readpv"]] = 0

        device = device_harness.create(
            "poller",
            device_cls,
            name="mapped_device",
            mapping={"OFF": 0, "ON": 1},
            **config,
        )

        fake_backend.emit_update(config["readpv"], value=99, units="")

        assert (
            device_harness.run("poller", device._cache.get, device, "value")
            == "<undefined>"
        )
        assert device_harness.run("poller", device._cache.get, device, "status") == (
            status.WARN,
            "PV SIM:MAP has an undefined value",
        )

    def test_poller_callback_refreshes_mapping_for_new_raw_value(
        self, device_harness, fake_backend, device_cls, device_config
    ):
        config = dict(device_config)
        fake_backend.value_choices[config["readpv"]] = ["OFF", "ON"]
        fake_backend.values[config["readpv"]] = 0

        device = device_harness.create(
            "poller",
            device_cls,
            name="mapped_device",
            mapping={"OFF": 0, "ON": 1},
            **config,
        )

        fake_backend.get_calls.clear()
        fake_backend.emit_update(config["readpv"], value=1, units="")
        assert device_harness.run("poller", lambda: device.mapping) == {
            "OFF": 0,
            "ON": 1,
        }
        assert fake_backend.get_calls == []

        fake_backend.value_choices[config["readpv"]] = ["OFF", "ON", "ERROR"]
        fake_backend.emit_update(config["readpv"], value=2, units="")

        assert fake_backend.get_calls == [
            ("get_value_choices", config["readpv"], None),
        ]
        assert device_harness.run("poller", lambda: device.mapping) == {
            "OFF": 0,
            "ON": 1,
            "ERROR": 2,
        }
        assert (
            device_harness.run("poller", device._cache.get, device, "value") == "ERROR"
        )

    def test_daemon_direct_read_refreshes_mapping_for_new_raw_value(
        self, device_harness, fake_backend, device_cls, device_config
    ):
        config = dict(device_config)
        fake_backend.value_choices[config["readpv"]] = ["OFF", "ON"]
        fake_backend.values[config["readpv"]] = 1

        device = device_harness.create(
            "daemon",
            device_cls,
            name="mapped_device",
            mapping={"OFF": 0, "ON": 1},
            monitor=False,
            **config,
        )

        assert device_harness.run("daemon", device.read, 0) == "ON"

        fake_backend.value_choices[config["readpv"]] = ["OFF", "ON", "ERROR"]
        fake_backend.values[config["readpv"]] = 2

        assert device_harness.run("daemon", device.read, 0) == "ERROR"
        assert device_harness.run("daemon", lambda: device.mapping) == {
            "OFF": 0,
            "ON": 1,
            "ERROR": 2,
        }

    def test_daemon_direct_read_returns_undefined_index_with_warning(
        self, device_harness, fake_backend, device_cls, device_config
    ):
        config = dict(device_config)
        fake_backend.value_choices[config["readpv"]] = ["OFF", "ON"]
        fake_backend.values[config["readpv"]] = 99

        device = device_harness.create(
            "daemon",
            device_cls,
            name="mapped_device",
            mapping={"OFF": 0, "ON": 1},
            monitor=False,
            **config,
        )

        assert device_harness.run("daemon", device.read, 0) == "<undefined>"
        assert device_harness.run("daemon", device.status, 0) == (
            status.WARN,
            "PV SIM:MAP has an undefined value",
        )

    def test_daemon_direct_read_maps_raw_numeric_value(
        self, device_harness, fake_backend, device_cls, device_config
    ):
        config = dict(device_config)
        fake_backend.value_choices[config["readpv"]] = [
            "OFF",
            "ON",
            "TWO",
            "THREE",
        ]
        fake_backend.values[config["readpv"]] = 3

        device = device_harness.create(
            "daemon",
            device_cls,
            name="mapped_device",
            mapping={"OFF": 0, "ON": 1, "TWO": 2, "THREE": 3},
            monitor=False,
            **config,
        )

        assert device_harness.run("daemon", lambda: device._inverse_mapping) == {
            0: "OFF",
            1: "ON",
            2: "TWO",
            3: "THREE",
        }
        fake_backend.get_calls.clear()

        assert device_harness.run("daemon", device.read, 0) == "THREE"
        assert fake_backend.get_calls == [
            ("get_pv_value", config["readpv"], True),
        ]

    def test_daemon_first_read_before_monitor_callback_returns_mapped_value(
        self, device_harness, fake_backend, device_cls, device_config
    ):
        config = dict(device_config)
        fake_backend.value_choices[config["readpv"]] = [
            "OFF",
            "ON",
            "TWO",
            "THREE",
        ]
        fake_backend.values[config["readpv"]] = 3

        daemon_device, _poller_device = device_harness.create_pair(
            device_cls,
            name="mapped_device",
            shared=config,
        )

        assert device_harness.run("daemon", daemon_device.read) == "THREE"

    def test_poller_callback_rejects_string_typed_raw(
        self, device_harness, fake_backend, device_cls, device_config
    ):
        config = dict(device_config)
        fake_backend.value_choices[config["readpv"]] = ["OFF", "ON"]
        fake_backend.values[config["readpv"]] = 0

        device = device_harness.create(
            "poller",
            device_cls,
            name="mapped_device",
            mapping={"OFF": 0, "ON": 1},
            **config,
        )

        # Invalid updates are reported through status and must not be cached.
        fake_backend.emit_update(config["readpv"], value="1", units="")

        assert device_harness.run("poller", device._cache.get, device, "value") is None
        assert (
            device_harness.run("poller", device._cache.get, device, "status")[0]
            == status.UNKNOWN
        )


class TestEpicsMappedMoveable:
    def test_rejects_unknown_target(self, device_harness, mapped_moveable):
        with pytest.raises(InvalidValueError, match="invalid position"):
            device_harness.run("daemon", mapped_moveable._mapTargetValue, "UNKNOWN")

    def test_daemon_mapped_moveable_maps_user_target_to_raw_value(
        self, device_harness, fake_backend
    ):
        config = mapped_config()
        config["writepv"] = config["readpv"]
        fake_backend.value_choices[config["readpv"]] = ["OFF", "ON"]
        fake_backend.values[config["readpv"]] = 0

        device = device_harness.create(
            "daemon",
            EpicsMappedMoveable,
            name="mapped_moveable",
            readpv=config["readpv"],
            writepv=config["writepv"],
            monitor=False,
        )
        device_harness.run("daemon", device.start, "ON")

        assert device_harness.run("daemon", lambda: device.mapping) == {
            "OFF": 0,
            "ON": 1,
        }
        assert fake_backend.put_calls[-1] == (config["writepv"], 1, False)

    def test_poller_mapped_moveable_writepv_callback_maps_target(
        self, device_harness, fake_backend
    ):
        config = mapped_config()
        config["writepv"] = config["readpv"]
        fake_backend.value_choices[config["readpv"]] = ["OFF", "ON"]
        fake_backend.values[config["readpv"]] = 0

        device = device_harness.create(
            "poller",
            EpicsMappedMoveable,
            name="mapped_moveable",
            readpv=config["readpv"],
            writepv=config["writepv"],
            mapping=config["mapping"],
        )
        fake_backend.get_calls.clear()

        fake_backend.emit_update(config["writepv"], value=1, units="")

        assert device_harness.run("poller", device._cache.get, device, "target") == "ON"
        assert fake_backend.get_calls == []

    def test_external_target_refreshes_wait_for_readback_status(
        self, device_harness, fake_backend
    ):
        config = mapped_config()
        config["wait_for_readback"] = True
        fake_backend.value_choices[config["readpv"]] = ["OFF", "ON"]
        fake_backend.value_choices[config["writepv"]] = ["OFF", "ON"]
        fake_backend.values[config["readpv"]] = 0
        fake_backend.values[config["writepv"]] = 0

        daemon_device, _poller_device = device_harness.create_pair(
            EpicsMappedMoveable,
            name="mapped_moveable",
            shared=config,
        )
        fake_backend.emit_update(config["readpv"], value=0)
        fake_backend.emit_update(config["writepv"], value=1)

        assert device_harness.run("daemon", daemon_device.status) == (
            status.BUSY,
            "moving to ON",
        )

    def test_mapped_moveable_external_writepv_update_changes_target(
        self, device_harness, fake_backend
    ):
        config = mapped_config()
        fake_backend.value_choices[config["readpv"]] = ["OFF", "ON"]
        fake_backend.value_choices[config["writepv"]] = ["OFF", "ON"]
        fake_backend.values[config["readpv"]] = 0
        fake_backend.values[config["writepv"]] = 0
        fake_backend.alarms[config["readpv"]] = (status.OK, "ok")

        daemon_device = device_harness.create(
            "daemon",
            EpicsMappedMoveable,
            name="mapped_moveable",
            readpv=config["readpv"],
            writepv=config["writepv"],
            mapping=config["mapping"],
        )
        device_harness.create(
            "poller",
            EpicsMappedMoveable,
            name="mapped_moveable",
            readpv=config["readpv"],
            writepv=config["writepv"],
            mapping=config["mapping"],
        )

        device_harness.run("daemon", daemon_device.start, "ON")
        fake_backend.emit_update(config["writepv"], value=0, units="")
        fake_backend.emit_update(config["readpv"], value=1, units="")
        observed_target = device_harness.run("daemon", lambda: daemon_device.target)

        assert observed_target == "OFF"

    def test_mapped_moveable_external_writepv_update_is_visible_before_readback(
        self, device_harness, fake_backend
    ):
        config = mapped_config()
        fake_backend.value_choices[config["readpv"]] = ["OFF", "ON"]
        fake_backend.value_choices[config["writepv"]] = ["OFF", "ON"]
        fake_backend.values[config["readpv"]] = 0
        fake_backend.values[config["writepv"]] = 0
        fake_backend.alarms[config["readpv"]] = (status.OK, "ok")
        daemon_device = device_harness.create(
            "daemon",
            EpicsMappedMoveable,
            name="mapped_moveable",
            readpv=config["readpv"],
            writepv=config["writepv"],
            mapping=config["mapping"],
        )
        device_harness.create(
            "poller",
            EpicsMappedMoveable,
            name="mapped_moveable",
            readpv=config["readpv"],
            writepv=config["writepv"],
            mapping=config["mapping"],
        )

        device_harness.run("daemon", daemon_device.start, "ON")
        fake_backend.emit_update(config["writepv"], value=0, units="")
        fake_backend.emit_update(config["readpv"], value=1, units="")
        observed_target = device_harness.run("daemon", lambda: daemon_device.target)

        assert observed_target == "OFF"

    def test_mapped_moveable_targetpv_callback_maps_target(
        self, device_harness, fake_backend
    ):
        config = mapped_config()
        config["writepv"] = config["readpv"]
        config["targetpv"] = "SIM:MAP.TARGET"
        fake_backend.value_choices[config["readpv"]] = ["OFF", "ON"]
        fake_backend.value_choices[config["targetpv"]] = ["OFF", "ON"]
        fake_backend.values[config["readpv"]] = 0
        fake_backend.values[config["targetpv"]] = 0

        device = device_harness.create(
            "poller",
            EpicsMappedMoveable,
            name="mapped_moveable",
            readpv=config["readpv"],
            writepv=config["writepv"],
            targetpv=config["targetpv"],
            mapping=config["mapping"],
        )

        fake_backend.get_calls.clear()
        fake_backend.emit_update(config["targetpv"], value=1, units="")

        assert device_harness.run("poller", device._cache.get, device, "target") == "ON"
        assert fake_backend.get_calls == []

    def test_mapped_moveable_finish_warns_if_target_not_reached(
        self, device_harness, fake_backend
    ):
        config = mapped_config()
        config["writepv"] = config["readpv"]
        config["monitor"] = False
        fake_backend.value_choices[config["readpv"]] = ["OFF", "ON"]
        fake_backend.values[config["readpv"]] = 0
        fake_backend.alarms[config["readpv"]] = (status.OK, "ok")

        daemon_device = device_harness.create(
            "daemon",
            EpicsMappedMoveable,
            name="mapped_moveable",
            readpv=config["readpv"],
            writepv=config["writepv"],
            mapping=config["mapping"],
            monitor=False,
        )
        device_harness.run("daemon", daemon_device.start, "ON")
        fake_backend.values[config["readpv"]] = 0

        def _finish_and_capture_warning():
            messages = []
            original_warning = daemon_device.log.warning

            def capture_warning(msg, *args, **kwargs):
                del kwargs
                messages.append(msg % args if args else msg)

            daemon_device.log.warning = capture_warning
            try:
                daemon_device.finish()
            finally:
                daemon_device.log.warning = original_warning
            return messages

        warning_messages = device_harness.run("daemon", _finish_and_capture_warning)

        assert any("did not reach target" in msg for msg in warning_messages)


class TestEpicsMappedMoveableCompletion:
    def test_status_is_ok_before_readback_matches_target_by_default(
        self, device_harness, fake_backend
    ):
        config = mapped_config()
        config["monitor"] = False
        fake_backend.value_choices[config["readpv"]] = ["OFF", "ON"]
        fake_backend.value_choices[config["writepv"]] = ["OFF", "ON"]
        fake_backend.values[config["readpv"]] = 0
        fake_backend.values[config["writepv"]] = 0

        device = device_harness.create(
            "daemon",
            EpicsMappedMoveable,
            name="mapped_moveable",
            **config,
        )

        device_harness.run("daemon", device.start, "ON")

        assert device_harness.run("daemon", device.status, 0)[0] == status.OK
        assert device_harness.run("daemon", device.isCompleted) is True

    def test_status_busy_until_readback_matches_target_when_requested(
        self, device_harness, fake_backend
    ):
        config = mapped_config()
        config["monitor"] = False
        config["wait_for_readback"] = True
        fake_backend.value_choices[config["readpv"]] = ["OFF", "ON"]
        fake_backend.value_choices[config["writepv"]] = ["OFF", "ON"]
        fake_backend.values[config["readpv"]] = 0
        fake_backend.values[config["writepv"]] = 0

        device = device_harness.create(
            "daemon",
            EpicsMappedMoveable,
            name="mapped_moveable",
            **config,
        )

        device_harness.run("daemon", device.start, "ON")

        assert device_harness.run("daemon", device.status, 0) == (
            status.BUSY,
            "moving to ON",
        )
        assert device_harness.run("daemon", device.isCompleted) is False

        fake_backend.values[config["readpv"]] = 1
        assert device_harness.run("daemon", device.status, 0)[0] == status.OK
        assert device_harness.run("daemon", device.isCompleted) is True


class TestEpicsManualMappedAnalogMoveable:
    def test_unknown_raw_target_has_no_mapped_target(
        self, device_harness, fake_backend, manual_mapped_moveable
    ):
        device, config = manual_mapped_moveable
        fake_backend.values[config["writepv"]] = 7

        assert device_harness.run("daemon", device.doReadTarget) is None

    def test_uncomparable_position_is_not_at_target(
        self, device_harness, manual_mapped_moveable
    ):
        device, _config = manual_mapped_moveable

        result = device_harness.run("daemon", device.doIsAtTarget, "not numeric", "14")

        assert result is False

    def test_uncomparable_readback_reports_busy(
        self, device_harness, fake_backend, manual_mapped_moveable
    ):
        device, config = manual_mapped_moveable
        fake_backend.values[config["readpv"]] = "not numeric"

        assert device_harness.run("daemon", device.status, 0)[0] == status.BUSY

    def test_daemon_manual_mapped_reports_busy_status_and_raw_target(
        self, device_harness, fake_backend
    ):
        config = analog_moveable_config()
        config["mapping"] = {"0": 0, "10": 10}
        config["monitor"] = False
        fake_backend.values[config["readpv"]] = 0
        fake_backend.values[config["writepv"]] = 0
        fake_backend.units[config["readpv"]] = "Hz"
        fake_backend.limits[config["writepv"]] = (0, 20)

        device = device_harness.create(
            "daemon",
            EpicsManualMappedAnalogMoveable,
            name="manual_mapped",
            **config,
        )

        device_harness.run("daemon", device.start, "10")

        assert fake_backend.put_calls[-1] == (config["writepv"], 10, False)
        assert device_harness.run("daemon", device.status, 0)[0] == status.BUSY
        assert device_harness.run("daemon", device.doReadTarget) == "10"

    def test_poller_manual_mapped_callbacks_update_status_and_limits(
        self, device_harness, fake_backend
    ):
        config = analog_moveable_config()
        config["mapping"] = {"0": 0, "10": 10}
        config["targetpv"] = "SIM:MAP.TARGET"
        fake_backend.values[config["readpv"]] = 0
        fake_backend.values[config["writepv"]] = 0
        fake_backend.values[config["targetpv"]] = 0
        fake_backend.units[config["readpv"]] = "Hz"
        fake_backend.limits[config["writepv"]] = (0, 20)

        device = device_harness.create(
            "poller",
            EpicsManualMappedAnalogMoveable,
            name="manual_mapped",
            **config,
        )

        fake_backend.emit_update(config["readpv"], value=3, units="Hz")
        fake_backend.emit_update(config["targetpv"], value=10)
        fake_backend.emit_update(config["writepv"], value=10, limits=(0, 20))

        assert device_harness.run("poller", device._cache.get, device, "value") == 3
        assert device_harness.run("poller", device._cache.get, device, "abslimits") == (
            0,
            20,
        )
        assert device_harness.run("poller", device._cache.get, device, "status")[0] == (
            status.BUSY
        )

        fake_backend.emit_update(config["readpv"], value=10, units="Hz")
        assert device_harness.run("poller", device._cache.get, device, "status")[0] == (
            status.OK
        )

    def test_daemon_manual_mapped_reads_poller_status_transitions(
        self, device_harness, fake_backend
    ):
        config = analog_moveable_config()
        config["mapping"] = {"0": 0, "10": 10}
        fake_backend.values[config["readpv"]] = 0
        fake_backend.values[config["writepv"]] = 0
        fake_backend.units[config["readpv"]] = "Hz"

        daemon_device, _poller_device = device_harness.create_pair(
            EpicsManualMappedAnalogMoveable,
            name="manual_mapped",
            shared=config,
        )

        device_harness.run("daemon", daemon_device.start, "10")
        assert device_harness.run("daemon", daemon_device.status)[0] == status.BUSY

        fake_backend.emit_update(config["readpv"], value=10, units="Hz")
        fake_backend.emit_update(config["writepv"], value=10, limits=(0, 20))
        assert device_harness.run("daemon", daemon_device.status)[0] == status.OK

        fake_backend.emit_update(config["readpv"], value=5, units="Hz")
        assert device_harness.run("daemon", daemon_device.status)[0] == status.BUSY

    def test_poller_keeps_target_in_user_space(self, device_harness, fake_backend):
        config = analog_moveable_config()
        config["mapping"] = {"0": 0, "10": 10}
        fake_backend.values[config["readpv"]] = 0
        fake_backend.values[config["writepv"]] = 0
        fake_backend.units[config["readpv"]] = "Hz"

        daemon_device, _poller_device = device_harness.create_pair(
            EpicsManualMappedAnalogMoveable,
            name="manual_mapped",
            shared=config,
        )

        device_harness.run("daemon", daemon_device.start, "10")
        # The poller sees the raw value on the write channel; the cached
        # target must stay the mapped user value
        fake_backend.emit_update(config["writepv"], value=10)

        assert (
            device_harness.run(
                "daemon", daemon_device._cache.get, daemon_device, "target"
            )
            == "10"
        )
        assert device_harness.run("daemon", lambda: daemon_device.target) == "10"

    def test_daemon_manual_mapped_read_prefers_cached_value_when_monitor_enabled(
        self, device_harness, fake_backend
    ):
        config = analog_moveable_config()
        config["mapping"] = {"0": 0, "10": 10}
        fake_backend.values[config["readpv"]] = 0
        fake_backend.values[config["writepv"]] = 0
        fake_backend.units[config["readpv"]] = "Hz"

        daemon_device, _poller_device = device_harness.create_pair(
            EpicsManualMappedAnalogMoveable,
            name="manual_mapped",
            shared=config,
        )

        fake_backend.emit_update(config["readpv"], value=10, units="Hz")
        fake_backend.values[config["readpv"]] = 0
        get_calls_before = len(fake_backend.get_calls)

        assert device_harness.run("daemon", daemon_device.read) == 10
        assert len(fake_backend.get_calls) == get_calls_before

    def test_manual_mapped_warn_alarm_while_moving_does_not_complete_wait(
        self, device_harness, fake_backend
    ):
        config = manual_moveable_config()
        fake_backend.values[config["readpv"]] = 28
        fake_backend.values[config["writepv"]] = 28
        fake_backend.alarms[config["readpv"]] = (status.OK, "ok")

        daemon_device, _poller_device = device_harness.create_pair(
            EpicsManualMappedAnalogMoveable,
            name="manual_mapped",
            shared=config,
        )
        device_harness.run("daemon", daemon_device.start, "14")
        fake_backend.alarms[config["readpv"]] = (status.WARN, "limit warning")

        observed_status = device_harness.run("daemon", daemon_device.status)
        completed = device_harness.run("daemon", daemon_device.isCompleted)

        assert observed_status[0] == status.BUSY
        assert completed is False

    def test_manual_mapped_maw_recovers_from_transient_disconnect(
        self, device_harness, fake_backend
    ):
        config = manual_moveable_config()
        fake_backend.values[config["readpv"]] = 28
        fake_backend.values[config["writepv"]] = 28
        fake_backend.units[config["readpv"]] = "Hz"
        fake_backend.alarms[config["readpv"]] = (status.OK, "ok")

        daemon_device, _poller_device = device_harness.create_pair(
            EpicsManualMappedAnalogMoveable,
            name="manual_mapped",
            shared=config,
        )

        def _flap_then_recover():
            from nicos import session as active_session

            original_delay = active_session.delay
            delay_calls = {"count": 0}

            def controlled_delay(seconds):
                delay_calls["count"] += 1
                if delay_calls["count"] == 1:
                    fake_backend.emit_connection(config["readpv"], False)
                    fake_backend.emit_connection(config["readpv"], True)
                    fake_backend.emit_update(config["readpv"], value=14, units="Hz")
                    fake_backend.emit_update(
                        config["writepv"], value=14, limits=(0, 40)
                    )
                if delay_calls["count"] > 20:
                    raise RuntimeError("test guard: maw did not recover")
                return original_delay(seconds)

            active_session.delay = controlled_delay
            try:
                return daemon_device.maw("14"), delay_calls["count"]
            finally:
                active_session.delay = original_delay

        value, delay_calls = device_harness.run("daemon", _flap_then_recover)

        assert delay_calls >= 1
        assert value == 14

    def test_manual_mapped_out_of_order_callbacks_keep_busy_until_readback_arrives(
        self, device_harness, fake_backend
    ):
        config = manual_moveable_config()
        fake_backend.values[config["readpv"]] = 28
        fake_backend.values[config["writepv"]] = 28
        fake_backend.units[config["readpv"]] = "Hz"
        fake_backend.alarms[config["readpv"]] = (status.OK, "ok")

        daemon_device, _poller_device = device_harness.create_pair(
            EpicsManualMappedAnalogMoveable,
            name="manual_mapped",
            shared=config,
        )

        device_harness.run("daemon", daemon_device.start, "14")
        fake_backend.emit_update(config["writepv"], value=14, limits=(0, 40))
        status_after_write = device_harness.run("daemon", daemon_device.status)
        fake_backend.emit_update(config["readpv"], value=14, units="Hz")
        status_after_read = device_harness.run("daemon", daemon_device.status)

        assert status_after_write[0] == status.BUSY
        assert status_after_read[0] == status.OK

    def test_manual_mapped_finish_warns_if_target_not_reached(
        self, device_harness, fake_backend
    ):
        config = manual_moveable_config()
        config["monitor"] = False
        fake_backend.values[config["readpv"]] = 28
        fake_backend.values[config["writepv"]] = 28
        fake_backend.alarms[config["readpv"]] = (status.OK, "ok")

        daemon_device = device_harness.create(
            "daemon",
            EpicsManualMappedAnalogMoveable,
            name="manual_mapped",
            **config,
        )
        device_harness.run("daemon", daemon_device.start, "14")

        def _finish_and_capture_warning():
            messages = []
            original_warning = daemon_device.log.warning

            def capture_warning(msg, *args, **kwargs):
                del kwargs
                messages.append(msg % args if args else msg)

            daemon_device.log.warning = capture_warning
            try:
                daemon_device.finish()
            finally:
                daemon_device.log.warning = original_warning
            return messages

        warning_messages = device_harness.run("daemon", _finish_and_capture_warning)

        assert any("did not reach target" in msg for msg in warning_messages)

    def test_manual_mapped_status_message_uses_current_target_not_previous_one(
        self, device_harness, fake_backend
    ):
        config = analog_moveable_config()
        config["mapping"] = {"14": 14, "28": 28}
        fake_backend.values[config["readpv"]] = 28
        fake_backend.values[config["writepv"]] = 28
        fake_backend.units[config["readpv"]] = "Hz"
        fake_backend.alarms[config["readpv"]] = (status.OK, "ok")

        daemon_device = device_harness.create(
            "daemon",
            EpicsManualMappedAnalogMoveable,
            name="manual_mapped",
            **config,
        )
        poller_device = device_harness.create(
            "poller",
            EpicsManualMappedAnalogMoveable,
            name="manual_mapped",
            **config,
        )

        device_harness.run("poller", poller_device._setROParam, "target", "28")

        device_harness.run("daemon", daemon_device.start, "14")
        fake_backend.emit_update(config["readpv"], value=28, units="Hz")
        st = device_harness.run("daemon", daemon_device.status)

        assert st[0] == status.BUSY
        assert "14" in st[1]
