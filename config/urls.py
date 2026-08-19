"""Routage racine du projet."""

from django.contrib import admin
from django.urls import include, path

from apps.core import views as core_views

# Console d'administration = admin Django personnalisé (§2, §7).
admin.site.site_header = "Gestion des Remplacements — Administration"
admin.site.site_title = "Remplacements"
admin.site.index_title = "Console d'administration"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("healthz", core_views.healthz, name="healthz"),
    path("parametres/", include("apps.referentiel.urls")),
    path("", include("apps.remplacements.urls")),
    path("", include("apps.core.urls")),
]
