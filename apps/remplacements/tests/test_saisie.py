"""Tests de la saisie et du workflow (Phase 3)."""

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from apps.accounts.models import RoleAppli
from apps.referentiel.models import (
    DestinataireFonctionnel,
    Fonction,
    Horaire,
    MotifRemplacement,
    Service,
)
from apps.remplacements.models import (
    Demande,
    JournalDemande,
    Notification,
    Personne,
    StatutDemande,
)

Utilisateur = get_user_model()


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
        "service": Service.objects.create(code="1NORD", libelle="Aile Nord 1"),
        "fonction": Fonction.objects.create(code="IDE", libelle="Infirmier"),
        "horaire": Horaire.objects.create(
            code="JM", duree_heures=Decimal("11.50"), libelle="6h30-18h30"
        ),
        "motif": MotifRemplacement.objects.create(code="Mal", libelle="Arrêt maladie"),
    }


def _prochain_lundi() -> dt.date:
    today = dt.date.today()
    return today + dt.timedelta(days=(7 - today.weekday()) % 7)


def _donnees_saisie(refs: dict[str, Any], **surcharge: Any) -> dict[str, Any]:
    lundi = _prochain_lundi()
    donnees = {
        "service": refs["service"].pk,
        "fonction": refs["fonction"].pk,
        "horaire": refs["horaire"].pk,
        "motif": refs["motif"].pk,
        "nom_remplace": "",
        "prenom_remplace": "",
        "commentaires": "",
        "date_debut": lundi.isoformat(),
        "date_fin": (lundi + dt.timedelta(days=18)).isoformat(),  # 3 semaines
        "jours": ["0", "1", "2", "3", "4"],  # lun→ven
    }
    donnees.update(surcharge)
    return donnees


@pytest.mark.django_db
def test_saisie_par_periode_genere_une_demande_par_jour(
    client_connecte: Client, refs: dict[str, Any]
) -> None:
    # 3 semaines de lundi à vendredi = 15 jours ouvrés (exemple du cahier §4).
    reponse = client_connecte.post(reverse("remplacements:saisie"), _donnees_saisie(refs))

    assert reponse.status_code == 302
    demandes = Demande.objects.all()
    assert demandes.count() == 15
    assert all(d.statut == StatutDemande.BROUILLON for d in demandes)
    assert all(d.weekday() < 5 for d in demandes.values_list("date_prestation", flat=True))
    # Journal alimenté à la création.
    assert JournalDemande.objects.filter(champ="création").count() == 15


@pytest.mark.django_db
def test_saisie_rattache_ou_cree_la_personne(client_connecte: Client, refs: dict[str, Any]) -> None:
    lundi = _prochain_lundi()
    donnees = _donnees_saisie(
        refs,
        nom_remplace="Dupont",
        prenom_remplace="Éléonore",
        date_fin=lundi.isoformat(),  # un seul jour
    )
    client_connecte.post(reverse("remplacements:saisie"), donnees)

    personne = Personne.objects.get(cle_normalisee="dupont eleonore")
    assert Demande.objects.get().personne_remplacee == personne


@pytest.mark.django_db
def test_saisie_hors_plage_refusee(client_connecte: Client, refs: dict[str, Any]) -> None:
    donnees = _donnees_saisie(refs, date_debut="2020-01-01", date_fin="2020-01-03")

    reponse = client_connecte.post(reverse("remplacements:saisie"), donnees)

    assert reponse.status_code == 200  # formulaire réaffiché avec erreur
    assert Demande.objects.count() == 0


@pytest.mark.django_db
def test_soumission_transactionnelle(client_connecte: Client, refs: dict[str, Any]) -> None:
    DestinataireFonctionnel.objects.create(
        role=DestinataireFonctionnel.Role.GESTIONNAIRE_PLANNING,
        libelle="Gestionnaire de planning",
        email="planning@exemple.interne",
    )
    demande = Demande.objects.create(service=refs["service"], date_prestation=_prochain_lundi())

    reponse = client_connecte.post(reverse("remplacements:soumettre", args=[demande.pk]))

    assert reponse.status_code == 200
    demande.refresh_from_db()
    assert demande.statut == StatutDemande.SOUMISE
    assert JournalDemande.objects.filter(demande=demande, champ="statut").exists()
    notif = Notification.objects.get(demande=demande)
    assert notif.statut_envoi == Notification.StatutEnvoi.EN_ATTENTE
    assert "planning@exemple.interne" in notif.destinataires


@pytest.mark.django_db
def test_soumettre_une_demande_deja_soumise_ne_fait_rien(
    client_connecte: Client, refs: dict[str, Any]
) -> None:
    demande = Demande.objects.create(
        service=refs["service"],
        date_prestation=_prochain_lundi(),
        statut=StatutDemande.SOUMISE,
    )

    reponse = client_connecte.post(reverse("remplacements:soumettre", args=[demande.pk]))

    assert "Transition impossible" in reponse.content.decode()
    demande.refresh_from_db()
    assert demande.statut == StatutDemande.SOUMISE


@pytest.mark.django_db
def test_soumettre_tout(client_connecte: Client, refs: dict[str, Any]) -> None:
    for _ in range(3):
        Demande.objects.create(service=refs["service"], date_prestation=_prochain_lundi())

    reponse = client_connecte.post(reverse("remplacements:soumettre_tout"))

    assert reponse.status_code == 302
    assert Demande.objects.filter(statut=StatutDemande.SOUMISE).count() == 3


@pytest.mark.django_db
def test_saisie_exige_authentification(settings: Any) -> None:
    settings.DEV_AUTH = False  # sans quoi l'auth simulée connecte d'office
    reponse = Client().get(reverse("remplacements:saisie"))
    assert reponse.status_code == 302  # redirigé vers la connexion
