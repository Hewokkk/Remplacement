"""Logique métier de la saisie et du workflow (cahier des charges §4, §3.6).

Regroupe : dédoublonnage des personnes, journal des modifications, mise en file
des notifications. Tout ce qui suit s'exécute dans la transaction de l'appelant.
"""

from __future__ import annotations

from typing import Any

from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.referentiel.models import DestinataireFonctionnel, MotifAnnulation

from .models import (
    Demande,
    EtatContrat,
    JournalDemande,
    Notification,
    Personne,
    StatutDemande,
    normaliser_cle,
)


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


def _emails_destinataires(*roles: str) -> list[str]:
    """Adresses fonctionnelles paramétrées pour les rôles demandés (écran « Mails »)."""
    return [d.email for d in DestinataireFonctionnel.objects.filter(role__in=roles) if d.email]


def _emails_planning_rh() -> list[str]:
    """Adresses fonctionnelles Gestionnaire de planning + RH (§3.6)."""
    return _emails_destinataires(
        DestinataireFonctionnel.Role.GESTIONNAIRE_PLANNING,
        DestinataireFonctionnel.Role.RH,
    )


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


# ---------------------------------------------------------------------------
#  Traitement par la gestionnaire de planning (Phase 4, §4.3)
# ---------------------------------------------------------------------------
#
#  Elle affecte un remplaçant, renseigne contrat/statut/paie et fait avancer la
#  demande dans le workflow SOUMISE → TRANSMISE → AFFECTEE (→ CLÔTURÉE), ou
#  l'annule. Chaque changement significatif met une notification en file, sans
#  jamais bloquer l'utilisateur (§3.6 : plus de MsgBox bloquant de l'Access).

# Statuts pendant lesquels l'affectation reste modifiable.
STATUTS_TRAITABLES = frozenset(
    {StatutDemande.SOUMISE, StatutDemande.TRANSMISE, StatutDemande.AFFECTEE}
)

# Champs d'affectation modifiables, avec leur libellé pour le journal (§3.6).
_CHAMPS_AFFECTATION: dict[str, str] = {
    "remplacant": "remplaçant",
    "type_contrat": "type de contrat",
    "saisie_planning": "saisie planning",
    "etat_contrat": "contrat",
    "statut_dossier": "statut dossier",
    "statut_paie": "paie",
    "commentaires": "commentaires",
}


def _libelle(valeur: Any) -> str:
    """Représentation texte d'une valeur pour le journal (vide si non renseignée)."""
    if valeur is None or valeur == "":
        return ""
    if valeur is True:
        return "oui"
    if valeur is False:
        return "non"
    return str(valeur)


def _utilisateur_ou_none(utilisateur: Any) -> Any:
    """Ne conserve un utilisateur que s'il est réellement persisté (compte de secours)."""
    return utilisateur if getattr(utilisateur, "pk", None) else None


def enregistrer_affectation(
    demande: Demande, cleaned: dict[str, Any], utilisateur: Any
) -> list[str]:
    """Applique l'affectation saisie, journalise chaque changement, met en file les notifs.

    Renvoie la liste des champs réellement modifiés. À exécuter dans la
    transaction de l'appelant.
    """
    remplacant = trouver_ou_creer_personne(
        cleaned.get("nom_remplacant", ""), cleaned.get("prenom_remplacant", "")
    )
    nouvelles: dict[str, Any] = {
        "remplacant": remplacant,
        "type_contrat": cleaned.get("type_contrat"),
        "saisie_planning": bool(cleaned.get("saisie_planning")),
        "etat_contrat": cleaned.get("etat_contrat") or "",
        "statut_dossier": (cleaned.get("statut_dossier") or "").strip(),
        "statut_paie": (cleaned.get("statut_paie") or "").strip(),
        "commentaires": (cleaned.get("commentaires") or "").strip(),
    }

    ancien_etat_contrat = demande.etat_contrat
    modifies: list[str] = []
    for champ, nouvelle in nouvelles.items():
        ancienne = getattr(demande, champ)
        if ancienne == nouvelle:
            continue
        journaliser(
            demande, utilisateur, _CHAMPS_AFFECTATION[champ], _libelle(ancienne), _libelle(nouvelle)
        )
        setattr(demande, champ, nouvelle)
        modifies.append(champ)

    if not modifies:
        return []

    demande.modifie_par = _utilisateur_ou_none(utilisateur) or demande.modifie_par
    demande.save()

    # Notifications non bloquantes des changements significatifs (§4.3).
    if "type_contrat" in modifies:
        enfiler_notification_changement_contrat(demande)
    if demande.etat_contrat == EtatContrat.KO and ancien_etat_contrat != EtatContrat.KO:
        enfiler_notification_contrat_ko(demande)
    return modifies


