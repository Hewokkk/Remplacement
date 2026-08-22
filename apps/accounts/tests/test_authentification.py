"""Tests de l'authentification locale (login + mot de passe, sans AD/LDAP)."""

from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client
from django.urls import reverse

from apps.accounts.models import RoleAppli

Utilisateur = get_user_model()


def test_page_de_connexion_saffiche(db: None) -> None:
    reponse = Client().get(reverse("login"))
    assert reponse.status_code == 200
    corps = reponse.content.decode()
    assert "Connexion" in corps
    assert 'name="password"' in corps


def test_acces_protege_redirige_vers_connexion(db: None) -> None:
    reponse = Client().get(reverse("remplacements:pilotage"))
    assert reponse.status_code == 302
    assert "connexion" in reponse["Location"].lower()


def test_connexion_avec_bon_mot_de_passe(db: None) -> None:
    user = Utilisateur.objects.create(username="marie", role_appli=RoleAppli.USER)
    user.set_password("secret123")
    user.save()

    client = Client()
    ok = client.login(username="marie", password="secret123")
    assert ok
    # La session donne accès à une page protégée.
    assert client.get(reverse("remplacements:pilotage")).status_code == 200


def test_connexion_mauvais_mot_de_passe_refusee(db: None) -> None:
    user = Utilisateur.objects.create(username="marie")
    user.set_password("secret123")
    user.save()
    assert Client().login(username="marie", password="faux") is False


def test_deconnexion(db: None) -> None:
    user = Utilisateur.objects.create(username="marie", role_appli=RoleAppli.USER)
    user.set_password("secret123")
    user.save()
    client = Client()
    client.login(username="marie", password="secret123")

    reponse = client.post(reverse("logout"))
    assert reponse.status_code == 302
    # Après déconnexion, l'accès protégé redirige de nouveau vers la connexion.
    assert client.get(reverse("remplacements:pilotage")).status_code == 302


@pytest.mark.django_db
def test_commande_creer_admin(settings: Any) -> None:
    call_command("creer_admin", "--username", "boss", "--password", "boss-pass")
    boss = Utilisateur.objects.get(username="boss")
    assert boss.role_appli == RoleAppli.ADMIN
    assert boss.is_staff is True
    assert boss.is_superuser is True
    assert boss.check_password("boss-pass")
    # Le compte admin peut se connecter et atteindre les Paramètres.
    client = Client()
    assert client.login(username="boss", password="boss-pass")
    assert client.get(reverse("referentiel:index")).status_code == 200
