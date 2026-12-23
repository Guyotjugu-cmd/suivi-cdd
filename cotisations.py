"""Onglet « Cotisation salariale » : lecture et saisie de la page « Simulation » d'un second Google Sheet
(simulation des cotisations TESA). Seules les cellules SANS formule peuvent être modifiées ;
les résultats restent calculés par le Google Sheet.
"""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

NOM_PAGE = "simulation"
LIGNES_VIDES = 3  # lignes vides proposées sous les salariés déjà saisis


def norm(s: Any) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9%€ ]", " ", s).split())


def lettre(col: int) -> str:
    """0 -> A, 26 -> AA."""
    s, n = "", col + 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def vide(v: Any) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v)) or (isinstance(v, str) and not v.strip())


@dataclass
class Cellule:
    valeur: Any = None  # valeur brute (nombre, texte) telle que calculée
    affiche: str = ""  # valeur telle qu'affichée dans le Google Sheet (« 12,31 € »)
    formule: str | None = None
    choix: list[str] | None = None  # liste déroulante éventuelle


@dataclass
class Colonne:
    col: int  # index 0-based dans la feuille
    titre: str
    groupe: str
    modifiable: bool
    genre: str  # "texte", "nombre" ou "choix"
    choix: list[str] = field(default_factory=list)
    format: str = ""  # "euro", "pourcent" ou ""


@dataclass
class Parametre:
    ligne: int  # numéro de ligne (1-based)
    col: int
    libelle: str
    cellule: Cellule
    note: str = ""

    @property
    def modifiable(self) -> bool:
        return self.cellule.formule is None


@dataclass
class Simulation:
    onglet: str
    titre: str
    colonnes: list[Colonne]
    lignes: list[int]  # numéros (1-based) des lignes de salariés affichées
    grille: dict[tuple[int, int], Cellule]  # (ligne 1-based, col 0-based)
    parametres: list[Parametre]
    totaux: list[tuple[str, str]]

    def cellule(self, ligne: int, col: int) -> Cellule:
        return self.grille.get((ligne, col), Cellule())


# --------------------------------------------------------------------------- lecture
def _valeur(effective: dict | None) -> Any:
    if not effective:
        return None
    for k in ("numberValue", "stringValue", "boolValue"):
        if k in effective:
            return effective[k]
    if "errorValue" in effective:
        return "#ERREUR"
    return None


def grille_depuis_api(donnees: dict) -> dict[tuple[int, int], Cellule]:
    """Réponse spreadsheets.get (includeGridData) d'un seul onglet -> cellules non vides."""
    grille: dict[tuple[int, int], Cellule] = {}
    for bloc in donnees.get("data", []):
        r0, c0 = bloc.get("startRow", 0), bloc.get("startColumn", 0)
        for i, ligne in enumerate(bloc.get("rowData", []) or []):
            for j, v in enumerate(ligne.get("values", []) or []):
                if not v:
                    continue
                saisi = v.get("userEnteredValue") or {}
                choix = None
                regle = (v.get("dataValidation") or {}).get("condition") or {}
                if regle.get("type") == "ONE_OF_LIST":
                    choix = [str(x.get("userEnteredValue", "")) for x in regle.get("values", [])]
                cel = Cellule(_valeur(v.get("effectiveValue")), str(v.get("formattedValue", "") or ""),
                              saisi.get("formulaValue"), choix)
                if cel.valeur is not None or cel.formule or cel.choix or cel.affiche:
                    grille[(r0 + i + 1, c0 + j)] = cel
    return grille


def _ligne(grille: dict, r: int) -> dict[int, Cellule]:
    return {c: cel for (rr, c), cel in grille.items() if rr == r}


def _texte(cel: Cellule) -> bool:
    return cel.formule is None and isinstance(cel.valeur, str) and bool(cel.valeur.strip())


