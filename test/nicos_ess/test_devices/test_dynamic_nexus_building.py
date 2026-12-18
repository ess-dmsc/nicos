import json
from pathlib import Path

import pytest

from nicos.core import MAIN, POLLER, ConfigurationError
from nicos_ess.devices.datasinks.nexus_structure import NexusStructureJsonFile
from nicos_ess.loki.devices.thermostated_cellholder import ThermoStatedCellHolder
from nicos_ess.utilities.json_utils import (
    build_named_index_map,
    get_by_named_path,
)

try:
    from unittest import TestCase, mock
except ImportError:
    pytestmark = pytest.mark.skip("all tests still WIP")


# Set to None because we load the setup after the mocks are in place.
session_setup = None


def _minimal_metainfo(counter: int = 1) -> dict:
    """Matches the access pattern from generateMetainfo to _insert_metadata/_insert_samples."""
    return {
        ("Exp", "run_title"): ("Test run", "Test run", "", "experiment"),
        ("Exp", "proposal"): ("123456", "123456", "", "experiment"),
        ("Exp", "title"): ("Beamtime Title", "Beamtime Title", "", "experiment"),
        ("Exp", "scripts"): (
            "import foo\nrun()",
            "import foo\nrun()",
            "",
            "experiment",
        ),
        ("Exp", "job_id"): ("uuid-123", "uuid-123", "", "experiment"),
        ("Exp", "users"): (
            [
                {
                    "name": "John Doe",
                    "email": "",
                    "affiliation": "European Spallation Source ERIC (ESS)",
                    "facility_user_id": "johndoe",
                }
            ],
            "({'name': 'John Doe', 'email': '', 'affiliation': 'European Spallation Source ERIC (ESS)', 'facility_user_id': 'johndoe'})",  # noqa: E501
            "",
            "experiment",
        ),
        ("Sample", "samples"): (
            {
                0: {
                    "samplename": "SampleA",
                    "sample_id": "scicat-id",
                    "description": "A test sample",
                }
            },
            "{0: {'samplename': 'SampleA', 'sample_id': 'scicat-id', 'description': 'A test sample'}}",  # noqa: E501
            "",
            "sample",
        ),
        ("Sample", "samplename"): ("SampleA", "SampleA", "", "sample"),
    }


