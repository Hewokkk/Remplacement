"""Export Excel vers la paie — CONTRAT D'INTERFACE INTOUCHABLE (cahier §5).

On reproduit le fichier de l'ancien Access sans rien « corriger » : il est
probablement réimporté automatiquement par un logiciel de paie en aval.

- Format : `.xls` **BIFF8 / Excel 97-2003** (via `xlwt`), surtout pas `.xlsx`.
- Fichier : ``Export remplacements.xls`` (avec l'espace).
- Feuille : ``RTRemplacementsExport``.
- **30 colonnes**, dans l'ordre exact, en-tête de la colonne 9 volontairement vide.

⚠ Les FORMATS de cellule (dates, versions « affichables » des booléens, valeur
brute Oui/Non) ne sont pas documentés dans le code repris — ils sont fixés ici de
façon centralisée et **doivent être validés** contre un export de référence de
l'ancienne appli via ``scripts/comparer_export.py`` (§5). Chaque choix incertain
est marqué « À VALIDER » ci-dessous.
"""

from __future__ import annotations

import datetime as dt
import io
from collections.abc import Callable, Iterable
from typing import Any

import xlwt

from apps.referentiel.models import DestinataireFonctionnel

from .models import Demande

NOM_FICHIER = "Export remplacements.xls"
NOM_FEUILLE = "RTRemplacementsExport"


# --- Formatage centralisé (points « À VALIDER » du §5) ----------------------


def _texte(valeur: Any) -> str:
    """Texte, chaîne vide si absent (jamais de « None » dans une cellule)."""
    return "" if valeur is None else str(valeur)


def _personne(personne: Any) -> str:
    return "" if personne is None else str(personne)


def _brut_oui_non(actif: bool) -> int:
    """Valeur BRUTE d'un booléen Oui/Non. À VALIDER : Access stocke -1/0 ; on
    exporte 1/0 (représentation Excel la plus courante)."""
    return 1 if actif else 0


def _affichable_oui_non(actif: bool) -> str:
    """Version AFFICHABLE d'un booléen (colonnes « Mon… » / « Ma… »).
    À VALIDER : libellé exact repris de l'ancien état (supposé « Oui » / vide)."""
    return "Oui" if actif else ""


def _auteur_annulation(demande: Demande) -> str:
    """Compte annulateur, à défaut le libellé repris (lignes migrées, §3.4)."""
    if demande.annule_par_id and demande.annule_par:
        return demande.annule_par.get_full_name() or demande.annule_par.get_username()
    return _texte(demande.annule_par_libelle)


def _date(valeur: dt.date | None) -> dt.date | str:
    """Date réelle (cellule datée) ou chaîne vide. Format appliqué à l'écriture."""
    return valeur if valeur else ""


# --- Le contrat : 30 colonnes, ordre et intitulés EXACTS --------------------
#
# Chaque entrée = (intitulé d'en-tête, accès à la valeur). Le contexte `ctx`
# porte les 3 mails fonctionnels (identiques pour toutes les lignes).

Accesseur = Callable[[Demande, dict[str, str]], Any]

COLONNES: list[tuple[str, Accesseur]] = [
    ("NumRemplacement", lambda d, c: d.pk),
    ("Service", lambda d, c: _texte(d.service.code)),
    ("DateDemande", lambda d, c: _date(d.date_prestation)),
    ("Fonction", lambda d, c: _texte(d.fonction_id)),
    ("CodeHoraire", lambda d, c: _texte(d.horaire_id)),
    ("Duree", lambda d, c: (d.horaire.duree_heures if d.horaire else "")),
    ("Horaires", lambda d, c: _texte(d.horaire.libelle) if d.horaire else ""),
    ("MotifRemplacement", lambda d, c: _texte(d.motif_id)),
    ("", lambda d, c: _personne(d.personne_remplacee)),  # col 9 : en-tête VIDE = salarié remplacé
    ("Urgent", lambda d, c: _brut_oui_non(d.urgent)),
    ("MonUrgent", lambda d, c: _affichable_oui_non(d.urgent)),
    ("SalarieRemplaçant", lambda d, c: _personne(d.remplacant)),
    # TypeContrat : PK numérique (≠ Fonction/Horaire/Motif dont la PK est le code)
    # → on sort le libellé, valeur métier attendue par la paie.
    ("TypeContrat", lambda d, c: _texte(d.type_contrat.libelle) if d.type_contrat else ""),
    ("SaisiePlanning", lambda d, c: _brut_oui_non(d.saisie_planning)),
    ("MaSaisiePlanning", lambda d, c: _affichable_oui_non(d.saisie_planning)),
    ("Annulation", lambda d, c: _brut_oui_non(d.statut == "ANNULEE")),
    ("MonAnnulation", lambda d, c: d.motif_annulation.libelle if d.motif_annulation else ""),
    ("DateAnnulation", lambda d, c: _date(d.date_annulation)),
    ("AuteurAnnulation", lambda d, c: _auteur_annulation(d)),
    ("Contrat", lambda d, c: _texte(d.etat_contrat)),
    ("Statut", lambda d, c: _texte(d.statut_dossier)),
    ("Paie", lambda d, c: _texte(d.statut_paie)),
    ("ComptaAnalytique", lambda d, c: _texte(d.service.code_analytique)),
    ("MailR", lambda d, c: _texte(d.service.mail_responsable)),
    ("MailBR", lambda d, c: _texte(d.service.mail_backup_1)),
    ("MailBR2", lambda d, c: _texte(d.service.mail_backup_2)),
    ("Commentaires", lambda d, c: _texte(d.commentaires)),
    ("MailGP", lambda d, c: c["GP"]),
    ("MailRH", lambda d, c: c["RH"]),
    ("MailPaie", lambda d, c: c["PAIE"]),
]

assert len(COLONNES) == 30, "Le contrat d'interface impose exactement 30 colonnes (§5)."


def mails_fonctionnels() -> dict[str, str]:
    """Les 3 mails fonctionnels (colonnes 28-30), identiques sur toutes les lignes."""
    par_role = {d.role: d.email for d in DestinataireFonctionnel.objects.all()}
    role = DestinataireFonctionnel.Role
    return {
        "GP": par_role.get(role.GESTIONNAIRE_PLANNING, ""),
        "RH": par_role.get(role.RH, ""),
        "PAIE": par_role.get(role.PAIE, ""),
    }


def generer_classeur(demandes: Iterable[Demande], *, mails: dict[str, str] | None = None) -> bytes:
    """Produit le classeur `.xls` BIFF8 en mémoire et renvoie ses octets.

    `demandes` doit être pré-chargée (`select_related` service/horaire/…) pour
    éviter les requêtes N+1 sur les colonnes de référentiel.
    """
    ctx = mails if mails is not None else mails_fonctionnels()

    classeur = xlwt.Workbook(encoding="utf-8")
    feuille = classeur.add_sheet(NOM_FEUILLE)
    style_date = xlwt.easyxf(num_format_str="DD/MM/YYYY")

    for col, (entete, _) in enumerate(COLONNES):
        feuille.write(0, col, entete)

    for ligne, demande in enumerate(demandes, start=1):
        for col, (_, accesseur) in enumerate(COLONNES):
            valeur = accesseur(demande, ctx)
            if isinstance(valeur, dt.date):
                feuille.write(ligne, col, valeur, style_date)
            else:
                feuille.write(ligne, col, valeur)

    flux = io.BytesIO()
    classeur.save(flux)
    return flux.getvalue()