def analyser(onglet: str, grille: dict[tuple[int, int], Cellule], lignes_vides: int = LIGNES_VIDES) -> Simulation:
    if not grille:
        raise ValueError(f"La page « {onglet} » est vide.")
    derniere = max(r for r, _ in grille)
    # Ligne d'en-tête : celle qui commence par « Salarié » et compte au moins 5 titres.
    entete = None
    for r in range(1, derniere + 1):
        cels = _ligne(grille, r)
        textes = [c for c, cel in cels.items() if _texte(cel)]
        if len(textes) >= 5 and norm(cels[min(textes)].valeur).startswith("salarie"):
            entete = r
            break
    if entete is None:
        raise ValueError("Ligne de titres « Salarié / réf. » introuvable dans la page Simulation.")
    titres = {c: " ".join(str(cel.valeur).split()) for c, cel in _ligne(grille, entete).items() if _texte(cel)}
    groupes_ligne = {c: str(cel.valeur).strip() for c, cel in _ligne(grille, entete - 1).items() if _texte(cel)}
    premiere_col = min(titres)

    # Lignes de salariés : sous l'en-tête, jusqu'à une éventuelle ligne « Total ».
    fin = derniere
    for r in range(entete + 1, derniere + 1):
        if norm(grille.get((r, premiere_col), Cellule()).valeur).startswith("total"):
            fin = r - 1
            break
    toutes = list(range(entete + 1, fin + 1))

    colonnes: list[Colonne] = []
    for c in sorted(titres):
        cels = [grille[(r, c)] for r in toutes if (r, c) in grille]
        groupe = next((groupes_ligne[g] for g in sorted(groupes_ligne, reverse=True) if g <= c), "")
        choix = next((cel.choix for cel in cels if cel.choix), None)
        affiches = " ".join(cel.affiche for cel in cels[:30])
        fmt = "euro" if "€" in affiches else "pourcent" if "%" in affiches else ""
        textes = [cel for cel in cels if cel.formule is None and isinstance(cel.valeur, str) and cel.valeur.strip()]
        genre = "choix" if choix else "texte" if (c == premiere_col or textes) else "nombre"
        colonnes.append(Colonne(c, titres[c], groupe, not any(cel.formule for cel in cels), genre, choix or [], fmt))

    saisies = [col.col for col in colonnes if col.modifiable]

    def remplie(r: int) -> bool:
        return any(not vide(grille.get((r, c), Cellule()).valeur) for c in saisies)

    remplies = [r for r in toutes if remplie(r)]
    dernier = max(remplies) if remplies else entete
    lignes = [r for r in toutes if r <= dernier]
    plafond = fin if fin < derniere else dernier + lignes_vides  # pas au-delà d'une ligne « Total »
    lignes += [x for x in range(dernier + 1, plafond + 1)][:lignes_vides]

    # Haut de page : titre, paramètres (« libellé | valeur | note ») et totaux.
    titre, parametres, totaux = "", [], []
    for r in range(1, entete - 1):
        cels = _ligne(grille, r)
        if not cels:
            continue
        cols = sorted(cels)
        premier = cels[cols[0]]
        if _texte(premier):
            libelle = str(premier.valeur).strip()
            droite = [c for c in cols if c > cols[0]]
            if not droite:
                if not titre:
                    titre = libelle
                continue
            c_val = droite[0]
            v = cels[c_val]
            if c_val > cols[0] + 3 or (_texte(v) and c_val != cols[0] + 1 and not v.choix):
                continue  # c'est un titre de bloc suivi d'autre chose, pas un paramètre
            note = next((str(cels[c].valeur).strip() for c in droite[1:] if _texte(cels[c])), "")
            parametres.append(Parametre(r, c_val, libelle, v, note))
        elif any(cel.formule for cel in cels.values()):
            for c in cols:
                if cels[c].affiche and c in titres:
                    totaux.append((titres[c], cels[c].affiche))
    return Simulation(onglet, titre, colonnes, lignes, grille, parametres, totaux)


