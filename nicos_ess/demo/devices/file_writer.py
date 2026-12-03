"""Device that controls and monitors the external file writers through Kafka."""

import threading
import time
import uuid
from datetime import datetime
from os import path

from streaming_data_types import (
    serialise_6s4t,
)

from nicos import session
from nicos.core import (
    ADMIN,
    POLLER,
    SIMULATION,
    Param,
    Readable,
    listof,
    status,
)
from nicos.utils import printTable, readFileCounter, updateFileCounter

# When stoptime is not defined use an easily recognisable timestamp
# far far in the future.
LATE_OCT_2191 = datetime.fromtimestamp(7_000_000_000)
HISTORY_LENGTH = 10
DELIVERY_TIMEOUT = 10
STOP_ANSWER_TIMEOUT = 10
NOT_STARTED, STARTED, WRITTEN = "NOT_STARTED", "STARTED", "WRITTEN"
REJECTED, FAILED, LOST = "REJECTED", "FAILED", "LOST"


class AlreadyWritingException(Exception):
    """Raised when a new job is requested while another job is active."""


class FileWriterStartError(Exception):
    pass


def incrementFileCounter():
    exp = session.experiment
    counterpath = path.normpath(path.join(exp.dataroot, exp.counterfile))
    if not path.isfile(counterpath):
        session.log.warning("creating new empty file counter file at %s", counterpath)
    nextnum = readFileCounter(counterpath, "file") + 1
    updateFileCounter(counterpath, "file", nextnum)
    return nextnum


def generateMetainfo():
    devices = [
        dev
        for (_, dev) in sorted(
            session.devices.items(), key=lambda name_dev: name_dev[0].lower()
        )
    ]
    metainfo = {}
    for device in devices:
        if "metadata" not in device.visibility:
            continue
        try:
            info = device.info()
        except Exception as err:
            device.log.warning("could not collect metadata, skipping", exc=err)
            continue
        for key, value, strvalue, unit, category in info:
            metainfo[device.name, key] = (value, strvalue, unit, category)
    return metainfo


def _daemon_controller():
    return getattr(getattr(session, "daemon_device", None), "_controller", None)


def _for_each_filewriter(method, *args):
    for dev in list(session.devices.values()):
        if isinstance(dev, FileWriter) and dev._mode != SIMULATION:
            getattr(dev, method)(*args)


def _owning_script():
    # A file started with "execute now" does not belong to the running script.
    if session.checkParallel():
        return None
    return getattr(_daemon_controller(), "reqid_work", None)


def _hook_into_daemon(controller):
    """Stop the files of a script that does not finish."""
    if getattr(controller.eventfunc, "file_writer_hook", False):
        return False
    emit = controller.eventfunc

    def eventfunc(event, data):
        emit(event, data)
        if event != "done":
            return
        try:
            if data.get("success"):
                _for_each_filewriter("release_jobs", data.get("reqid"))
            else:
                reason = "the script did not finish"
                _for_each_filewriter("stop_jobs", reason, data.get("reqid"))
        except Exception:
            session.log.exception("file writer: handling the end of a script failed")

    eventfunc.file_writer_hook = True
    controller.eventfunc = eventfunc
    return True


def _command_id(job_id):
    # the format main always sent: a deployed file writer rejected uuid4 ids
    digits = job_id.replace("-", "")[:12] + "5" + "0" * 11 + uuid.uuid1().hex[:8]
    return str(uuid.UUID(digits[:16] + "8" + digits[17:]))


def _stop_message(job, stop_time):
    return serialise_6s4t(
        job_id=job["id"],
        command_id=_command_id(job["id"]),
        service_id=job["service"],
        stop_time=stop_time,
        run_name="",
    )


def _stoppable(job):
    return job["stop"] is None and job["state"] in (NOT_STARTED, STARTED, LOST)


