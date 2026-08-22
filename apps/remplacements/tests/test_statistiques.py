"""Tests du module d'indicateurs (Phase 9, §7)."""

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from apps.accounts.models import RoleAppli
from apps.referentiel.models import (
    Horaire,
    MotifAnnulation,
    MotifRemplacement,
    Service,
    TypeContrat,
)
from apps.remplacements.models import Demande, StatutDemande
from apps.remplacements.statistiques import calculer_statistiques

Utilisateur = get_user_model()

DEBUT = dt.date(2026, 1, 1)
FIN = dt.date(2026, 12, 31)


@pytest.fixture
def refs(db: None) -> dict[str, Any]:
    return {
        "nord": Service.objects.create(code="1NORD", libelle="Nord"),
        "sud": Service.objects.create(code="2SUD", libelle="Sud"),
        "mal": MotifRemplacement.objects.create(
            code="Mal", libelle="Maladie", est_structurel=False
        ),
        "reqin": MotifRemplacement.objects.create(
            code="REQIN", libelle="Structurel", est_structurel=True
        ),
        "interim": TypeContrat.objects.create(libelle="Intérim ADECCO"),
        "cdd": TypeContrat.objects.create(libelle="CDD LONG"),
        "nu": Horaire.objects.create(code="NU", duree_heures=Decimal("10.0"), libelle="nuit"),
        "annul": MotifAnnulation.objects.create(code="ANNUL", libelle="Annulé"),
    }


def _d(refs: dict[str, Any], service: str, jour: dt.date, **extra: Any) -> Demande:
    return Demande.objects.create(service=refs[service], date_prestation=jour, **extra)


def test_indicateurs_de_base(refs: dict[str, Any]) -> None:
    # 4 demandes : 1 structurelle, 3 absences ; 2 couvertes ; 1 intérim ; 1 urgente.
    _d(
        refs,
        "nord",
        dt.date(2026, 3, 5),
        motif=refs["reqin"],
        statut=StatutDemande.AFFECTEE,
        type_contrat=refs["interim"],
    )
    _d(refs, "nord", dt.date(2026, 3, 6), motif=refs["mal"], statut=StatutDemande.CLOTUREE)
    _d(
        refs,
        "sud",
        dt.date(2026, 4, 1),
        motif=refs["mal"],
        statut=StatutDemande.SOUMISE,
        urgent=True,
    )
    _d(
        refs,
        "sud",
        dt.date(2026, 4, 2),
        motif=refs["mal"],
        statut=StatutDemande.ANNULEE,
        motif_annulation=refs["annul"],
    )

    stats = calculer_statistiques(DEBUT, FIN)

    assert stats["total"] == 4
    assert stats["structurelles"] == 1
    assert stats["absences"] == 3
    assert stats["part_structurel"] == 25.0
    assert stats["couvertes"] == 2  # AFFECTEE + CLOTUREE
    assert stats["taux_couverture"] == 50.0
    assert stats["interim"] == 1
    assert stats["urgentes"] == 1


def test_part_interim_par_service(refs: dict[str, Any]) -> None:
    _d(refs, "nord", dt.date(2026, 5, 1), motif=refs["mal"], type_contrat=refs["interim"])
    _d(refs, "nord", dt.date(2026, 5, 2), motif=refs["mal"], type_contrat=refs["cdd"])
    _d(refs, "sud", dt.date(2026, 5, 3), motif=refs["mal"], type_contrat=refs["cdd"])

    stats = calculer_statistiques(DEBUT, FIN)
    par_service = {s["code"]: s for s in stats["par_service"]}

    assert par_service["1NORD"]["n"] == 2
    assert par_service["1NORD"]["interim"] == 1
    assert par_service["1NORD"]["pct_interim"] == 50.0
    assert par_service["2SUD"]["pct_interim"] == 0.0


def test_repartition_par_motif_marque_le_structurel(refs: dict[str, Any]) -> None:
    _d(refs, "nord", dt.date(2026, 6, 1), motif=refs["reqin"])
    _d(refs, "nord", dt.date(2026, 6, 2), motif=refs["mal"])
    _d(refs, "nord", dt.date(2026, 6, 3), motif=refs["mal"])

    stats = calculer_statistiques(DEBUT, FIN)
    par_motif = {m["code"]: m for m in stats["par_motif"]}

    assert par_motif["Mal"]["n"] == 2
    assert par_motif["Mal"]["structurel"] is False
    assert par_motif["REQIN"]["structurel"] is True


def test_evolution_mensuelle_couvre_toute_la_periode(refs: dict[str, Any]) -> None:
    _d(refs, "nord", dt.date(2026, 3, 10), motif=refs["reqin"])
    _d(refs, "nord", dt.date(2026, 3, 20), motif=refs["mal"])

    stats = calculer_statistiques(dt.date(2026, 1, 1), dt.date(2026, 3, 31))
    # 3 mois dans la période, même vides.
    assert len(stats["evolution"]) == 3
    mars = stats["evolution"][2]
    assert mars["total"] == 2
    assert mars["structurel"] == 1
    assert mars["absences"] == 1
    assert stats["evolution"][0]["total"] == 0  # janvier vide


def test_hors_periode_exclu(refs: dict[str, Any]) -> None:
    _d(refs, "nord", dt.date(2025, 12, 31), motif=refs["mal"])  # avant
    _d(refs, "nord", dt.date(2026, 6, 1), motif=refs["mal"])  # dans
    stats = calculer_statistiques(DEBUT, FIN)
    assert stats["total"] == 1


def test_periode_vide_ne_plante_pas(refs: dict[str, Any]) -> None:
    stats = calculer_statistiques(DEBUT, FIN)
    assert stats["total"] == 0
    assert stats["taux_couverture"] == 0.0
    assert stats["par_motif"] == []


def test_supprimees_exclues(refs: dict[str, Any]) -> None:
    d = _d(refs, "nord", dt.date(2026, 6, 1), motif=refs["mal"])
    _d(refs, "nord", dt.date(2026, 6, 2), motif=refs["mal"])
    d.supprimer_logiquement()
    assert calculer_statistiques(DEBUT, FIN)["total"] == 1


# --- Vue --------------------------------------------------------------------


def test_vue_statistiques_exige_authentification(db: None, settings: Any) -> None:
    reponse = Client().get(reverse("remplacements:statistiques"))
    assert reponse.status_code == 302


def test_vue_statistiques_saffiche(refs: dict[str, Any]) -> None:
    agent = Utilisateur.objects.create(username="agent", role_appli=RoleAppli.USER)
    client = Client()
    client.force_login(agent)
    _d(refs, "nord", dt.date(2026, 6, 1), motif=refs["reqin"])

    reponse = client.get(
        reverse("remplacements:statistiques"), {"debut": "2026-01-01", "fin": "2026-12-31"}
    )
    assert reponse.status_code == 200
    assert reponse.context["stats"]["total"] == 1
    assert "Structurel (REQIN)" in reponse.content.decode()
