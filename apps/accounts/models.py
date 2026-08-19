"""Modèle utilisateur personnalisé (cahier des charges §3.5).

`personne` (référentiel des salariés) et les liens `personne`/`service` sur
l'utilisateur seront ajoutés en Phase 2. On fige dès maintenant un modèle
utilisateur personnalisé : c'est une contrainte Django (impossible à changer
proprement après la première migration).
"""

from django.contrib.auth.models import AbstractUser
from django.db import models


class RoleAppli(models.TextChoices):
    """Rôle de permission (déduit des groupes AD en production, §6).

    Deux niveaux seulement : `USER` utilise l'application ; `ADMIN` peut en plus
    éditer les paramètres (référentiels) via la console d'administration. La
    différenciation métier des utilisateurs (service, identité) se fait par
    d'autres champs, pas par le rôle. Les destinataires fonctionnels
    (Gestionnaire de planning / RH / Paie) sont de simples adresses mail
    paramétrables, pas des rôles.
    """

    USER = "USER", "Utilisateur"
    ADMIN = "ADMIN", "Administrateur"


class Utilisateur(AbstractUser):
    """Compte applicatif.

    Le champ `username` hérité sert de login AD (valeur de REMOTE_USER nettoyée).
    """

    role_appli = models.CharField(
        "rôle",
        max_length=32,
        choices=RoleAppli.choices,
        default=RoleAppli.USER,
    )

    class Meta:
        verbose_name = "utilisateur"
        verbose_name_plural = "utilisateurs"

    def __str__(self) -> str:
        nom_complet = self.get_full_name()
        return f"{nom_complet} ({self.username})" if nom_complet else self.username
