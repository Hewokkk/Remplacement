"""Module d'indicateurs (cahier des charges §7 / Phase 9).

Absent de l'Access (un bouton l'annonçait sans rien derrière). On calcule sur une
période : taux de couverture, part de l'intérim (par service), volume par motif,
**part du structurel — REQIN — vs absences réelles** (indicateur RH majeur, §4), et
l'évolution mensuelle.

Agrégations SQL pures (ORM), sans dépendance : la présentation (barres CSS) est
dans le gabarit. `part_interim` repose sur le libellé du type de contrat commençant
par « Intérim » (pas de booléen dédié dans le référentiel repris).
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from django.db.models import Count, Q
from django.db.models.functions import TruncMonth

from .models import Demande, StatutDemande

# Un type de contrat est de l'intérim si son libellé commence par « Intérim »
# (ex. « Intérim ADECCO », « Intérim APPEL »… dans le référentiel repris).
_PREFIXE_INTERIM = "intérim"

MOIS_COURTS = [
    "",
    "jan",
    "fév",
    "mar",
    "avr",
    "mai",
    "juin",
    "juil",
    "aoû",
    "sep",
    "oct",
    "nov",
    "déc",
]


def _pourcentage(partie: int, total: int) -> float:
    return round(100 * partie / total, 1) if total else 0.0


def _mois_de_la_periode(debut: dt.date, fin: dt.date) -> list[dt.date]:
    """Liste des 1ers de mois entre `debut` et `fin` inclus (timeline continue)."""
    mois: list[dt.date] = []
    courant = debut.replace(day=1)
    fin_mois = fin.replace(day=1)
    while courant <= fin_mois:
        mois.append(courant)
        if courant.month == 12:
            courant = courant.replace(year=courant.year + 1, month=1)
        else:
            courant = courant.replace(month=courant.month + 1)
    return mois


def calculer_statistiques(debut: dt.date, fin: dt.date) -> dict[str, Any]:
    """Renvoie tous les indicateurs de la période [debut, fin]."""
    base = Demande.objects.filter(
        supprime_le__isnull=True,
        date_prestation__gte=debut,
        date_prestation__lte=fin,
    )
    est_interim = Q(type_contrat__libelle__istartswith=_PREFIXE_INTERIM)

    total = base.count()
    couvertes = base.filter(statut__in=[StatutDemande.AFFECTEE, StatutDemande.CLOTUREE]).count()
    structurelles = base.filter(motif__est_structurel=True).count()
    absences = base.filter(motif__est_structurel=False).count()
    interim = base.filter(est_interim).count()
    urgentes = base.filter(urgent=True).count()
    annulees = base.filter(statut=StatutDemande.ANNULEE).count()

    # --- Répartition par motif (avec marquage structurel) ------------------
    par_motif = [
        {
            "code": ligne["motif__code"] or "—",
            "libelle": ligne["motif__libelle"] or "(sans motif)",
            "structurel": bool(ligne["motif__est_structurel"]),
            "n": ligne["n"],
            "pct": _pourcentage(ligne["n"], total),
        }
        for ligne in base.values("motif__code", "motif__libelle", "motif__est_structurel")
        .annotate(n=Count("id"))
        .order_by("-n")
    ]

    # --- Répartition par service (+ part d'intérim par « agence », §7) ------
    par_service = [
        {
            "code": ligne["service__code"],
            "n": ligne["n"],
            "pct": _pourcentage(ligne["n"], total),
            "interim": ligne["interim"],
            "pct_interim": _pourcentage(ligne["interim"], ligne["n"]),
        }
        for ligne in base.values("service__code")
        .annotate(n=Count("id"), interim=Count("id", filter=est_interim))
        .order_by("-n")
    ]

    # --- Répartition par statut --------------------------------------------
    libelles_statut = dict(StatutDemande.choices)
    par_statut = [
        {
            "statut": ligne["statut"],
            "libelle": libelles_statut.get(ligne["statut"], ligne["statut"]),
            "n": ligne["n"],
            "pct": _pourcentage(ligne["n"], total),
        }
        for ligne in base.values("statut").annotate(n=Count("id")).order_by("-n")
    ]

    # --- Évolution mensuelle (structurel vs absences) ----------------------
    par_mois_brut = {
        ligne["mois"]: ligne
        for ligne in base.annotate(mois=TruncMonth("date_prestation"))
        .values("mois")
        .annotate(
            total=Count("id"),
            structurel=Count("id", filter=Q(motif__est_structurel=True)),
        )
    }
    max_mois = max((v["total"] for v in par_mois_brut.values()), default=0)
    evolution = []
    for premier in _mois_de_la_periode(debut, fin):
        ligne = par_mois_brut.get(premier, {"total": 0, "structurel": 0})
        t = ligne["total"]
        struct = ligne["structurel"]
        evolution.append(
            {
                "label": f"{MOIS_COURTS[premier.month]} {premier:%y}",
                "total": t,
                "structurel": struct,
                "absences": t - struct,
                "hauteur": round(100 * t / max_mois) if max_mois else 0,
                "part_structurel": _pourcentage(struct, t),
            }
        )

    return {
        "debut": debut,
        "fin": fin,
        "total": total,
        "couvertes": couvertes,
        "taux_couverture": _pourcentage(couvertes, total),
        "structurelles": structurelles,
        "part_structurel": _pourcentage(structurelles, total),
        "absences": absences,
        "part_absences": _pourcentage(absences, total),
        "interim": interim,
        "part_interim": _pourcentage(interim, total),
        "urgentes": urgentes,
        "part_urgentes": _pourcentage(urgentes, total),
        "annulees": annulees,
        "part_annulees": _pourcentage(annulees, total),
        "par_motif": par_motif,
        "par_service": par_service,
        "par_statut": par_statut,
        "evolution": evolution,
    }