class TestDynamicNexusBuilding(TestCase):
    def create_patch(self, name):
        patcher = mock.patch(name)
        thing = patcher.start()
        self.addCleanup(patcher.stop)
        return thing

    @pytest.fixture(autouse=True)
    def prepare(self, session, log, monkeypatch):
        # Ensure relative paths in setups resolve from repo root
        repo_root = Path(__file__).resolve().parents[3]
        monkeypatch.chdir(repo_root)

        self.session = session
        self.log = log
        self.session.sessiontype = POLLER

        # Patch KafkaConsumer so loading the forwarder setup doesn't try to connect
        self.kafka_consumer_patch = self.create_patch(
            "nicos_ess.devices.kafka.consumer.KafkaConsumer"
        )
        self.kafka_consumer_patch.return_value.topics.return_value = (
            "TEST_forwarderStatus"
        )

        # Start clean and load the three setups needed for the integrated path:
        # forwarder -> motors -> nexus structure
        self.session.unloadSetup()
        self.session.loadSetup("ess_experiment", {})
        self.session.loadSetup("ess_forwarder", {})
        self.session.loadSetup("ess_motors", {})
        self.session.loadSetup("ess_nexus_structure", {})
        self.session.loadSetup("ess_nexus_aliases", {})

        # Devices under test
        self.forwarder = self.session.getDevice("KafkaForwarder")
        self.motor = self.session.getDevice("motor1")
        self.nexus: NexusStructureJsonFile = self.session.getDevice("NexusStructure")
        # Match the setup definition’s alias (if applicable)
        self.nexus.alias = "NexusStructure_Basic"

        yield

        # Teardown
        self.motor.values["position"] = 0
        self.motor.values["nexus_config"] = []
        self.session.unloadSetup()
        self.session.sessiontype = MAIN

    def _motor1_children(self):
        return self.nexus._nexus_config_groups()["/entry/instrument"]["motor1"][
            "children"
        ]

    def test_static_value_to_nexus(self):
        self.motor.nexus_config = [
            {
                "group_name": "motor1",
                "nx_class": "NXcollection",
                "suffix": "info",
                "value": "some_value_in_nexus",
                "dataset_type": "static_value",
            }
        ]
        assert self._motor1_children()[0]["config"] == {
            "name": "motor1_info",
            "values": "some_value_in_nexus",
            "dtype": "string",
        }

    def test_static_read_to_nexus(self):
        self.motor.nexus_config = [
            {
                "group_name": "motor1",
                "nx_class": "NXcollection",
                "units": "mm",
                "suffix": "readback",
                "dataset_type": "static_read",
            }
        ]
        self.motor.values["position"] = 42
        assert self._motor1_children()[0]["config"] == {
            "name": "motor1_readback",
            "values": 42,
            "dtype": "int",
        }

    def test_forwarded_nx_log_to_nexus(self):
        self.motor.nexus_config = [
            {
                "group_name": "motor1",
                "nx_class": "NXcollection",
                "units": "mm",
                "dataset_type": "nx_log",
                "source_name": "IOC:m1.RBV",
                "schema": "f144",
                "topic": "ymir_motion",
            }
        ]
        [nxlog] = self._motor1_children()
        assert nxlog["name"] == "motor1"
        assert nxlog["children"][0]["module"] == "f144"
        assert nxlog["children"][0]["config"]["source"] == "IOC:m1.RBV"
        assert nxlog["children"][0]["config"]["topic"] == "ymir_motion"

    def test_nicos_nx_log_to_nexus(self):
        self.motor.nexus_config = [
            {
                "group_name": "motor1",
                "nx_class": "NXcollection",
                "units": "mm",
                "dataset_type": "nx_log",
            }
        ]
        [nxlog] = self._motor1_children()
        assert nxlog["name"] == "motor1"
        assert nxlog["children"][0]["module"] == "f144"
        assert nxlog["children"][0]["config"]["source"] == "motor1"
        assert nxlog["children"][0]["config"]["topic"] == "instr_nicos_devices"

    def test_nicos_nx_log_with_string_value_warns(self):
        self.motor.nexus_config = [
            {
                "group_name": "motor1",
                "nx_class": "NXcollection",
                "dataset_type": "nx_log",
            }
        ]
        self.motor.values["position"] = "not_a_number"
        self.motor.read(0)
        with mock.patch.object(self.nexus._obj.log, "warning") as warning:
            self.nexus._nexus_config_groups()
        warning.assert_called_once()

    def test_name_replaces_device_name(self):
        self.motor.nexus_config = [
            {
                "group_name": "motor1",
                "nx_class": "NXsensor",
                "name": "value_log",
                "dataset_type": "nx_log",
            }
        ]
        [nxlog] = self._motor1_children()
        assert nxlog["name"] == "value_log"
        assert nxlog["children"][0]["config"]["source"] == "motor1"

    def test_empty_name_is_rejected(self):
        with pytest.raises(ConfigurationError):
            self.motor.nexus_config = [
                {
                    "group_name": "motor1",
                    "nx_class": "NXsensor",
                    "name": "",
                    "dataset_type": "nx_log",
                }
            ]

    def _value_log(self, group_name="motor1"):
        return {
            "group_name": group_name,
            "nx_class": "NXsensor",
            "name": "value_log",
            "dataset_type": "nx_log",
        }

    def test_same_name_twice_in_a_group_is_skipped(self):
        self.motor.nexus_config = [self._value_log(), self._value_log()]
        with self.log.assert_warns("motor1/value_log' is already written"):
            assert len(self._motor1_children()) == 1

    def test_name_already_in_the_template_is_skipped(self):
        self.motor.nexus_config = [
            {
                "nexus_path": "/entry",
                "group_name": "sample",
                "nx_class": "NXsample",
                "name": "depends_on",
                "value": "other",
                "dataset_type": "static_value",
            }
        ]
        with self.log.assert_warns("/entry/sample/depends_on' is already in"):
            doc = json.loads(self.nexus.get_structure(_minimal_metainfo(), counter=1))

        depends_on = get_by_named_path(
            doc, build_named_index_map(doc), "/entry/sample/depends_on"
        )
        assert depends_on["config"]["values"] != "other"

    def _get_structure_paths(self):
        doc = json.loads(self.nexus.get_structure(_minimal_metainfo(), counter=1))
        return doc, build_named_index_map(doc, include_datasets=True)

    def test_physical_component_gets_depends_on(self):
        self.motor.nexus_config = [self._value_log()]
        doc, path_map = self._get_structure_paths()
        depends_on = get_by_named_path(
            doc, path_map, "/entry/instrument/motor1/depends_on"
        )
        assert depends_on["config"]["values"] == "."

    def test_given_depends_on_is_kept(self):
        self.motor.nexus_config = [
            self._value_log(),
            {
                "group_name": "motor1",
                "nx_class": "NXsensor",
                "name": "depends_on",
                "value": "/entry/sample/transformations/x",
                "dataset_type": "static_value",
            },
        ]
        doc, path_map = self._get_structure_paths()
        depends_on = get_by_named_path(
            doc, path_map, "/entry/instrument/motor1/depends_on"
        )
        assert depends_on["config"]["values"] == "/entry/sample/transformations/x"

    def test_other_groups_get_no_depends_on(self):
        self.motor.nexus_config = [
            {**self._value_log(), "nx_class": "NXcollection"},
        ]
        _, path_map = self._get_structure_paths()
        assert "/entry/instrument/motor1/value_log" in path_map
        assert "/entry/instrument/motor1/depends_on" not in path_map

    def test_alias_is_not_written_again(self):
        self.motor.nexus_config = [self._value_log()]
        self.session.getDevice("motor_alias").alias = "motor1"
        assert len(self._motor1_children()) == 1

    def test_sample_info_does_not_repeat_an_existing_field(self):
        self.motor.nexus_config = [
            {
                "nexus_path": "/entry",
                "group_name": "sample",
                "nx_class": "NXsample",
                "name": "temperature",
                "dataset_type": "nx_log",
            }
        ]
        metainfo = _minimal_metainfo()
        metainfo[("Sample", "samples")] = (
            {0: {"samplename": "SampleA", "temperature": "0"}},
            "",
            "",
            "sample",
        )

        with self.log.assert_no_msg_matches("is not written"):
            doc = json.loads(self.nexus.get_structure(metainfo, counter=1))

        path_map = build_named_index_map(doc, include_datasets=True)
        sample = get_by_named_path(doc, path_map, "/entry/sample")
        assert [c.get("name") for c in sample["children"]].count("temperature") == 1
        assert not any(
            c.get("config", {}).get("name") == "temperature" for c in sample["children"]
        )
        metadata_temperature = get_by_named_path(
            doc, path_map, "/entry/sample/metadata/temperature"
        )
        assert metadata_temperature["config"]["values"] == "0"

    def test_dynamic_build_adds_to_existing_and_nested_groups(self):
        self.motor.nexus_config = [
            {
                "nexus_path": "/entry/sample/temperature_env",
                "group_name": "sensor",
                "nx_class": "NXsensor",
                "name": "value_log",
                "dataset_type": "nx_log",
            },
            {
                "nexus_path": "/entry/sample",
                "group_name": "temperature_env",
                "nx_class": "NXenvironment",
                "name": "name",
                "value": "cryostat",
                "dataset_type": "static_value",
            },
            {
                "nexus_path": "/entry",
                "group_name": "sample",
                "nx_class": "NXsample",
                "name": "temperature",
                "dataset_type": "nx_log",
            },
        ]

        doc = json.loads(self.nexus.get_structure(_minimal_metainfo(), counter=1))

        entry = doc["children"][0]
        samples = [c for c in entry["children"] if c.get("name") == "sample"]
        assert len(samples) == 1
        path_map = build_named_index_map(doc, include_datasets=True)
        for path in (
            "/entry/sample/name",
            "/entry/sample/temperature",
            "/entry/sample/temperature_env/name",
            "/entry/sample/temperature_env/sensor/value_log",
        ):
            assert get_by_named_path(doc, path_map, path) is not None

    def test_dynamic_build_places_groups_by_path(self):
        """Motor nexus_config → NexusStructure insertion under correct paths."""
        # Two entries for the same device, different dataset types & paths
        nx_conf1 = {
            "group_name": "motor1",
            "nx_class": "NXcollection",
            "units": "mm",
            "suffix": "readback",
            "dataset_type": "static_read",
            "nexus_path": "/entry/instrument",
        }
        nx_conf2 = {
            "group_name": "motor1",
            "nx_class": "NXcollection",
            "units": "",
            "suffix": "info",
            "value": "some_value_in_nexus",
            "dataset_type": "static_value",
            "nexus_path": "/entry/sample",
        }

        position = 123  # int on purpose (dtype inference should yield "int")
        self.motor.nexus_config = [nx_conf1, nx_conf2]
        self.motor.values["position"] = position

        # Build the final NeXus JSON via the structure device
        raw = self.nexus.get_structure(_minimal_metainfo(counter=5), counter=5)
        doc = json.loads(raw)

        # Resolve groups by named path
        path_map = build_named_index_map(doc, include_datasets=True)

        # --- /entry/instrument ---
        instrument = get_by_named_path(doc, path_map, "/entry/instrument")
        assert isinstance(instrument, dict)

        motor_groups_instr = [
            c
            for c in instrument.get("children", [])
            if isinstance(c, dict)
            and c.get("type") == "group"
            and c.get("name") == "motor1"
        ]
        assert motor_groups_instr, "Expected 'motor1' group under /entry/instrument"
        motor1_instr = motor_groups_instr[0]

        datasets_instr = [
            c
            for c in motor1_instr.get("children", [])
            if isinstance(c, dict) and c.get("module") == "dataset"
        ]
        assert datasets_instr, "Expected a dataset under /entry/instrument/motor1"
        ds_instr = datasets_instr[0]
        assert (
            ds_instr["config"]["name"]
            == f"{nx_conf1['group_name']}_{nx_conf1['suffix']}"
        )
        assert ds_instr["config"]["values"] == position
        assert ds_instr["config"]["dtype"] == "int"

        # make sure we can also get it by path and that it matches
        motor_groups_instr_by_path = get_by_named_path(
            doc, path_map, "/entry/instrument/motor1"
        )
        assert motor_groups_instr_by_path == motor1_instr

        # --- /entry/sample ---
        sample = get_by_named_path(doc, path_map, "/entry/sample")
        assert isinstance(sample, dict)

        motor_groups_sample = [
            c
            for c in sample.get("children", [])
            if isinstance(c, dict)
            and c.get("type") == "group"
            and c.get("name") == "motor1"
        ]
        assert motor_groups_sample, "Expected 'motor1' group under /entry/sample"
        motor1_sample = motor_groups_sample[0]

        datasets_sample = [
            c
            for c in motor1_sample.get("children", [])
            if isinstance(c, dict) and c.get("module") == "dataset"
        ]
        assert datasets_sample, "Expected a dataset under /entry/sample/motor1"
        ds_sample = datasets_sample[0]
        assert (
            ds_sample["config"]["name"]
            == f"{nx_conf2['group_name']}_{nx_conf2['suffix']}"
        )
        assert ds_sample["config"]["values"] == nx_conf2["value"]
        assert ds_sample["config"]["dtype"] == "string"

        # make sure we can also get it by path and that it matches
        motor_groups_sample_by_path = get_by_named_path(
            doc, path_map, "/entry/sample/motor1"
        )
        assert motor_groups_sample_by_path == motor1_sample

        # try reading sample name and description inserted by nexus structure
        sample_name_ds = get_by_named_path(doc, path_map, "/entry/sample/name")
        assert sample_name_ds is not None
        assert sample_name_ds["config"]["values"] == "SampleA"

        sample_desc_ds = get_by_named_path(
            doc, path_map, "/entry/sample/metadata/description"
        )
        assert sample_desc_ds is not None
        assert sample_desc_ds["config"]["values"] == "A test sample"
        sample_id_ds = get_by_named_path(
            doc, path_map, "/entry/sample/metadata/sample_id"
        )
        assert sample_id_ds["config"]["values"] == "scicat-id"

        # --- /entry ---
        # check that users metadata is inserted correctly
        john_doe_group = get_by_named_path(doc, path_map, "/entry/user_JohnDoe")
        john_doe_name_ds = get_by_named_path(doc, path_map, "/entry/user_JohnDoe/name")
        john_doe_affil_ds = get_by_named_path(
            doc, path_map, "/entry/user_JohnDoe/affiliation"
        )
        john_doe_id_ds = get_by_named_path(
            doc, path_map, "/entry/user_JohnDoe/facility_user_id"
        )
        assert john_doe_name_ds is not None
        assert john_doe_name_ds["config"]["values"] == "John Doe"
        assert john_doe_affil_ds is not None
        assert (
            john_doe_affil_ds["config"]["values"]
            == "European Spallation Source ERIC (ESS)"
        )
        assert john_doe_id_ds is not None
        assert john_doe_id_ds["config"]["values"] == "johndoe"
        assert john_doe_group is not None
        assert john_doe_name_ds in john_doe_group["children"]
        assert john_doe_affil_ds in john_doe_group["children"]
        assert john_doe_id_ds in john_doe_group["children"]

    def test_no_sample(self):
        samples = {}
        samplename = ""
        counter = 5
        metainfo = _minimal_metainfo(counter)
        metainfo[("Sample", "samples")] = (samples, str(samples), "", "sample")
        metainfo[("Sample", "samplename")] = (samplename, str(samplename), "", "sample")
        with self.log.assert_warns("Running filewriter without a sample"):
            self.nexus.get_structure(metainfo, counter)

    def test_empty_sample(self):
        samples = {0: {"name": ""}}
        samplename = ""
        counter = 5
        metainfo = _minimal_metainfo(counter)
        metainfo[("Sample", "samples")] = (samples, str(samples), "", "sample")
        metainfo[("Sample", "samplename")] = (samplename, str(samplename), "", "sample")
        with self.log.assert_warns("Running filewriter without a sample"):
            self.nexus.get_structure(metainfo, counter)

    def test_add_sample_name_from_thermostated_cell_holder(self):
        self.nexus.nexus_config_path = (
            "test/nicos_ess/json_test/test_structure_loki.json"
        )
        samples = {
            0: {"samplename": "SampleA", "position": "T1"},
            1: {"samplename": "SampleB", "position": "T2"},
            2: {"samplename": "SampleC", "position": "T3"},
            3: {"samplename": "SampleD", "position": "T4"},
            4: {"samplename": "SampleE", "position": "T5"},
            5: {"samplename": "SampleF", "position": "T6"},
            6: {"samplename": "SampleG", "position": "T7"},
            7: {"samplename": "SampleH", "position": "T8"},
        }
        samplename = ""
        counter = 5

        self.session.loadSetup("ess_loki_sample_changer", {})
        self.cellholder: ThermoStatedCellHolder = self.session.getDevice(
            "sample_changer"
        )
        self.cellholder.cartridges = [
            {
                "type": "narrow",
                "positions": [
                    (0.0, 0.0),
                    (29.0, 0.0),
                    (58.0, 0.0),
                    (87.0, 0.0),
                    (116.0, 0.0),
                    (145.0, 0.0),
                    (174.0, 0.0),
                    (203.0, 0.0),
                ],
                "labels": ["T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8"],
            },
            {"type": "blank", "positions": [], "labels": []},
            {"type": "blank", "positions": [], "labels": []},
            {"type": "blank", "positions": [], "labels": []},
            {"type": "blank", "positions": [], "labels": []},
            {"type": "blank", "positions": [], "labels": []},
        ]
        metainfo = _minimal_metainfo(counter)
        metainfo[("Sample", "samples")] = (samples, str(samples), "", "sample")
        metainfo[("Sample", "samplename")] = (samplename, str(samplename), "", "sample")
        metainfo[("sample_changer", "value")] = ("T5", "T5", "", "general")
        self.cellholder.move("T5")
        structure = self.nexus.get_structure(metainfo, counter)
        doc = json.loads(structure)
        path_map = build_named_index_map(doc, include_datasets=True)
        sample_name_ds = get_by_named_path(doc, path_map, "/entry/sample/name")
        assert sample_name_ds is not None
        assert sample_name_ds["config"]["values"] == "SampleE"

        cellholder_ds = get_by_named_path(doc, path_map, "/entry/sample/sample_changer")
        assert cellholder_ds is not None
        assert cellholder_ds["children"][0]["config"]["values"] == "T5"

    def test_thermostated_cell_holder_loaded_but_no_sample(self):
        self.nexus.nexus_config_path = (
            "test/nicos_ess/json_test/test_structure_loki.json"
        )
        samples = {}
        samplename = ""
        counter = 5
        metainfo = _minimal_metainfo(counter)
        metainfo[("Sample", "samples")] = (samples, str(samples), "", "sample")
        metainfo[("Sample", "samplename")] = (samplename, str(samplename), "", "sample")
        self.session.loadSetup("ess_loki_sample_changer", {})
        self.cellholder: ThermoStatedCellHolder = self.session.getDevice(
            "sample_changer"
        )
        self.cellholder.cartridges = [
            {
                "type": "narrow",
                "positions": [
                    (0.0, 0.0),
                    (29.0, 0.0),
                    (58.0, 0.0),
                    (87.0, 0.0),
                    (116.0, 0.0),
                    (145.0, 0.0),
                    (174.0, 0.0),
                    (203.0, 0.0),
                ],
                "labels": ["T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8"],
            },
            {"type": "blank", "positions": [], "labels": []},
            {"type": "blank", "positions": [], "labels": []},
            {"type": "blank", "positions": [], "labels": []},
            {"type": "blank", "positions": [], "labels": []},
            {"type": "blank", "positions": [], "labels": []},
        ]

        with self.log.assert_warns("Running filewriter without a sample"):
            self.nexus.get_structure(metainfo, counter)

    def _load_ngem_nexus(self):
        self.session.loadSetup("ess_portable_nexus_group", {})
        return self.session.getDevice("ngem_nexus")

    def test_portable_group_is_added(self):
        self._load_ngem_nexus()
        with self.log.assert_warns("position not set"):
            doc, path_map = self._get_structure_paths()
        group = get_by_named_path(doc, path_map, "/entry/instrument/ngem")
        assert group["attributes"][0]["values"] == "NXdetector"
        [stream] = get_by_named_path(doc, path_map, "/entry/instrument/ngem/data")[
            "children"
        ]
        assert stream["module"] == "ev44"
        assert stream["config"] == {
            "source": "ngem",
            "topic": "test_detector_portable_ngem",
        }
        depends_on = get_by_named_path(
            doc, path_map, "/entry/instrument/ngem/depends_on"
        )
        assert depends_on["config"]["values"] == "."
        assert "/entry/instrument/ngem/transformations" not in path_map
        for name in [
            "detector_number",
            "x_pixel_offset",
            "y_pixel_offset",
            "z_pixel_offset",
        ]:
            assert f"/entry/instrument/ngem/{name}" in path_map

    def test_portable_group_position_is_written(self):
        self._load_ngem_nexus().position = (3.0, 0.5, -0.1)
        doc, path_map = self._get_structure_paths()
        path = "/entry/instrument/ngem/transformations"
        depends_on = get_by_named_path(
            doc, path_map, "/entry/instrument/ngem/depends_on"
        )
        assert depends_on["config"]["values"] == f"{path}/distance"
        for name, value, vector, next_ in [
            ("distance", 3.0, [0.0, 0.0, 1.0], f"{path}/height"),
            ("height", 0.5, [0.0, 1.0, 0.0], f"{path}/x_offset"),
            ("x_offset", -0.1, [1.0, 0.0, 0.0], "."),
        ]:
            translation = get_by_named_path(doc, path_map, f"{path}/{name}")
            attributes = {a["name"]: a["values"] for a in translation["attributes"]}
            assert translation["config"]["values"] == value
            assert attributes["vector"] == vector
            assert attributes["depends_on"] == next_

    def test_portable_group_already_in_template_is_refused(self):
        ngem_nexus = self._load_ngem_nexus()
        ngem_nexus.position = (1.0, 0.0, 0.0)
        ngem_nexus._setROParam("group_name", "multiblade_detector")
        with pytest.raises(ConfigurationError, match="already in the NeXus template"):
            self.nexus.get_structure(_minimal_metainfo(), counter=1)
