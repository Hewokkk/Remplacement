"""Tests de la table centrale : contrôle de date, machine à états, contraintes."""

import datetime as dt

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.referentiel.models import MotifAnnulation, Service
from apps.remplacements.models import Demande, StatutDemande


@pytest.fixture
def service(db: None) -> Service:
    return Service.objects.create(code="1NORD", libelle="Service 1NORD")


# -- Contrôle de plage des dates (§3.4) -------------------------------------


@pytest.mark.django_db
def test_date_prestation_dans_la_plage_est_valide(service: Service) -> None:
    demande = Demande(service=service, date_prestation=dt.date.today())
    demande.full_clean()  # ne lève pas


@pytest.mark.django_db
def test_date_prestation_aberrante_est_refusee(service: Service) -> None:
    # Le genre de valeur qu'on trouve dans l'Access (an 125).
    demande = Demande(service=service, date_prestation=dt.date(125, 1, 1))
    with pytest.raises(ValidationError) as exc:
        demande.full_clean()
    assert "date_prestation" in exc.value.message_dict


# -- Machine à états (§3.4) --------------------------------------------------


@pytest.mark.django_db
def test_transitions_autorisees(service: Service) -> None:
    demande = Demande(service=service, date_prestation=dt.date.today())
    assert demande.statut == StatutDemande.BROUILLON
    assert demande.peut_passer_a(StatutDemande.SOUMISE)
    assert demande.peut_passer_a(StatutDemande.ANNULEE)
    assert not demande.peut_passer_a(StatutDemande.AFFECTEE)  # saut interdit


@pytest.mark.django_db
def test_changer_statut_refuse_les_sauts(service: Service) -> None:
    demande = Demande(service=service, date_prestation=dt.date.today())
    with pytest.raises(ValidationError):
        demande.changer_statut(StatutDemande.CLOTUREE)
    # Chemin nominal
    demande.changer_statut(StatutDemande.SOUMISE)
    assert demande.statut == StatutDemande.SOUMISE


@pytest.mark.django_db
def test_suppression_logique(service: Service) -> None:
    demande = Demande.objects.create(service=service, date_prestation=dt.date.today())
    demande.supprimer_logiquement()
    demande.refresh_from_db()
    assert demande.supprime_le is not None  # jamais de suppression physique


# -- Contrainte de cohérence de l'annulation (§3.4) --------------------------


@pytest.mark.django_db
def test_annulee_exige_un_motif(service: Service) -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        Demande.objects.create(
            service=service,
            date_prestation=dt.date.today(),
            statut=StatutDemande.ANNULEE,  # sans motif_annulation → interdit
        )


@pytest.mark.django_db
def test_motif_annulation_interdit_hors_annulation(service: Service) -> None:
    motif = MotifAnnulation.objects.create(code="ANNUL_CADRE", libelle="Annulation par le cadre")
    with pytest.raises(IntegrityError), transaction.atomic():
        Demande.objects.create(
            service=service,
            date_prestation=dt.date.today(),
            statut=StatutDemande.BROUILLON,  # motif présent hors annulation → interdit
            motif_annulation=motif,
        )


@pytest.mark.django_db
def test_annulation_coherente_est_acceptee(service: Service) -> None:
    motif = MotifAnnulation.objects.create(code="ANNUL_CADRE", libelle="Annulation par le cadre")
    demande = Demande.objects.create(
        service=service,
        date_prestation=dt.date.today(),
        statut=StatutDemande.ANNULEE,
        motif_annulation=motif,
        date_annulation=dt.date.today(),
    )
    assert demande.pk is not None
