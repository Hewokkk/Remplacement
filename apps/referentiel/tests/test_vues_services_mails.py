"""Tests des fenêtres Services (générique) et Mails (écran dédié)."""

import pytest
from django.test import Client
from django.urls import reverse

from apps.referentiel.models import DestinataireFonctionnel, Service


@pytest.mark.django_db
def test_creation_service(client_admin: Client) -> None:
    reponse = client_admin.post(
        reverse("referentiel:creer", args=["services"]),
        {"code": "5SUD", "libelle": "Aile Sud 5"},
    )
    assert reponse.status_code == 200
    assert Service.objects.filter(code="5SUD", libelle="Aile Sud 5").exists()


@pytest.mark.django_db
def test_service_mail_invalide_rejete(client_admin: Client) -> None:
    service = Service.objects.create(code="1NORD", libelle="Aile Nord 1")

    reponse = client_admin.post(
        reverse("referentiel:modifier", args=["services", service.pk]),
        {"libelle": "Aile Nord 1", "mail_responsable": "pas-un-email"},
    )

    service.refresh_from_db()
    assert reponse.status_code == 200
    assert service.mail_responsable == ""  # mail invalide non enregistré


@pytest.mark.django_db
def test_service_edition_valide(client_admin: Client) -> None:
    service = Service.objects.create(code="1NORD", libelle="ancien")

    client_admin.post(
        reverse("referentiel:modifier", args=["services", service.pk]),
        {
            "libelle": "Aile Nord 1",
            "mail_responsable": "nord1@exemple.interne",
            "code_analytique": "45% 15329 - 32% 15328 - 23% 15331",
        },
    )

    service.refresh_from_db()
    assert service.libelle == "Aile Nord 1"
    assert service.mail_responsable == "nord1@exemple.interne"
    assert service.code_analytique.startswith("45% 15329")


@pytest.mark.django_db
def test_mails_ecran_affiche_les_destinataires(client_admin: Client) -> None:
    DestinataireFonctionnel.objects.create(
        role=DestinataireFonctionnel.Role.GESTIONNAIRE_PLANNING, libelle="Gestionnaire de planning"
    )
    reponse = client_admin.get(reverse("referentiel:mails"))
    assert reponse.status_code == 200
    assert "destinataires des notifications" in reponse.content.decode()


@pytest.mark.django_db
def test_mail_modifie(client_admin: Client) -> None:
    dest = DestinataireFonctionnel.objects.create(
        role=DestinataireFonctionnel.Role.RH, libelle="Service RH"
    )
    client_admin.post(
        reverse("referentiel:mail_modifier", args=[dest.role]),
        {"email": "rh@exemple.interne", "nom": "", "prenom": ""},
    )
    dest.refresh_from_db()
    assert dest.email == "rh@exemple.interne"


@pytest.mark.django_db
def test_mail_invalide_rejete(client_admin: Client) -> None:
    dest = DestinataireFonctionnel.objects.create(
        role=DestinataireFonctionnel.Role.PAIE, libelle="Service Paie"
    )
    client_admin.post(
        reverse("referentiel:mail_modifier", args=[dest.role]),
        {"email": "pas-un-email", "nom": "", "prenom": ""},
    )
    dest.refresh_from_db()
    assert dest.email == ""  # non enregistré