class FileWriter(Readable):
    """Start and stop file writing jobs and follow them on the status topics."""

    parameters = {
        "jobs": Param(
            "The most recent jobs, kept in the cache",
            type=listof(dict),
            internal=True,
            settable=True,
        ),
        "writing": Param(
            "Whether a file is being written",
            type=bool,
            internal=True,
            settable=True,
        ),
    }

    def doPreinit(self, mode):
        self._lock = threading.RLock()
        self._jobs = {}
        self._sim_job = False

    def doInit(self, mode):
        if session.sessiontype != POLLER:
            self.writing = False

    def doStatus(self, maxage=0):
        cur_status = (status.OK, "")
        if self.writing:
            cur_status = (status.BUSY, "recording data") 
        self._cache.put(self._name, "status", cur_status, time.time())
        return cur_status

    def doRead(self, maxage=0):
        return ""

    def start_job(self):
        """Start a new file-writing job."""
        if self._mode == SIMULATION:
            self._sim_job = True
        else:
            self.check_okay_to_start()
            if self.writing:
                raise AlreadyWritingException(
                    "cannot start writing as writing already in progress"
                )
            self.writing = True
            file_num = incrementFileCounter()
            job_id = self._generate_uuid(file_num)
            start_time = datetime.now()
            start_time.strftime("%Y-%m-%d %H:%M:%S")

            self._start_job(file_num, job_id, "", start_time)
            self.doStatus()
        self.log.info("Filewriting started")

    def _start_job(
        self, counter, job_id, structure, start_time, stop_time=None, replay_of=None
    ):
        job = {
            "id": job_id,
            "number": counter,
            "state": STARTED,
            "start": start_time.timestamp(),
            "stop": stop_time.timestamp() if stop_time else None,
            "error": "",
            "service": "",
            "offset": None,
            "replay_of": replay_of,
            "script": _owning_script(),
            "deadline": time.time(),
        }
        self._jobs[job_id] = job

    def _job(self, job_id):
        with self._lock:
            return dict(self._jobs[job_id])

    def _generate_uuid(self, file_num=""):
        proposal_str = f"{session.experiment.propinfo.get('proposal', '000000'):0>6}"[-6:]
        file_num_str = f"{file_num:0>6}"[-6:]
        # set version to name-based SHA1 hash (constructed)
        prefix = f"{proposal_str}{file_num_str}5"
        random_uuid = uuid.uuid1().hex
        generated_str = prefix + random_uuid[: len(random_uuid) - len(prefix)]
        # set specific variant accepted as RFC 4122 for k2n verification
        return str(uuid.UUID(generated_str[:16] + "8" + generated_str[17:]))

    def stop_job(self, job_number=None):
        if self._mode == SIMULATION:
            self._sim_job = True
        else:
            self.writing = False
            job_id = list(self._jobs.keys())[~0]
            self._jobs[job_id]["state"] = WRITTEN
            self._jobs[job_id]["stop"] = time.time()
        self.log.info("Filewriting stopped")

    def check_okay_to_start(self):
        if not session.experiment.propinfo.get("proposal"):
            if self._mode == SIMULATION:
                self.log.warning("no proposal number has been set")
            else:
                raise RuntimeError("cannot start writing as proposal number not set")
        if self.writing:
            raise AlreadyWritingException(
                "cannot start writing as writing already in progress"
            )

    def get_active_jobs(self):
        return ["abcd1234-abcd-1234-abcd-abcdef123456"] if self._sim_job else []

    def list_jobs(self, n=None):
        def fmt(timestamp):
            if not timestamp:
                return ""
            return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(timestamp))

        admin = session.daemon_device.current_script().user.level == ADMIN
        headers = ["job", "job  GUID"][: 1 + admin]
        headers += ["status", "start time", "stop time", "replay of", "error"]
        rows = [
            [str(job["number"])]
            + [job["id"]] * admin
            + [job["state"], fmt(job["start"]), fmt(job["stop"])]
            + [str(job["replay_of"] or ""), job["error"]]
            for job in self._copy_jobs()[-max(int(n or 0), 0) :]
        ]
        printTable(headers, rows, self.log.info)

    def replay_job(self, job_number):
        if self._mode == SIMULATION:
            return
        self.check_okay_to_start()
        job = next(
            (j for j in self._copy_jobs() if str(j["number"]) == str(job_number)), None
        )
        if not job:
            raise RuntimeError("Could not replay job as that job number was not found")
        file_num = inwritingr()
        self._start_job(
            file_num,
            self._generate_uuid(file_num),
            "",
            datetime.fromtimestamp(job["start"]),
            stop_time=datetime.fromtimestamp(job["stop"]),
            replay_of=job["number"],
        )

        self.log.info("Replay of job #%s started", job["number"])

    def _copy_jobs(self):
        with self._lock:
            return [dict(job) for job in self._jobs.values()]

