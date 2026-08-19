"""Logique métier de la saisie et du workflow (cahier des charges §4, §3.6).

Regroupe : dédoublonnage des personnes, journal des modifications, mise en file
des notifications. Tout ce qui suit s'exécute dans la transaction de l'appelant.
"""

from __future__ import annotations

from typing import Any

from apps.referentiel.models import DestinataireFonctionnel

from .models import Demande, JournalDemande, Notification, Personne, normaliser_cle


def trouver_ou_creer_personne(nom: str, prenom: str = "") -> Personne | None:
    """Rattache une saisie libre à une personne unique (dédoublonnage par clé).

    Renvoie None si aucun nom n'est fourni (ex. poste structurel REQIN).
    """
    nom = (nom or "").strip()
    if not nom:
        return None
    cle = normaliser_cle(nom, prenom)
    personne = Personne.objects.filter(cle_normalisee=cle).first()
    if personne is None:
        personne = Personne.objects.create(nom=nom, prenom=(prenom or "").strip())
    return personne


def journaliser(
    demande: Demande,
    utilisateur: Any,
    champ: str,
    ancienne_valeur: str,
    nouvelle_valeur: str,
) -> None:
    """Écrit une entrée dans le journal de la demande (§3.6)."""
    JournalDemande.objects.create(
        demande=demande,
        utilisateur=utilisateur if getattr(utilisateur, "pk", None) else None,
        champ=champ,
        ancienne_valeur=ancienne_valeur,
        nouvelle_valeur=nouvelle_valeur,
    )


def _emails_planning_rh() -> list[str]:
    """Adresses fonctionnelles Gestionnaire de planning + RH (§3.6)."""
    roles = [
        DestinataireFonctionnel.Role.GESTIONNAIRE_PLANNING,
        DestinataireFonctionnel.Role.RH,
    ]
    return [d.email for d in DestinataireFonctionnel.objects.filter(role__in=roles) if d.email]


def enfiler_notification_soumission(demande: Demande) -> Notification | None:
    """Met en file (statut EN_ATTENTE) le mail « nouvelle demande » vers GP + RH.

    Le worker dépilera cette file (Phase 5) ; on ne bloque jamais l'utilisateur
    sur l'envoi (§3.6). Renvoie None si aucun destinataire n'est configuré.
    """
    destinataires = _emails_planning_rh()
    if not destinataires:
        return None
    sujet = (
        f"[Remplacements] Nouvelle demande — {demande.service.code} "
        f"du {demande.date_prestation:%d/%m/%Y}"
    )
    corps = (
        f"Une demande de remplacement a été soumise.\n\n"
        f"Service : {demande.service}\n"
        f"Date : {demande.date_prestation:%d/%m/%Y}\n"
        f"Horaire : {demande.horaire_id or '-'}\n"
        f"Motif : {demande.motif_id or '-'}\n"
        f"Urgent : {'oui' if demande.urgent else 'non'}\n"
    )
    return Notification.objects.create(
        demande=demande,
        type=Notification.Type.NOUVELLE_DEMANDE,
        destinataires=";".join(destinataires),
        sujet=sujet,
        corps=corps,
    )
