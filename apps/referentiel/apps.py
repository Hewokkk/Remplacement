from django.apps import AppConfig


class ReferentielConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.referentiel"
    label = "referentiel"
    # Regroupe, dans la console d'administration, l'écran « Paramétrages » de l'Access.
    verbose_name = "Paramètres"
