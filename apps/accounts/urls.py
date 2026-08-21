from django.urls import path

from . import views

app_name = "comptes"

urlpatterns = [
    path("", views.utilisateurs_liste, name="utilisateurs"),
    path("nouveau/", views.utilisateur_nouveau, name="nouveau"),
    path("creer/", views.utilisateur_creer, name="creer"),
    path("<int:pk>/modifier/", views.utilisateur_modifier, name="modifier"),
]
