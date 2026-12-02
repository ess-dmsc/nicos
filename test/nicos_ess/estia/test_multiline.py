import pytest

from nicos_ess.devices.epics.pva import epics_common
from nicos_ess.estia.devices.multiline import MultilineController
from test.nicos_ess.test_devices.doubles.epics_pva_backend import FakeEpicsBackend


# simple wrapper to streamline device setup
def _create_master(daemon_device_harness, devcls, /, *args, **kwargs):
    return daemon_device_harness.create_master(devcls, *args, **kwargs)


PV_ROOT = "SIM:MUL:"


@pytest.fixture
def fake_backend(monkeypatch):
    backend = FakeEpicsBackend()
    monkeypatch.setattr(
        epics_common, "create_wrapper", lambda timeout, use_pva: backend
    )
    backend.value_choices[f"{PV_ROOT}MeasState-R"] = [
        "Idle",
        "Requested",
        "Measuring",
        "Processing",
        "Error",
    ]
    backend.values[f"{PV_ROOT}FrontEndSplitter-S"] = "1"
    backend.values[f"{PV_ROOT}FESOption-S"] = "1"
    backend.values[f"{PV_ROOT}MeasStart-S"] = "1"
    backend.values[f"{PV_ROOT}AlignmentStart-S"] = "1"
    backend.values[f"{PV_ROOT}DataLenLength-R"] = list()
    backend.values[f"{PV_ROOT}AlignDataMin-R"] = list()
    backend.values[f"{PV_ROOT}AlignDataMax-R"] = list()
    backend.values[f"{PV_ROOT}DataLenAnErr-R"] = list()
    backend.values[f"{PV_ROOT}DataLenBeamInt-R"] = list()
    backend.values[f"{PV_ROOT}DataLenTempErr-R"] = list()
    backend.values[f"{PV_ROOT}DataLenMoveErr-R"] = list()
    backend.values[f"{PV_ROOT}DataLenIntensErr-R"] = list()
    backend.values[f"{PV_ROOT}DataLenUSBErr-R"] = list()
    backend.values[f"{PV_ROOT}DataLenDLLErr-R"] = list()
    backend.values[f"{PV_ROOT}DataLenLSpeedErr-R"] = list()
    backend.values[f"{PV_ROOT}DataLenLTempErr-R"] = list()
    backend.values[f"{PV_ROOT}DataLenDAQErr-R"] = list()
    backend.values[f"{PV_ROOT}MeasCounter-R"] = list()
    backend.values[f"{PV_ROOT}Gains-R"] = list()
    backend.values[f"{PV_ROOT}MeasEnableChannel-S"] = list()
    backend.values[f"{PV_ROOT}SelectedChannels-R"] = list()

    return backend


@pytest.fixture
def multiline_setup(daemon_device_harness):
    controller = (
        _create_master(
            daemon_device_harness,
            MultilineController,
            name="controller",
        ),
    )
    return {"controller": controller}


class TestMultiline:
    def _create_pair(self, device_harness):
        return device_harness.create_pair(
            MultilineController,
            name="controller",
            shared={
                "readpv": PV_ROOT,
                "pvprefix": PV_ROOT,
                "monitor": True,
                "pva": True,
            },
        )

    def test_initializes(self, device_harness, fake_backend):

        daemon_device, poller_device = self._create_pair(device_harness)

        assert daemon_device is not None
        assert poller_device is not None
