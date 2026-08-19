"""Écrans de paramétrage façon Access (fenêtres « Liste des… »), en HTMX.

Vues génériques pilotées par `fenetres.REGISTRE`. Réservées aux administrateurs
(seuls habilités à éditer les paramètres). Chaque fenêtre reproduit le
comportement des listes de l'Access : grille éditable en ligne, corbeille par
ligne, boutons « Nouveau » / « Fermer ».
"""

from django.contrib.auth.decorators import user_passes_test
from django.core.exceptions import ValidationError
from django.db.models import ProtectedError
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .fenetres import REGISTRE, Fenetre, fenetres_ordonnees
from .models import DestinataireFonctionnel

admin_requis = user_passes_test(lambda u: u.is_authenticated and u.is_staff)


def _tuile(label: str, icone: str, url: str | None) -> dict[str, str | None]:
    """Une tuile du menu Paramétrages. `url=None` = fonctionnalité à venir."""
    return {"label": label, "icone": icone, "url": url}


def _config(slug: str) -> Fenetre:
    cfg = REGISTRE.get(slug)
    if cfg is None:
        raise Http404(f"Référentiel inconnu : {slug}")
    return cfg


def _rendre_ligne(
    request: HttpRequest,
    cfg: Fenetre,
    objet: object | None,
    *,
    nouveau: bool = False,
    enregistre: bool = False,
    erreur: str = "",
) -> HttpResponse:
    return render(
        request,
        "referentiel/_ligne.html",
        {
            "cfg": cfg,
            "objet": objet,
            "nouveau": nouveau,
            "enregistre": enregistre,
            "erreur": erreur,
        },
    )


def _premier_message(exc: ValidationError) -> str:
    messages = exc.messages
    return messages[0] if messages else "Valeur invalide."


@admin_requis
def index(request: HttpRequest) -> HttpResponse:
    """Menu des fenêtres de paramétrage (équivalent de l'écran « Paramétrages »).

    Organisé en tuiles à icônes, groupées comme l'écran Access d'origine. Les
    tuiles sans URL sont des fonctionnalités à venir (phases ultérieures).
    """
    par_groupe: dict[str, list[dict[str, str | None]]] = {}
    for f in fenetres_ordonnees():
        par_groupe.setdefault(f.groupe, []).append(
            _tuile(f.label, f.icone, reverse("referentiel:liste", args=[f.slug]))
        )
    # Les « Mails » (destinataires fonctionnels) ont un écran dédié.
    par_groupe.setdefault("Services", []).append(
        _tuile("Mails", "✉️", reverse("referentiel:mails"))
    )

    groupes = [
        {"titre": "Services", "tuiles": par_groupe.get("Services", [])},
        {"titre": "Listes déroulantes", "tuiles": par_groupe.get("Listes déroulantes", [])},
        {"titre": "Statistiques", "tuiles": [_tuile("Statistiques", "📊", None)]},  # Phase 9
        {"titre": "Export Excel", "tuiles": [_tuile("Export Excel", "📗", None)]},  # Phase 6
    ]
    return render(request, "referentiel/index.html", {"groupes": groupes})


@admin_requis
def liste(request: HttpRequest, slug: str) -> HttpResponse:
    cfg = _config(slug)
    objets = cfg.model._default_manager.all()
    return render(request, "referentiel/fenetre.html", {"cfg": cfg, "objets": objets})


@admin_requis
def ligne_nouvelle(request: HttpRequest, slug: str) -> HttpResponse:
    return _rendre_ligne(request, _config(slug), None, nouveau=True)


@admin_requis
@require_POST
def creer(request: HttpRequest, slug: str) -> HttpResponse:
    cfg = _config(slug)
    valeurs = {col.nom: request.POST.get(col.nom, "").strip() for col in cfg.colonnes}
    manque = any(not valeurs[col.nom] for col in cfg.colonnes if col.obligatoire)

    if cfg.avec_code:
        code = request.POST.get(cfg.code_field, "").strip()
        if not code or manque:
            return _rendre_ligne(
                request, cfg, None, nouveau=True, erreur="Champs obligatoires manquants."
            )
        if cfg.model._default_manager.filter(**{cfg.code_field: code}).exists():
            return _rendre_ligne(
                request, cfg, None, nouveau=True, erreur=f"Le code « {code} » existe déjà."
            )
        objet = cfg.model(**{cfg.code_field: code}, **valeurs)
    else:
        if manque:
            return _rendre_ligne(
                request, cfg, None, nouveau=True, erreur="Champs obligatoires manquants."
            )
        objet = cfg.model(**valeurs)

    try:
        objet.full_clean()
        objet.save()
    except ValidationError as exc:
        return _rendre_ligne(request, cfg, None, nouveau=True, erreur=_premier_message(exc))
    return _rendre_ligne(request, cfg, objet, enregistre=True)


@admin_requis
@require_POST
def modifier(request: HttpRequest, slug: str, pk: str) -> HttpResponse:
    cfg = _config(slug)
    objet = get_object_or_404(cfg.model, pk=pk)
    for col in cfg.colonnes:
        setattr(objet, col.nom, request.POST.get(col.nom, "").strip())
    if any(not request.POST.get(col.nom, "").strip() for col in cfg.colonnes if col.obligatoire):
        return _rendre_ligne(request, cfg, objet, erreur="Champs obligatoires manquants.")
    try:
        objet.full_clean()
        objet.save()
    except ValidationError as exc:
        return _rendre_ligne(request, cfg, objet, erreur=_premier_message(exc))
    return _rendre_ligne(request, cfg, objet, enregistre=True)


@admin_requis
@require_POST
def supprimer(request: HttpRequest, slug: str, pk: str) -> HttpResponse:
    cfg = _config(slug)
    objet = get_object_or_404(cfg.model, pk=pk)
    try:
        objet.delete()
    except ProtectedError:
        # Valeur référencée par de l'historique : on ne supprime jamais, on désactive.
        if hasattr(objet, "actif"):
            objet.actif = False
            objet.save(update_fields=["actif"])
        return _rendre_ligne(
            request, cfg, objet, erreur="Utilisé par des demandes : désactivé plutôt que supprimé."
        )
    return HttpResponse("")  # ligne retirée du tableau


# ---------------------------------------------------------------------------
#  Écran « Mails » : destinataires fonctionnels (GP / RH / Paie), lignes fixes.
# ---------------------------------------------------------------------------


@admin_requis
def mails_liste(request: HttpRequest) -> HttpResponse:
    destinataires = DestinataireFonctionnel.objects.all()
    return render(request, "referentiel/mails.html", {"destinataires": destinataires})


@admin_requis
@require_POST
def mail_modifier(request: HttpRequest, role: str) -> HttpResponse:
    dest = get_object_or_404(DestinataireFonctionnel, pk=role)
    dest.email = request.POST.get("email", "").strip()
    dest.nom = request.POST.get("nom", "").strip()
    dest.prenom = request.POST.get("prenom", "").strip()
    try:
        dest.full_clean()
        dest.save()
    except ValidationError as exc:
        return render(
            request, "referentiel/_mail_ligne.html", {"dest": dest, "erreur": _premier_message(exc)}
        )
    return render(request, "referentiel/_mail_ligne.html", {"dest": dest, "enregistre": True})
