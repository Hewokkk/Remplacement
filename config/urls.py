"""Routage racine du projet.

Tout le paramétrage (référentiels, mails, comptes) passe par l'écran
« Paramètres » façon Access — l'ancienne console technique (admin Django) est
retirée (décision client 2026-08-21).
"""

from django.urls import include, path

from apps.core import views as core_views

urlpatterns = [
    path("healthz", core_views.healthz, name="healthz"),
    path("parametres/", include("apps.referentiel.urls")),
    path("comptes/", include("apps.accounts.urls")),
    path("", include("apps.remplacements.urls")),
    path("", include("apps.core.urls")),
]
