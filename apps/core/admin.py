"""Nettoyage de la console d'administration.

La console d'administration (admin Django) doit refléter l'écran « Paramétrages »
de l'application Access : uniquement des paramètres métier (services, mails,
référentiels…). On retire donc les modèles techniques que Django-Q2 enregistre
tout seul (file des tâches asynchrones) : c'est de la plomberie, invisible pour
les utilisateurs. La file reste supervisable via les commandes `qmonitor`/`qinfo`.

Ce module est importé après celui de `django_q` (ordre de `INSTALLED_APPS`),
donc ses modèles sont déjà enregistrés au moment où on les retire.
"""

from django.contrib import admin
from django.contrib.auth.models import Group

# File des tâches asynchrones (Django-Q2) : plomberie, pas un paramètre métier.
for _model in list(admin.site._registry):
    if _model._meta.app_label == "django_q":
        admin.site.unregister(_model)

# Groupes Django : inutiles, les rôles sont portés par Utilisateur.role_appli.
if admin.site.is_registered(Group):
    admin.site.unregister(Group)
