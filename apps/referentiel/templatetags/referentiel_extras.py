"""Filtres utilitaires pour les fenêtres de paramétrage génériques."""

from django import template

register = template.Library()


@register.filter
def attr(obj: object, nom: str) -> object:
    """Renvoie la valeur d'un champ dont le nom est déterminé dynamiquement."""
    valeur = getattr(obj, nom, "")
    return "" if valeur is None else valeur
