"""Vues du socle : sonde de santé et page d'accueil."""

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render


def healthz(request: HttpRequest) -> JsonResponse:
    """Sonde de vivacité pour Docker / le proxy (ne touche pas la base de données)."""
    return JsonResponse({"status": "ok"})


def accueil(request: HttpRequest) -> HttpResponse:
    """Page d'accueil provisoire : confirme l'identité et le rôle de l'utilisateur."""
    return render(request, "core/accueil.html")
