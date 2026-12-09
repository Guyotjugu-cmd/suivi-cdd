"""Lecture / écriture du Google Sheet.

Principes de sécurité :
  * on n'écrit QUE dans les colonnes de config.COLONNES_EDITABLES ;
  * on n'écrase JAMAIS une cellule qui contient une formule ;
  * avant d'écrire, on relit la feuille : si quelqu'un a modifié la cellule entre-temps
    (ou déplacé la ligne), on n'écrit pas et on le signale (pas d'écrasement silencieux).

La partie "logique" (analyser_grille, diff, Classeur.ecrire...) ne dépend pas de gspread,
ce qui permet de la tester sans connexion.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

import config


# --------------------------------------------------------------------------- utilitaires
def norm(s: Any) -> str:
    """Normalise un en-tête : espaces/retours à la ligne réduits, minuscules."""
    return " ".join(str(s).split()).casefold()


def vide(v: Any) -> bool:
    if v is None:
        return True
    if isinstance(v, float) and math.isnan(v):
        return True
    return str(v).strip() == ""


def to_float(v: Any) -> float:
    """'1 234,50 €' -> 1234.5 ; ne lève jamais d'exception (renvoie NaN)."""
    if isinstance(v, bool):
        return float("nan")
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v)
    for car in (" ", "\xa0", " ", "€"):
        s = s.replace(car, "")
    try:
        return float(s.replace(",", "."))
    except ValueError:
        return float("nan")


def egal(a: Any, b: Any) -> bool:
    if vide(a) and vide(b):
        return True
    if vide(a) or vide(b):
        return False
    fa, fb = to_float(a), to_float(b)
    if not (math.isnan(fa) or math.isnan(fb)):
        return abs(fa - fb) < 1e-9
    return str(a).strip() == str(b).strip()


def a1(ligne: int, col: int) -> str:
    """(ligne, colonne) en base 1 -> notation A1 (ex. 5, 3 -> 'C5')."""
    lettres = ""
    while col > 0:
        col, reste = divmod(col - 1, 26)
        lettres = chr(65 + reste) + lettres
    return f"{lettres}{ligne}"


def valeur_pour_sheet(v: Any) -> Any:
    if vide(v):
        return ""
    if hasattr(v, "item"):  # types numpy -> types Python
        v = v.item()
    return v


# --------------------------------------------------------------------------- modèle
@dataclass
class Table:
    titre: str
    ligne_entete: int
    colonnes: list[str]
    col_index: dict[str, int]  # nom de colonne -> index 0-based dans la feuille
    df: pd.DataFrame  # toutes les lignes jusqu'au "Total" (lignes libres comprises) + "_ligne"
    formules: set[tuple[int, str]] = field(default_factory=set)  # (ligne, colonne) avec formule

    @property
    def salaries(self) -> pd.DataFrame:
        return self.df[~self.df[config.COL_NOM].map(vide)]

    @property
    def lignes_libres(self) -> list[int]:
        libres = self.df[self.df[config.COL_NOM].map(vide)]
        return [int(x) for x in libres["_ligne"]]


@dataclass
class Modif:
    ligne: int
    colonne: str
    ancienne: Any
    nouvelle: Any
    nom_attendu: str = ""


@dataclass
class Rapport:
    ecrites: int = 0
    conflits: list[str] = field(default_factory=list)
    ignorees: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.conflits and not self.ignorees


# --------------------------------------------------------------------------- lecture
def analyser_grille(titre: str, valeurs: list[list], formules: list[list] | None = None) -> Table | None:
    """Transforme le contenu brut d'un onglet en Table. Renvoie None si l'onglet
    ne contient pas de colonne 'Salarié' (ex. un onglet de notes)."""
    formules = formules or []
    i_ent = next(
        (i for i, l in enumerate(valeurs[:20]) if any(norm(c) == norm(config.COL_NOM) for c in l)),
        None,
    )
    if i_ent is None:
        return None

    largeur = max(len(l) for l in valeurs)

    def pad(l: list) -> list:
        return list(l) + [""] * (largeur - len(l))

    connus = {norm(c): c for c in config.COLONNES_CONNUES}
    colonnes: list[str] = []
    col_index: dict[str, int] = {}
    for j, h in enumerate(pad(valeurs[i_ent])):
        h = " ".join(str(h).split())
        if not h:
            continue
        h = connus.get(norm(h), h)
        base, n = h, 2
        while h in col_index:  # en-têtes en double
            h, n = f"{base} ({n})", n + 1
        colonnes.append(h)
        col_index[h] = j

    j_nom = col_index[config.COL_NOM]
    lignes, numeros = [], []
    for r in range(i_ent + 1, len(valeurs)):
        l = pad(valeurs[r])
        if norm(l[j_nom]) == "total":  # ligne de pied de tableau
            break
        lignes.append([l[col_index[c]] for c in colonnes])
        numeros.append(r + 1)

    df = pd.DataFrame(lignes, columns=colonnes, dtype=object)
    for c in colonnes:
        if c in config.COLONNES_TEXTE:
            df[c] = df[c].map(lambda v: "" if vide(v) else str(v).strip())
            continue
        conv = df[c].map(lambda v: float("nan") if vide(v) else to_float(v))
        if all(vide(v) or not math.isnan(x) for v, x in zip(df[c], conv)):
            df[c] = conv.astype(float)
        else:
            df[c] = df[c].map(lambda v: "" if vide(v) else str(v).strip())
    df["_ligne"] = numeros

    cellules_formule: set[tuple[int, str]] = set()
    for r, num in zip(range(i_ent + 1, i_ent + 1 + len(numeros)), numeros):
        if r < len(formules):
            l = pad(formules[r])
            for c in colonnes:
                cell = l[col_index[c]]
                if isinstance(cell, str) and cell.startswith("="):
                    cellules_formule.add((num, c))

    return Table(titre, i_ent + 1, colonnes, col_index, df, cellules_formule)


