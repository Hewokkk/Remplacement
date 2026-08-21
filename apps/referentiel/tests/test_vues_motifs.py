"""Tests des fenêtres de paramétrage génériques (via le référentiel « motifs »)."""

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from apps.accounts.models import RoleAppli
from apps.referentiel.models import (
    Fonction,
    Horaire,
    MotifAnnulation,
    MotifRemplacement,
    Service,
    TypeContrat,
)
from apps.remplacements.models import Demande

Utilisateur = get_user_model()


def _liste(slug: str) -> str:
    return reverse("referentiel:liste", args=[slug])


@pytest.mark.django_db
def test_menu_parametres_accessible(client_admin: Client) -> None:
    reponse = client_admin.get(reverse("referentiel:index"))
    assert reponse.status_code == 200
    assert "Paramétrages" in reponse.content.decode()


@pytest.mark.django_db
def test_acces_refuse_aux_non_admin(settings: Any) -> None:
    settings.DEV_AUTH = False
    simple = Utilisateur.objects.create(username="agent", role_appli=RoleAppli.USER)
    client = Client()
    client.force_login(simple)

    reponse = client.get(_liste("motifs"))

    assert reponse.status_code == 302  # redirigé (pas administrateur)


@pytest.mark.django_db
def test_fenetre_affiche_les_motifs(client_admin: Client) -> None:
    MotifRemplacement.objects.create(code="Mal", libelle="Arrêt maladie")

    reponse = client_admin.get(_liste("motifs"))

    assert reponse.status_code == 200
    corps = reponse.content.decode()
    assert "Liste des motifs de remplacement" in corps
    assert "Arrêt maladie" in corps


@pytest.mark.django_db
def test_slug_inconnu_renvoie_404(client_admin: Client) -> None:
    assert client_admin.get(_liste("inexistant")).status_code == 404


@pytest.mark.django_db
def test_creation(client_admin: Client) -> None:
    reponse = client_admin.post(
        reverse("referentiel:creer", args=["motifs"]),
        {"code": "For", "libelle": "Formation"},
    )
    assert reponse.status_code == 200
    assert MotifRemplacement.objects.filter(code="For", libelle="Formation").exists()


@pytest.mark.django_db
def test_creation_refuse_le_doublon(client_admin: Client) -> None:
    MotifRemplacement.objects.create(code="CP", libelle="Congés payés")

    reponse = client_admin.post(
        reverse("referentiel:creer", args=["motifs"]), {"code": "CP", "libelle": "Autre"}
    )

    assert "existe déjà" in reponse.content.decode()
    assert MotifRemplacement.objects.filter(code="CP").count() == 1


@pytest.mark.django_db
def test_creation_refuse_champs_vides(client_admin: Client) -> None:
    reponse = client_admin.post(
        reverse("referentiel:creer", args=["motifs"]), {"code": "", "libelle": ""}
    )

    assert "obligatoires" in reponse.content.decode()
    assert MotifRemplacement.objects.count() == 0


@pytest.mark.django_db
def test_creation_horaire_valide_le_type_numerique(client_admin: Client) -> None:
    # Durée non numérique → rejetée par la validation du modèle (DecimalField).
    reponse = client_admin.post(
        reverse("referentiel:creer", args=["horaires"]),
        {"code": "ZZ", "duree_heures": "abc", "libelle": "0h-0h"},
    )
    assert reponse.status_code == 200
    assert not Horaire.objects.filter(code="ZZ").exists()


@pytest.mark.django_db
def test_creation_horaire_valide(client_admin: Client) -> None:
    client_admin.post(
        reverse("referentiel:creer", args=["horaires"]),
        {"code": "TEST", "duree_heures": "7.50", "libelle": "8h-15h30"},
    )
    assert Horaire.objects.get(code="TEST").duree_heures == Decimal("7.50")


@pytest.mark.django_db
def test_modification(client_admin: Client) -> None:
    MotifRemplacement.objects.create(code="Mal", libelle="ancien")

    client_admin.post(
        reverse("referentiel:modifier", args=["motifs", "Mal"]), {"libelle": "Arrêt maladie"}
    )

    assert MotifRemplacement.objects.get(code="Mal").libelle == "Arrêt maladie"


@pytest.mark.django_db
def test_suppression_non_reference(client_admin: Client) -> None:
    MotifRemplacement.objects.create(code="ZZ", libelle="À supprimer")

    reponse = client_admin.post(reverse("referentiel:supprimer", args=["motifs", "ZZ"]))

    assert reponse.status_code == 200
    assert not MotifRemplacement.objects.filter(code="ZZ").exists()


@pytest.mark.django_db
def test_type_contrat_creation_et_doublon(client_admin: Client) -> None:
    # Fenêtre « types-contrat » : liste sans code (identifiant = libellé éditable).
    reponse = client_admin.post(
        reverse("referentiel:creer", args=["types-contrat"]), {"libelle": "CDD LONG"}
    )
    assert reponse.status_code == 200
    assert TypeContrat.objects.filter(libelle="CDD LONG").exists()

    # Doublon refusé (contrainte d'unicité du libellé).
    client_admin.post(reverse("referentiel:creer", args=["types-contrat"]), {"libelle": "CDD LONG"})
    assert TypeContrat.objects.filter(libelle="CDD LONG").count() == 1


