"""Écran de gestion des comptes, intégré aux Paramètres (remplace l'admin Django).

Liste / création / édition en ligne des utilisateurs : login, nom, prénom, rôle
(Utilisateur / Administrateur), actif. Le rôle pilote les droits comme à la
connexion SSO (voir `backends.configure_user`) : ADMIN ⇒ is_staff & is_superuser.
L'authentification réelle passe par SSO/REMOTE_USER — les comptes créés ici
n'ont pas de mot de passe local (`set_unusable_password`).
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import user_passes_test
from django.core.exceptions import ValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from .models import RoleAppli

Utilisateur = get_user_model()

admin_requis = user_passes_test(lambda u: u.is_authenticated and u.is_staff)


def _appliquer_role(user: Any, role: str) -> None:
    """Aligne les droits Django sur le rôle applicatif (même règle qu'à la connexion)."""
    user.role_appli = role
    est_admin = role == RoleAppli.ADMIN
    user.is_staff = est_admin
    user.is_superuser = est_admin


def _rendre_ligne(
    request: HttpRequest,
    user: Any | None = None,
    *,
    nouveau: bool = False,
    enregistre: bool = False,
    erreur: str = "",
) -> HttpResponse:
    return render(
        request,
        "accounts/_utilisateur_ligne.html",
        {
            "u": user,
            "roles": RoleAppli.choices,
            "nouveau": nouveau,
            "enregistre": enregistre,
            "erreur": erreur,
        },
    )


def _role_valide(valeur: str, defaut: str) -> str:
    return valeur if valeur in RoleAppli.values else defaut


@admin_requis
def utilisateurs_liste(request: HttpRequest) -> HttpResponse:
    return render(
        request,
        "accounts/utilisateurs.html",
        {"utilisateurs": Utilisateur.objects.order_by("username"), "roles": RoleAppli.choices},
    )


@admin_requis
def utilisateur_nouveau(request: HttpRequest) -> HttpResponse:
    return _rendre_ligne(request, None, nouveau=True)


@admin_requis
@require_POST
def utilisateur_creer(request: HttpRequest) -> HttpResponse:
    username = request.POST.get("username", "").strip()
    if not username:
        return _rendre_ligne(request, None, nouveau=True, erreur="Le login est obligatoire.")
    if Utilisateur.objects.filter(username__iexact=username).exists():
        return _rendre_ligne(
            request, None, nouveau=True, erreur=f"Le login « {username} » existe déjà."
        )

    mot_de_passe = request.POST.get("password", "")
    if not mot_de_passe:
        return _rendre_ligne(request, None, nouveau=True, erreur="Le mot de passe est obligatoire.")

    user = Utilisateur(
        username=username,
        last_name=request.POST.get("last_name", "").strip(),
        first_name=request.POST.get("first_name", "").strip(),
        is_active="is_active" in request.POST,
    )
    _appliquer_role(user, _role_valide(request.POST.get("role_appli", ""), RoleAppli.USER))
    user.set_password(mot_de_passe)
    try:
        # `password` exclu de full_clean : il est déjà haché par set_password.
        user.full_clean(exclude=["password"])
    except ValidationError as exc:
        return _rendre_ligne(request, None, nouveau=True, erreur=exc.messages[0])
    user.save()
    return _rendre_ligne(request, user, enregistre=True)


@admin_requis
@require_POST
def utilisateur_modifier(request: HttpRequest, pk: int) -> HttpResponse:
    user = get_object_or_404(Utilisateur, pk=pk)
    username = request.POST.get("username", "").strip()
    if not username:
        return _rendre_ligne(request, user, erreur="Le login est obligatoire.")
    if (
        username.lower() != user.username.lower()
        and Utilisateur.objects.filter(username__iexact=username).exclude(pk=user.pk).exists()
    ):
        return _rendre_ligne(request, user, erreur=f"Le login « {username} » existe déjà.")

    role = _role_valide(request.POST.get("role_appli", ""), user.role_appli)
    is_active = "is_active" in request.POST

    # Garde-fou anti-verrouillage : on ne se retire pas à soi-même l'accès admin.
    if user.pk == request.user.pk and (role != RoleAppli.ADMIN or not is_active):
        return _rendre_ligne(
            request, user, erreur="Vous ne pouvez pas retirer votre propre accès administrateur."
        )

    user.username = username
    user.last_name = request.POST.get("last_name", "").strip()
    user.first_name = request.POST.get("first_name", "").strip()
    user.is_active = is_active
    _appliquer_role(user, role)
    # Mot de passe : renseigné = réinitialisation ; vide = inchangé.
    mot_de_passe = request.POST.get("password", "")
    if mot_de_passe:
        user.set_password(mot_de_passe)
    try:
        user.full_clean(exclude=["password"])
    except ValidationError as exc:
        return _rendre_ligne(request, user, erreur=exc.messages[0])
    user.save()
    return _rendre_ligne(request, user, enregistre=True)
