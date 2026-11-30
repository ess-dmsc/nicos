import threading
import time
from enum import Enum

import numpy
from streaming_data_types import deserialise_ad00, deserialise_ADAr

from nicos import session
from nicos.core import (
    LIVE,
    SIMULATION,
    ArrayDesc,
    Attach,
    CacheError,
    Override,
    Param,
    ProgrammingError,
    Value,
    oneof,
    pvname,
    status,
    usermethod,
)
from nicos.devices.epics.pva import EpicsDevice
from nicos.devices.epics.status import SEVERITY_TO_STATUS, STAT_TO_STATUS
from nicos.devices.generic import (
    ActiveChannel,
    Detector,
    ImageChannelMixin,
    ManualSwitch,
)
from nicos.utils import byteBuffer, createThread
from nicos_ess.devices.epics.pva import EpicsAnalogMoveable, EpicsMappedMoveable

deserialiser_by_schema = {
    "ADAr": deserialise_ADAr,
    "ad00": deserialise_ad00,
}

data_type_t = {
    "Int8": numpy.int8,
    "UInt8": numpy.uint8,
    "Int16": numpy.int16,
    "UInt16": numpy.uint16,
    "Int32": numpy.int32,
    "UInt32": numpy.uint32,
    "Int64": numpy.int64,
    "UInt64": numpy.uint64,
    "Float32": numpy.float32,
    "Float64": numpy.float64,
}

binning_factor_map = {
    0: "1x1",
    1: "2x2",
    2: "4x4",
}

PROJECTION, FLATFIELD, DARKFIELD, INVALID = 0, 1, 2, 3


class ImageMode(Enum):
    SINGLE = 0
    MULTIPLE = 1
    CONTINUOUS = 2


class TriggerSource(Enum):
    INTERNAL = 0
    EXTERNAL = 1
    SOFTWARE = 2
    MASTER_PULSE = 3


class TriggerMode(Enum):
    NORMAL = 0
    START = 1


# "Edge", "Level", "Sync Readout"
class TriggerActive(Enum):
    EDGE = 0
    LEVEL = 1
    SYNC_READOUT = 2


class TriggerGlobalExposure(Enum):
    DELAYED = 0
    GLOBAL_RESET = 1


class TriggerPolarity(Enum):
    NEGATIVE = 0
    POSITIVE = 1


class TriggerConnector(Enum):
    INTERFACE = 0
    BNC = 1


class TriggerInternalHandling(Enum):
    SHORT_EXPOSURE = 0
    INDIVIDUAL = 1


class CoolingMode(Enum):
    OFF = 0
    ON = 1
    MAX = 2


class ImageType(ManualSwitch):
    """
    Class that contains the image type for a tomography experiment using the
    epics AreaDetector class.
    """

    parameter_overrides = {
        "fmtstr": Override(default="%d"),
        "states": Override(
            mandatory=False, default=list(range(PROJECTION, INVALID + 1))
        ),
        "maxage": Override(default=0),
        "pollinterval": Override(default=None, userparam=False, settable=False),
    }

    hardware_access = False

    _image_key_to_image_type = {
        PROJECTION: "Projection",
        FLATFIELD: "Flat field",
        DARKFIELD: "Dark field",
        INVALID: "Invalid",
    }

    def doStatus(self, maxage=0):
        if self.target == INVALID:
            return status.WARN, "State is invalid for a tomography experiment."
        return status.OK, self._image_key_to_image_type[self.target]

    def doStart(self, target):
        ManualSwitch.doStart(self, target)
        if self._mode != SIMULATION:
            if not self._cache:
                raise CacheError(
                    self,
                    "Detector requires a running cache for "
                    "full functionality. Please check its status.",
                )
            curr_time = time.time()
            self._cache.put(self._name, "value", target, curr_time)
            self._cache.put(self._name, "status", self.doStatus(), curr_time)

    @usermethod
    def set_to_projection(self):
        """Set the image key to projection"""
        self.move(PROJECTION)

    @usermethod
    def set_to_flat_field(self):
        """Set the image key to flat field"""
        self.move(FLATFIELD)

    @usermethod
    def set_to_dark_field(self):
        """Set the image key to dark field"""
        self.move(DARKFIELD)

    @usermethod
    def set_to_invalid(self):
        """Set the image key to invalid"""
        self.move(INVALID)


