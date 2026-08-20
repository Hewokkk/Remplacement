"""Tests du traitement/affectation par la gestionnaire de planning (Phase 4, §4.3)."""

import datetime as dt
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import Client
from django.urls import reverse

from apps.accounts.models import RoleAppli
from apps.referentiel.models import (
    DestinataireFonctionnel,
    MotifAnnulation,
    Service,
    TypeContrat,
)
from apps.remplacements.models import (
    Demande,
    JournalDemande,
    Notification,
    Personne,
    StatutDemande,
)
from apps.remplacements.services import (
    annuler_demande,
    appliquer_transition,
    enregistrer_affectation,
)

Utilisateur = get_user_model()


@pytest.fixture
def agent(db: None) -> Any:
    return Utilisateur.objects.create(username="planning", role_appli=RoleAppli.USER)


@pytest.fixture
def client_connecte(agent: Any, settings: Any) -> Client:
    settings.DEV_AUTH = False
    client = Client()
    client.force_login(agent)
    return client


@pytest.fixture
def service(db: None) -> Service:
    return Service.objects.create(
        code="1NORD",
        libelle="Aile Nord",
        mail_responsable="chef.nord@exemple.interne",
    )


@pytest.fixture
def demande_soumise(service: Service) -> Demande:
    return Demande.objects.create(
        service=service,
        date_prestation=dt.date(2026, 8, 10),
        statut=StatutDemande.SOUMISE,
    )


def _cleaned(**surcharge: Any) -> dict[str, Any]:
    donnees: dict[str, Any] = {
        "nom_remplacant": "",
        "prenom_remplacant": "",
        "type_contrat": None,
        "saisie_planning": False,
        "etat_contrat": "",
        "statut_dossier": "",
        "statut_paie": "",
        "commentaires": "",
    }
    donnees.update(surcharge)
    return donnees


# --- Affectation -----------------------------------------------------------


def test_affectation_cree_le_remplacant_et_renseigne_les_champs(
    demande_soumise: Demande, agent: Any
) -> None:
    contrat = TypeContrat.objects.create(libelle="CDD")
    modifies = enregistrer_affectation(
        demande_soumise,
        _cleaned(
            nom_remplacant="Durand",
            prenom_remplacant="Léa",
            type_contrat=contrat,
            saisie_planning=True,
            statut_paie="Transmis",
        ),
        agent,
    )

    demande_soumise.refresh_from_db()
    assert demande_soumise.remplacant is not None
    assert demande_soumise.remplacant.nom == "Durand"
    assert demande_soumise.type_contrat_id == contrat.pk
    assert demande_soumise.saisie_planning is True
    assert demande_soumise.statut_paie == "Transmis"
    assert set(modifies) >= {"remplacant", "type_contrat", "saisie_planning", "statut_paie"}
    # Un remplaçant unique a bien été créé par dédoublonnage.
    assert Personne.objects.filter(cle_normalisee="durand lea").count() == 1


def test_affectation_journalise_chaque_changement(demande_soumise: Demande, agent: Any) -> None:
    enregistrer_affectation(demande_soumise, _cleaned(nom_remplacant="Bernard"), agent)
    champs = set(
        JournalDemande.objects.filter(demande=demande_soumise).values_list("champ", flat=True)
    )
    assert "remplaçant" in champs


def test_affectation_sans_changement_ne_fait_rien(demande_soumise: Demande, agent: Any) -> None:
    modifies = enregistrer_affectation(demande_soumise, _cleaned(), agent)
    assert modifies == []
    assert JournalDemande.objects.filter(demande=demande_soumise).count() == 0


# --- Workflow --------------------------------------------------------------


def test_workflow_complet_soumise_transmise_affectee_cloturee(
    demande_soumise: Demande, agent: Any
) -> None:
    appliquer_transition(demande_soumise, StatutDemande.TRANSMISE, agent)
    assert demande_soumise.statut == StatutDemande.TRANSMISE

    # Impossible d'affecter sans remplaçant.
    with pytest.raises(ValidationError):
        appliquer_transition(demande_soumise, StatutDemande.AFFECTEE, agent)

    enregistrer_affectation(demande_soumise, _cleaned(nom_remplacant="Petit"), agent)
    appliquer_transition(demande_soumise, StatutDemande.AFFECTEE, agent)
    assert demande_soumise.statut == StatutDemande.AFFECTEE

    appliquer_transition(demande_soumise, StatutDemande.CLOTUREE, agent)
    assert demande_soumise.statut == StatutDemande.CLOTUREE


def test_transition_illegale_est_refusee(demande_soumise: Demande, agent: Any) -> None:
    # SOUMISE → AFFECTEE saute une étape : interdit par la machine à états.
    with pytest.raises(ValidationError):
        appliquer_transition(demande_soumise, StatutDemande.AFFECTEE, agent)


# --- Annulation ------------------------------------------------------------


def test_annulation_renseigne_motif_et_notifie_selon_les_cases(
    demande_soumise: Demande, agent: Any
) -> None:
    DestinataireFonctionnel.objects.create(
        role=DestinataireFonctionnel.Role.GESTIONNAIRE_PLANNING,
        libelle="Planning",
        email="planning@exemple.interne",
    )
    DestinataireFonctionnel.objects.create(
        role=DestinataireFonctionnel.Role.RH, libelle="RH", email="rh@exemple.interne"
    )
    motif = MotifAnnulation.objects.create(
        code="RETOUR", libelle="Retour de l'agent", notifie_planning_rh=True, notifie_service=True
    )

    annuler_demande(demande_soumise, motif, agent)

    demande_soumise.refresh_from_db()
    assert demande_soumise.statut == StatutDemande.ANNULEE
    assert demande_soumise.motif_annulation_id == "RETOUR"
    assert demande_soumise.date_annulation is not None
    assert demande_soumise.annule_par_id == agent.pk

    notif = Notification.objects.get(type=Notification.Type.ANNULATION)
    assert "planning@exemple.interne" in notif.destinataires
    assert "rh@exemple.interne" in notif.destinataires
    # notifie_service → boîte du service demandeur.
    assert "chef.nord@exemple.interne" in notif.destinataires


