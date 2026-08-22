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

from .export_paie import NOM_FICHIER, generer_classeur
from .forms import AnnulationForm, SaisieDemandeForm, TraitementDemandeForm
from .models import Demande, StatutDemande, normaliser_cle
from .services import (
    STATUTS_TRAITABLES,
    annuler_demande,
    appliquer_transition,
    enfiler_notification_soumission,
    enregistrer_affectation,
    journaliser,
    trouver_ou_creer_personne,
)
from .statistiques import calculer_statistiques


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
    """Liste des demandes non supprimées, filtrable par service (« page du service »)."""
    demandes = (
        Demande.objects.filter(supprime_le__isnull=True)
        .select_related("service", "horaire", "motif", "personne_remplacee")
        .order_by("-cree_le")
    )
    service_id = request.GET.get("service", "").strip()
    service_courant = None
    if service_id:
        demandes = demandes.filter(service_id=service_id)
        service_courant = Service.objects.filter(pk=service_id).first()
    return render(
        request,
        "remplacements/demandes.html",
        {
            "demandes": demandes,
            "services": Service.objects.filter(actif=True),
            "service_courant": service_courant,
            "service_id": service_id,
        },
    )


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
#  Traitement / affectation par la gestionnaire de planning (§4.3)
# ---------------------------------------------------------------------------

# Transitions déclenchables par un bouton du traitement. ANNULEE est exclue :
# elle passe par `annuler` car elle exige un motif (contrainte de cohérence).
TRANSITIONS_TRAITEMENT = {
    StatutDemande.TRANSMISE,
    StatutDemande.AFFECTEE,
    StatutDemande.CLOTUREE,
}


def _initial_traitement(demande: Demande) -> dict[str, Any]:
    """Pré-remplit le formulaire d'affectation à partir de la demande."""
    remplacant = demande.remplacant
    return {
        "nom_remplacant": remplacant.nom if remplacant else "",
        "prenom_remplacant": remplacant.prenom if remplacant else "",
        "type_contrat": demande.type_contrat_id,
        "saisie_planning": demande.saisie_planning,
        "etat_contrat": demande.etat_contrat,
        "statut_dossier": demande.statut_dossier,
        "statut_paie": demande.statut_paie,
        "commentaires": demande.commentaires,
    }


@login_required
def traiter(request: HttpRequest, pk: int) -> HttpResponse:
    """Écran de traitement d'une demande : affectation + actions de workflow (§4.3)."""
    demande = get_object_or_404(Demande, pk=pk, supprime_le__isnull=True)
    modifiable = demande.statut in STATUTS_TRAITABLES

    if request.method == "POST":
        if not modifiable:
            messages.error(request, "Cette demande n'est plus modifiable.")
            return redirect("remplacements:traiter", pk=demande.pk)
        form = TraitementDemandeForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                modifies = enregistrer_affectation(
                    demande, form.cleaned_data, _utilisateur(request)
                )
            if modifies:
                messages.success(request, "Affectation enregistrée.")
            else:
                messages.info(request, "Aucune modification.")
            return redirect("remplacements:traiter", pk=demande.pk)
    else:
        form = TraitementDemandeForm(initial=_initial_traitement(demande))

    return render(
        request,
        "remplacements/traitement.html",
        {
            "demande": demande,
            "form": form,
            "annulation_form": AnnulationForm(),
            "modifiable": modifiable,
            # Boutons de workflow proposés (intersection règles métier ∩ écran).
            "transitions": demande.transitions_possibles() & TRANSITIONS_TRAITEMENT,
            "peut_annuler": StatutDemande.ANNULEE in demande.transitions_possibles(),
        },
    )


@login_required
@require_POST
def changer_statut(request: HttpRequest, pk: int) -> HttpResponse:
    """Fait avancer une demande dans le workflow (TRANSMISE / AFFECTEE / CLÔTURÉE)."""
    demande = get_object_or_404(Demande, pk=pk, supprime_le__isnull=True)
    cible = request.POST.get("statut", "")
    if cible not in TRANSITIONS_TRAITEMENT:
        messages.error(request, "Transition non autorisée.")
        return redirect("remplacements:traiter", pk=demande.pk)
    try:
        with transaction.atomic():
            appliquer_transition(demande, cible, _utilisateur(request))
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    else:
        messages.success(request, f"Demande {demande.get_statut_display().lower()}.")
    return redirect("remplacements:traiter", pk=demande.pk)


