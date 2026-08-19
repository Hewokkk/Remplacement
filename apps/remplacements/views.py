"""Écrans de saisie et de suivi des demandes + workflow (cahier des charges §4)."""

import datetime as dt
from typing import Any

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from apps.referentiel.models import Fonction, Horaire, MotifRemplacement, Service

from .forms import SaisieDemandeForm
from .models import Demande, StatutDemande, normaliser_cle
from .services import (
    enfiler_notification_soumission,
    journaliser,
    trouver_ou_creer_personne,
)


def _utilisateur(request: HttpRequest) -> Any:
    return request.user if request.user.is_authenticated else None


@login_required
def saisie(request: HttpRequest) -> HttpResponse:
    """Écran de saisie unique avec saisie par période (§4)."""
    if request.method == "POST":
        form = SaisieDemandeForm(request.POST)
        if form.is_valid():
            dates = form.dates_a_generer()
            donnees = form.cleaned_data
            utilisateur = _utilisateur(request)
            # Tout ou rien : la génération multi-jours est atomique (fini la perte
            # silencieuse de l'Access).
            with transaction.atomic():
                personne = trouver_ou_creer_personne(
                    donnees["nom_remplace"], donnees["prenom_remplace"]
                )
                for jour in dates:
                    demande = Demande.objects.create(
                        service=donnees["service"],
                        date_prestation=jour,
                        fonction=donnees["fonction"],
                        horaire=donnees["horaire"],
                        motif=donnees["motif"],
                        personne_remplacee=personne,
                        urgent=donnees["urgent"],
                        commentaires=donnees["commentaires"],
                        cree_par=utilisateur,
                        modifie_par=utilisateur,
                    )
                    journaliser(demande, utilisateur, "création", "", "Brouillon créé")
            messages.success(
                request,
                f"{len(dates)} demande(s) créée(s) en brouillon pour le service "
                f"{donnees['service'].code}.",
            )
            return redirect("remplacements:demandes")
    else:
        form = SaisieDemandeForm()
    return render(request, "remplacements/saisie.html", {"form": form})


@login_required
def demandes_liste(request: HttpRequest) -> HttpResponse:
    """Liste des demandes non supprimées (base du pilotage, enrichie en Phase 4)."""
    demandes = (
        Demande.objects.filter(supprime_le__isnull=True)
        .select_related("service", "horaire", "motif", "personne_remplacee")
        .order_by("-cree_le")
    )
    return render(request, "remplacements/demandes.html", {"demandes": demandes})


def _soumettre(demande: Demande, request: HttpRequest) -> bool:
    """Passe une demande BROUILLON → SOUMISE (transaction + journal + notification)."""
    if not demande.peut_passer_a(StatutDemande.SOUMISE):
        return False
    utilisateur = _utilisateur(request)
    with transaction.atomic():
        ancien = demande.statut
        demande.changer_statut(StatutDemande.SOUMISE)
        demande.modifie_par = utilisateur
        demande.save(update_fields=["statut", "modifie_par", "modifie_le"])
        journaliser(demande, utilisateur, "statut", ancien, demande.statut)
        enfiler_notification_soumission(demande)
    return True


@login_required
@require_POST
def soumettre(request: HttpRequest, pk: int) -> HttpResponse:
    demande = get_object_or_404(Demande, pk=pk, supprime_le__isnull=True)
    try:
        ok = _soumettre(demande, request)
    except ValidationError:
        ok = False
    return render(
        request,
        "remplacements/_demande_ligne.html",
        {"demande": demande, "erreur": "" if ok else "Transition impossible."},
    )


@login_required
@require_POST
def soumettre_tout(request: HttpRequest) -> HttpResponse:
    """Soumet tous les brouillons (l'agent soumet ses demandes, §4.2)."""
    brouillons = Demande.objects.filter(statut=StatutDemande.BROUILLON, supprime_le__isnull=True)
    nombre = 0
    for demande in brouillons:
        if _soumettre(demande, request):
            nombre += 1
    messages.success(request, f"{nombre} demande(s) soumise(s).")
    return redirect("remplacements:demandes")


# ---------------------------------------------------------------------------
#  Pilotage (équivalent Access `FRemplacementsBis`, §4.4 / §7)
# ---------------------------------------------------------------------------

MOIS_FR = [
    "",
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
]

# Colonnes triables : chaque clé pointe vers un champ réellement indexé (fini le
# `LIKE "*…*"` de l'Access qui interdisait tout index — cahier §7).
TRIS = {
    "date": "date_prestation",
    "service": "service__code",
    "statut": "statut",
}


def _premier_du_mois(valeur: str | None) -> dt.date:
    """Interprète un paramètre `AAAA-MM` ; à défaut, le mois courant."""
    if valeur:
        try:
            annee, mois = valeur.split("-")
            return dt.date(int(annee), int(mois), 1)
        except (ValueError, TypeError):
            pass
    return dt.date.today().replace(day=1)


