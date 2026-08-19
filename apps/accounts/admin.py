"""Console d'administration des comptes (cahier des charges §2, §7)."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Utilisateur


@admin.register(Utilisateur)
class UtilisateurAdmin(UserAdmin):
    list_display = ("username", "first_name", "last_name", "role_appli", "is_active", "is_staff")
    list_filter = ("role_appli", "is_active", "is_staff", "is_superuser")
    search_fields = ("username", "first_name", "last_name", "email")

    # On ajoute le rôle applicatif aux écrans standard de l'admin utilisateur.
    # (concaténation avec les fieldsets hérités ; le dict littéral n'est pas vu
    # comme le TypedDict interne de django-stubs, d'où l'ignore ciblé.)
    fieldsets = UserAdmin.fieldsets + (  # type: ignore[operator]
        ("Application", {"fields": ("role_appli",)}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (("Application", {"fields": ("role_appli",)}),)