# --------------------------------------------------------------------------- écriture
def valeur_pour_sheet(v: Any) -> Any:
    if vide(v):
        return ""
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        f = float(v)
        return int(f) if f.is_integer() else round(f, 6)
    try:  # numpy
        import numpy as np

        if isinstance(v, np.generic):
            return valeur_pour_sheet(v.item())
    except ImportError:  # pragma: no cover
        pass
    return str(v).strip()


def identiques(a: Any, b: Any) -> bool:
    a, b = valeur_pour_sheet(a), valeur_pour_sheet(b)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return abs(a - b) < 1e-9
    return a == b


@dataclass
class Changement:
    ligne: int
    col: int
    avant: Any
    apres: Any


def changements(sim: Simulation, nouvelles: dict[tuple[int, int], Any]) -> tuple[list[Changement], list[str]]:
    """Garde les changements des cellules sans formule ; renvoie aussi les refus (cellules à formule)."""
    ok, refus = [], []
    for (r, c), v in nouvelles.items():
        cel = sim.cellule(r, c)
        if identiques(cel.valeur, v):
            continue
        if cel.formule is not None:
            refus.append(f"{lettre(c)}{r}")
            continue
        ok.append(Changement(r, c, cel.valeur, valeur_pour_sheet(v)))
    return ok, refus


class Cotisations:
    """Connexion au Google Sheet de simulation (le compte de service doit y être Éditeur)."""

    def __init__(self, tableur):
        self._sh = tableur

    @classmethod
    def connecter(cls, cible: str, identifiants: str | dict) -> "Cotisations":
        import gspread

        gc = (gspread.service_account_from_dict(identifiants) if isinstance(identifiants, dict)
              else gspread.service_account(filename=identifiants))
        return cls(gc.open_by_url(cible) if cible.startswith("http") else gc.open_by_key(cible))

    @property
    def url(self) -> str:
        return self._sh.url

    def onglet(self) -> str:
        titres = [ws.title for ws in self._sh.worksheets()]
        for t in titres:
            if norm(t) == NOM_PAGE:
                return t
        for t in titres:
            if NOM_PAGE in norm(t):
                return t
        raise ValueError(f"Page « Simulation » introuvable (pages du classeur : {', '.join(titres)}).")

    def _grille(self, onglet: str) -> dict[tuple[int, int], Cellule]:
        rep = self._sh.fetch_sheet_metadata(params={
            "ranges": "'" + onglet.replace("'", "''") + "'",
            "includeGridData": "true",
            "fields": "sheets(data(startRow,startColumn,rowData(values("
                      "formattedValue,effectiveValue,userEnteredValue,dataValidation))))",
        })
        feuilles = rep.get("sheets", [])
        return grille_depuis_api(feuilles[0]) if feuilles else {}

    def lire(self) -> Simulation:
        onglet = self.onglet()
        return analyser(onglet, self._grille(onglet))

    def ecrire(self, sim: Simulation, modifs: list[Changement]) -> tuple[int, list[str]]:
        """Écrit les changements ; revérifie juste avant qu'aucune cellule visée n'a reçu de formule."""
        if not modifs:
            return 0, []
        actuelle = self._grille(sim.onglet)
        a_ecrire, refus = [], []
        for m in modifs:
            if actuelle.get((m.ligne, m.col), Cellule()).formule is not None:
                refus.append(f"{lettre(m.col)}{m.ligne}")
            else:
                a_ecrire.append(m)
        if a_ecrire:
            prefixe = "'" + sim.onglet.replace("'", "''") + "'!"
            self._sh.values_batch_update({
                "valueInputOption": "RAW",
                "data": [{"range": f"{prefixe}{lettre(m.col)}{m.ligne}", "values": [[m.apres]]} for m in a_ecrire],
            })
        return len(a_ecrire), refus


# ------------------------------------------------------------------ remplissage depuis le Tableau
@dataclass
class Remplissage:
    valeurs: dict[tuple[int, int], Any]  # (ligne, col) -> valeur proposée (rien n'est écrit)
    manque: int  # lignes vides à ajouter pour placer tout le monde
    nouveaux: list[str]  # salariés placés sur une ligne vide
    mis_a_jour: list[str]  # salariés déjà présents dont les heures/jours/acompte sont repris
    retires: list[str]  # anciennes lignes vidées (salariés absents du Tableau, exemples)
    colonnes: list[str]  # colonnes remplies


