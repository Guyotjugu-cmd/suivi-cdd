"""Lecture / écriture du Google Sheet.

Principes de sécurité :
  * on n'écrit QUE dans les colonnes de config.COLONNES_EDITABLES ;
  * on n'écrase JAMAIS une cellule qui contient une formule ;
  * avant d'écrire, on relit la feuille : si quelqu'un a modifié la cellule entre-temps
    (ou déplacé la ligne), on n'écrit pas et on le signale (pas d'écrasement silencieux).

La partie "logique" (analyser_onglet, diff, Classeur.ecrire...) ne dépend pas de gspread,
ce qui permet de la tester sans connexion.
"""
from __future__ import annotations

import math
import unicodedata
from concurrent.futures import ThreadPoolExecutor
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
SEP = " › "  # séparateur onglet / tableau dans les identifiants de tableau


def cle_table(onglet: str, nom: str) -> str:
    return f"{onglet}{SEP}{nom}"


@dataclass
class Table:
    titre: str  # identifiant unique : « onglet › nom du tableau »
    ligne_entete: int
    colonnes: list[str]
    col_index: dict[str, int]  # nom de colonne -> index 0-based dans la feuille
    df: pd.DataFrame  # lignes du tableau jusqu'au "Total" (lignes libres comprises) + "_ligne"
    formules: set[tuple[int, str]] = field(default_factory=set)  # (ligne, colonne) avec formule
    onglet: str = ""
    nom: str = ""

    @property
    def salaries(self) -> pd.DataFrame:
        return self.df[~self.df[config.COL_NOM].map(vide)]

    @property
    def editables(self) -> list[str]:
        """Colonnes modifiables de ce tableau : celles de config.COLONNES_EDITABLES présentes,
        sauf si toutes leurs cases sont des formules (colonne calculée par le Sheet)."""
        out = []
        for col in config.COLONNES_EDITABLES:
            if col not in self.colonnes:
                continue
            lignes = list(self.df["_ligne"])
            if lignes and all((l, col) in self.formules for l in lignes):
                continue
            out.append(col)
        return out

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
def cle(s: Any) -> str:
    """Clé de comparaison d'un en-tête : sans accents, ni espaces, ni ponctuation."""
    s = unicodedata.normalize("NFKD", str(s))
    return "".join(c for c in s.casefold() if c.isalnum() and not unicodedata.combining(c))


def _alias() -> dict[str, str]:
    out = {cle(c): c for c in config.COLONNES_CONNUES}
    for col, autres in config.ALIAS_ENTETES.items():
        for a in autres:
            out.setdefault(cle(a), col)
    return out


def _lettre(col: int) -> str:
    return a1(1, col + 1)[:-1]


def _colonnes_du_tableau(entetes: list, j_nom: int) -> list[tuple[str, int]]:
    """Colonnes d'un tableau, de « Salarié » vers la droite, jusqu'au bord du tableau :
    une colonne vide (séparateur), un autre tableau (MSA…) ou un en-tête déjà vu."""
    alias = _alias()
    cles = [cle(h) for h in entetes]
    out: list[tuple[str, int]] = [(config.COL_NOM, j_nom)]
    vus = {config.COL_NOM}
    j = j_nom + 1
    while j < len(entetes):
        k = cles[j]
        if not k:
            if j == j_nom + 1 and config.COL_TYPE not in vus and alias.get(cles[j + 1] if j + 1 < len(cles) else "") != config.COL_TYPE:
                out.append((config.COL_TYPE, j))  # colonne du type sans en-tête (ex. RCN)
                vus.add(config.COL_TYPE)
                j += 1
                continue
            # colonne vide : on continue seulement si une colonne attendue suit juste après
            suite = next((cles[x] for x in range(j + 1, min(j + 3, len(cles))) if cles[x]), "")
            if alias.get(suite) and alias[suite] not in vus:
                j += 1
                continue
            break
        if k == cle(config.COL_NOM) or k.startswith("msa") or k.startswith("totalmsa"):
            break
        nom = alias.get(k, " ".join(str(entetes[j]).split()))
        if nom in vus:
            if k in alias:  # en-tête déjà vu : début d'un autre tableau
                break
            base, n = nom, 2
            while nom in vus:
                nom, n = f"{base} ({n})", n + 1
        out.append((nom, j))
        vus.add(nom)
        j += 1
    return out


