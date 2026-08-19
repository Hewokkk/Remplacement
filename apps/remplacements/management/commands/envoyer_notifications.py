"""Dépile et envoie la file de notifications (déclenchement manuel / cron de secours).

python manage.py envoyer_notifications
"""

from typing import Any

from django.core.management.base import BaseCommand

from apps.remplacements.taches import traiter_file_notifications


class Command(BaseCommand):
    help = "Envoie les notifications en attente."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--limite", type=int, default=50)

    def handle(self, *args: Any, **options: Any) -> None:
        resultat = traiter_file_notifications(limite=options["limite"])
        self.stdout.write(
            self.style.SUCCESS(
                f"Notifications : {resultat['envoyes']} envoyée(s), {resultat['echecs']} en échec."
            )
        )
