"""Crée (ou met à jour) un compte administrateur — amorçage de l'auth locale.

Sans annuaire AD, il faut au moins un compte admin pour accéder à l'écran
« Utilisateurs » et créer les autres comptes. À lancer une fois au déploiement :

    python manage.py creer_admin --username admin --password « … »

Idempotent : relancé, il remet le rôle admin et (si fourni) le mot de passe.
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import RoleAppli

Utilisateur = get_user_model()


class Command(BaseCommand):
    help = "Crée ou met à jour un compte administrateur (auth locale)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--username", required=True)
        parser.add_argument("--password", default=None)

    def handle(self, *args: Any, **options: Any) -> None:
        username = options["username"].strip()
        password = options["password"]
        if not username:
            raise CommandError("Le login est obligatoire.")

        user, cree = Utilisateur.objects.get_or_create(username=username)
        if cree and not password:
            raise CommandError("Un mot de passe est requis pour créer le compte (--password).")

        user.role_appli = RoleAppli.ADMIN
        user.is_staff = True
        user.is_superuser = True
        user.is_active = True
        if password:
            user.set_password(password)
        user.save()

        action = "créé" if cree else "mis à jour"
        self.stdout.write(self.style.SUCCESS(f"Compte administrateur « {username} » {action}."))
