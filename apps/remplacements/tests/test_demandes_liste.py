"""Tests de la liste des demandes filtrable par service (« page du service »)."""

import datetime as dt

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from apps.accounts.models import RoleAppli
from apps.referentiel.models import Service
from apps.remplacements.models import Demande

Utilisateur = get_user_model()
URL = reverse("remplacements:demandes")


@pytest.fixture
def client_connecte(db: None) -> Client:
    agent = Utilisateur.objects.create(username="agent", role_appli=RoleAppli.USER)
    client = Client()
    client.force_login(agent)
    return client


@pytest.fixture
def services(db: None) -> dict[str, Service]:
    return {
        "nord": Service.objects.create(code="1NORD", libelle="Nord"),
        "sud": Service.objects.create(code="2SUD", libelle="Sud"),
    }


def test_sans_filtre_montre_tous_les_services(
    client_connecte: Client, services: dict[str, Service]
) -> None:
    Demande.objects.create(service=services["nord"], date_prestation=dt.date(2026, 8, 1))
    Demande.objects.create(service=services["sud"], date_prestation=dt.date(2026, 8, 2))

    reponse = client_connecte.get(URL)
    assert reponse.status_code == 200
    assert len(reponse.context["demandes"]) == 2
    assert reponse.context["service_courant"] is None


def test_filtre_par_service(client_connecte: Client, services: dict[str, Service]) -> None:
    Demande.objects.create(service=services["nord"], date_prestation=dt.date(2026, 8, 1))
    Demande.objects.create(service=services["sud"], date_prestation=dt.date(2026, 8, 2))

    reponse = client_connecte.get(URL, {"service": services["nord"].pk})
    demandes = reponse.context["demandes"]
    assert len(demandes) == 1
    assert demandes[0].service_id == services["nord"].pk
    assert reponse.context["service_courant"] == services["nord"]


def test_accueil_propose_le_selecteur_de_service(
    client_connecte: Client, services: dict[str, Service]
) -> None:
    reponse = client_connecte.get(reverse("core:accueil"))
    corps = reponse.content.decode()
    assert "Choisir un service" in corps
    assert "1NORD" in corps  # le code du service figure dans le menu déroulant