class AreaDetector(ImageChannelMixin, EpicsDevice, ActiveChannel):
    parameters = {
        "pv_root": Param("Area detector EPICS prefix", type=pvname, mandatory=True),
        "image_pv": Param("Image PV name", type=pvname, mandatory=True),
    }

    arraydesc = ArrayDesc("", shape=(10, 10), dtype=numpy.uint32)
    _last_update = 0
    _plot_update_delay = 2.0

    def _init_area_detector_state(self):
        self._image_processing_lock = threading.Lock()
        self._current_status = (status.OK, "")
        self._image_array = numpy.zeros(
            self.arraydesc.shape, dtype=self.arraydesc.dtype
        )

    def doPreinit(self, mode):
        self._init_area_detector_state()
        if mode == SIMULATION:
            return

        self._record_fields = {}
        self._set_custom_record_fields()
        EpicsDevice.doPreinit(self, mode)

    def doInit(self, mode):
        EpicsDevice.doInit(self, mode)
        if mode != SIMULATION:
            self._refresh_array_metadata()

    def doPrepare(self):
        self._update_status(status.BUSY, "Preparing")
        self._refresh_array_metadata()
        self._update_status(status.OK, "")

    def _update_status(self, new_status, message):
        self._current_status = new_status, message
        self._cache.put(self._name, "status", self._current_status, time.time())

    def _set_custom_record_fields(self):
        self._record_fields["max_size_x"] = "MaxSizeX_RBV"
        self._record_fields["max_size_y"] = "MaxSizeY_RBV"
        self._record_fields["data_type"] = "DataType_RBV"
        self._record_fields["readpv"] = "NumImagesCounter_RBV"
        self._record_fields["detector_state"] = "DetectorState_RBV"
        self._record_fields["detector_state.STAT"] = "DetectorState_RBV.STAT"
        self._record_fields["detector_state.SEVR"] = "DetectorState_RBV.SEVR"
        self._record_fields["array_rate_rbv"] = "ArrayRate_RBV"
        self._record_fields["acquire"] = "Acquire"
        self._record_fields["acquire_status"] = "AcquireBusy"
        self._record_fields["image_pv"] = self.image_pv

    def _get_pv_parameters(self):
        return set(self._record_fields) | set(["image_pv"])

    def _get_pv_name(self, pvparam):
        pv_name = self._record_fields.get(pvparam)
        if pvparam == "image_pv":
            return self.image_pv
        if pv_name:
            return self.pv_root + pv_name
        return getattr(self, pvparam)

    def valueInfo(self):
        return (Value(self.name, fmtstr="%d"),)

    def arrayInfo(self):
        return (self._refresh_array_metadata(),)

    def _refresh_array_metadata(self):
        shape = self._get_array_shape()
        data_type = self._get_array_dtype()
        self._plot_update_delay = (shape[0] * shape[1]) / 2097152.0
        if (
            self.arraydesc.name != self.name
            or self.arraydesc.shape != shape
            or self.arraydesc.dtype != data_type
        ):
            self.arraydesc = ArrayDesc(self.name, shape=shape, dtype=data_type)
            self._image_array = numpy.zeros(shape, dtype=data_type)
        return self.arraydesc

    def _get_array_shape(self):
        return self._get_pv("max_size_y"), self._get_pv("max_size_x")

    def _get_array_dtype(self):
        return numpy.uint32

    def status_change_callback(
        self, name, param, value, units, limits, severity, message, **kwargs
    ):
        if (
            param == "readpv"
            and value != 0
            and time.monotonic() >= self._last_update + self._plot_update_delay
        ):
            _thread = createThread(f"get_image_{time.time_ns()}", self.get_image)

        EpicsDevice.status_change_callback(
            self, name, param, value, units, limits, severity, message, **kwargs
        )

    def get_image(self):
        arraydesc = self._refresh_array_metadata()
        dataarray = numpy.asarray(self._get_pv("image_pv")).reshape(arraydesc.shape)
        self.putResult(LIVE, dataarray, time.time())
        self._last_update = time.monotonic()

    def putResult(self, quality, data, timestamp):
        image = numpy.ascontiguousarray(data)
        self._image_array = image
        databuffer = [byteBuffer(image)]
        datadesc = [
            dict(
                dtype=image.dtype.str,
                shape=image.shape,
                labels={
                    "x": {"define": "classic"},
                    "y": {"define": "classic"},
                },
                plotcount=1,
            )
        ]
        if databuffer:
            parameters = dict(
                uid=0,
                time=timestamp,
                det=self._get_live_detector_name(),
                tag=LIVE,
                datadescs=datadesc,
            )
            labelbuffers = []
            with self._image_processing_lock:
                session.updateLiveData(parameters, databuffer, labelbuffers)

    def doStatus(self, maxage=0):
        detector_state = self._get_pv("acquire_status", True)
        alarm_status = STAT_TO_STATUS.get(
            self._get_pv("detector_state.STAT"), status.UNKNOWN
        )
        alarm_severity = SEVERITY_TO_STATUS.get(
            self._get_pv("detector_state.SEVR"), status.UNKNOWN
        )
        if detector_state != "Done" and alarm_severity < status.BUSY:
            alarm_severity = status.BUSY
        self._write_alarm_to_log(detector_state, alarm_severity, alarm_status)
        return alarm_severity, detector_state

    def _write_alarm_to_log(self, pv_value, severity, stat):
        msg_format = "%s (%s)"
        if severity in [status.ERROR, status.UNKNOWN]:
            self.log.error(msg_format, pv_value, stat)
        elif severity == status.WARN:
            self.log.warning(msg_format, pv_value, stat)

    def doStart(self):
        self.doAcquire()

    def doAcquire(self):
        self._put_pv("acquire", 1)

    def doFinish(self):
        self.doStop()

    def doStop(self):
        self._put_pv("acquire", 0)

    def doRead(self, maxage=0):
        return self._get_pv("readpv")

    def doReadArray(self, quality):
        self._refresh_array_metadata()
        return self._image_array

    def _get_live_detector_name(self):
        if len(self._sdevs) != 1:
            raise ProgrammingError(
                f"{self.name} must be attached to exactly one Detector, "
                f"found: {self._sdevs}"
            )
        return next(iter(self._sdevs))

    def get_topic_and_source(self):
        return None, None