def analyser_onglet(onglet: str, valeurs: list[list], formules: list[list] | None = None) -> list[Table]:
    """Trouve tous les tableaux de salariés d'un onglet : chaque en-tête « Salarié »
    commence un tableau, dont le titre est la ligne juste au-dessus (ex. « LIN »)."""
    formules = formules or []
    if not valeurs:
        return []
    largeur = max(len(l) for l in valeurs)
    grille = [list(l) + [""] * (largeur - len(l)) for l in valeurs]
    k_nom = cle(config.COL_NOM)
    entetes = [(i, j) for i, l in enumerate(grille) for j, c in enumerate(l) if cle(c) == k_nom]
    lignes_entete = {i for i, _ in entetes}
    pos_entetes = set(entetes)

    tables: list[Table] = []
    noms: set[str] = set()
    for i_ent, j_nom in entetes:
        cols = _colonnes_du_tableau(grille[i_ent], j_nom)
        j_fin = max(j for _, j in cols)

        nom = ""
        for i_titre in (i_ent - 1, i_ent - 2):
            if i_titre >= 0 and i_titre not in lignes_entete:
                nom = next((" ".join(str(c).split()) for c in grille[i_titre][max(0, j_nom - 2): j_fin + 1] if not vide(c)), "")
                if nom:
                    break
        nom = nom or f"Tableau {_lettre(j_nom)}{i_ent + 1}"
        base, n = nom, 2
        while nom in noms:
            nom, n = f"{base} ({n})", n + 1
        noms.add(nom)

        lignes, numeros = [], []
        for r in range(i_ent + 1, len(grille)):
            v = grille[r][j_nom]
            debut_autre = any((x, j) in pos_entetes for x in (r, r + 1) for j in range(j_nom, j_fin + 1))
            if cle(v).startswith("total") or debut_autre:
                break
            lignes.append([grille[r][j] for _, j in cols])
            numeros.append(r + 1)

        colonnes = [c for c, _ in cols]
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
        for num in numeros:
            if num - 1 < len(formules):
                l = formules[num - 1]
                for c, j in cols:
                    cell = l[j] if j < len(l) else ""
                    if isinstance(cell, str) and cell.startswith("="):
                        cellules_formule.add((num, c))

        tables.append(Table(cle_table(onglet, nom), i_ent + 1, colonnes, dict(cols), df, cellules_formule, onglet,
                            config.canonique(nom)))
    return tables


def lire_feuille(ws) -> list[Table]:
    valeurs = ws.get_all_values(value_render_option="UNFORMATTED_VALUE")
    formules = ws.get_all_values(value_render_option="FORMULA")
    return analyser_onglet(ws.title, valeurs, formules)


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


# --------------------------------------------------------------------------- nouveau mois
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]


