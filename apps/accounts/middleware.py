"""Middleware d'authentification de développement (cahier des charges §6).

En production, Apache (`mod_auth_gssapi`) valide le ticket Kerberos et transmet
l'identité via l'en-tête HTTP `REMOTE_USER`. En développement, on n'a ni Apache
ni KDC : ce middleware injecte un `REMOTE_USER` simulé quand `DEV_AUTH` est actif,
juste avant `RemoteUserMiddleware`. Il est totalement inerte en production.
"""

from collections.abc import Callable

from django.conf import settings
from django.http import HttpRequest, HttpResponse

# Clé d'en-tête telle que Django la lit (RemoteUserMiddleware.header).
REMOTE_USER_META_KEY = "REMOTE_USER"


class DevAuthMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if getattr(settings, "DEV_AUTH", False) and not request.META.get(REMOTE_USER_META_KEY):
            request.META[REMOTE_USER_META_KEY] = settings.DEV_AUTH_USER
        return self.get_response(request)