def appliquer_transition(demande: Demande, nouveau_statut: str, utilisateur: Any) -> None:
    """Fait avancer la demande dans le workflow (§4.3). Lève ValidationError si interdit."""
    if nouveau_statut == StatutDemande.AFFECTEE and demande.remplacant_id is None:
        raise ValidationError("Impossible d'affecter : aucun remplaçant renseigné.")
    ancien = demande.statut
    demande.changer_statut(nouveau_statut)  # valide la transition ou lève
    demande.modifie_par = _utilisateur_ou_none(utilisateur) or demande.modifie_par
    demande.save(update_fields=["statut", "modifie_par", "modifie_le"])
    journaliser(demande, utilisateur, "statut", ancien, demande.statut)


def annuler_demande(demande: Demande, motif: MotifAnnulation, utilisateur: Any) -> None:
    """Annule une demande (SOUMISE/TRANSMISE/AFFECTEE → ANNULEE) avec un motif obligatoire.

    La cohérence statut⟺motif est garantie par la contrainte `ck_annulation_coherente`.
    """
    ancien = demande.statut
    demande.changer_statut(StatutDemande.ANNULEE)  # valide la transition ou lève
    demande.motif_annulation = motif
    demande.date_annulation = timezone.now().date()
    demande.annule_par = _utilisateur_ou_none(utilisateur)
    demande.modifie_par = _utilisateur_ou_none(utilisateur) or demande.modifie_par
    demande.save(
        update_fields=[
            "statut",
            "motif_annulation",
            "date_annulation",
            "annule_par",
            "modifie_par",
            "modifie_le",
        ]
    )
    journaliser(demande, utilisateur, "statut", ancien, demande.statut)
    enfiler_notification_annulation(demande)


# -- Notifications de traitement (destinataires par défaut, à valider §10) ------


def enfiler_notification_changement_contrat(demande: Demande) -> Notification | None:
    """Met en file le mail « contrat mis à jour » vers RH + Paie."""
    destinataires = _emails_destinataires(
        DestinataireFonctionnel.Role.RH, DestinataireFonctionnel.Role.PAIE
    )
    if not destinataires:
        return None
    sujet = (
        f"[Remplacements] Contrat mis à jour — {demande.service.code} "
        f"du {demande.date_prestation:%d/%m/%Y}"
    )
    corps = (
        f"Le contrat d'une demande de remplacement a été mis à jour.\n\n"
        f"Service : {demande.service}\n"
        f"Date : {demande.date_prestation:%d/%m/%Y}\n"
        f"Remplaçant : {demande.remplacant or '-'}\n"
        f"Type de contrat : {demande.type_contrat or '-'}\n"
    )
    return Notification.objects.create(
        demande=demande,
        type=Notification.Type.CHANGEMENT_CONTRAT,
        destinataires=";".join(destinataires),
        sujet=sujet,
        corps=corps,
    )


def enfiler_notification_contrat_ko(demande: Demande) -> Notification | None:
    """Met en file l'alerte « contrat KO » vers le gestionnaire de planning + RH."""
    destinataires = _emails_planning_rh()
    if not destinataires:
        return None
    sujet = (
        f"[Remplacements] Contrat KO — {demande.service.code} "
        f"du {demande.date_prestation:%d/%m/%Y}"
    )
    corps = (
        f"Une demande de remplacement présente un contrat KO à régulariser.\n\n"
        f"Service : {demande.service}\n"
        f"Date : {demande.date_prestation:%d/%m/%Y}\n"
        f"Remplaçant : {demande.remplacant or '-'}\n"
    )
    return Notification.objects.create(
        demande=demande,
        type=Notification.Type.CONTRAT_KO,
        destinataires=";".join(destinataires),
        sujet=sujet,
        corps=corps,
    )


def enfiler_notification_annulation(demande: Demande) -> Notification | None:
    """Met en file le mail d'annulation selon les cases du motif (§3.4, paramétrable).

    Les booléens du `MotifAnnulation` remplacent la règle codée en dur du VBA :
    `notifie_planning_rh` → gestionnaire de planning + RH ; `notifie_service` →
    boîtes du service demandeur (responsable + backups).
    """
    motif = demande.motif_annulation
    if motif is None:
        return None
    destinataires: list[str] = []
    if motif.notifie_planning_rh:
        destinataires += _emails_planning_rh()
    if motif.notifie_service:
        service = demande.service
        destinataires += [
            m for m in (service.mail_responsable, service.mail_backup_1, service.mail_backup_2) if m
        ]
    # Dédoublonnage en conservant l'ordre.
    destinataires = list(dict.fromkeys(destinataires))
    if not destinataires:
        return None
    sujet = (
        f"[Remplacements] Annulation — {demande.service.code} "
        f"du {demande.date_prestation:%d/%m/%Y}"
    )
    corps = (
        f"Une demande de remplacement a été annulée.\n\n"
        f"Service : {demande.service}\n"
        f"Date : {demande.date_prestation:%d/%m/%Y}\n"
        f"Motif d'annulation : {motif.libelle}\n"
    )
    return Notification.objects.create(
        demande=demande,
        type=Notification.Type.ANNULATION,
        destinataires=";".join(destinataires),
        sujet=sujet,
        corps=corps,
    )
