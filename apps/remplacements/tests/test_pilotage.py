"""Tests de l'écran de pilotage (Phase 4) : fenêtre mensuelle, filtres, tri, HTMX."""

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from apps.accounts.models import RoleAppli
from apps.referentiel.models import Fonction, Horaire, MotifRemplacement, Service
from apps.remplacements.models import Demande, Personne, StatutDemande

Utilisateur = get_user_model()

URL = reverse("remplacements:pilotage")


@pytest.fixture
def client_connecte(db: None, settings: Any) -> Client:
    settings.DEV_AUTH = False
    agent = Utilisateur.objects.create(username="agent", role_appli=RoleAppli.USER)
    client = Client()
    client.force_login(agent)
    return client


@pytest.fixture
def refs(db: None) -> dict[str, Any]:
    return {
        "nord": Service.objects.create(code="1NORD", libelle="Aile Nord 1"),
        "sud": Service.objects.create(code="2SUD", libelle="Aile Sud 2"),
        "ide": Fonction.objects.create(code="IDE", libelle="Infirmier"),
        "nu": Horaire.objects.create(
            code="NU", duree_heures=Decimal("10.75"), libelle="20h15-7h00"
        ),
        "mal": MotifRemplacement.objects.create(code="Mal", libelle="Arrêt maladie"),
    }


def _demande(refs: dict[str, Any], service_key: str, jour: dt.date, **extra: Any) -> Demande:
    return Demande.objects.create(
        service=refs[service_key],
        date_prestation=jour,
        fonction=refs["ide"],
        horaire=refs["nu"],
        motif=refs["mal"],
        **extra,
    )


def test_pilotage_exige_authentification(db: None, settings: Any) -> None:
    settings.DEV_AUTH = False
    reponse = Client().get(URL)
    assert reponse.status_code == 302
    assert "/login" in reponse["Location"] or "connexion" in reponse["Location"].lower()


def test_ne_montre_que_le_mois_demande(client_connecte: Client, refs: dict[str, Any]) -> None:
    _demande(refs, "nord", dt.date(2026, 7, 10))  # juillet
    _demande(refs, "nord", dt.date(2026, 8, 5))  # août
    _demande(refs, "nord", dt.date(2026, 8, 25))  # août

    reponse = client_connecte.get(URL, {"mois": "2026-08"})
    assert reponse.status_code == 200
    assert reponse.context["total"] == 2
    assert "Août 2026" in reponse.content.decode()


def test_exclut_les_demandes_supprimees(client_connecte: Client, refs: dict[str, Any]) -> None:
    d = _demande(refs, "nord", dt.date(2026, 8, 5))
    _demande(refs, "nord", dt.date(2026, 8, 6))
    d.supprimer_logiquement()

    reponse = client_connecte.get(URL, {"mois": "2026-08"})
    assert reponse.context["total"] == 1


def test_filtre_par_service(client_connecte: Client, refs: dict[str, Any]) -> None:
    _demande(refs, "nord", dt.date(2026, 8, 5))
    _demande(refs, "sud", dt.date(2026, 8, 6))

    reponse = client_connecte.get(URL, {"mois": "2026-08", "service": refs["sud"].pk})
    assert reponse.context["total"] == 1
    assert reponse.context["demandes"][0].service_id == refs["sud"].pk


def test_filtre_par_urgent(client_connecte: Client, refs: dict[str, Any]) -> None:
    _demande(refs, "nord", dt.date(2026, 8, 5), urgent=True)
    _demande(refs, "nord", dt.date(2026, 8, 6), urgent=False)

    urgentes = client_connecte.get(URL, {"mois": "2026-08", "urgent": "1"})
    assert urgentes.context["total"] == 1
    assert urgentes.context["demandes"][0].urgent is True

    non_urgentes = client_connecte.get(URL, {"mois": "2026-08", "urgent": "0"})
    assert non_urgentes.context["total"] == 1
    assert non_urgentes.context["demandes"][0].urgent is False


def test_filtre_par_statut(client_connecte: Client, refs: dict[str, Any]) -> None:
    _demande(refs, "nord", dt.date(2026, 8, 5), statut=StatutDemande.BROUILLON)
    _demande(refs, "nord", dt.date(2026, 8, 6), statut=StatutDemande.SOUMISE)

    reponse = client_connecte.get(URL, {"mois": "2026-08", "statut": StatutDemande.SOUMISE})
    assert reponse.context["total"] == 1
    assert reponse.context["demandes"][0].statut == StatutDemande.SOUMISE


