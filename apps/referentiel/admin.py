"""Console d'administration des paramètres (repli technique).

Le paramétrage courant se fait via les fenêtres façon Access (voir views.py) ;
l'admin Django reste un repli technique. La répartition analytique normalisée
est laissée en dormance (§3.2) : aucun écran, on édite la chaîne brute
« Compta analytique » du service.
"""

from django.contrib import admin

from .models import (
    DestinataireFonctionnel,
    Fonction,
    Horaire,
    MotifAnnulation,
    MotifRemplacement,
    Service,
    TypeContrat,
)


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("code", "libelle", "code_analytique", "mail_responsable", "actif")
    list_filter = ("actif",)
    search_fields = ("code", "libelle")
    fieldsets = (
        (None, {"fields": ("code", "libelle", "actif")}),
        ("Mails fonctionnels", {"fields": ("mail_responsable", "mail_backup_1", "mail_backup_2")}),
        ("Compta analytique", {"fields": ("code_analytique",)}),
    )


@admin.register(Horaire)
class HoraireAdmin(admin.ModelAdmin):
    list_display = ("code", "libelle", "duree_heures", "franchit_minuit", "actif")
    list_filter = ("franchit_minuit", "actif")
    search_fields = ("code", "libelle")


@admin.register(MotifRemplacement)
class MotifRemplacementAdmin(admin.ModelAdmin):
    list_display = ("code", "libelle", "est_structurel", "actif")
    list_filter = ("est_structurel", "actif")
    search_fields = ("code", "libelle")


@admin.register(Fonction)
class FonctionAdmin(admin.ModelAdmin):
    list_display = ("code", "libelle", "actif")
    list_filter = ("actif",)
    search_fields = ("code", "libelle")


@admin.register(TypeContrat)
class TypeContratAdmin(admin.ModelAdmin):
    list_display = ("libelle", "actif")
    list_filter = ("actif",)
    search_fields = ("libelle",)


@admin.register(MotifAnnulation)
class MotifAnnulationAdmin(admin.ModelAdmin):
    list_display = ("code", "libelle", "notifie_planning_rh", "notifie_service", "actif")
    list_filter = ("notifie_planning_rh", "notifie_service", "actif")
    search_fields = ("code", "libelle")


@admin.register(DestinataireFonctionnel)
class DestinataireFonctionnelAdmin(admin.ModelAdmin):
    list_display = ("get_role_display", "email", "nom", "prenom")
