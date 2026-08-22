"""Vues du socle : sonde de santé et page d'accueil."""

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render

from apps.referentiel.models import Service


def healthz(request: HttpRequest) -> JsonResponse:
    """Sonde de vivacité pour Docker / le proxy (ne touche pas la base de données)."""
    return JsonResponse({"status": "ok"})


def accueil(request: HttpRequest) -> HttpResponse:
    """Accueil : panneaux d'actions + sélecteur de service (accès direct à ses demandes)."""
    contexte = {}
    if request.user.is_authenticated:
        contexte["services"] = Service.objects.filter(actif=True)
    return render(request, "core/accueil.html", contexte)
