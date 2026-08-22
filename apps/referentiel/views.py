"""Écrans de paramétrage façon Access (fenêtres « Liste des… »), en HTMX.

Vues génériques pilotées par `fenetres.REGISTRE`. Réservées aux administrateurs
(seuls habilités à éditer les paramètres). Chaque fenêtre reproduit le
comportement des listes de l'Access : grille éditable en ligne, corbeille par
ligne, boutons « Nouveau » / « Fermer ».
"""

from django.contrib.auth.decorators import user_passes_test
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Model, ProtectedError
from django.http import Http404, HttpRequest, HttpResponse, QueryDict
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


def _valeurs_colonnes(cfg: Fenetre, post: QueryDict) -> dict[str, object]:
    """Lit les colonnes depuis le POST. Case à cocher = présente si cochée."""
    valeurs: dict[str, object] = {}
    for col in cfg.colonnes:
        if col.est_booleen:
            valeurs[col.nom] = col.nom in post
        else:
            valeurs[col.nom] = post.get(col.nom, "").strip()
    return valeurs


def _manque_obligatoire(cfg: Fenetre, valeurs: dict[str, object]) -> bool:
    """Un champ texte obligatoire est vide (les cases à cocher ne sont jamais « manquantes »)."""
    return any(
        not valeurs[col.nom] for col in cfg.colonnes if col.obligatoire and not col.est_booleen
    )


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
        {
            "titre": "Comptes",
            "tuiles": [_tuile("Utilisateurs", "👥", reverse("comptes:utilisateurs"))],
        },
        {
            "titre": "Statistiques",
            "tuiles": [_tuile("Statistiques", "📊", reverse("remplacements:statistiques"))],
        },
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
    valeurs = _valeurs_colonnes(cfg, request.POST)
    manque = _manque_obligatoire(cfg, valeurs)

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

    # Colonnes éditables (texte ou case à cocher).
    valeurs = _valeurs_colonnes(cfg, request.POST)
    for col in cfg.colonnes:
        setattr(objet, col.nom, valeurs[col.nom])
    if _manque_obligatoire(cfg, valeurs):
        return _rendre_ligne(request, cfg, objet, erreur="Champs obligatoires manquants.")

    # L'identifiant (code) est lui aussi éditable : on corrige une faute de frappe
    # en ligne, sans être obligé de supprimer puis recréer la ligne. Absent du POST
    # = inchangé (rétrocompatibilité).
    if cfg.avec_code and cfg.code_field in request.POST:
        nouveau_code = request.POST[cfg.code_field].strip()
        if not nouveau_code:
            label = cfg.code_label or "Code"
            return _rendre_ligne(request, cfg, objet, erreur=f"{label} obligatoire.")
        if nouveau_code != getattr(objet, cfg.code_field):
            return _renommer(request, cfg, objet, nouveau_code)

    try:
        objet.full_clean()
        objet.save()
    except ValidationError as exc:
        return _rendre_ligne(request, cfg, objet, erreur=_premier_message(exc))
    return _rendre_ligne(request, cfg, objet, enregistre=True)


def _renommer(request: HttpRequest, cfg: Fenetre, objet: Model, nouveau_code: str) -> HttpResponse:
    """Renomme l'identifiant d'une ligne existante.

    Deux cas selon le modèle :
    - identifiant = champ unique ordinaire (ex. Service.code, pas la PK) → simple
      mise à jour du champ ;
    - identifiant = clé primaire (ex. Horaire, Motif — le code sert de PK et de
      référence aux demandes) → renommer une PK revient à recréer la ligne. On
      l'autorise tant qu'elle n'est pas encore référencée par une demande
      (typiquement : on corrige une saisie qu'on vient de créer). Si elle l'est,
      le renommage est bloqué (PROTECT) avec un message clair.
    """
    if cfg.model._default_manager.filter(**{cfg.code_field: nouveau_code}).exists():
        return _rendre_ligne(request, cfg, objet, erreur=f"Le code « {nouveau_code} » existe déjà.")

    identifiant_est_pk = cfg.model._meta.pk.name == cfg.code_field
    if not identifiant_est_pk:
        setattr(objet, cfg.code_field, nouveau_code)
        try:
            objet.full_clean()
            objet.save()
        except ValidationError as exc:
            return _rendre_ligne(request, cfg, objet, erreur=_premier_message(exc))
        return _rendre_ligne(request, cfg, objet, enregistre=True)

    # Renommage d'une clé primaire = recréation + suppression de l'ancienne.
    ancien_code = objet.pk
    nouveau = cfg.model()
    for champ in cfg.model._meta.fields:
        setattr(nouveau, champ.name, getattr(objet, champ.name))
    setattr(nouveau, cfg.code_field, nouveau_code)
    try:
        with transaction.atomic():
            nouveau.full_clean()
            nouveau.save(force_insert=True)
            cfg.model._default_manager.filter(pk=ancien_code).delete()  # PROTECT si référencé
    except ValidationError as exc:
        return _rendre_ligne(request, cfg, objet, erreur=_premier_message(exc))
    except ProtectedError:
        return _rendre_ligne(
            request,
            cfg,
            objet,
            erreur="Code utilisé par des demandes : renommage impossible ici.",
        )
    return _rendre_ligne(request, cfg, nouveau, enregistre=True)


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
