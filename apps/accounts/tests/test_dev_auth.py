"""Vérifie la chaîne d'authentification simulée de développement (§6)."""

from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.test import Client

from apps.accounts.models import RoleAppli

Utilisateur = get_user_model()


@pytest.mark.django_db
def test_dev_auth_cree_l_utilisateur_role_user(settings: Any) -> None:
    settings.DEV_AUTH = True
    settings.DEV_AUTH_USER = "j.durand@EXEMPLE.INTERNE"
    settings.DEV_AUTH_ROLE = RoleAppli.USER

    reponse = Client().get("/healthz")

    assert reponse.status_code == 200
    # Le login est nettoyé (realm retiré, minuscules).
    utilisateur = Utilisateur.objects.get(username="j.durand")
    assert utilisateur.role_appli == RoleAppli.USER
    # Un simple utilisateur n'accède pas à la console d'administration.
    assert utilisateur.is_staff is False
    assert utilisateur.is_superuser is False


@pytest.mark.django_db
def test_dev_auth_role_admin_devient_superuser(settings: Any) -> None:
    settings.DEV_AUTH = True
    settings.DEV_AUTH_USER = "admin.local"
    settings.DEV_AUTH_ROLE = RoleAppli.ADMIN

    Client().get("/healthz")

    utilisateur = Utilisateur.objects.get(username="admin.local")
    assert utilisateur.is_superuser is True
    assert utilisateur.is_staff is True


@pytest.mark.django_db
def test_sans_dev_auth_aucun_utilisateur_cree(settings: Any) -> None:
    settings.DEV_AUTH = False

    Client().get("/healthz")

    assert Utilisateur.objects.count() == 0