class TimepixDetector(AreaDetector):
    parameters = {
        "threshold_fine": Param(
            "Threshold fine value.",
            settable=True,
            volatile=True,
        ),
        "threshold_coarse": Param(
            "Threshold coarse value.",
            settable=True,
            volatile=True,
        ),
        "acquiretime": Param("Exposure time ", settable=True, volatile=True),
        "acquireperiod": Param(
            "Time between exposure starts.", settable=True, volatile=True
        ),
        "nprocessing": Param(
            "Number of .tpx files queued for processing.", settable=False, volatile=True
        ),
        "min_photons": Param(
            "Minimum number of photons for a neutron.", settable=True, volatile=True
        ),
        "min_psd": Param(
            "Minimum pulse shape discrimination value for a neutron.",
            settable=True,
            volatile=True,
        ),
        "max_photons": Param(
            "Maximum number of photons for a neutron.",
            type=int,
            settable=True,
            volatile=True,
        ),
        "max_psd": Param(
            "Maximum pulse shape discrimination value for a neutron.",
            type=float,
            settable=True,
            volatile=True,
        ),
        "photon_max_pixel_distance": Param(
            "Maximum distance in pixels between pixels of the same photon.",
            type=float,
            settable=True,
            volatile=True,
        ),
        "photon_max_pixel_time_gap": Param(
            "Maximum time between pixels of the same photon.",
            type=float,
            unit="s",
            settable=True,
            volatile=True,
        ),
        "photon_min_pixels": Param(
            "Minimum number of pixels for a photon.",
            type=int,
            settable=True,
            volatile=True,
        ),
        "photon_max_pixels": Param(
            "Maximum number of pixels for a photon.",
            type=int,
            settable=True,
            volatile=True,
        ),
        "use_tdc1": Param(
            "Whether EMPIR uses TDC1 when it turns pixels into photons.",
            type=bool,
            settable=True,
            volatile=True,
        ),
        "event_max_photon_distance": Param(
            "Maximum distance in pixels between photons of the same event.",
            type=float,
            settable=True,
            volatile=True,
        ),
        "event_max_photon_time_gap": Param(
            "Maximum time between photons of the same event.",
            type=float,
            unit="s",
            settable=True,
            volatile=True,
        ),
        "event_max_duration": Param(
            "Maximum duration of an event.",
            type=float,
            unit="s",
            settable=True,
            volatile=True,
        ),
        "event_time_window_extension": Param(
            "Extension of the event time window.",
            type=float,
            settable=True,
            volatile=True,
        ),
        "image_size_x": Param(
            "Size of the EMPIR image in x.",
            type=int,
            settable=True,
            volatile=True,
        ),
        "image_size_y": Param(
            "Size of the EMPIR image in y.",
            type=int,
            settable=True,
            volatile=True,
        ),
        "image_time_resolution": Param(
            "Time resolution of the EMPIR image.",
            type=float,
            unit="s",
            settable=True,
            volatile=True,
        ),
        "image_time_limit": Param(
            "Time limit of the EMPIR image.",
            type=int,
            settable=True,
            volatile=True,
        ),
        "external_trigger_reference": Param(
            "External trigger time reference for the EMPIR image.",
            type=str,
            settable=True,
            volatile=True,
        ),
    }

    def doPreinit(self, mode):
        self._init_area_detector_state()
        if mode == SIMULATION:
            return

        self._control_pvs = {
            "acquire_time": "AcquireTime",
            "acquire_period": "AcquirePeriod",
            "threshold_fine": "CHIP0_Vth_fine",
            "threshold_coarse": "CHIP0_Vth_coarse",
            "folder_path": "RawFilePath",
        }
        self._record_fields = {
            key + "_rbv": value + "_RBV" for key, value in self._control_pvs.items()
        }
        self._record_fields.update(self._control_pvs)
        self._set_custom_record_fields()
        EpicsDevice.doPreinit(self, mode)

    def _set_custom_record_fields(self):
        AreaDetector._set_custom_record_fields(self)
        self._record_fields["write_data"] = "WriteData"
        self._record_fields["num_processing"] = "N_Processing"
        self._record_fields["path_to_add"] = "PathToAdd"
        self._record_fields["path_last_added"] = "PathLastAdded"
        self._record_fields["min_photons"] = "EvFlit_PhMin"
        self._record_fields["min_psd"] = "EvFlit_PsdMin"
        self._record_fields["max_photons"] = "EvFlit_PhMax"
        self._record_fields["max_psd"] = "EvFlit_PsdMax"
        self._record_fields["photon_max_pixel_distance"] = "PxPh_dSpace"
        self._record_fields["photon_max_pixel_time_gap"] = "PxPh_dTime"
        self._record_fields["photon_min_pixels"] = "PxPh_NPixMin"
        self._record_fields["photon_max_pixels"] = "PxPh_NPixMax"
        self._record_fields["use_tdc1"] = "PxPh_Tdc1"
        self._record_fields["event_max_photon_distance"] = "PhEv_dSpace"
        self._record_fields["event_max_photon_time_gap"] = "PhEv_dTime"
        self._record_fields["event_max_duration"] = "PhEv_DurMax"
        self._record_fields["event_time_window_extension"] = "PhEv_dTimeExt"
        self._record_fields["image_size_x"] = "EvImg_SizeX"
        self._record_fields["image_size_y"] = "EvImg_SizeY"
        self._record_fields["image_time_resolution"] = "EvImg_TimeRes"
        self._record_fields["image_time_limit"] = "EvImg_TimeLimit"
        self._record_fields["external_trigger_reference"] = "EvImg_ExtTrig"
        self._record_fields["first_trigger"] = "FirstTrigger"
        self._record_fields["ts_ready"] = "TSReady"

    def to_str(self, int_list):
        """Convert list of ints to string, ignoring trailing nulls."""
        return bytes(int_list).decode("utf-8", errors="ignore").rstrip("\x00")

    def to_int_list(self, s):
        """Convert string to list of ints with a trailing null."""
        return list(s.encode("utf-8")) + [0]

    def _wait_until(self, pv_name, expected_value, precision=None, timeout=5.0):
        """Set up a subscription and wait until the PV reaches the expected value."""
        event = threading.Event()

        def callback(name, param, value, units, limits, severity, message, **kwargs):
            if precision is not None and isinstance(value, (int, float)):
                if abs(value - expected_value) <= precision:
                    event.set()
            else:
                if value == expected_value:
                    event.set()

        sub = self._epics_wrapper.subscribe(
            f"{self.pv_root}{self._record_fields[pv_name]}",
            pv_name,
            callback,
        )
        try:
            # already done? exit immediately
            current_value = self._get_pv(
                pv_name,
                as_string=not isinstance(expected_value, (int, float)),
            )
            if precision is not None and isinstance(current_value, (int, float)):
                if abs(current_value - expected_value) <= precision:
                    return
            else:
                if current_value == expected_value:
                    return
            # wait for callback to signal completion
            if not event.wait(timeout):
                raise TimeoutError(
                    f"Timeout waiting for {pv_name} to become {expected_value}"
                )
        finally:
            self._epics_wrapper.close_subscription(sub)

    def doStart(self):
        foldername = f"raw_tpx_{time.time_ns()}"
        path_name = f"file:/data/{foldername}"
        ascii_path_name = self.to_int_list(path_name)

        # first we need to set the output folder path. use time_ns to make it unique
        self._put_pv("folder_path", ascii_path_name)

        # we then need to set write_data to 1 to actually update the path
        self._put_pv("write_data", 1)

        # force ts_ready to 0 so we can wait for it to become 1 after triggering
        self._put_pv("ts_ready", 0)

        # we then start the acquisition as normal
        self.doAcquire()
        # wait until the IOC has received a trigger
        self._wait_until("ts_ready", 1)

        # we then need to set the path_toAdd to the same filename for empir to look for the new folder
        self._put_pv("path_to_add", foldername)
        # wait until EMPIR has confirmed it has queued the new folder for processing
        self._wait_until("path_last_added", foldername)

    def doReadNprocessing(self):
        return self._get_pv("num_processing")

    def doReadMin_Photons(self):
        return self._get_pv("min_photons")

    def doWriteMin_Photons(self, value):
        self._put_pv("min_photons", value)

    def doReadMin_Psd(self):
        return self._get_pv("min_psd")

    def doWriteMin_Psd(self, value):
        self._put_pv("min_psd", value)

    def doReadMax_Photons(self):
        return self._get_pv("max_photons")

    def doWriteMax_Photons(self, value):
        self._put_pv("max_photons", value)

    def doReadMax_Psd(self):
        return self._get_pv("max_psd")

    def doWriteMax_Psd(self, value):
        self._put_pv("max_psd", value)

    def doReadPhoton_Max_Pixel_Distance(self):
        return self._get_pv("photon_max_pixel_distance")

    def doWritePhoton_Max_Pixel_Distance(self, value):
        self._put_pv("photon_max_pixel_distance", value)

    def doReadPhoton_Max_Pixel_Time_Gap(self):
        return self._get_pv("photon_max_pixel_time_gap")

    def doWritePhoton_Max_Pixel_Time_Gap(self, value):
        self._put_pv("photon_max_pixel_time_gap", value)

    def doReadPhoton_Min_Pixels(self):
        return self._get_pv("photon_min_pixels")

    def doWritePhoton_Min_Pixels(self, value):
        self._put_pv("photon_min_pixels", value)

    def doReadPhoton_Max_Pixels(self):
        return self._get_pv("photon_max_pixels")

    def doWritePhoton_Max_Pixels(self, value):
        self._put_pv("photon_max_pixels", value)

    def doReadUse_Tdc1(self):
        return bool(self._get_pv("use_tdc1"))

    def doWriteUse_Tdc1(self, value):
        self._put_pv("use_tdc1", int(value))

    def doReadEvent_Max_Photon_Distance(self):
        return self._get_pv("event_max_photon_distance")

    def doWriteEvent_Max_Photon_Distance(self, value):
        self._put_pv("event_max_photon_distance", value)

    def doReadEvent_Max_Photon_Time_Gap(self):
        return self._get_pv("event_max_photon_time_gap")

    def doWriteEvent_Max_Photon_Time_Gap(self, value):
        self._put_pv("event_max_photon_time_gap", value)

    def doReadEvent_Max_Duration(self):
        return self._get_pv("event_max_duration")

    def doWriteEvent_Max_Duration(self, value):
        self._put_pv("event_max_duration", value)

    def doReadEvent_Time_Window_Extension(self):
        return self._get_pv("event_time_window_extension")

    def doWriteEvent_Time_Window_Extension(self, value):
        self._put_pv("event_time_window_extension", value)

    def doReadImage_Size_X(self):
        return self._get_pv("image_size_x")

    def doWriteImage_Size_X(self, value):
        self._put_pv("image_size_x", value)

    def doReadImage_Size_Y(self):
        return self._get_pv("image_size_y")

    def doWriteImage_Size_Y(self, value):
        self._put_pv("image_size_y", value)

    def doReadImage_Time_Resolution(self):
        return self._get_pv("image_time_resolution")

    def doWriteImage_Time_Resolution(self, value):
        self._put_pv("image_time_resolution", value)

    def doReadImage_Time_Limit(self):
        return self._get_pv("image_time_limit")

    def doWriteImage_Time_Limit(self, value):
        self._put_pv("image_time_limit", value)

    def doReadExternal_Trigger_Reference(self):
        return self._get_pv("external_trigger_reference", as_string=True)

    def doWriteExternal_Trigger_Reference(self, value):
        self._put_pv("external_trigger_reference", value)

    def doReadAcquiretime(self):
        return self._get_pv("acquire_time_rbv")

    def doWriteAcquiretime(self, value):
        self._put_pv("acquire_time", value)

    def doReadAcquireperiod(self):
        return self._get_pv("acquire_period_rbv")

    def doWriteAcquireperiod(self, value):
        self._put_pv("acquire_period", value)

    def doReadThreshold_Fine(self):
        return self._get_pv("threshold_fine_rbv")

    def doWriteThreshold_Fine(self, value):
        self._put_pv("threshold_fine", value)

    def doReadThreshold_Coarse(self):
        return self._get_pv("threshold_coarse_rbv")

    def doWriteThreshold_Coarse(self, value):
        self._put_pv("threshold_coarse", value)


