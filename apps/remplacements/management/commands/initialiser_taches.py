"""Enregistre les tâches planifiées du worker (idempotent).

Planifie le dépilage de la file de notifications toutes les minutes. À lancer
une fois au déploiement (le worker Django-Q2 exécute ensuite la planification).

    python manage.py initialiser_taches
"""

from typing import Any

from django.core.management.base import BaseCommand
from django_q.models import Schedule
from django_q.tasks import schedule

FONCTION = "apps.remplacements.taches.traiter_file_notifications"


class Command(BaseCommand):
    help = "Enregistre les tâches planifiées (envoi des notifications)."

    def handle(self, *args: Any, **options: Any) -> None:
        if Schedule.objects.filter(func=FONCTION).exists():
            self.stdout.write("Tâche d'envoi des notifications déjà planifiée.")
            return
        schedule(
            FONCTION,
            name="Envoi des notifications",
            schedule_type=Schedule.MINUTES,
            minutes=1,
        )
        self.stdout.write(
            self.style.SUCCESS("Envoi des notifications planifié (toutes les minutes).")
        )
