"""Fixtures partagées des tests de référentiel."""

from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.test import Client

from apps.accounts.models import RoleAppli

Utilisateur = get_user_model()


@pytest.fixture
def client_admin(db: None, settings: Any) -> Client:
    """Client authentifié en administrateur (auth simulée coupée pour maîtriser l'utilisateur)."""
    settings.DEV_AUTH = False
    admin = Utilisateur.objects.create(username="adm", role_appli=RoleAppli.ADMIN, is_staff=True)
    client = Client()
    client.force_login(admin)
    return client
