"""Dépose l'export paie `.xls` dans le dossier configuré (§5).

Cas d'usage : dépôt planifié sur le partage SMB (chemin = variable EXPORT_DIR,
jamais codé en dur). En développement, EXPORT_DIR pointe sur un dossier local.

    python manage.py exporter_paie --debut 2026-08-01 --fin 2026-08-31

Sans dates, exporte le mois courant.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.remplacements.export_paie import NOM_FICHIER, generer_classeur
from apps.remplacements.models import Demande


def _mois_courant() -> tuple[dt.date, dt.date]:
    premier = dt.date.today().replace(day=1)
    if premier.month == 12:
        suivant = premier.replace(year=premier.year + 1, month=1)
    else:
        suivant = premier.replace(month=premier.month + 1)
    return premier, suivant - dt.timedelta(days=1)


class Command(BaseCommand):
    help = "Génère l'export paie .xls d'une plage de dates et le dépose dans EXPORT_DIR."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--debut", type=dt.date.fromisoformat, default=None)
        parser.add_argument("--fin", type=dt.date.fromisoformat, default=None)

    def handle(self, *args: Any, **options: Any) -> None:
        debut: dt.date | None = options["debut"]
        fin: dt.date | None = options["fin"]
        if debut is None or fin is None:
            defaut_debut, defaut_fin = _mois_courant()
            debut = debut or defaut_debut
            fin = fin or defaut_fin
        if fin < debut:
            raise CommandError("La date de fin précède la date de début.")

        demandes = (
            Demande.objects.filter(
                supprime_le__isnull=True,
                date_prestation__gte=debut,
                date_prestation__lte=fin,
            )
            .select_related(
                "service",
                "fonction",
                "horaire",
                "motif",
                "personne_remplacee",
                "remplacant",
                "type_contrat",
                "motif_annulation",
                "annule_par",
            )
            .order_by("date_prestation", "service__code", "id")
        )

        octets = generer_classeur(demandes)

        dossier = Path(settings.EXPORT_DIR)
        dossier.mkdir(parents=True, exist_ok=True)
        chemin = dossier / NOM_FICHIER
        chemin.write_bytes(octets)

        self.stdout.write(
            self.style.SUCCESS(
                f"Export paie : {demandes.count()} ligne(s) du {debut:%d/%m/%Y} "
                f"au {fin:%d/%m/%Y} → {chemin}"
            )
        )