def test_annulation_sans_case_cochee_ne_notifie_pas(demande_soumise: Demande, agent: Any) -> None:
    motif = MotifAnnulation.objects.create(code="AUTRE", libelle="Autre")
    annuler_demande(demande_soumise, motif, agent)
    assert not Notification.objects.filter(type=Notification.Type.ANNULATION).exists()


# --- Notifications de traitement ------------------------------------------


def test_changement_contrat_met_en_file_rh_et_paie(demande_soumise: Demande, agent: Any) -> None:
    DestinataireFonctionnel.objects.create(
        role=DestinataireFonctionnel.Role.RH, libelle="RH", email="rh@exemple.interne"
    )
    DestinataireFonctionnel.objects.create(
        role=DestinataireFonctionnel.Role.PAIE, libelle="Paie", email="paie@exemple.interne"
    )
    contrat = TypeContrat.objects.create(libelle="Intérim")

    enregistrer_affectation(demande_soumise, _cleaned(type_contrat=contrat), agent)

    notif = Notification.objects.get(type=Notification.Type.CHANGEMENT_CONTRAT)
    assert "rh@exemple.interne" in notif.destinataires
    assert "paie@exemple.interne" in notif.destinataires


def test_contrat_ko_met_en_file_une_alerte(demande_soumise: Demande, agent: Any) -> None:
    DestinataireFonctionnel.objects.create(
        role=DestinataireFonctionnel.Role.GESTIONNAIRE_PLANNING,
        libelle="Planning",
        email="planning@exemple.interne",
    )
    enregistrer_affectation(demande_soumise, _cleaned(etat_contrat="KO"), agent)
    assert Notification.objects.filter(type=Notification.Type.CONTRAT_KO).count() == 1


# --- Vues ------------------------------------------------------------------


def test_traiter_exige_authentification(demande_soumise: Demande, settings: Any) -> None:
    settings.DEV_AUTH = False
    reponse = Client().get(reverse("remplacements:traiter", args=[demande_soumise.pk]))
    assert reponse.status_code == 302


def test_traiter_get_affiche_le_formulaire(
    client_connecte: Client, demande_soumise: Demande
) -> None:
    reponse = client_connecte.get(reverse("remplacements:traiter", args=[demande_soumise.pk]))
    assert reponse.status_code == 200
    assert reponse.context["modifiable"] is True


def test_traiter_post_enregistre_laffectation(
    client_connecte: Client, demande_soumise: Demande
) -> None:
    reponse = client_connecte.post(
        reverse("remplacements:traiter", args=[demande_soumise.pk]),
        {
            "nom_remplacant": "Moreau",
            "prenom_remplacant": "",
            "saisie_planning": "on",
            "etat_contrat": "",
            "statut_dossier": "",
            "statut_paie": "",
            "commentaires": "",
        },
    )
    assert reponse.status_code == 302
    demande_soumise.refresh_from_db()
    assert demande_soumise.remplacant is not None
    assert demande_soumise.remplacant.nom == "Moreau"


def test_changer_statut_via_la_vue(client_connecte: Client, demande_soumise: Demande) -> None:
    reponse = client_connecte.post(
        reverse("remplacements:changer_statut", args=[demande_soumise.pk]),
        {"statut": StatutDemande.TRANSMISE},
    )
    assert reponse.status_code == 302
    demande_soumise.refresh_from_db()
    assert demande_soumise.statut == StatutDemande.TRANSMISE


def test_changer_statut_annulee_refuse_par_la_vue(
    client_connecte: Client, demande_soumise: Demande
) -> None:
    # ANNULEE ne passe pas par changer_statut (motif obligatoire) : rejeté.
    client_connecte.post(
        reverse("remplacements:changer_statut", args=[demande_soumise.pk]),
        {"statut": StatutDemande.ANNULEE},
    )
    demande_soumise.refresh_from_db()
    assert demande_soumise.statut == StatutDemande.SOUMISE


def test_annuler_via_la_vue(client_connecte: Client, demande_soumise: Demande) -> None:
    motif = MotifAnnulation.objects.create(code="ERR", libelle="Erreur de saisie")
    reponse = client_connecte.post(
        reverse("remplacements:annuler", args=[demande_soumise.pk]),
        {"motif_annulation": motif.pk},
    )
    assert reponse.status_code == 302
    demande_soumise.refresh_from_db()
    assert demande_soumise.statut == StatutDemande.ANNULEE


def test_traiter_post_sur_demande_non_modifiable_est_bloque(
    client_connecte: Client, service: Service
) -> None:
    close = Demande.objects.create(
        service=service, date_prestation=dt.date(2026, 8, 10), statut=StatutDemande.CLOTUREE
    )
    client_connecte.post(
        reverse("remplacements:traiter", args=[close.pk]),
        {"nom_remplacant": "Trop", "saisie_planning": "on"},
    )
    close.refresh_from_db()
    assert close.remplacant is None
