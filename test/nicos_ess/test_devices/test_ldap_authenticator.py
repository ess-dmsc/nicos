"""Tests for the ESS LDAP authenticator access levels (SWAP-6063)."""

from types import SimpleNamespace

import pytest

from nicos.core import ADMIN, GUEST, USER
from nicos.services.daemon.auth import AuthenticationError
from nicos_ess.devices.auth import ldap as ess_ldap
from nicos_ess.devices.auth.ldap import (
    EMPLOYEES_OU,
    SCIENCE_USERS_OU,
    Authenticator,
)

INSTRUMENT_GROUPROLES = {"ECDC": "user", "ECDC SE": "user"}
NIDO_GROUPROLES = {"ECDC": "admin"}


class FakeConnection:
    """Stands in for ldap3.Connection: finds the user only in one org unit."""

    def __init__(self, user_org_unit, department):
        self.user_org_unit = user_org_unit
        self.department = department
        self.entries = []

    def search(self, org_unit, search_filter, attributes):
        if org_unit != self.user_org_unit:
            self.entries = []
            return False

        if self.department is None:
            entry = SimpleNamespace(entry_attributes=[])
        else:
            entry = SimpleNamespace(
                entry_attributes=["department"],
                department=SimpleNamespace(value=self.department),
            )
        self.entries = [entry]
        return True


@pytest.fixture
def login(daemon_device_harness, monkeypatch):
    """Log in a user found in user_org_unit with the given department."""

    def _login(user_org_unit, department, **config):
        def fake_connection(*args, **kwargs):
            return FakeConnection(user_org_unit, department)

        monkeypatch.setattr(ess_ldap.ldap3, "Connection", fake_connection)
        authenticator = daemon_device_harness.create_master(
            Authenticator, uri=["esss.lu.se"], **config
        )
        return authenticator.authenticate("someone", "secret")

    return _login


@pytest.mark.parametrize(
    "user_org_unit, department, grouproles, expected_level",
    [
        (SCIENCE_USERS_OU, None, INSTRUMENT_GROUPROLES, GUEST),
        (SCIENCE_USERS_OU, "Some Lab", INSTRUMENT_GROUPROLES, GUEST),
        (SCIENCE_USERS_OU, None, NIDO_GROUPROLES, GUEST),

        (EMPLOYEES_OU, "ECDC", INSTRUMENT_GROUPROLES, USER),
        (EMPLOYEES_OU, "ECDC SE", INSTRUMENT_GROUPROLES, USER),
        (EMPLOYEES_OU, "Other", INSTRUMENT_GROUPROLES, GUEST),
        (EMPLOYEES_OU, None, INSTRUMENT_GROUPROLES, GUEST),

        (EMPLOYEES_OU, "ECDC", NIDO_GROUPROLES, ADMIN),
        (EMPLOYEES_OU, "ECDC SE", NIDO_GROUPROLES, GUEST),
    ],
)
def test_access_level(login, user_org_unit, department, grouproles, expected_level):
    user = login(user_org_unit, department, grouproles=grouproles)

    assert user.level == expected_level


def test_user_not_in_any_org_unit_cannot_log_in(login):
    with pytest.raises(AuthenticationError):
        login("OU=Somewhere Else", "ECDC", grouproles=INSTRUMENT_GROUPROLES)


def test_org_unit_role_raises_science_users_to_user(login):
    user = login(
        SCIENCE_USERS_OU,
        None,
        grouproles=INSTRUMENT_GROUPROLES,
        orgunitroles={SCIENCE_USERS_OU: "user"},
    )

    assert user.level == USER


def test_explicit_user_role_raises_level(login):
    user = login(
        SCIENCE_USERS_OU,
        None,
        grouproles=INSTRUMENT_GROUPROLES,
        userroles={"someone": "admin"},
    )

    assert user.level == ADMIN


def test_explicit_user_role_does_not_lower_group_level(login):
    user = login(
        EMPLOYEES_OU,
        "ECDC",
        grouproles=NIDO_GROUPROLES,
        userroles={"someone": "guest"},
    )

    assert user.level == ADMIN
