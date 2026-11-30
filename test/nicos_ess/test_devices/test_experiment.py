import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from yuos_query.yuos_client import YuosCacheClient

from nicos.commands.measure import count
from nicos.commands.scan import scan
from nicos.core import UsageError
from nicos_ess.devices.experiment import EssExperiment
from nicos_ess.devices.sample import EssSample

CACHE_FILE = "test/nicos_ess/test_devices/data/cached_proposals/cached_proposals_1.json"


@pytest.fixture
def experiment(daemon_device_harness, monkeypatch):
    sample = daemon_device_harness.create_master(
        EssSample,
        name="sample",
    )
    monkeypatch.setattr(
        "nicos_ess.devices.experiment.createThread",
        Mock(),
    )
    experiment = daemon_device_harness.create_master(
        EssExperiment,
        name="experiment",
        cache_filepath="test/nicos_ess/test_devices/data/cached_proposals/cached_proposals_1.json",
        dataroot="test/nicos_ess/test_devices/data",
        sample=sample,
    )
    return experiment


@pytest.fixture()
def session(session):
    session = session
    session.unloadSetup()
    session.loadSetup("ess_experiment", {})
    yield session
    session.unloadSetup()


class TestEssExperiment:
    def test_can_query_yuos(self, experiment):
        assert experiment._canQueryProposals()

    def test_new_experiment_from_cached_proposal(self, experiment):
        experiment._yuos_client.update_cache()
        result = experiment._queryProposals(kwds={"admin": True})[0]
        exp_args = {
            "proposal": result["proposal"],
            "title": result["title"],
            "users": result["users"],
        }
        experiment.new(**exp_args)
        # from ExpPanel._set_samples()
        samples = {}
        for index, sample in enumerate(result["samples"]):
            if not sample.get("name", ""):
                sample["name"] = f"sample {index + 1}"
            samples[index] = sample
        experiment.sample.set_samples(dict(samples))

        assert experiment.proposal == "123456"
        assert experiment.title == "A test proposal"
        assert experiment.users == [
            {
                "name": "Jane Doe",
                "email": "",
                "affiliation": "European Spallation Source ERIC (ESS)",
                "facility_user_id": "janedoe",
            },
            {
                "name": "John Doe",
                "email": "",
                "affiliation": "European Spallation Source ERIC (ESS)",
                "facility_user_id": "johndoe",
            },
        ]
        assert experiment.get_samples() == [
            {
                "name": "cathode coin cell (Charged)",
                "temperature": "0",
                "electric_field": "0",
                "magnetic_field": "0",
            },
            {
                "name": "cathode coin cell (Discharged)",
                "temperature": "0",
                "electric_field": "0",
                "magnetic_field": "0",
            },
        ]

    def test_new_experiment_from_cached_proposal_with_fed_id(self, experiment):
        experiment._yuos_client.update_cache()
        result = experiment._queryProposals(kwds={"fed_id": "johndoe"})[0]
        exp_args = {
            "proposal": result["proposal"],
            "title": result["title"],
            "users": result["users"],
        }
        experiment.new(**exp_args)

        assert experiment.proposal == "123456"
        assert experiment.title == "A test proposal"
        assert experiment.users == [
            {
                "name": "Jane Doe",
                "email": "",
                "affiliation": "European Spallation Source ERIC (ESS)",
                "facility_user_id": "janedoe",
            },
            {
                "name": "John Doe",
                "email": "",
                "affiliation": "European Spallation Source ERIC (ESS)",
                "facility_user_id": "johndoe",
            },
        ]

    def test_users_from_cache_without_email(self, experiment):
        # TODO: delete this test once the yuos_query version that writes the
        # email to the cache is released, together with the no-email branch
        # in EssExperiment._user_from_cache.
        experiment._yuos_client = YuosCacheClient.create(
            "test/nicos_ess/test_devices/data/cached_proposals/cached_proposals_1.json"
        )
        experiment._yuos_client.update_cache()
        result = experiment._queryProposals(kwds={"admin": True})[0]

        assert result["users"] == [
            {
                "name": "Jane Doe",
                "email": "",
                "affiliation": "European Spallation Source ERIC (ESS)",
                "facility_user_id": "janedoe",
            },
            {
                "name": "John Doe",
                "email": "",
                "affiliation": "European Spallation Source ERIC (ESS)",
                "facility_user_id": "johndoe",
            },
        ]

    def test_users_from_cache_with_email(self, experiment):
        experiment._yuos_client = YuosCacheClient.create(
            "test/nicos_ess/test_devices/data/cached_proposals/"
            "cached_proposals_with_email.json"
        )
        experiment._yuos_client.update_cache()
        result = experiment._queryProposals(kwds={"admin": True})[0]

        assert result["users"] == [
            {
                "name": "Jane Doe",
                "email": "jane.doe@ess.eu",
                "affiliation": "European Spallation Source ERIC (ESS)",
                "facility_user_id": "janedoe",
            },
            {
                "name": "John Doe",
                "email": "john.doe@ess.eu",
                "affiliation": "European Spallation Source ERIC (ESS)",
                "facility_user_id": "johndoe",
            },
        ]

    def test_proposer_who_is_also_a_visitor_is_listed_once(self, experiment):
        jane = ("Jane", "Doe", "janedoe", "ESS", "jane.doe@ess.eu")
        john = ("John", "Doe", "johndoe", "ESS", "john.doe@ess.eu")
        query_result = SimpleNamespace(proposer=jane, users=[jane, john])

        users = experiment._extract_users(query_result)

        assert [user["facility_user_id"] for user in users] == [
            "janedoe",
            "johndoe",
        ]

    def test_proposer_who_is_not_a_visitor_is_added(self, experiment):
        jane = ("Jane", "Doe", "janedoe", "ESS", "jane.doe@ess.eu")
        john = ("John", "Doe", "johndoe", "ESS", "john.doe@ess.eu")
        query_result = SimpleNamespace(proposer=john, users=[jane])

        users = experiment._extract_users(query_result)

        assert [user["facility_user_id"] for user in users] == [
            "janedoe",
            "johndoe",
        ]

    def test_no_proposals_using_unknown_fed_id(self, experiment):
        experiment._yuos_client.update_cache()
        result = experiment._queryProposals(kwds={"fed_id": "unknownuser"})
        assert len(result) == 0

    def test_update_experiment(self, experiment):
        experiment._yuos_client.update_cache()
        result = experiment._queryProposals(kwds={"admin": True})[0]
        exp_args = {
            "proposal": result["proposal"],
            "title": result["title"],
            "users": result["users"],
        }
        experiment.new(**exp_args)
        new_exp_args = {
            "title": "A new proposal title",
            "users": [
                {
                    "name": "JaneJane DoeDoe",
                    "email": "",
                    "affiliation": "European Spallation Source ERIC (ESS)",
                    "facility_user_id": "janejanedoedoe",
                },
            ],
        }
        experiment.update(**new_exp_args)
        assert experiment.proposal == "123456"
        assert experiment.title == "A new proposal title"
        assert experiment.users == [
            {
                "name": "JaneJane DoeDoe",
                "email": "",
                "affiliation": "European Spallation Source ERIC (ESS)",
                "facility_user_id": "janejanedoedoe",
            },
        ]

    def test_update_experiment_fails_with_dict_of_users(self, experiment):
        experiment._yuos_client.update_cache()
        result = experiment._queryProposals(kwds={"admin": True})[0]
        exp_args = {
            "proposal": result["proposal"],
            "title": result["title"],
            "users": result["users"],
        }
        experiment.new(**exp_args)
        new_exp_args = {
            "title": "A new proposal title",
            "users": {
                "name": "JaneJane DoeDoe",
                "email": "",
                "affiliation": "European Spallation Source ERIC (ESS)",
                "facility_user_id": "janejanedoedoe",
            },
        }
        with pytest.raises(UsageError):
            experiment.update(**new_exp_args)

    def test_update_experiment_fails_with_user_missing_name(self, experiment):
        experiment._yuos_client.update_cache()
        result = experiment._queryProposals(kwds={"admin": True})[0]
        exp_args = {
            "proposal": result["proposal"],
            "title": result["title"],
            "users": result["users"],
        }
        experiment.new(**exp_args)
        new_exp_args = {
            "title": "A new proposal title",
            "users": [
                {
                    "user": "JaneJane DoeDoe",
                    "email": "",
                    "affiliation": "European Spallation Source ERIC (ESS)",
                    "facility_user_id": "janejanedoedoe",
                },
            ],
        }
        with pytest.raises(KeyError):
            experiment.update(**new_exp_args)

    def test_update_experiment_fails_with_dict_of_local_contacts(self, experiment):
        experiment._yuos_client.update_cache()
        result = experiment._queryProposals(kwds={"admin": True})[0]
        exp_args = {
            "proposal": result["proposal"],
            "title": result["title"],
            "users": result["users"],
        }
        experiment.new(**exp_args)
        new_exp_args = {
            "title": "A new proposal title",
            "localcontacts": {
                "name": "JaneJane DoeDoe",
                "email": "",
                "affiliation": "European Spallation Source ERIC (ESS)",
                "facility_user_id": "janejanedoedoe",
            },
        }
        with pytest.raises(UsageError):
            experiment.update(**new_exp_args)

    def test_update_experiment_fails_with_local_contact_missing_name(self, experiment):
        experiment._yuos_client.update_cache()
        result = experiment._queryProposals(kwds={"admin": True})[0]
        exp_args = {
            "proposal": result["proposal"],
            "title": result["title"],
            "users": result["users"],
        }
        experiment.new(**exp_args)
        new_exp_args = {
            "title": "A new proposal title",
            "localcontacts": [
                {
                    "contact": "JaneJane DoeDoe",
                    "email": "",
                    "affiliation": "European Spallation Source ERIC (ESS)",
                    "facility_user_id": "janejanedoedoe",
                },
            ],
        }
        with pytest.raises(KeyError):
            experiment.update(**new_exp_args)

    def test_finish_clears_experiment_proposal(self, experiment):
        experiment._yuos_client.update_cache()
        result = experiment._queryProposals(kwds={"admin": True})[0]
        exp_args = {
            "proposal": result["proposal"],
            "title": result["title"],
            "users": result["users"],
        }
        experiment.new(**exp_args)
        # from ExpPanel._set_samples()
        samples = {}
        for index, sample in enumerate(result["samples"]):
            if not sample.get("name", ""):
                sample["name"] = f"sample {index + 1}"
            samples[index] = sample
        experiment.sample.set_samples(dict(samples))
        experiment.finish()
        assert experiment.proposal == "0"
        assert experiment.users == []
        assert experiment.get_samples() == []

    def test_new_experiment_takes_experiment_id_from_cache(self, experiment, tmp_path):
        cache = json.loads(Path(CACHE_FILE).read_text())
        cache["123456"]["experiment_id"] = "123456-1"
        cache_file = tmp_path / "cache.json"
        cache_file.write_text(json.dumps(cache))
        experiment._yuos_client = YuosCacheClient.create(str(cache_file))
        experiment._yuos_client.update_cache()

        result = experiment._queryProposals(kwds={"admin": True})[0]
        experiment.new(proposal=result["proposal"], title=result["title"])

        assert result["experiment"] == "123456-1"
        assert experiment.proposal == "123456"
        assert experiment.experiment == "123456-1"

    def test_explicit_experiment_id_is_used(self, experiment):
        experiment._yuos_client.update_cache()
        experiment.new(proposal="123456", experiment="123456-2")

        assert experiment.experiment == "123456-2"

    def test_cache_without_experiment_id_gives_empty_experiment(self, experiment):
        experiment._yuos_client.update_cache()
        experiment.new(proposal="123456")

        assert experiment.experiment == ""

    def test_finish_clears_experiment_id(self, experiment):
        experiment._yuos_client.update_cache()
        experiment.new(proposal="123456", experiment="123456-1")
        experiment.finish()

        assert experiment.experiment == ""

    def test_get_current_run_number(self, experiment):
        assert experiment.get_current_run_number() == 1


session_setup = None


class TestEssExperimentWithSession:
    def test_experiment_can_be_created_in_session(self, session):
        assert isinstance(session.experiment, EssExperiment)

    def test_get_proposal_path(self, session):
        proposal_path = session.experiment.proposalpath_of("123456")
        assert proposal_path == "ymir/123456/raw"


class TestEssExperimentScan:
    @pytest.fixture
    def scan_session(self, session, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "data").mkdir()
        session.unloadSetup()
        session.loadSetup("ess_experiment_scan", {})
        session.experiment.setDetectors([session.getDevice("det")])
        yield session
        session.unloadSetup()

    def test_scan_counts_in_dataroot_only(self, scan_session, tmp_path):
        scan(scan_session.getDevice("motor"), [0, 1], t=0.01)

        assert (tmp_path / "data" / "counters").read_text() == "scan 1\n"
        assert not (tmp_path / "counters").exists()
        assert scan_session.experiment.lastscan == 1

    def test_count(self, scan_session):
        count(t=0.01)

    def test_title_before_first_proposal_is_empty(self, scan_session):
        assert scan_session.experiment.title == ""
