from django.urls import path

from . import views

app_name = "remplacements"

urlpatterns = [
    path("saisie/", views.saisie, name="saisie"),
    path("pilotage/", views.pilotage, name="pilotage"),
    path("demandes/", views.demandes_liste, name="demandes"),
    path("demandes/soumettre-tout/", views.soumettre_tout, name="soumettre_tout"),
    path("demandes/<int:pk>/soumettre/", views.soumettre, name="soumettre"),
]
