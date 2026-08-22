"""Tests de l'écran Utilisateurs (gestion des comptes dans les Paramètres)."""

from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from apps.accounts.models import RoleAppli

Utilisateur = get_user_model()


@pytest.fixture
def admin(db: None) -> Any:
    return Utilisateur.objects.create(
        username="adm", role_appli=RoleAppli.ADMIN, is_staff=True, is_superuser=True
    )


@pytest.fixture
def client_admin(admin: Any, settings: Any) -> Client:
    settings.DEV_AUTH = False
    client = Client()
    client.force_login(admin)
    return client


def test_liste_reservee_aux_admins(db: None, settings: Any) -> None:
    settings.DEV_AUTH = False
    simple = Utilisateur.objects.create(username="agent", role_appli=RoleAppli.USER)
    client = Client()
    client.force_login(simple)
    assert client.get(reverse("comptes:utilisateurs")).status_code == 302


def test_creation_utilisateur(client_admin: Client) -> None:
    client_admin.post(
        reverse("comptes:creer"),
        {
            "username": "jdupont",
            "last_name": "Dupont",
            "first_name": "Jean",
            "role_appli": "USER",
            "is_active": "on",
            "password": "motdepasse1",
        },
    )
    u = Utilisateur.objects.get(username="jdupont")
    assert u.last_name == "Dupont"
    assert u.role_appli == RoleAppli.USER
    assert u.is_staff is False
    # Le compte peut se connecter avec le mot de passe défini (auth locale).
    assert u.check_password("motdepasse1")


def test_creation_sans_mot_de_passe_refusee(client_admin: Client) -> None:
    reponse = client_admin.post(
        reverse("comptes:creer"), {"username": "sanspwd", "role_appli": "USER"}
    )
    assert "mot de passe" in reponse.content.decode().lower()
    assert not Utilisateur.objects.filter(username="sanspwd").exists()


def test_reinitialisation_mot_de_passe(client_admin: Client) -> None:
    u = Utilisateur.objects.create(username="chef", role_appli=RoleAppli.USER)
    u.set_password("ancien")
    u.save()
    client_admin.post(
        reverse("comptes:modifier", args=[u.pk]),
        {"username": "chef", "role_appli": "USER", "is_active": "on", "password": "nouveau1"},
    )
    u.refresh_from_db()
    assert u.check_password("nouveau1")


def test_creation_login_obligatoire_et_unique(client_admin: Client) -> None:
    Utilisateur.objects.create(username="exist")
    r1 = client_admin.post(reverse("comptes:creer"), {"username": "", "role_appli": "USER"})
    assert "obligatoire" in r1.content.decode().lower()
    r2 = client_admin.post(reverse("comptes:creer"), {"username": "exist", "role_appli": "USER"})
    assert "existe déjà" in r2.content.decode()


def test_role_admin_synchronise_les_droits(client_admin: Client) -> None:
    u = Utilisateur.objects.create(username="chef", role_appli=RoleAppli.USER)
    client_admin.post(
        reverse("comptes:modifier", args=[u.pk]),
        {"username": "chef", "role_appli": "ADMIN", "is_active": "on"},
    )
    u.refresh_from_db()
    assert u.role_appli == RoleAppli.ADMIN
    assert u.is_staff is True
    assert u.is_superuser is True


def test_desactivation_via_case_actif(client_admin: Client) -> None:
    u = Utilisateur.objects.create(username="parti", role_appli=RoleAppli.USER, is_active=True)
    # is_active absent du POST → compte désactivé.
    client_admin.post(
        reverse("comptes:modifier", args=[u.pk]), {"username": "parti", "role_appli": "USER"}
    )
    u.refresh_from_db()
    assert u.is_active is False


def test_garde_fou_auto_verrouillage(client_admin: Client, admin: Any) -> None:
    # L'admin connecté ne peut pas se retirer son propre rôle admin.
    reponse = client_admin.post(
        reverse("comptes:modifier", args=[admin.pk]),
        {"username": "adm", "role_appli": "USER", "is_active": "on"},
    )
    assert "administrateur" in reponse.content.decode().lower()
    admin.refresh_from_db()
    assert admin.role_appli == RoleAppli.ADMIN  # inchangé


def test_console_technique_retiree(client_admin: Client) -> None:
    # L'admin Django n'est plus routé.
    assert client_admin.get("/admin/").status_code == 404
    # L'accueil ne propose plus la console technique, mais bien les Paramètres.
    corps = client_admin.get(reverse("core:accueil")).content.decode()
    assert "Console technique" not in corps
    assert "Paramètres" in corps
