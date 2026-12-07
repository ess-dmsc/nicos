import ldap3

from nicos.core import (
    ACCESS_LEVELS,
    GUEST,
    Override,
    Param,
    User,
    dictof,
    listof,
    oneof,
)
from nicos.services.daemon.auth import AuthenticationError
from nicos.services.daemon.auth.ldap import Authenticator as LDAPAuthenticator

SCIENCE_USERS_OU = "OU=Science Users,OU=ESS Users,DC=esss,DC=lu,DC=se"
EMPLOYEES_OU = "OU=Employees,OU=ESS Users,DC=esss,DC=lu,DC=se"


class Authenticator(LDAPAuthenticator):
    parameters = {
        "org_units": Param(
            "The org units to look in for the user in order",
            type=listof(str),
            settable=False,
            userparam=False,
            mandatory=False,
            default=[SCIENCE_USERS_OU, EMPLOYEES_OU],
        ),
        "orgunitroles": Param(
            "Minimum access level for every user found in the given org unit, "
            "regardless of their department",
            type=dictof(str, oneof(*ACCESS_LEVELS.values())),
            settable=False,
            userparam=False,
            mandatory=False,
            default={SCIENCE_USERS_OU: "user"},
        ),
    }
    parameter_overrides = {
        "groupbasedn": Override(mandatory=False),
        "userbasedn": Override(mandatory=False),
    }

    def authenticate(self, username, password):
        connection = self._connect_to_server(username, password)

        org_unit = None
        department = None
        for candidate_org_unit in self.org_units:
            user_entry = self._find_user(connection, candidate_org_unit, username)
            if user_entry is not None:
                org_unit = candidate_org_unit
                department = self._get_department(user_entry)
                break

        if org_unit is None:
            raise AuthenticationError("Could not authenticate account")

        user_level = self._check_org_unit_rights(org_unit, GUEST)
        user_level = self._check_explicit_rights(username, user_level)
        user_level = self._check_group_rights(department, user_level)

        return User(username, user_level)

    def _check_org_unit_rights(self, org_unit, user_level):
        if org_unit in self.orgunitroles:
            org_unit_level = self._access_levels[self.orgunitroles[org_unit]]
            user_level = max(user_level, org_unit_level)
        return user_level

    def _check_group_rights(self, group, user_level):
        if group in self.grouproles:
            user_level = max(user_level, self._access_levels[self.grouproles[group]])
        return user_level

    def _check_explicit_rights(self, username, user_level):
        if username in self.userroles:
            explicit_level = self._access_levels[self.userroles[username]]
            user_level = max(user_level, explicit_level)
        return user_level

    def _connect_to_server(self, username, password):
        error = None
        try:
            connection = ldap3.Connection(
                self.uri,
                user=f"{username}@esss.lu.se",
                password=password,
                auto_bind=True,
                read_only=True,
            )
        except ldap3.core.exceptions.LDAPException as err:
            # this avoids leaking credential details via tracebacks
            error = str(err)
        if error:
            raise AuthenticationError(f"LDAP connection failed ({error})")
        return connection

    def _find_user(self, connection, org_unit, username):
        """Return the user's LDAP entry if exactly one is found in the org
        unit, otherwise None. The entry's department may be empty."""
        try:
            found = connection.search(
                org_unit,
                f"(sAMAccountName={username})",
                attributes=["department"],
            )
        except ldap3.core.exceptions.LDAPException:
            return None

        if not found or len(connection.entries) != 1:
            return None
        return connection.entries[0]

    def _get_department(self, user_entry):
        """Return the user's department, or None when it is not set."""
        if "department" not in user_entry.entry_attributes:
            return None
        return user_entry.department.value