@login_required
@require_POST
def annuler(request: HttpRequest, pk: int) -> HttpResponse:
    """Annule une demande avec un motif obligatoire (§3.4)."""
    demande = get_object_or_404(Demande, pk=pk, supprime_le__isnull=True)
    form = AnnulationForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Motif d'annulation obligatoire.")
        return redirect("remplacements:traiter", pk=demande.pk)
    try:
        with transaction.atomic():
            annuler_demande(demande, form.cleaned_data["motif_annulation"], _utilisateur(request))
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    else:
        messages.success(request, "Demande annulée.")
    return redirect("remplacements:traiter", pk=demande.pk)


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


def _date_iso(valeur: str | None) -> dt.date | None:
    """Interprète un paramètre `AAAA-MM-JJ` ; None si absent ou invalide."""
    if not valeur:
        return None
    try:
        return dt.date.fromisoformat(valeur)
    except (ValueError, TypeError):
        return None


def _construire_qs_pilotage(p: Any) -> tuple[Any, dict[str, Any]]:
    """Construit la sélection du pilotage (fenêtre de dates + filtres par colonne).

    Partagé par l'écran de pilotage et l'export paie (§5) : garantit que
    l'export porte sur **exactement** la même sélection que ce qui est affiché,
    sur la même plage de dates. Ne trie pas (à la charge de l'appelant).
    """
    # --- Fenêtre mensuelle -------------------------------------------------
    premier = _premier_du_mois(p.get("mois"))
    suivant = _mois_suivant(premier)
    dernier = suivant - dt.timedelta(days=1)
    precedent = (premier - dt.timedelta(days=1)).replace(day=1)

    # Bornes de dates ajustables (§7) : quand l'une est fournie, elles priment
    # sur le mois. Une seule borne = fenêtre ouverte de ce côté. Sinon on affiche
    # le mois courant (navigation ← / →).
    debut = _date_iso(p.get("debut"))
    fin = _date_iso(p.get("fin"))
    bornes_actives = bool(debut or fin)
    if debut and fin and fin < debut:
        debut, fin = fin, debut
    if bornes_actives:
        date_min = debut or dt.date.min
        date_max = fin or dt.date.max
    else:
        date_min, date_max = premier, dernier
    # Rejoue dans les liens pour rester collant au tri/filtre (pas à la nav mensuelle).
    bornes: dict[str, str] = {}
    if debut:
        bornes["debut"] = f"{debut:%Y-%m-%d}"
    if fin:
        bornes["fin"] = f"{fin:%Y-%m-%d}"

    qs = Demande.objects.filter(
        supprime_le__isnull=True,
        date_prestation__gte=date_min,
        date_prestation__lte=date_max,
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

    meta = {
        "premier": premier,
        "precedent": precedent,
        "suivant": suivant,
        "dernier": dernier,
        "debut": debut,
        "fin": fin,
        "bornes": bornes,
        "bornes_actives": bornes_actives,
        "filtres": filtres,
    }
    return qs, meta


@login_required
def pilotage(request: HttpRequest) -> HttpResponse:
    """Grille dense filtrable/triable côté serveur, navigable mois par mois.

    Rendu complet en accès direct, fragment `#pilotage-corps` en requête HTMX
    (navigation, filtres et tri sans rechargement de page).
    """
    p = request.GET
    qs, meta = _construire_qs_pilotage(p)
    premier = meta["premier"]
    precedent = meta["precedent"]
    suivant = meta["suivant"]
    debut, fin = meta["debut"], meta["fin"]
    bornes = meta["bornes"]
    bornes_actives = meta["bornes_actives"]
    filtres = meta["filtres"]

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
    # La navigation mensuelle abandonne les bornes (retour en mode mois) ;
    # le tri et les filtres les conservent.
    etat = {**filtres, "tri": tri, "sens": sens}
    lien_precedent = "?" + urlencode({**etat, "mois": f"{precedent:%Y-%m}"})
    lien_suivant = "?" + urlencode({**etat, "mois": f"{suivant:%Y-%m}"})
    # Export paie : même fenêtre + mêmes filtres que l'affichage courant (§5).
    lien_export = "?" + urlencode({**filtres, **bornes, "mois": f"{premier:%Y-%m}"})

    entetes = []
    for cle, libelle in (("date", "Date"), ("service", "Service"), ("statut", "Statut")):
        actif = cle == tri
        # Un clic sur la colonne déjà triée ascendante bascule en descendant.
        nouveau_sens = "desc" if (actif and sens == "asc") else "asc"
        lien = "?" + urlencode(
            {**filtres, **bornes, "mois": f"{premier:%Y-%m}", "tri": cle, "sens": nouveau_sens}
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

    if debut and fin:
        mois_label = f"Du {debut:%d/%m/%Y} au {fin:%d/%m/%Y}"
    elif debut:
        mois_label = f"À partir du {debut:%d/%m/%Y}"
    elif fin:
        mois_label = f"Jusqu'au {fin:%d/%m/%Y}"
    else:
        mois_label = f"{MOIS_FR[premier.month].capitalize()} {premier.year}"

    contexte = {
        "demandes": demandes,
        "total": len(demandes),
        "mois_label": mois_label,
        "mois_valeur": f"{premier:%Y-%m}",
        "lien_precedent": lien_precedent,
        "lien_suivant": lien_suivant,
        "lien_export": lien_export,
        "entetes": entetes,
        "tri": tri,
        "sens": sens,
        # Bornes de dates ajustables (§7) : valeurs actives + état pour ré-afficher.
        "bornes_actives": bornes_actives,
        "date_debut": bornes.get("debut", ""),
        "date_fin": bornes.get("fin", ""),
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


@login_required
def exporter_paie(request: HttpRequest) -> HttpResponse:
    """Export paie `.xls` (§5) de la sélection courante du pilotage.

    Réutilise le constructeur de requête du pilotage : l'export porte sur la
    même plage de dates et les mêmes filtres que ce qui est affiché. Tri stable
    (date, service) indépendant du tri d'affichage, pour un export reproductible.
    """
    qs, _meta = _construire_qs_pilotage(request.GET)
    demandes = qs.select_related("type_contrat", "motif_annulation", "annule_par").order_by(
        "date_prestation", "service__code", "id"
    )

    octets = generer_classeur(demandes)
    reponse = HttpResponse(octets, content_type="application/vnd.ms-excel")
    # Nom de fichier avec espace : encodé pour l'en-tête, conservé tel quel pour la paie.
    reponse["Content-Disposition"] = f'attachment; filename="{NOM_FICHIER}"'
    return reponse


# ---------------------------------------------------------------------------
#  Statistiques (module d'indicateurs, §7 / Phase 9)
# ---------------------------------------------------------------------------


def _debut_par_defaut(fin: dt.date) -> dt.date:
    """1er du mois, 11 mois avant `fin` → fenêtre glissante de 12 mois."""
    total = fin.month - 1 - 11
    annee = fin.year + total // 12
    mois = total % 12 + 1
    return dt.date(annee, mois, 1)


@login_required
def statistiques(request: HttpRequest) -> HttpResponse:
    """Tableau de bord d'indicateurs sur une période (défaut : 12 derniers mois)."""
    p = request.GET
    fin = _date_iso(p.get("fin")) or dt.date.today()
    debut = _date_iso(p.get("debut")) or _debut_par_defaut(fin)
    if fin < debut:
        debut, fin = fin, debut

    contexte = {
        "stats": calculer_statistiques(debut, fin),
        "date_debut": f"{debut:%Y-%m-%d}",
        "date_fin": f"{fin:%Y-%m-%d}",
    }
    return render(request, "remplacements/statistiques.html", contexte)