def lire_feuille(ws) -> Table | None:
    valeurs = ws.get_all_values(value_render_option="UNFORMATTED_VALUE")
    formules = ws.get_all_values(value_render_option="FORMULA")
    return analyser_grille(ws.title, valeurs, formules)


def diff(avant: pd.DataFrame, apres: pd.DataFrame, editables: list[str] | None = None) -> list[Modif]:
    """Compare le tableau affiché (avant) et le tableau édité (après), ligne par ligne
    (la colonne '_ligne' sert d'identifiant)."""
    editables = editables or config.COLONNES_EDITABLES
    av = avant.set_index("_ligne")
    ap = apres.set_index("_ligne")
    out: list[Modif] = []
    for ligne in ap.index:
        if ligne not in av.index:
            continue
        for col in editables:
            if col in ap.columns and col in av.columns and not egal(av.at[ligne, col], ap.at[ligne, col]):
                out.append(
                    Modif(int(ligne), col, av.at[ligne, col], ap.at[ligne, col], str(av.at[ligne, config.COL_NOM]))
                )
    return out


# --------------------------------------------------------------------------- Google Sheets
class Classeur:
    def __init__(self, tableur):
        self._sh = tableur

    @classmethod
    def connecter(cls, cible: str, identifiants: str | dict) -> "Classeur":
        """`identifiants` : chemin de credentials.json, ou son contenu (dict, secrets en ligne)."""
        import gspread  # import tardif : inutile pour les tests

        if isinstance(identifiants, dict):
            gc = gspread.service_account_from_dict(identifiants)
        else:
            gc = gspread.service_account(filename=identifiants)
        sh = gc.open_by_url(cible) if cible.startswith("http") else gc.open_by_key(cible)
        return cls(sh)

    @property
    def url(self) -> str:
        return self._sh.url

    def tables(self) -> dict[str, Table]:
        """Tous les onglets qui contiennent un tableau de salariés."""
        out: dict[str, Table] = {}
        for ws in self._sh.worksheets():
            t = lire_feuille(ws)
            if t is not None:
                out[ws.title] = t
        return out

    def lire(self, titre: str) -> Table:
        t = lire_feuille(self._sh.worksheet(titre))
        if t is None:
            raise ValueError(f"L'onglet « {titre} » ne contient pas de colonne « {config.COL_NOM} ».")
        return t

    # -- écriture --------------------------------------------------------------------
    def ecrire(self, titre: str, modifs: list[Modif]) -> Rapport:
        rapport = Rapport()
        if not modifs:
            return rapport
        ws = self._sh.worksheet(titre)
        frais = lire_feuille(ws)  # relecture juste avant d'écrire
        idx = frais.df.set_index("_ligne")
        data = []
        for m in modifs:
            etiquette = f"ligne {m.ligne}, « {m.colonne} »"
            if m.colonne not in config.COLONNES_EDITABLES or m.colonne not in frais.col_index:
                rapport.ignorees.append(f"{etiquette} : colonne non modifiable par l'application")
            elif m.ligne not in idx.index:
                rapport.conflits.append(f"{etiquette} : la ligne n'existe plus")
            elif not egal(idx.at[m.ligne, config.COL_NOM], m.nom_attendu):
                rapport.conflits.append(f"{etiquette} : la ligne a changé dans le Google Sheet (actualisez)")
            elif (m.ligne, m.colonne) in frais.formules:
                rapport.ignorees.append(f"{etiquette} : la cellule contient une formule (non écrasée)")
            elif not egal(idx.at[m.ligne, m.colonne], m.ancienne):
                rapport.conflits.append(f"{etiquette} : modifiée entre-temps dans le Google Sheet (actualisez)")
            else:
                data.append(
                    {"range": a1(m.ligne, frais.col_index[m.colonne] + 1), "values": [[valeur_pour_sheet(m.nouvelle)]]}
                )
        if data:
            ws.batch_update(data, value_input_option="USER_ENTERED")
            rapport.ecrites = len(data)
        return rapport

    def ajouter_salarie(self, titre: str, valeurs: dict[str, Any]) -> tuple[int, Rapport]:
        """Écrit le salarié dans la première ligne libre du tableau (les formules des
        autres colonnes sont déjà présentes dans ces lignes). Renvoie (ligne, rapport)."""
        t = self.lire(titre)
        libres = t.lignes_libres
        if not libres:
            raise ValueError(
                "Plus de ligne libre dans le tableau : dans Google Sheets, insérez une ligne "
                "au-dessus de « Total » en copiant une ligne vide (pour garder les formules)."
            )
        ligne = libres[0]
        idx = t.df.set_index("_ligne")
        modifs = [
            Modif(ligne, col, idx.at[ligne, col], v, nom_attendu="")
            for col, v in valeurs.items()
            if col in config.COLONNES_EDITABLES and col in idx.columns and not vide(v)
        ]
        return ligne, self.ecrire(titre, modifs)

    def vider_ligne(self, titre: str, ligne: int, nom_attendu: str) -> Rapport:
        """'Supprime' un salarié : vide ses cellules de saisie (les formules restent)."""
        t = self.lire(titre)
        idx = t.df.set_index("_ligne")
        if ligne not in idx.index:
            return Rapport(conflits=[f"ligne {ligne} : introuvable"])
        modifs = [
            Modif(ligne, col, idx.at[ligne, col], None, nom_attendu=nom_attendu)
            for col in config.COLONNES_EDITABLES
            if col in idx.columns and not vide(idx.at[ligne, col]) and (ligne, col) not in t.formules
        ]
        return self.ecrire(titre, modifs)
