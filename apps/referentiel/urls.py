from django.urls import path

from . import views

app_name = "referentiel"

urlpatterns = [
    path("", views.index, name="index"),
    path("mails/", views.mails_liste, name="mails"),
    path("mails/<str:role>/modifier/", views.mail_modifier, name="mail_modifier"),
    path("<slug:slug>/", views.liste, name="liste"),
    path("<slug:slug>/nouveau/", views.ligne_nouvelle, name="ligne_nouvelle"),
    path("<slug:slug>/creer/", views.creer, name="creer"),
    path("<slug:slug>/<str:pk>/modifier/", views.modifier, name="modifier"),
    path("<slug:slug>/<str:pk>/supprimer/", views.supprimer, name="supprimer"),
]
