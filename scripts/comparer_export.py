#!/usr/bin/env python
"""Compare deux exports paie `.xls` cellule par cellule (validation §5).

Objectif : l'identité parfaite entre le fichier produit par la nouvelle appli et
un export de référence de l'ancienne, sur une même plage de dates. Toute
différence est listée (feuille, dimensions, en-têtes, valeurs).

    uv run python scripts/comparer_export.py reference.xls nouveau.xls

Sortie : code 0 si identiques, 1 sinon (utilisable en CI / recette).
Lecture via `xlrd` (dépendance de dev). On compare les VALEURS de cellule ;
c'est ce que réimporte le logiciel de paie en aval, pas les octets du conteneur.
"""

from __future__ import annotations

import sys

import xlrd


def _cellules(chemin: str) -> tuple[str, list[list[object]]]:
    classeur = xlrd.open_workbook(chemin)
    feuille = classeur.sheet_by_index(0)
    lignes = [
        [feuille.cell_value(r, c) for c in range(feuille.ncols)] for r in range(feuille.nrows)
    ]
    return feuille.name, lignes


def comparer(chemin_ref: str, chemin_nouveau: str) -> list[str]:
    """Renvoie la liste des différences (vide si les deux fichiers sont identiques)."""
    nom_ref, ref = _cellules(chemin_ref)
    nom_new, new = _cellules(chemin_nouveau)
    ecarts: list[str] = []

    if nom_ref != nom_new:
        ecarts.append(f"Nom de feuille : référence={nom_ref!r} vs nouveau={nom_new!r}")
    if len(ref) != len(new):
        ecarts.append(f"Nombre de lignes : référence={len(ref)} vs nouveau={len(new)}")

    for i in range(min(len(ref), len(new))):
        lref, lnew = ref[i], new[i]
        if len(lref) != len(lnew):
            ecarts.append(f"Ligne {i + 1} : {len(lref)} colonnes vs {len(lnew)}")
        for j in range(min(len(lref), len(lnew))):
            if lref[j] != lnew[j]:
                repere = "en-tête" if i == 0 else f"ligne {i + 1}"
                ecarts.append(
                    f"{repere}, colonne {j + 1} : référence={lref[j]!r} vs nouveau={lnew[j]!r}"
                )
    return ecarts


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(f"Usage : {argv[0]} <reference.xls> <nouveau.xls>", file=sys.stderr)
        return 2
    ecarts = comparer(argv[1], argv[2])
    if not ecarts:
        print("✓ Identiques : aucune différence de cellule.")
        return 0
    print(f"✗ {len(ecarts)} différence(s) :")
    for e in ecarts:
        print(f"  - {e}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