def nom_mois_suivant(onglet: str) -> str:
    """« BS Décembre » -> « BS Janvier », « Paie mars 2026 » -> « Paie avril 2026 »,
    « BS Décembre 2026 » -> « BS Janvier 2027 ». Sinon « <onglet> (suite) »."""
    import re

    mots = re.split(r"(\W+)", onglet)
    for i, mot in enumerate(mots):
        if cle(mot) in [cle(m) for m in MOIS]:
            n = [cle(m) for m in MOIS].index(cle(mot))
            suivant = MOIS[(n + 1) % 12]
            if mot.isupper():
                suivant = suivant.upper()
            elif mot[:1].isupper():
                suivant = suivant.capitalize()
            mots[i] = suivant
            if n == 11:  # décembre -> janvier : année suivante si elle figure dans le nom
                mots = [str(int(m) + 1) if re.fullmatch(r"(19|20)\d\d", m) else m for m in mots]
            return "".join(mots)
    return f"{onglet} (suite)"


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
        """Tous les tableaux de salariés de tous les onglets, par identifiant « onglet › nom »."""
        out: dict[str, Table] = {}
        feuilles = [ws for ws in self._sh.worksheets() if not ws.title.startswith(config.PREFIXE_ONGLETS_APP)]
        titres = [ws.title for ws in feuilles]
        if not titres:
            return out
        # Deux requêtes pour tout le classeur (valeurs + formules) au lieu de deux par onglet.
        plages = ["'" + t.replace("'", "''") + "'" for t in titres]
        try:
            from gspread.utils import fill_gaps

            def lot(rendu: str) -> list[list[list]]:
                rep = self._sh.values_batch_get(plages, params={"valueRenderOption": rendu})
                out_ = []
                for v in rep.get("valueRanges", []):
                    try:
                        out_.append(fill_gaps(v.get("values", [[]])))
                    except KeyError:
                        out_.append([[]])
                return out_

            with ThreadPoolExecutor(2) as pool:  # les deux en même temps
                valeurs, formules = pool.map(lot, ("UNFORMATTED_VALUE", "FORMULA"))
            if len(valeurs) != len(titres) or len(formules) != len(titres):
                raise ValueError("réponse incomplète")
        except Exception:  # noqa: BLE001 - repli sûr : lecture onglet par onglet
            for ws in feuilles:
                for t in lire_feuille(ws):
                    out[t.titre] = t
            return out
        for titre, v, f in zip(titres, valeurs, formules):
            for t in analyser_onglet(titre, v, f):
                out[t.titre] = t
        return out

    def _onglet(self, titre: str):
        onglet = titre.split(SEP, 1)[0]
        return self._sh.worksheet(onglet)

    def lire(self, titre: str) -> Table:
        """Relit un tableau précis (« onglet › nom »)."""
        for t in lire_feuille(self._onglet(titre)):
            if t.titre == titre:
                return t
        raise ValueError(f"Tableau « {titre} » introuvable (titre modifié dans le Google Sheet ?).")

    # -- écriture --------------------------------------------------------------------
    def ecrire(self, titre: str, modifs: list[Modif]) -> Rapport:
        rapport = Rapport()
        if not modifs:
            return rapport
        ws = self._onglet(titre)
        frais = self.lire(titre)  # relecture juste avant d'écrire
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

    @property
    def tableur(self):
        return self._sh

    def onglets(self) -> list[str]:
        return [ws.title for ws in self._sh.worksheets()]

    def nouveau_mois(self, source: str, nom: str, garder_salaries: bool = False) -> Rapport:
        """Duplique l'onglet `source` sous le nom `nom` (formules et mise en forme comprises),
        puis vide les cases de saisie de chaque tableau. Avec garder_salaries, les noms et
        types restent : les autres colonnes de saisie (ACP, jours, heures, transport…) sont vidées."""
        nom = " ".join(nom.split())
        if not nom:
            return Rapport(conflits=["Donnez un nom au nouvel onglet."])
        if nom.casefold() in {o.casefold() for o in self.onglets()}:
            return Rapport(conflits=[f"Un onglet « {nom} » existe déjà."])
        ws = self._sh.worksheet(source)
        nouveau = ws.duplicate(insert_sheet_index=ws.index + 1, new_sheet_name=nom)
        garder = {config.COL_NOM, config.COL_TYPE} if garder_salaries else set()
        data = []
        for t in lire_feuille(nouveau):
            for _, r in t.df.iterrows():
                ligne = int(r["_ligne"])
                for col in dict.fromkeys([*config.COLONNES_EDITABLES, config.COL_TRANSPORT]):  # montants du mois
                    if col in t.col_index and col not in garder and not vide(r[col]) and (ligne, col) not in t.formules:
                        data.append({"range": a1(ligne, t.col_index[col] + 1), "values": [[""]]})
        if data:
            nouveau.batch_update(data, value_input_option="USER_ENTERED")
        return Rapport(ecrites=len(data))

    def nouvelle_entreprise(self, onglet: str, modele: str, nom: str) -> Rapport:
        """Ajoute le tableau d'une nouvelle entreprise en bas de l'onglet `onglet` : copie du tableau
        `modele` (titre, en-têtes, formules, mise en forme, ligne Total), renommé et vidé de sa saisie."""
        nom = " ".join(str(nom or "").split())
        if not nom:
            return Rapport(conflits=["Donnez le nom de l'entreprise."])
        ws = self._sh.worksheet(onglet)
        valeurs = ws.get_all_values(value_render_option="UNFORMATTED_VALUE")
        tables_o = analyser_onglet(onglet, valeurs, ws.get_all_values(value_render_option="FORMULA"))
        if any(config.meme_entreprise(t.nom, nom) for t in tables_o):
            return Rapport(conflits=[f"L'entreprise « {config.canonique(nom)} » existe déjà dans « {onglet} »."])
        t = next((x for x in tables_o if x.titre == modele), tables_o[0] if tables_o else None)
        if t is None:
            return Rapport(conflits=[f"Aucun tableau à copier dans « {onglet} »."])
        j_nom = t.col_index[config.COL_NOM]
        j0, j_fin = max(0, j_nom - 2), max(t.col_index.values())
        i_ent = t.ligne_entete - 1  # en-tête (base 0)

        def texte(i, j):
            return i < len(valeurs) and j < len(valeurs[i]) and not vide(valeurs[i][j])

        i_titre = next((i for i in (i_ent - 1, i_ent - 2) if i >= 0 and any(texte(i, j) for j in range(j0, j_fin + 1))),
                       i_ent)
        j_titre = next((j for j in range(j0, j_fin + 1) if texte(i_titre, j)), j_nom) if i_titre < i_ent else None
        i_fin = int(t.df["_ligne"].max()) - 1 if len(t.df) else i_ent
        if i_fin + 1 < len(valeurs) and cle(valeurs[i_fin + 1][j_nom] if j_nom < len(valeurs[i_fin + 1]) else "") \
                .startswith("total"):
            i_fin += 1
        hauteur = i_fin - i_titre + 1
        dest = len(valeurs) + 2  # deux lignes vides sous ce qui existe
        if dest + hauteur > ws.row_count:
            ws.add_rows(dest + hauteur - ws.row_count + 5)
        zone = {"startColumnIndex": j0, "endColumnIndex": j_fin + 1, "sheetId": ws.id}
        self._sh.batch_update({"requests": [{"copyPaste": {
            "source": {**zone, "startRowIndex": i_titre, "endRowIndex": i_fin + 1},
            "destination": {**zone, "startRowIndex": dest, "endRowIndex": dest + hauteur},
            "pasteType": "PASTE_NORMAL", "pasteOrientation": "NORMAL"}}]})
        decal = dest - i_titre
        data = []
        if j_titre is not None:
            data.append({"range": a1(dest + 1, j_titre + 1), "values": [[nom]]})
        else:  # pas de ligne de titre dans le modèle : on l'écrit au-dessus de l'en-tête
            data.append({"range": a1(dest, j_nom + 1), "values": [[nom]]})
        for _, r in t.df.iterrows():
            ligne = int(r["_ligne"])
            for col in config.COLONNES_EDITABLES:
                if col in t.col_index and not vide(r[col]) and (ligne, col) not in t.formules:
                    data.append({"range": a1(ligne + decal, t.col_index[col] + 1), "values": [[""]]})
        ws.batch_update(data, value_input_option="USER_ENTERED")
        return Rapport(ecrites=len(data))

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
