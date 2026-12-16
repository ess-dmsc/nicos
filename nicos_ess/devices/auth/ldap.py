import ldap3
from contextlib import suppress

from nicos.core import GUEST, USER, Override, Param, User, listof
from nicos.services.daemon.auth import AuthenticationError
from nicos.services.daemon.auth.ldap import Authenticator as LDAPAuthenticator
from nicos.utils.credentials.keystore import nicoskeystore

SCIENCE_USERS_OU = "OU=Science Users,OU=ESS Users,DC=esss,DC=lu,DC=se"
EMPLOYEES_OU = "OU=Employees,OU=ESS Users,DC=esss,DC=lu,DC=se"
CONSULTANTS_OU = "OU=Consultants,OU=ESS Users,DC=esss,DC=lu,DC=se"


class Authenticator(LDAPAuthenticator):
    parameters = {
        "org_units": Param(
            "The org units to look in for the user in order",
            type=listof(str),
            settable=False,
            userparam=False,
            mandatory=False,
            default=[SCIENCE_USERS_OU, EMPLOYEES_OU, CONSULTANTS_OU],
        ),
    }
    parameter_overrides = {
        "groupbasedn": Override(mandatory=False),
        "userbasedn": Override(mandatory=False),
    }

    def authenticate(self, username, password):
        if username.isdigit():
            # It is from a card reader.
            return self._connect_using_user_id(username)

        connection = self._connect_to_server(username, password)

        user_entry = None
        for org_unit in self.org_units:
            user_entry = self._find_user(connection, org_unit, username)
            if user_entry is not None:
                break

        if user_entry is None:
            raise AuthenticationError("Could not authenticate account")

        department = self._get_department(user_entry)
        user_level = self._check_explicit_rights(username, GUEST)
        user_level = self._check_group_rights(department, user_level)

        data = {"name": username}
        with suppress(Exception):
            data["display_name"] = user_entry.displayName.value

        return User(username, user_level, data)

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

    def _connect_using_user_id(self, user_id):
        conn = ldap3.Connection(
            self.uri[0],
            user=nicoskeystore.getCredential("ldap_user"),
            password=nicoskeystore.getCredential("ldap_password"),
            auto_bind=True,
            read_only=True,
        )
        for ou in self.org_units:
            conn.search(ou, f"(extensionAttribute7={user_id})", attributes=["*"])
            if len(conn.entries) > 0:
                data = {"name": conn.entries[0].sAMAccountName.value}
                with suppress(Exception):
                    data["display_name"] = conn.entries[0].displayName.value
                return User(conn.entries[0].sAMAccountName.value, USER, data)
        raise AuthenticationError(
            "User could not be determined from card. Please enter credentials manually."
        )
