"""Configuration des fenêtres de paramétrage façon Access.

Un seul jeu de vues/templates génériques (voir views.py) est piloté par ces
descriptions. Le menu reproduit l'écran « Paramétrages » de l'Access :
Services, Mails (écran dédié), Motifs, Types de contrat, Codes horaires.
Fonctions et Motifs d'annulation restent éditables dans l'admin technique
(absents de l'écran Access) — décision client 2026-08-18.

`avec_code=False` : référentiel dont l'identifiant est une valeur libre éditable
(pas de colonne « code » distincte), ex. la liste des types de contrat.
"""

from dataclasses import dataclass

from django.db import models

from . import models as m


@dataclass(frozen=True)
class Colonne:
    nom: str  # nom du champ du modèle
    label: str  # en-tête de colonne
    classe_css: str = ""  # ex. "cellule-centre"
    obligatoire: bool = False
    type: str = "texte"  # "texte" | "booleen" (case à cocher)

    @property
    def est_booleen(self) -> bool:
        return self.type == "booleen"


@dataclass(frozen=True)
class Fenetre:
    slug: str  # segment d'URL
    titre: str  # titre de la fenêtre (« Liste des… »)
    label: str  # libellé court (tuile du menu)
    icone: str  # emoji de la tuile
    model: type[models.Model]
    code_label: str  # en-tête de la colonne identifiante (si avec_code)
    colonnes: tuple[Colonne, ...]  # colonnes éditables en plus du code
    code_field: str = "code"
    groupe: str = "Listes déroulantes"
    avec_code: bool = True  # False = identifiant = première colonne éditable


_FENETRES: tuple[Fenetre, ...] = (
    Fenetre(
        "services",
        "Liste des services",
        "Services",
        "🏥",
        m.Service,
        "Code",
        (
            Colonne("libelle", "Libellé", obligatoire=True),
            Colonne("mail_responsable", "Mail demandeur"),
            Colonne("mail_backup_1", "Backup 1"),
            Colonne("mail_backup_2", "Backup 2"),
            Colonne("code_analytique", "Compta analytique"),
        ),
        groupe="Services",
    ),
    Fenetre(
        "motifs",
        "Liste des motifs de remplacement",
        "Motifs Remplacement",
        "🏷️",
        m.MotifRemplacement,
        "Abréviation",
        (Colonne("libelle", "Libellé du motif", obligatoire=True),),
    ),
    Fenetre(
        "types-contrat",
        "Liste des types de contrat",
        "Types de contrat",
        "📄",
        m.TypeContrat,
        "",
        (Colonne("libelle", "Libellé Type de Contrat", obligatoire=True),),
        avec_code=False,
    ),
    Fenetre(
        "horaires",
        "Liste des horaires",
        "Codes Horaires",
        "🕐",
        m.Horaire,
        "Code Horaire",
        (
            Colonne("duree_heures", "Durée", "cellule-centre", obligatoire=True),
            Colonne("libelle", "Horaires"),
        ),
    ),
    Fenetre(
        "fonctions",
        "Liste des fonctions",
        "Fonctions",
        "👤",
        m.Fonction,
        "Code",
        (Colonne("libelle", "Libellé de la fonction", obligatoire=True),),
    ),
    Fenetre(
        "motifs-annulation",
        "Liste des motifs d'annulation",
        "Motifs Annulation",
        "🚫",
        m.MotifAnnulation,
        "Code",
        (
            Colonne("libelle", "Libellé", obligatoire=True),
            Colonne(
                "notifie_planning_rh", "Notifie Planning + RH", "cellule-centre", type="booleen"
            ),
            Colonne("notifie_service", "Notifie le service", "cellule-centre", type="booleen"),
        ),
    ),
)

REGISTRE: dict[str, Fenetre] = {f.slug: f for f in _FENETRES}


def fenetres_ordonnees() -> tuple[Fenetre, ...]:
    return _FENETRES