def _mois_suivant(premier: dt.date) -> dt.date:
    if premier.month == 12:
        return premier.replace(year=premier.year + 1, month=1)
    return premier.replace(month=premier.month + 1)


@login_required
def pilotage(request: HttpRequest) -> HttpResponse:
    """Grille dense filtrable/triable côté serveur, navigable mois par mois.

    Rendu complet en accès direct, fragment `#pilotage-corps` en requête HTMX
    (navigation, filtres et tri sans rechargement de page).
    """
    p = request.GET

    # --- Fenêtre mensuelle -------------------------------------------------
    premier = _premier_du_mois(p.get("mois"))
    suivant = _mois_suivant(premier)
    dernier = suivant - dt.timedelta(days=1)
    precedent = (premier - dt.timedelta(days=1)).replace(day=1)

    qs = Demande.objects.filter(
        supprime_le__isnull=True,
        date_prestation__gte=premier,
        date_prestation__lte=dernier,
    ).select_related("service", "fonction", "horaire", "motif", "personne_remplacee", "remplacant")

    # --- Filtres par colonne (WHERE indexés) -------------------------------
    filtres: dict[str, str] = {}
    for champ, colonne in (
        ("service", "service_id"),
        ("fonction", "fonction_id"),
        ("horaire", "horaire_id"),
        ("motif", "motif_id"),
        ("statut", "statut"),
    ):
        val = p.get(champ, "").strip()
        if val:
            qs = qs.filter(**{colonne: val})
            filtres[champ] = val

    urgent = p.get("urgent", "").strip()
    if urgent in {"0", "1"}:
        qs = qs.filter(urgent=(urgent == "1"))
        filtres["urgent"] = urgent

    # Recherche par nom : on normalise et on attaque en `startswith` la clé
    # indexée `cle_normalisee` — indexable, contrairement au `*…*` de l'Access.
    q = p.get("q", "").strip()
    if q:
        cle = normaliser_cle(q, "")
        qs = qs.filter(
            Q(personne_remplacee__cle_normalisee__startswith=cle)
            | Q(remplacant__cle_normalisee__startswith=cle)
        )
        filtres["q"] = q

    # --- Tri serveur (liste blanche) ---------------------------------------
    tri = p.get("tri", "date")
    if tri not in TRIS:
        tri = "date"
    sens = p.get("sens", "asc")
    if sens not in {"asc", "desc"}:
        sens = "asc"
    prefixe = "-" if sens == "desc" else ""
    qs = qs.order_by(f"{prefixe}{TRIS[tri]}", "service__code", "id")

    demandes = list(qs)

    # --- Liens (état complet encodé dans l'URL de chaque lien) --------------
    etat = {**filtres, "tri": tri, "sens": sens}
    lien_precedent = "?" + urlencode({**etat, "mois": f"{precedent:%Y-%m}"})
    lien_suivant = "?" + urlencode({**etat, "mois": f"{suivant:%Y-%m}"})

    entetes = []
    for cle, libelle in (("date", "Date"), ("service", "Service"), ("statut", "Statut")):
        actif = cle == tri
        # Un clic sur la colonne déjà triée ascendante bascule en descendant.
        nouveau_sens = "desc" if (actif and sens == "asc") else "asc"
        lien = "?" + urlencode(
            {**filtres, "mois": f"{premier:%Y-%m}", "tri": cle, "sens": nouveau_sens}
        )
        entetes.append(
            {
                "cle": cle,
                "libelle": libelle,
                "lien": lien,
                "actif": actif,
                "sens": sens if actif else "",
            }
        )

    contexte = {
        "demandes": demandes,
        "total": len(demandes),
        "mois_label": f"{MOIS_FR[premier.month].capitalize()} {premier.year}",
        "mois_valeur": f"{premier:%Y-%m}",
        "lien_precedent": lien_precedent,
        "lien_suivant": lien_suivant,
        "entetes": entetes,
        "tri": tri,
        "sens": sens,
        # Valeurs actives des filtres (pour ré-afficher la barre)
        "f": filtres,
        # Options des listes déroulantes (seulement les référentiels actifs)
        "services": Service.objects.filter(actif=True),
        "fonctions": Fonction.objects.filter(actif=True),
        "horaires": Horaire.objects.filter(actif=True),
        "motifs": MotifRemplacement.objects.filter(actif=True),
        "statuts": StatutDemande.choices,
    }

    gabarit = (
        "remplacements/_pilotage_corps.html"
        if request.headers.get("HX-Request")
        else "remplacements/pilotage.html"
    )
    return render(request, gabarit, contexte)
