"""Backend d'authentification par en-tête REMOTE_USER (cahier des charges §6).

Kerberos fournit l'identité, pas les groupes. En production (Phase 8), on
interrogera LDAP pour déduire le rôle applicatif des groupes AD. En attendant,
le rôle est attribué depuis `DEV_AUTH_ROLE` lorsque la simulation est active.
"""

from typing import Any

from django.conf import settings
from django.contrib.auth.backends import RemoteUserBackend
from django.http import HttpRequest

from .models import RoleAppli


class RoleRemoteUserBackend(RemoteUserBackend):
    """Crée/rattache l'utilisateur à partir de REMOTE_USER et lui affecte un rôle."""

    create_unknown_user = True

    def clean_username(self, username: str) -> str:
        # Kerberos renvoie souvent `login@REALM` : on ne conserve que le login.
        return username.split("@", 1)[0].strip().lower()

    def configure_user(
        self,
        request: HttpRequest | None,
        user: Any,
        created: bool = True,
    ) -> Any:
        # TODO Phase 8 : déduire role_appli des groupes AD via une requête LDAP.
        if getattr(settings, "DEV_AUTH", False):
            role = settings.DEV_AUTH_ROLE
            if role in RoleAppli.values:
                user.role_appli = role
            est_admin = user.role_appli == RoleAppli.ADMIN
            user.is_staff = est_admin
            user.is_superuser = est_admin
            user.save(update_fields=["role_appli", "is_staff", "is_superuser"])
        return user
