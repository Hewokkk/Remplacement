from django.urls import path

from . import views

app_name = "remplacements"

urlpatterns = [
    path("saisie/", views.saisie, name="saisie"),
    path("pilotage/", views.pilotage, name="pilotage"),
    path("pilotage/export-paie.xls", views.exporter_paie, name="exporter_paie"),
    path("statistiques/", views.statistiques, name="statistiques"),
    path("demandes/", views.demandes_liste, name="demandes"),
    path("demandes/soumettre-tout/", views.soumettre_tout, name="soumettre_tout"),
    path("demandes/<int:pk>/soumettre/", views.soumettre, name="soumettre"),
    path("demandes/<int:pk>/traiter/", views.traiter, name="traiter"),
    path("demandes/<int:pk>/statut/", views.changer_statut, name="changer_statut"),
    path("demandes/<int:pk>/annuler/", views.annuler, name="annuler"),
]
