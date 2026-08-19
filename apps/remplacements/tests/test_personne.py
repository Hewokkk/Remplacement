"""Tests du référentiel des personnes : normalisation de la clé de dédoublonnage."""

import pytest

from apps.remplacements.models import Personne, normaliser_cle


def test_normaliser_cle_sans_accents_ni_casse_ni_espaces() -> None:
    assert normaliser_cle("DUPONT", "Éléonore") == "dupont eleonore"
    assert normaliser_cle("  Le   Guen ", "Aï") == "le guen ai"
    assert normaliser_cle("Martin", None) == "martin"


@pytest.mark.django_db
def test_cle_normalisee_renseignee_a_l_enregistrement() -> None:
    personne = Personne.objects.create(nom="Dupont", prenom="Éléonore")
    assert personne.cle_normalisee == "dupont eleonore"
