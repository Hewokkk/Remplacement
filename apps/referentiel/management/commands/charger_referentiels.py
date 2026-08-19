"""Charge les données de référence non personnelles (cahier des charges §9).

Idempotent et rejouable : `update_or_create` sur la clé. Les adresses mail
réelles seront saisies ensuite dans la console d'administration.

    python manage.py charger_referentiels
"""

from decimal import Decimal
from typing import Any

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.referentiel.models import (
    DestinataireFonctionnel,
    Fonction,
    Horaire,
    MotifAnnulation,
    MotifRemplacement,
    Service,
    TypeContrat,
)

# code des 14 services (§9). Libellés provisoires, à préciser en admin.
SERVICES = [
    "1NORD",
    "2EST",
    "2NORD",
    "3EST",
    "3N/4N",
    "3NORD",
    "4EST",
    "4NORD",
    "HDJ",
    "P1",
    "P2",
    "P3",
    "P4",
    "RDC/RDJ",
]

# code | durée (h) | plage | franchit_minuit
HORAIRES = [
    ("J HDJ", "7.40", "8h30-16h54", False),
    ("J RENF", "7.75", "8H45-17H00", False),
    ("JA", "7.10", "8H30-16H06", False),
    ("JM", "11.50", "6h30-18h30", False),
    ("JM1", "11.50", "7h30-19h30", False),
    ("JM2", "11.50", "8h00-20h00", False),
    ("JM3", "11.50", "8H15-20H15", False),
    ("JRDJ", "7.10", "11H00-18H06", False),
    ("JS", "11.50", "8h45-20h45", False),
    ("JS1", "11.50", "8h30-20h30", False),
    ("M", "7.37", "6h30-14h22", False),
    ("MA", "7.10", "6H30-14H06", False),
    ("NU", "10.75", "20h15-7h00", True),  # franchit minuit
    ("S", "7.37", "13h23-20h45", False),
    ("SRDJ", "7.10", "11H30-19H06", False),
]

# code | libellé | est_structurel
MOTIFS = [
    ("AT", "Accident de travail", False),
    ("CP", "Congés payés", False),
    ("Enf", "Enfant malade", False),
    ("Evt", "Evènement exceptionnel", False),
    ("For", "Formation", False),
    ("Inj", "Absence injustifiée", False),
    ("INV", "INVALIDITE", False),
    ("IRP", "délégation", False),
    ("JCF", "Récupération férié", False),
    ("Mal", "Arrêt maladie", False),
    ("Mat", "Maternité", False),
    ("PAR", "Congé parental", False),
    ("Rec", "Heures de récupération", False),
    ("REQIN", "absence structurelle dans planning", True),  # structurel
    ("RR", "REPOS TEMPS PARTIEL", False),
    ("RTT", "JRTT", False),
    ("SS", "Congé sans solde (sabbatique, formation, convenance personnelle…)", False),
]

# code | libellé
FONCTIONS = [
    ("IDE", "Infirmier(ère) diplômé(e) d'État"),
    ("ASD", "Aide-soignant(e)"),
]

# Types de contrat — liste unique reproduisant l'Access (11 valeurs exactes).
# L'éclatement nature/mode/canal/issue est un mapping appliqué en aval (§3.3).
TYPES_CONTRAT = [
    "CDD LONG",
    "HS",
    "HC",
    "Intérim APPEL",
    "Intérim DOMINO RH",
    "Intérim ADECCO",
    "Intérim INTERACTION",
    "Intérim IPOKRAT",
    "NON POURVU",
    "VACATION CDD",
    "EN INTERNE",
]

# code | libellé  (règles de notification à préciser plus tard, défaut = False)
MOTIFS_ANNULATION = [
    ("ANNUL_CADRE", "Annulation par le cadre"),
    ("ABSENCE_PRISE_POSTE", "Absence à la prise de poste"),
    ("POURVU_INTERNE", "Pourvu en interne"),
    ("ANNUL_AGENT", "Annulation par l'agent"),
    ("INTERIM", "Intérim"),
]

# role | libellé  (emails saisis ensuite en admin, §9)
DESTINATAIRES = [
    (DestinataireFonctionnel.Role.GESTIONNAIRE_PLANNING, "Gestionnaire de planning"),
    (DestinataireFonctionnel.Role.RH, "Service RH"),
    (DestinataireFonctionnel.Role.PAIE, "Service Paie"),
]


class Command(BaseCommand):
    help = "Charge les référentiels non personnels (services, horaires, motifs, etc.)."

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        for code in SERVICES:
            Service.objects.update_or_create(code=code, defaults={"libelle": f"Service {code}"})
        for code, duree, plage, nuit in HORAIRES:
            Horaire.objects.update_or_create(
                code=code,
                defaults={
                    "libelle": plage,
                    "duree_heures": Decimal(duree),
                    "franchit_minuit": nuit,
                },
            )
        for code, libelle, structurel in MOTIFS:
            MotifRemplacement.objects.update_or_create(
                code=code, defaults={"libelle": libelle, "est_structurel": structurel}
            )
        for code, libelle in FONCTIONS:
            Fonction.objects.update_or_create(code=code, defaults={"libelle": libelle})
        for libelle in TYPES_CONTRAT:
            TypeContrat.objects.update_or_create(libelle=libelle)
        for code, libelle in MOTIFS_ANNULATION:
            MotifAnnulation.objects.update_or_create(code=code, defaults={"libelle": libelle})
        for role, libelle in DESTINATAIRES:
            DestinataireFonctionnel.objects.update_or_create(
                role=role, defaults={"libelle": libelle}
            )

        self.stdout.write(
            self.style.SUCCESS(
                "Référentiels chargés : "
                f"{Service.objects.count()} services, "
                f"{Horaire.objects.count()} horaires, "
                f"{MotifRemplacement.objects.count()} motifs, "
                f"{Fonction.objects.count()} fonctions, "
                f"{TypeContrat.objects.count()} types de contrat, "
                f"{MotifAnnulation.objects.count()} motifs d'annulation, "
                f"{DestinataireFonctionnel.objects.count()} destinataires."
            )
        )