@pytest.mark.django_db
def test_type_contrat_modification(client_admin: Client) -> None:
    tc = TypeContrat.objects.create(libelle="Intérim APEL")  # faute à corriger

    client_admin.post(
        reverse("referentiel:modifier", args=["types-contrat", tc.pk]),
        {"libelle": "Intérim APPEL"},
    )

    tc.refresh_from_db()
    assert tc.libelle == "Intérim APPEL"


@pytest.mark.django_db
def test_renommer_code_service_non_pk(client_admin: Client) -> None:
    # Service.code n'est pas la PK : corriger une faute de frappe = simple MAJ.
    service = Service.objects.create(code="1NROD", libelle="Aile Nord")  # faute
    client_admin.post(
        reverse("referentiel:modifier", args=["services", service.pk]),
        {"code": "1NORD", "libelle": "Aile Nord"},
    )
    service.refresh_from_db()  # même ligne (pk inchangé), code corrigé
    assert service.code == "1NORD"


@pytest.mark.django_db
def test_renommer_code_pk_non_reference(client_admin: Client) -> None:
    # Motif : le code EST la PK. Renommage autorisé tant que non référencé.
    MotifRemplacement.objects.create(code="MAL", libelle="Arrêt maladie")  # faute de casse
    client_admin.post(
        reverse("referentiel:modifier", args=["motifs", "MAL"]),
        {"code": "Mal", "libelle": "Arrêt maladie"},
    )
    assert MotifRemplacement.objects.filter(code="Mal").exists()
    assert not MotifRemplacement.objects.filter(code="MAL").exists()


@pytest.mark.django_db
def test_renommer_code_pk_reference_bloque(client_admin: Client) -> None:
    service = Service.objects.create(code="1NORD", libelle="S")
    motif = MotifRemplacement.objects.create(code="Mal", libelle="Arrêt maladie")
    Demande.objects.create(service=service, date_prestation=dt.date.today(), motif=motif)

    reponse = client_admin.post(
        reverse("referentiel:modifier", args=["motifs", "Mal"]),
        {"code": "Maladie", "libelle": "Arrêt maladie"},
    )

    assert "impossible" in reponse.content.decode().lower()
    assert MotifRemplacement.objects.filter(code="Mal").exists()  # inchangé
    assert not MotifRemplacement.objects.filter(code="Maladie").exists()


@pytest.mark.django_db
def test_renommer_vers_code_existant_refuse(client_admin: Client) -> None:
    MotifRemplacement.objects.create(code="Mal", libelle="Arrêt maladie")
    MotifRemplacement.objects.create(code="CP", libelle="Congés payés")

    reponse = client_admin.post(
        reverse("referentiel:modifier", args=["motifs", "CP"]),
        {"code": "Mal", "libelle": "Congés payés"},
    )

    assert "existe déjà" in reponse.content.decode()
    assert MotifRemplacement.objects.filter(code="CP").exists()


@pytest.mark.django_db
def test_code_vide_refuse(client_admin: Client) -> None:
    MotifRemplacement.objects.create(code="Mal", libelle="Arrêt maladie")
    reponse = client_admin.post(
        reverse("referentiel:modifier", args=["motifs", "Mal"]),
        {"code": "", "libelle": "Arrêt maladie"},
    )
    assert "obligatoire" in reponse.content.decode().lower()
    assert MotifRemplacement.objects.filter(code="Mal").exists()


@pytest.mark.django_db
def test_bouton_retour_en_haut_des_fenetres(client_admin: Client) -> None:
    reponse = client_admin.get(_liste("motifs"))
    assert "Retour aux paramètres" in reponse.content.decode()


@pytest.mark.django_db
def test_fenetre_fonctions_creation(client_admin: Client) -> None:
    client_admin.post(
        reverse("referentiel:creer", args=["fonctions"]), {"code": "IDE", "libelle": "Infirmier"}
    )
    assert Fonction.objects.filter(code="IDE", libelle="Infirmier").exists()


@pytest.mark.django_db
def test_motif_annulation_cases_a_cocher_creation(client_admin: Client) -> None:
    # notifie_planning_rh coché, notifie_service décoché (absent du POST).
    client_admin.post(
        reverse("referentiel:creer", args=["motifs-annulation"]),
        {"code": "ANNUL_AGENT", "libelle": "Annulation agent", "notifie_planning_rh": "on"},
    )
    motif = MotifAnnulation.objects.get(code="ANNUL_AGENT")
    assert motif.notifie_planning_rh is True
    assert motif.notifie_service is False


@pytest.mark.django_db
def test_motif_annulation_bascule_une_case(client_admin: Client) -> None:
    MotifAnnulation.objects.create(code="X", libelle="X", notifie_planning_rh=True)
    # Édition sans la case cochée → la case repasse à False.
    client_admin.post(
        reverse("referentiel:modifier", args=["motifs-annulation", "X"]),
        {"code": "X", "libelle": "X"},
    )
    assert MotifAnnulation.objects.get(code="X").notifie_planning_rh is False


@pytest.mark.django_db
def test_suppression_reference_desactive(client_admin: Client) -> None:
    service = Service.objects.create(code="1NORD", libelle="Service 1NORD")
    motif = MotifRemplacement.objects.create(code="Mal", libelle="Arrêt maladie")
    Demande.objects.create(service=service, date_prestation=dt.date.today(), motif=motif)

    reponse = client_admin.post(reverse("referentiel:supprimer", args=["motifs", "Mal"]))

    motif.refresh_from_db()
    assert motif.actif is False
    assert "désactivé" in reponse.content.decode()
