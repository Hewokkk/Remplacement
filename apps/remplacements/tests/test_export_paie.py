"""Tests de l'export paie .xls — contrat d'interface (Phase 6, §5)."""

import datetime as dt
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import xlrd
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client
from django.urls import reverse

from apps.accounts.models import RoleAppli
from apps.referentiel.models import (
    DestinataireFonctionnel,
    Fonction,
    Horaire,
    MotifAnnulation,
    MotifRemplacement,
    Service,
    TypeContrat,
)
from apps.remplacements.export_paie import COLONNES, NOM_FEUILLE, NOM_FICHIER, generer_classeur
from apps.remplacements.models import Demande, Personne, StatutDemande

Utilisateur = get_user_model()

# Les 30 en-têtes, dans l'ordre EXACT du contrat (§5). Col 9 volontairement vide.
ENTETES_ATTENDUS = [
    "NumRemplacement", "Service", "DateDemande", "Fonction", "CodeHoraire",
    "Duree", "Horaires", "MotifRemplacement", "", "Urgent",
    "MonUrgent", "SalarieRemplaçant", "TypeContrat", "SaisiePlanning", "MaSaisiePlanning",
    "Annulation", "MonAnnulation", "DateAnnulation", "AuteurAnnulation", "Contrat",
    "Statut", "Paie", "ComptaAnalytique", "MailR", "MailBR",
    "MailBR2", "Commentaires", "MailGP", "MailRH", "MailPaie",
]  # fmt: skip


def _lire(octets: bytes) -> Any:
    return xlrd.open_workbook(file_contents=octets).sheet_by_index(0)


@pytest.fixture
def refs(db: None) -> dict[str, Any]:
    for role, email in (
        (DestinataireFonctionnel.Role.GESTIONNAIRE_PLANNING, "gp@x.interne"),
        (DestinataireFonctionnel.Role.RH, "rh@x.interne"),
        (DestinataireFonctionnel.Role.PAIE, "paie@x.interne"),
    ):
        DestinataireFonctionnel.objects.create(role=role, libelle=role, email=email)
    return {
        "service": Service.objects.create(
            code="1NORD",
            libelle="Aile Nord",
            code_analytique="45% 15329 - 55% 15330",
            mail_responsable="resp@x.interne",
            mail_backup_1="bk1@x.interne",
            mail_backup_2="bk2@x.interne",
        ),
        "ide": Fonction.objects.create(code="IDE", libelle="Infirmier"),
        "nu": Horaire.objects.create(
            code="NU", duree_heures=Decimal("10.75"), libelle="20h15-7h00"
        ),
        "mal": MotifRemplacement.objects.create(code="Mal", libelle="Arrêt maladie"),
        "cdd": TypeContrat.objects.create(libelle="CDD LONG"),
    }


def _demande(refs: dict[str, Any], jour: dt.date, **extra: Any) -> Demande:
    donnees: dict[str, Any] = {
        "service": refs["service"],
        "date_prestation": jour,
        "fonction": refs["ide"],
        "horaire": refs["nu"],
        "motif": refs["mal"],
    }
    donnees.update(extra)
    return Demande.objects.create(**donnees)


def test_entetes_et_nom_de_feuille(refs: dict[str, Any]) -> None:
    feuille = _lire(generer_classeur([]))
    assert feuille.name == NOM_FEUILLE
    assert feuille.ncols == 30
    entetes = [feuille.cell_value(0, c) for c in range(30)]
    assert entetes == ENTETES_ATTENDUS


def test_contrat_a_bien_30_colonnes() -> None:
    assert len(COLONNES) == 30
    assert NOM_FICHIER == "Export remplacements.xls"


def test_valeurs_dune_ligne_complete(refs: dict[str, Any]) -> None:
    remplacant = Personne.objects.create(nom="Durand", prenom="Léa")
    remplacee = Personne.objects.create(nom="Petit", prenom="Jo")
    demande = _demande(
        refs,
        dt.date(2026, 8, 10),
        personne_remplacee=remplacee,
        remplacant=remplacant,
        type_contrat=refs["cdd"],
        urgent=True,
        saisie_planning=True,
        etat_contrat="KO",
        statut_dossier="En cours",
        statut_paie="F",
        commentaires="RAS",
    )

    feuille = _lire(generer_classeur([demande]))
    v = {ENTETES_ATTENDUS[c] or "SalarieRemplace": feuille.cell_value(1, c) for c in range(30)}

    assert v["NumRemplacement"] == demande.pk
    assert v["Service"] == "1NORD"
    assert v["Fonction"] == "IDE"
    assert v["CodeHoraire"] == "NU"
    assert v["Duree"] == 10.75
    assert v["Horaires"] == "20h15-7h00"
    assert v["MotifRemplacement"] == "Mal"
    assert v["SalarieRemplace"] == "Petit Jo"  # colonne 9 (en-tête vide)
    assert v["Urgent"] == 1
    assert v["MonUrgent"] == "Oui"
    assert v["SalarieRemplaçant"] == "Durand Léa"
    assert v["TypeContrat"] == "CDD LONG"  # libellé, pas l'id numérique
    assert v["SaisiePlanning"] == 1
    assert v["Contrat"] == "KO"
    assert v["Statut"] == "En cours"
    assert v["Paie"] == "F"
    assert v["ComptaAnalytique"] == "45% 15329 - 55% 15330"
    assert v["MailR"] == "resp@x.interne"
    assert v["MailBR2"] == "bk2@x.interne"
    assert v["Commentaires"] == "RAS"
    # Mails fonctionnels (identiques sur chaque ligne)
    assert v["MailGP"] == "gp@x.interne"
    assert v["MailRH"] == "rh@x.interne"
    assert v["MailPaie"] == "paie@x.interne"