class ADSimDetector(AreaDetector):
    """
    Device that controls and acquires data from an ADSimDetector.
    """

    parameters = {
        "imagemode": Param(
            "Mode to acquire images.",
            type=oneof("single", "multiple", "continuous"),
            settable=True,
            default="continuous",
            volatile=True,
        ),
        "binning": Param(
            "Binning factor",
            type=oneof("1x1", "2x2", "4x4"),
            settable=True,
            default="1x1",
            volatile=False,
        ),
        "sizex": Param("Image X size.", settable=True, volatile=True),
        "sizey": Param("Image Y size.", settable=True, volatile=True),
        "startx": Param("Image X start index.", settable=True, volatile=True),
        "starty": Param("Image Y start index.", settable=True, volatile=True),
        "binx": Param("Binning factor X", settable=True, volatile=True),
        "biny": Param("Binning factor Y", settable=True, volatile=True),
        "acquiretime": Param("Exposure time", settable=True, volatile=True),
        "acquireperiod": Param("Acquire period", settable=True, volatile=True),
        "numimages": Param(
            "Number of images to take (only in imageMode=multiple).",
            settable=True,
            volatile=True,
        ),
        "numexposures": Param(
            "Number of exposures per image.", settable=True, volatile=True
        ),
    }

    def doPreinit(self, mode):
        self._init_area_detector_state()
        if mode == SIMULATION:
            return

        self._control_pvs = {
            "size_x": "SizeX",
            "size_y": "SizeY",
            "min_x": "MinX",
            "min_y": "MinY",
            "bin_x": "BinX",
            "bin_y": "BinY",
            "acquire_time": "AcquireTime",
            "acquire_period": "AcquirePeriod",
            "num_images": "NumImages",
            "num_exposures": "NumExposures",
            "image_mode": "ImageMode",
        }
        self._record_fields = {
            key + "_rbv": value + "_RBV" for key, value in self._control_pvs.items()
        }
        self._record_fields.update(self._control_pvs)
        AreaDetector._set_custom_record_fields(self)
        EpicsDevice.doPreinit(self, mode)

    def _get_pv_parameters(self):
        return set(self._record_fields) | set(["image_pv"])

    def _get_array_shape(self):
        shape = self._get_pv("size_y"), self._get_pv("size_x")
        binning_factor = int(self.binning[0])
        return (shape[0] // binning_factor, shape[1] // binning_factor)

    def _get_array_dtype(self):
        return data_type_t[self._get_pv("data_type", as_string=True)]

    def _write_alarm_to_log(self, pv_value, severity, stat):
        msg_format = "%s (%s)"
        if severity in [status.ERROR, status.UNKNOWN]:
            self.log.error(msg_format, pv_value, stat)
        elif severity == status.WARN:
            self.log.warning(msg_format, pv_value, stat)

    def _limit_size(self, value, max_pv):
        max_value = self._get_pv(max_pv)
        if value > max_value:
            value = max_value
        elif value < max_value:
            self.subarraymode = True
        return int(value)

    def _limit_start(self, value):
        if value < 0:
            value = 0
        elif value > 0:
            self.subarraymode = True
        return int(value)

    def check_if_max_size(self):
        if (
            self.sizex == self._get_pv("max_size_x")
            and self.sizey == self._get_pv("max_size_y")
            and self.startx == 0
            and self.starty == 0
        ):
            self.subarraymode = False

    def doReadSizex(self):
        return self._get_pv("size_x_rbv")

    def doWriteSizex(self, value):
        self._put_pv("size_x", self._limit_size(value, "max_size_x"))
        self.check_if_max_size()

    def doReadSizey(self):
        return self._get_pv("size_y_rbv")

    def doWriteSizey(self, value):
        self._put_pv("size_y", self._limit_size(value, "max_size_y"))
        self.check_if_max_size()

    def doReadStartx(self):
        return self._get_pv("min_x_rbv")

    def doWriteStartx(self, value):
        self._put_pv("min_x", self._limit_start(value))

    def doReadStarty(self):
        return self._get_pv("min_y_rbv")

    def doWriteStarty(self, value):
        self._put_pv("min_y", self._limit_start(value))

    def doReadBinx(self):
        return self._get_pv("bin_x_rbv")

    def doWriteBinx(self, value):
        self._put_pv("bin_x", value)

    def doReadBiny(self):
        return self._get_pv("bin_y_rbv")

    def doWriteBiny(self, value):
        self._put_pv("bin_y", value)

    def doReadAcquiretime(self):
        return self._get_pv("acquire_time")

    def doWriteAcquiretime(self, value):
        self._put_pv("acquire_time", value)

    def doReadAcquireperiod(self):
        return self._get_pv("acquire_period")

    def doWriteAcquireperiod(self, value):
        return self._put_pv("acquire_period", value)

    def doReadNumimages(self):
        return self._get_pv("num_images_rbv")

    def doWriteNumimages(self, value):
        self._put_pv("num_images", value)

    def doReadNumexposures(self):
        return self._get_pv("num_exposures_rbv")

    def doWriteNumexposures(self, value):
        self._put_pv("num_exposures", value)

    def doWriteImagemode(self, value):
        self._put_pv("image_mode", ImageMode[value.upper()].value)

    def doReadImagemode(self):
        return ImageMode(self._get_pv("image_mode")).name.lower()


class OrcaFlash4(AreaDetector):
    """
    Device that controls and acquires data from an Orca Flash 4 area detector.
    """

    parameters = {
        "topicpv": Param(
            "Topic pv name where the image is.",
            type=str,
            mandatory=True,
            settable=False,
            default=False,
        ),
        "sourcepv": Param(
            "Source pv name for the image data on the topic.",
            type=str,
            mandatory=True,
            settable=False,
            default=False,
        ),
        "imagemode": Param(
            "Mode to acquire images.",
            type=oneof("single", "multiple", "continuous"),
            settable=True,
            default="continuous",
            volatile=True,
        ),
        "binning": Param(
            "Binning factor",
            type=oneof("1x1", "2x2", "4x4"),
            settable=True,
            default="1x1",
            volatile=True,
        ),
        "subarraymode": Param(
            "Subarray of whole image active.",
            type=bool,
            settable=True,
            default=False,
            volatile=True,
        ),
        "sizex": Param("Image X size.", settable=True, volatile=True),
        "sizey": Param("Image Y size.", settable=True, volatile=True),
        "startx": Param("Image X start index.", settable=True, volatile=True),
        "starty": Param("Image Y start index.", settable=True, volatile=True),
        "binx": Param("Binning factor X", settable=True, volatile=True),
        "biny": Param("Binning factor Y", settable=True, volatile=True),
        "numimages": Param(
            "Number of images to take (only in imageMode=multiple).",
            settable=True,
            volatile=True,
        ),
        "numexposures": Param(
            "Number of exposures per image.", settable=True, volatile=True
        ),
        "numtriggers": Param(
            "Number of triggers per image.", settable=True, volatile=True
        ),
        "triggeractive": Param(
            "In sync_readout mode, exposure is set via numtriggers, not acquiretime/acquireperiod.",
            type=oneof("edge", "level", "sync_readout"),
            settable=True,
            volatile=True,
        ),
        "chip_coolingmode": Param(
            "Cooling mode of the camera.",
            type=oneof("off", "on", "max"),
            settable=True,
            volatile=True,
        ),
        "chip_temperature": Param(
            "Temperature of the camera.", settable=False, volatile=True
        ),
        "watercooler_mode": Param(
            "Set if the watercooler is on or off.",
            settable=True,
            volatile=True,
            type=oneof("ON", "OFF"),
        ),
        "watercooler_temperature": Param(
            "Temperature of the water cooling the camera.", settable=True, volatile=True
        ),
        "acquiretime": Param("Exposure time ", settable=True, volatile=True),
        "acquireperiod": Param(
            "Time between exposure starts.", settable=True, volatile=True
        ),
    }

    attached_devices = {
        "watercooler_mode": Attach(
            "Run mode on/off", EpicsMappedMoveable, optional=True
        ),
        "watercooler_temperature": Attach(
            "Temperature of the water", EpicsAnalogMoveable, optional=True
        ),
    }

    def doPreinit(self, mode):
        self._init_area_detector_state()
        if mode == SIMULATION:
            return

        self._control_pvs = {
            "size_x": "SizeX",
            "size_y": "SizeY",
            "min_x": "MinX",
            "min_y": "MinY",
            "bin_x": "BinX",
            "bin_y": "BinY",
            "acquire_time": "AcquireTime",
            "acquire_period": "AcquirePeriod",
            "num_images": "NumImages",
            "num_exposures": "NumExposures",
            "image_mode": "ImageMode",
        }
        self._record_fields = {
            key + "_rbv": value + "_RBV" for key, value in self._control_pvs.items()
        }
        self._record_fields.update(self._control_pvs)
        self._set_custom_record_fields()
        EpicsDevice.doPreinit(self, mode)

    def doPrepare(self):
        AreaDetector.doPrepare(self)

        # Set up external trigger
        self._put_pv("trigger_source", TriggerSource.EXTERNAL.value)
        self._put_pv("trigger_mode", TriggerMode.NORMAL.value)
        self._put_pv("trigger_active", TriggerActive.SYNC_READOUT.value)
        self._put_pv("trigger_global_exposure", TriggerGlobalExposure.DELAYED.value)
        self._put_pv("trigger_polarity", TriggerPolarity.POSITIVE.value)
        self._put_pv("trigger_connector", TriggerConnector.BNC.value)
        self._put_pv(
            "internal_trigger_handling", TriggerInternalHandling.SHORT_EXPOSURE.value
        )

    def _set_custom_record_fields(self):
        AreaDetector._set_custom_record_fields(self)
        self._record_fields["subarray_mode"] = "SubarrayMode-S"
        self._record_fields["subarray_mode_rbv"] = "SubarrayMode-RB"
        self._record_fields["binning_factor"] = "Binning-S"
        self._record_fields["binning_factor_rbv"] = "Binning-RB"
        self._record_fields["chip_temperature"] = "Temperature-R"
        self._record_fields["cooling_mode"] = "SensorCooler-S"
        self._record_fields["cooling_mode_rbv"] = "SensorCooler-RB"
        self._record_fields["trigger_source"] = "TriggerSource-S"
        self._record_fields["trigger_source_rbv"] = "TriggerSource-RB"
        self._record_fields["trigger_mode"] = "TriggerMode-S"
        self._record_fields["trigger_mode_rbv"] = "TriggerMode-RB"
        self._record_fields["trigger_active"] = "TriggerActive-S"
        self._record_fields["trigger_active_rbv"] = "TriggerActive-RB"
        self._record_fields["trigger_global_exposure"] = "TriggerGlobalExposure-S"
        self._record_fields["trigger_global_exposure_rbv"] = "TriggerGlobalExposure-RB"
        self._record_fields["trigger_polarity"] = "TriggerPolarity-S"
        self._record_fields["trigger_polarity_rbv"] = "TriggerPolarity-RB"
        self._record_fields["trigger_connector"] = "TriggerConnector-S"
        self._record_fields["trigger_connector_rbv"] = "TriggerConnector-RB"
        self._record_fields["num_triggers"] = "TriggerTimes-S"
        self._record_fields["num_triggers_rbv"] = "TriggerTimes-RB"
        self._record_fields["trigger_delay"] = "TriggerDelay-S"
        self._record_fields["trigger_delay_rbv"] = "TriggerDelay-RB"
        self._record_fields["internal_trigger_handling"] = "InternalTriggerHandling-S"
        self._record_fields["internal_trigger_handling_rbv"] = (
            "InternalTriggerHandling-RB"
        )
        self._record_fields["topicpv"] = self.topicpv
        self._record_fields["sourcepv"] = self.sourcepv

    def _get_pv_parameters(self):
        return set(self._record_fields) | set(["image_pv", "topicpv", "sourcepv"])

    def _get_pv_name(self, pvparam):
        pv_name = self._record_fields.get(pvparam)
        if pvparam == "image_pv":
            return self.image_pv
        if pvparam == "topicpv":
            return self.topicpv
        if pvparam == "sourcepv":
            return self.sourcepv
        if pv_name:
            return self.pv_root + pv_name
        return getattr(self, pvparam)

    def _get_array_shape(self):
        shape = self._get_pv("size_y"), self._get_pv("size_x")
        binning_factor = int(self.binning[0])
        return (shape[0] // binning_factor, shape[1] // binning_factor)

    def _get_array_dtype(self):
        return data_type_t[self._get_pv("data_type", as_string=True)]

    def doStatus(self, maxage=0):
        detector_state = self._get_pv("acquire_status", True)
        alarm_status = STAT_TO_STATUS.get(
            self._get_pv("detector_state.STAT"), status.UNKNOWN
        )
        alarm_severity = SEVERITY_TO_STATUS.get(
            self._get_pv("detector_state.SEVR"), status.UNKNOWN
        )
        if detector_state != "Done" and alarm_severity < status.BUSY:
            alarm_severity = status.BUSY
        self._write_alarm_to_log(detector_state, alarm_severity, alarm_status)
        return alarm_severity, f"{detector_state}, image mode is {self.imagemode}"

    def _write_alarm_to_log(self, pv_value, severity, stat):
        msg_format = "%s (%s)"
        if severity in [status.ERROR, status.UNKNOWN]:
            self.log.error(msg_format, pv_value, stat)
        elif severity == status.WARN:
            self.log.warning(msg_format, pv_value, stat)

    def _limit_size(self, value, max_pv):
        max_value = self._get_pv(max_pv)
        if value > max_value:
            value = max_value
        elif value < max_value:
            self.subarraymode = True
        return int(value)

    def _limit_start(self, value):
        if value < 0:
            value = 0
        elif value > 0:
            self.subarraymode = True
        return int(value)

    def check_if_max_size(self):
        if (
            self.sizex == self._get_pv("max_size_x")
            and self.sizey == self._get_pv("max_size_y")
            and self.startx == 0
            and self.starty == 0
        ):
            self.subarraymode = False

    def doStart(self):
        num_images = self.preselection if self.iscontroller else None

        if num_images == 0:
            return
        elif not num_images or num_images < 0:
            self.imagemode = "continuous"
        elif num_images == 1:
            self.imagemode = "single"
        elif num_images > 1:
            self.imagemode = "multiple"
            self.numimages = num_images

        self.doAcquire()

    def doReadSizex(self):
        return self._get_pv("size_x_rbv")

    def doWriteSizex(self, value):
        self._put_pv("size_x", self._limit_size(value, "max_size_x"))
        self.check_if_max_size()

    def doReadSizey(self):
        return self._get_pv("size_y_rbv")

    def doWriteSizey(self, value):
        self._put_pv("size_y", self._limit_size(value, "max_size_y"))
        self.check_if_max_size()

    def doReadStartx(self):
        return self._get_pv("min_x_rbv")

    def doWriteStartx(self, value):
        self._put_pv("min_x", self._limit_start(value))

    def doReadStarty(self):
        return self._get_pv("min_y_rbv")

    def doWriteStarty(self, value):
        self._put_pv("min_y", self._limit_start(value))

    def doReadBinx(self):
        return self._get_pv("bin_x_rbv")

    def doWriteBinx(self, value):
        self._put_pv("bin_x", value)

    def doReadBiny(self):
        return self._get_pv("bin_y_rbv")

    def doWriteBiny(self, value):
        self._put_pv("bin_y", value)

    def doReadNumimages(self):
        return self._get_pv("num_images_rbv")

    def doWriteNumimages(self, value):
        self._put_pv("num_images", value)

    def doReadNumexposures(self):
        return self._get_pv("num_exposures_rbv")

    def doWriteNumexposures(self, value):
        self._put_pv("num_exposures", value)

    def doWriteImagemode(self, value):
        self._put_pv("image_mode", ImageMode[value.upper()].value)

    def doReadImagemode(self):
        return ImageMode(self._get_pv("image_mode")).name.lower()

    def doReadSubarraymode(self):
        return self._get_pv("subarray_mode_rbv")

    def doWriteSubarraymode(self, value):
        self._put_pv("subarray_mode", value)

    def doReadBinning(self):
        return binning_factor_map[self._get_pv("binning_factor_rbv")]

    def doWriteBinning(self, value):
        self._put_pv("binning_factor", value)

    def doReadNumtriggers(self):
        return self._get_pv("num_triggers_rbv")

    def doWriteNumtriggers(self, value):
        self._put_pv("num_triggers", value)

    def doReadTriggeractive(self):
        return TriggerActive(self._get_pv("trigger_active_rbv")).name.lower()

    def doWriteTriggeractive(self, value):
        self._put_pv("trigger_active", TriggerActive[value.upper()].value)

    def get_topic_and_source(self):
        return self._get_pv("topicpv", as_string=True), self._get_pv(
            "sourcepv", as_string=True
        )

    def doReadChip_Coolingmode(self):
        return CoolingMode(self._get_pv("cooling_mode_rbv")).name.lower()

    def doWriteChip_Coolingmode(self, value):
        if self.watercooler_mode.upper() == "OFF" and value.upper() != "OFF":
            if self._attached_watercooler_mode is None:
                self.log.warning(
                    f"Cannot set chip cooling mode to {value} "
                    f"because there is no attached cooler."
                )
                return

            self.log.warning(
                f"Cannot set chip cooling mode to {value} if water cooler is OFF."
            )
            return

        self._put_pv("cooling_mode", CoolingMode[value.upper()].value)

    def doReadChip_Temperature(self):
        return self._get_pv("chip_temperature")

    def doReadWatercooler_Mode(self):
        if self._attached_watercooler_mode is not None:
            watercooler_mode = self._attached_watercooler_mode.read()

            if (
                self.chip_coolingmode.upper() != "OFF"
                and watercooler_mode.upper() == "OFF"
            ):
                self.log.warning(
                    f"The chip cooling mode is {self.chip_coolingmode}. "
                    f"Turn it off since the water cooler is off."
                )
                self.chip_coolingmode = "off"

            return watercooler_mode

        # We don't know the value but safe to assume it is off
        return "OFF"

    def doWriteWatercooler_Mode(self, value):
        if value.upper() == "OFF" and self.chip_coolingmode.upper() != "OFF":
            self.log.warning(
                f"Cannot turn off water cooler if cooling mode "
                f"is {self.chip_coolingmode}."
            )
            return

        if self._attached_watercooler_mode is not None:
            self._attached_watercooler_mode.start(value)

    def doReadWatercooler_Temperature(self):
        if self._attached_watercooler_temperature is not None:
            return self._attached_watercooler_temperature.read()
        return -273.15

    def doWriteWatercooler_Temperature(self, value):
        if self._attached_watercooler_temperature is not None:
            self._attached_watercooler_temperature.start(value)

    def time2pulses(self, time):
        return round(14 * time)

    def pulses2time(self, pulses):
        return pulses / 14

    def doReadAcquiretime(self):
        """
        doReadAcquireperiod and doReadAcquiretime were chosen to be the same
        for Orca in NICOS because at ESS only this mode of operation is required
        (for now at least)
        """
        return self.pulses2time(self._get_pv("num_triggers_rbv"))

    def doWriteAcquiretime(self, value):
        """
        doWriteAcquiretime and doWriteAcquireperiod were chosen to be the same
        for Orca in NICOS because at ESS only this mode of operation is required
        (for now at least)
        """
        self._put_pv("num_triggers", self.time2pulses(value))

    def doReadAcquireperiod(self):
        """
        doReadAcquireperiod and doReadAcquiretime were chosen to be the same
        for Orca in NICOS because at ESS only this mode of operation is required
        (for now at least)
        """
        return self.pulses2time(self._get_pv("num_triggers_rbv"))

    def doWriteAcquireperiod(self, value):
        """
        doWriteAcquiretime and doWriteAcquireperiod were chosen to be the same
        for Orca in NICOS because at ESS only this mode of operation is required
        (for now at least)
        """
        self._put_pv("num_triggers", self.time2pulses(value))


class AreaDetectorCollector(Detector):
    """Detector that collects area-detector image channels."""

    def get_array_size(self, topic, source):
        for area_detector in self._attached_images:
            if (topic, source) == area_detector.get_topic_and_source():
                return area_detector.arrayInfo()[0].shape
        self.log.error(
            "No array size was found for area detector with topic %s and source %s.",
            topic,
            source,
        )
        return []
