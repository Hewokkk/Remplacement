"""Tests des référentiels : seed, contrainte somme = 100, marqueurs métier."""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command

from apps.referentiel.models import (
    Horaire,
    MotifRemplacement,
    Service,
    TypeContrat,
    somme_pourcentages,
    valider_somme_repartition,
)


def test_valider_somme_repartition_ok() -> None:
    # 100 exact : pas d'erreur.
    valider_somme_repartition([Decimal("45"), Decimal("32"), Decimal("23")])
    # Aucune ligne : toléré (service pas encore paramétré).
    valider_somme_repartition([])


def test_valider_somme_repartition_ko() -> None:
    with pytest.raises(ValidationError):
        valider_somme_repartition([Decimal("90"), Decimal("5")])


@pytest.mark.django_db
def test_charger_referentiels_est_idempotent() -> None:
    call_command("charger_referentiels")
    call_command("charger_referentiels")  # rejouable sans doublon

    assert Service.objects.count() == 14
    assert Horaire.objects.count() == 15
    assert MotifRemplacement.objects.count() == 17
    assert TypeContrat.objects.count() == 11

    # NU franchit minuit (décision de cadrage validée).
    assert Horaire.objects.get(code="NU").franchit_minuit is True
    assert Horaire.objects.get(code="M").franchit_minuit is False

    # REQIN est marqué structurel (indicateur RH).
    assert MotifRemplacement.objects.get(code="REQIN").est_structurel is True
    assert MotifRemplacement.objects.get(code="Mal").est_structurel is False


@pytest.mark.django_db
def test_somme_pourcentages_agrege() -> None:
    from apps.referentiel.models import RepartitionAnalytique

    service = Service.objects.create(code="1NORD", libelle="Service 1NORD")
    RepartitionAnalytique.objects.create(
        service=service, centre_cout="15329", pourcentage=Decimal("45")
    )
    RepartitionAnalytique.objects.create(
        service=service, centre_cout="15328", pourcentage=Decimal("55")
    )

    assert somme_pourcentages(service) == Decimal("100")