def test_date_demande_est_une_cellule_datee(refs: dict[str, Any]) -> None:
    demande = _demande(refs, dt.date(2026, 8, 10))
    classeur = xlrd.open_workbook(file_contents=generer_classeur([demande]))
    feuille = classeur.sheet_by_index(0)
    col = ENTETES_ATTENDUS.index("DateDemande")
    cellule = feuille.cell(1, col)
    assert cellule.ctype == xlrd.XL_CELL_DATE
    y, m, d, *_ = xlrd.xldate_as_tuple(cellule.value, classeur.datemode)
    assert (y, m, d) == (2026, 8, 10)


def test_champs_absents_sortent_vides(refs: dict[str, Any]) -> None:
    # Sans remplaçant, sans horaire, sans annulation : jamais de "None".
    demande = _demande(refs, dt.date(2026, 8, 10), horaire=None)
    feuille = _lire(generer_classeur([demande]))
    ligne = [feuille.cell_value(1, c) for c in range(30)]
    assert "None" not in [str(x) for x in ligne]
    assert feuille.cell_value(1, ENTETES_ATTENDUS.index("Duree")) == ""
    assert feuille.cell_value(1, ENTETES_ATTENDUS.index("SalarieRemplaçant")) == ""
    assert feuille.cell_value(1, ENTETES_ATTENDUS.index("DateAnnulation")) == ""


def test_annulation_sort_le_motif(refs: dict[str, Any]) -> None:
    motif = MotifAnnulation.objects.create(code="ANNUL_AGENT", libelle="Annulation par l'agent")
    demande = _demande(
        refs,
        dt.date(2026, 8, 10),
        statut=StatutDemande.ANNULEE,
        motif_annulation=motif,
        date_annulation=dt.date(2026, 8, 9),
        annule_par_libelle="Service RH",
    )
    feuille = _lire(generer_classeur([demande]))
    assert feuille.cell_value(1, ENTETES_ATTENDUS.index("Annulation")) == 1
    assert (
        feuille.cell_value(1, ENTETES_ATTENDUS.index("MonAnnulation")) == "Annulation par l'agent"
    )
    assert feuille.cell_value(1, ENTETES_ATTENDUS.index("AuteurAnnulation")) == "Service RH"


# --- Vue d'export ----------------------------------------------------------


@pytest.fixture
def client_connecte(db: None, settings: Any) -> Client:
    settings.DEV_AUTH = False
    agent = Utilisateur.objects.create(username="agent", role_appli=RoleAppli.USER)
    client = Client()
    client.force_login(agent)
    return client


def test_vue_export_renvoie_un_xls_nomme(client_connecte: Client, refs: dict[str, Any]) -> None:
    _demande(refs, dt.date(2026, 8, 5))
    reponse = client_connecte.get(reverse("remplacements:exporter_paie"), {"mois": "2026-08"})
    assert reponse.status_code == 200
    assert reponse["Content-Type"] == "application/vnd.ms-excel"
    assert 'filename="Export remplacements.xls"' in reponse["Content-Disposition"]
    feuille = _lire(reponse.content)
    assert feuille.nrows == 2  # en-tête + 1 demande


def test_vue_export_respecte_la_plage_de_dates(
    client_connecte: Client, refs: dict[str, Any]
) -> None:
    _demande(refs, dt.date(2026, 8, 5))
    _demande(refs, dt.date(2026, 9, 5))
    reponse = client_connecte.get(reverse("remplacements:exporter_paie"), {"mois": "2026-08"})
    feuille = _lire(reponse.content)
    assert feuille.nrows == 2  # seule la demande d'août


def test_vue_export_exige_authentification(db: None, settings: Any) -> None:
    settings.DEV_AUTH = False
    reponse = Client().get(reverse("remplacements:exporter_paie"))
    assert reponse.status_code == 302


# --- Commande de management ------------------------------------------------


def test_commande_ecrit_le_fichier(refs: dict[str, Any], tmp_path: Path, settings: Any) -> None:
    settings.EXPORT_DIR = str(tmp_path)
    _demande(refs, dt.date(2026, 8, 10))
    call_command("exporter_paie", "--debut", "2026-08-01", "--fin", "2026-08-31")
    fichier = tmp_path / NOM_FICHIER
    assert fichier.exists()
    feuille = _lire(fichier.read_bytes())
    assert feuille.nrows == 2


# --- Script de comparaison (validation §5) ---------------------------------


def _charger_comparateur() -> Any:
    """Charge scripts/comparer_export.py (hors package) par son chemin."""
    import importlib.util

    racine = Path(__file__).resolve().parents[3]
    chemin = racine / "scripts" / "comparer_export.py"
    spec = importlib.util.spec_from_file_location("comparer_export", chemin)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_comparateur_detecte_identite_et_differences(refs: dict[str, Any], tmp_path: Path) -> None:
    comparer = _charger_comparateur().comparer
    demande = _demande(refs, dt.date(2026, 8, 10), statut_paie="F")
    ref = tmp_path / "ref.xls"
    ref.write_bytes(generer_classeur([demande]))

    # Identique à lui-même : aucun écart.
    identique = tmp_path / "identique.xls"
    identique.write_bytes(ref.read_bytes())
    assert comparer(str(ref), str(identique)) == []

    # Une valeur change → au moins un écart détecté.
    demande.statut_paie = "C"
    demande.save(update_fields=["statut_paie"])
    modifie = tmp_path / "modifie.xls"
    modifie.write_bytes(generer_classeur([demande]))
    ecarts = comparer(str(ref), str(modifie))
    assert ecarts and any("Paie" in e or "colonne 22" in e for e in ecarts)
