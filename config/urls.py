"""Routage racine du projet.

Authentification locale (login + mot de passe). Tout le paramétrage
(référentiels, mails, comptes) passe par l'écran « Paramètres » façon Access —
l'ancienne console technique (admin Django) est retirée (décision client
2026-08-21).
"""

from django.contrib.auth import views as auth_views
from django.urls import include, path

from apps.core import views as core_views

urlpatterns = [
    path("healthz", core_views.healthz, name="healthz"),
    path(
        "connexion/",
        auth_views.LoginView.as_view(template_name="registration/login.html"),
        name="login",
    ),
    path("deconnexion/", auth_views.LogoutView.as_view(), name="logout"),
    path("parametres/", include("apps.referentiel.urls")),
    path("comptes/", include("apps.accounts.urls")),
    path("", include("apps.remplacements.urls")),
    path("", include("apps.core.urls")),
]