def _colonne(sim: Simulation, *debuts: str) -> Colonne | None:
    for c in sim.colonnes:
        if c.modifiable and any(norm(c.titre) == d or norm(c.titre).startswith(d + " ") for d in debuts):
            return c
    return None


def remplissage(sim: Simulation, salaries: list[dict], mois: int | None = None,
                profil: str | None = None, defauts: dict[int, Any] | None = None) -> Remplissage:
    """Prépare la saisie de la simulation à partir des salariés du Tableau (nom, heures, jours, acompte).
    Un salarié déjà présent garde sa ligne (et son profil fiscal) ; les autres prennent les lignes vides ou
    celles des salariés qui ne sont plus dans le Tableau, qui sont vidées."""
    c_nom = sim.colonnes[0]
    cols = {"heures": _colonne(sim, "heures", "heure", "nb heures"), "jours": _colonne(sim, "jours", "nb jours"),
            "acompte": _colonne(sim, "acompte", "acomptes")}
    source: dict[str, str] = {}  # « Brut / h » reste vide : le Google Sheet prend le taux horaire par défaut
    saisie = [c for c in sim.colonnes if c.modifiable]
    c_profil = _colonne(sim, "profil fiscal", "profil")
    defauts = dict(defauts or {})  # colonne -> valeur pour les cases vides (profil fiscal, CPF CDD…)
    if profil and c_profil is not None:
        defauts.setdefault(c_profil.col, profil)
    valeurs: dict[tuple[int, int], Any] = {}
    voulus = {norm(s["nom"]): s for s in salaries if not vide(s.get("nom"))}
    occupees: dict[int, str] = {}  # ligne -> nom normalisé
    libres: list[int] = []
    for r in sim.lignes:
        nom = sim.cellule(r, c_nom.col).valeur
        if vide(nom):
            libres.append(r)
        elif norm(nom) in voulus and norm(nom) not in occupees.values():
            occupees[r] = norm(nom)
        else:
            libres.append(r)  # salarié absent du Tableau, exemple : la ligne est réutilisée
    retires = [str(sim.cellule(r, c_nom.col).valeur) for r in libres if not vide(sim.cellule(r, c_nom.col).valeur)]
    ligne_de = {n: r for r, n in occupees.items()}
    nouveaux, mis_a_jour, manque = [], [], 0
    for n, s in voulus.items():
        if n in ligne_de:
            r = ligne_de[n]
            mis_a_jour.append(s["nom"])
        elif libres:
            r = libres.pop(0)
            for c in saisie:  # ligne reprise : on efface ce qui appartenait à l'ancien salarié
                valeurs[(r, c.col)] = None
            valeurs[(r, c_nom.col)] = s["nom"]
            nouveaux.append(s["nom"])
        else:
            manque += 1
            continue
        for col, v in defauts.items():  # valeur par défaut seulement là où rien n'est saisi
            if not vide(v) and vide(valeurs.get((r, col), sim.cellule(r, col).valeur)):
                valeurs[(r, col)] = v
        for cle_, c in cols.items():
            if c is not None:
                v = s.get(source.get(cle_, cle_))
                valeurs[(r, c.col)] = None if vide(v) else float(v)
    for r in libres:  # lignes restantes d'anciens salariés : vidées
        if not vide(sim.cellule(r, c_nom.col).valeur):
            for c in saisie:
                valeurs[(r, c.col)] = None
    if mois:
        for p in sim.parametres:
            if p.modifiable and norm(p.libelle).startswith("mois de paie"):
                valeurs[(p.ligne, p.col)] = mois
    return Remplissage(valeurs, manque, nouveaux, mis_a_jour, retires,
                       [c_nom.titre] + [c.titre for c in cols.values() if c is not None])