def test_recherche_par_nom_normalisee(client_connecte: Client, refs: dict[str, Any]) -> None:
    dupont = Personne.objects.create(nom="Dupont", prenom="Éléa")
    martin = Personne.objects.create(nom="Martin", prenom="Léo")
    _demande(refs, "nord", dt.date(2026, 8, 5), personne_remplacee=dupont)
    _demande(refs, "nord", dt.date(2026, 8, 6), personne_remplacee=martin)

    # Insensible à la casse et aux accents (clé normalisée).
    reponse = client_connecte.get(URL, {"mois": "2026-08", "q": "DUPONT"})
    assert reponse.context["total"] == 1
    assert reponse.context["demandes"][0].personne_remplacee_id == dupont.pk


def test_recherche_trouve_le_remplacant(client_connecte: Client, refs: dict[str, Any]) -> None:
    remplacant = Personne.objects.create(nom="Bernard", prenom="Zoé")
    _demande(refs, "nord", dt.date(2026, 8, 5), remplacant=remplacant)
    _demande(refs, "nord", dt.date(2026, 8, 6))

    reponse = client_connecte.get(URL, {"mois": "2026-08", "q": "bernard"})
    assert reponse.context["total"] == 1


def test_tri_par_date(client_connecte: Client, refs: dict[str, Any]) -> None:
    _demande(refs, "nord", dt.date(2026, 8, 20))
    _demande(refs, "nord", dt.date(2026, 8, 3))

    asc = client_connecte.get(URL, {"mois": "2026-08", "tri": "date", "sens": "asc"})
    dates_asc = [d.date_prestation for d in asc.context["demandes"]]
    assert dates_asc == sorted(dates_asc)

    desc = client_connecte.get(URL, {"mois": "2026-08", "tri": "date", "sens": "desc"})
    dates_desc = [d.date_prestation for d in desc.context["demandes"]]
    assert dates_desc == sorted(dates_desc, reverse=True)


def test_tri_inconnu_retombe_sur_date(client_connecte: Client, refs: dict[str, Any]) -> None:
    _demande(refs, "nord", dt.date(2026, 8, 5))
    reponse = client_connecte.get(URL, {"mois": "2026-08", "tri": "injection; DROP"})
    assert reponse.status_code == 200
    assert reponse.context["tri"] == "date"


def test_bornes_de_dates_priment_sur_le_mois(client_connecte: Client, refs: dict[str, Any]) -> None:
    _demande(refs, "nord", dt.date(2026, 8, 5))
    _demande(refs, "nord", dt.date(2026, 9, 20))
    _demande(refs, "nord", dt.date(2026, 10, 1))

    # Fenêtre libre à cheval sur deux mois : ignore le paramètre `mois`.
    reponse = client_connecte.get(
        URL, {"mois": "2026-08", "debut": "2026-08-01", "fin": "2026-09-30"}
    )
    assert reponse.status_code == 200
    assert reponse.context["total"] == 2
    assert reponse.context["bornes_actives"] is True


def test_borne_unique_est_acceptee(client_connecte: Client, refs: dict[str, Any]) -> None:
    _demande(refs, "nord", dt.date(2026, 8, 5))
    _demande(refs, "nord", dt.date(2026, 12, 24))

    # Seule la borne de début : toutes les demandes à partir de cette date.
    reponse = client_connecte.get(URL, {"debut": "2026-09-01"})
    assert reponse.context["total"] == 1
    assert reponse.context["demandes"][0].date_prestation == dt.date(2026, 12, 24)


def test_navigation_mensuelle_liens(client_connecte: Client, refs: dict[str, Any]) -> None:
    reponse = client_connecte.get(URL, {"mois": "2026-01"})
    assert "mois=2025-12" in reponse.context["lien_precedent"]
    assert "mois=2026-02" in reponse.context["lien_suivant"]


def test_requete_htmx_renvoie_le_fragment(client_connecte: Client, refs: dict[str, Any]) -> None:
    _demande(refs, "nord", dt.date(2026, 8, 5))

    complet = client_connecte.get(URL, {"mois": "2026-08"})
    fragment = client_connecte.get(URL, {"mois": "2026-08"}, HTTP_HX_REQUEST="true")

    assert "<!doctype html>" in complet.content.decode().lower()
    corps = fragment.content.decode()
    assert "<!doctype html>" not in corps.lower()
    assert "pilotage-filtres" in corps
