"""Indemnités kilométriques des salariés : deux pages par année dans le Google Sheet des cotisations.

« Indemnités km 2027 » : une ligne par salarié, les km saisis mois par mois, tout le reste en formules.
« Barème km 2027 » : les taux, à corriger là quand un nouveau barème sort ; les formules suivent.

Le barème porte sur les km de toute l'année : l'indemnité d'un mois est donc celle des km cumulés à la fin du mois,
moins celle des km cumulés à la fin du mois précédent. Le passage d'une tranche se régularise tout seul.

Les formules séparent leurs arguments par « ; » et ne contiennent aucun nombre à virgule : elles sont ainsi lues de la
même façon par un Google Sheet réglé en français ou en anglais.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import config
from cotisations import Cellule, Cotisations, grille_depuis_api, lettre, norm, vide

MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
# Barème fiscal des voitures : (libellé, CV, taux jusqu'à 5 000 km, taux jusqu'à 20 000 km, forfait, taux au-delà)
BAREME = [("3 CV et moins", 3, 0.529, 0.316, 1065, 0.370),
          ("4 CV", 4, 0.606, 0.340, 1330, 0.407),
          ("5 CV", 5, 0.636, 0.357, 1395, 0.427),
          ("6 CV", 6, 0.665, 0.374, 1457, 0.447),
          ("7 CV et plus", 7, 0.697, 0.394, 1515, 0.470)]
SEUIL_1, SEUIL_2, MAJORATION = 5000, 20000, 0.20
SOURCE = ("Source : barème voitures relevé le 02/01/2027 sur legisocial.fr (page « indemnités kilométriques 2027 ») et "
          "urssaf.fr. À vérifier à chaque nouveau barème, en général au printemps.")
LIGNES = 200  # lignes prêtes à remplir à la création
L_ENTETE, L_DEBUT = 3, 4  # numéros de ligne dans le Google Sheet

# Colonnes (A = 0)
NOM, ENT, CV, ELEC, KM_AN, IND_AN, KM, IND = 0, 1, 2, 3, 4, 5, 6, 18
TAUX_1, TAUX_2, FORFAIT, TAUX_3, COEF, CUMUL = 30, 31, 32, 33, 34, 35
NB_COL = CUMUL + 12

NUIT = {"red": 23 / 255, "green": 42 / 255, "blue": 73 / 255}
BLANC = {"red": 1, "green": 1, "blue": 1}
SAISIE = {"red": 1, "green": 0.97, "blue": 0.88}  # fond des cases à remplir
GRIS = {"red": 0.95, "green": 0.95, "blue": 0.96}
F_EUROS = '#,##0.00 "€";-#,##0.00 "€";"–"'
F_KM = "#,##0.##"


def page_tableau(annee: int) -> str:
    return f"Indemnités km {annee}"


def page_bareme(annee: int) -> str:
    return f"Barème km {annee}"


def titres() -> list[str]:
    return (["Salarié", "Entreprise", "Chevaux fiscaux", "Électrique", "Km année", "Indemnité année"]
            + [f"Km {m}" for m in MOIS] + [f"Indemnité {m}" for m in MOIS]
            + ["Taux 1", "Taux 2", "Forfait", "Taux 3", "Coefficient"] + [f"Cumul {m}" for m in MOIS])


def formules(r: int, annee: int) -> dict[int, str]:
    """Formules de la ligne r : {colonne: formule}."""
    b = f"'{page_bareme(annee)}'!"
    f = {KM_AN: f'=IF(COUNT($G{r}:$R{r})=0;"";SUM($G{r}:$R{r}))',
         IND_AN: f'=IF($C{r}="";"";{lettre(CUMUL + 11)}{r})',
         COEF: f'=IF($C{r}="";"";IF($D{r}="Oui";1+{b}$B$11;1))'}
    for i, col in enumerate((TAUX_1, TAUX_2, FORFAIT, TAUX_3)):  # 3 CV au moins, 7 CV et plus = dernière ligne
        f[col] = f'=IF($C{r}="";"";VLOOKUP(MAX($C{r};{b}$B$4);{b}$B$4:$F$8;{i + 2};TRUE))'
    t1, t2, fo, t3, co_ = (f"${lettre(c)}{r}" for c in (TAUX_1, TAUX_2, FORFAIT, TAUX_3, COEF))
    for m in range(12):
        km = f"SUM($G{r}:{lettre(KM + m)}{r})"
        f[CUMUL + m] = (f'=IF($C{r}="";"";ROUND({co_}*IF({km}<={b}$B$9;{km}*{t1};'
                        f'IF({km}<={b}$B$10;{km}*{t2}+{fo};{km}*{t3}));2))')
        avant = f"-{lettre(CUMUL + m - 1)}{r}" if m else ""
        f[IND + m] = f'=IF($C{r}="";"";ROUND({lettre(CUMUL + m)}{r}{avant};2))'
    return f


# --------------------------------------------------------------------------- écriture
def _cel(v: Any, texte: bool = False) -> dict:
    if vide(v):
        return {}
    if isinstance(v, str):
        return {"userEnteredValue": {"formulaValue" if v.startswith("=") and not texte else "stringValue": v}}
    return {"userEnteredValue": {"numberValue": v}}


def _zone(feuille: int, l1: int, l2: int, c1: int, c2: int) -> dict:
    """Lignes l1 à l2 (numéros du Google Sheet, comprises), colonnes c1 à c2 (A = 0, comprises)."""
    return {"sheetId": feuille, "startRowIndex": l1 - 1, "endRowIndex": l2, "startColumnIndex": c1, "endColumnIndex": c2 + 1}


def _valeurs(feuille: int, ligne: int, lignes: list[list], col: int = 0, texte: bool = False) -> dict:
    """texte=True pour les noms : écrits tels quels, jamais lus comme une formule."""
    return {"updateCells": {"start": {"sheetId": feuille, "rowIndex": ligne - 1, "columnIndex": col},
                            "rows": [{"values": [_cel(v, texte) for v in x]} for x in lignes], "fields": "userEnteredValue"}}


def _format(zone: dict, **f) -> dict:
    return {"repeatCell": {"range": zone, "cell": {"userEnteredFormat": f},
                           "fields": ",".join(f"userEnteredFormat.{k}" for k in f)}}


def _nombre(motif: str) -> dict:
    return {"type": "NUMBER", "pattern": motif}


def _largeur(feuille: int, c1: int, c2: int, px: int) -> dict:
    return {"updateDimensionProperties": {"range": {"sheetId": feuille, "dimension": "COLUMNS", "startIndex": c1,
                                                    "endIndex": c2 + 1}, "properties": {"pixelSize": px}, "fields": "pixelSize"}}


def _lignes_salaries(feuille: int, annee: int, l1: int, l2: int) -> list[dict]:
    """Formules, formats et listes déroulantes des lignes l1 à l2 (sans les valeurs saisies)."""
    lignes = []
    for r in range(l1, l2 + 1):
        f = formules(r, annee)
        lignes.append([f.get(c) for c in range(KM_AN, NB_COL)])

    def regle(zone, condition, message):
        return {"setDataValidation": {"range": zone, "rule": {"condition": condition, "strict": True,
                                                             "showCustomUi": True, "inputMessage": message}}}
    return [
        _valeurs(feuille, l1, [x[:2] for x in lignes], KM_AN),
        _valeurs(feuille, l1, [x[IND - KM_AN:] for x in lignes], IND),
        _format(_zone(feuille, l1, l2, NOM, ELEC), backgroundColor=SAISIE),
        _format(_zone(feuille, l1, l2, CV, ELEC), horizontalAlignment="CENTER"),
        _format(_zone(feuille, l1, l2, KM_AN, KM_AN), numberFormat=_nombre(F_KM), textFormat={"bold": True}),
        _format(_zone(feuille, l1, l2, IND_AN, IND_AN), numberFormat=_nombre(F_EUROS), textFormat={"bold": True}),
        _format(_zone(feuille, l1, l2, KM, KM + 11), numberFormat=_nombre(F_KM), backgroundColor=SAISIE),
        _format(_zone(feuille, l1, l2, IND, IND + 11), numberFormat=_nombre(F_EUROS)),
        _format(_zone(feuille, l1, l2, TAUX_1, COEF), numberFormat=_nombre("#,##0.000")),
        _format(_zone(feuille, l1, l2, CUMUL, CUMUL + 11), numberFormat=_nombre(F_EUROS)),
        regle(_zone(feuille, l1, l2, CV, CV), {"type": "NUMBER_BETWEEN", "values": [
            {"userEnteredValue": "1"}, {"userEnteredValue": "99"}]}, "Case P.6 de la carte grise, par exemple 5."),
        regle(_zone(feuille, l1, l2, ELEC, ELEC), {"type": "ONE_OF_LIST", "values": [
            {"userEnteredValue": "Oui"}, {"userEnteredValue": "Non"}]}, "Oui pour une voiture 100 % électrique."),
        regle(_zone(feuille, l1, l2, KM, KM + 11), {"type": "NUMBER_GREATER_THAN_EQ", "values": [
            {"userEnteredValue": "0"}]}, "Km professionnels du mois, avec la voiture personnelle."),
    ]


def requetes_bareme(annee: int, feuille: int) -> list[dict]:
    return [
        {"addSheet": {"properties": {"sheetId": feuille, "title": page_bareme(annee),
                                     "gridProperties": {"rowCount": 20, "columnCount": 6}}}},
        _valeurs(feuille, 1, [
            [f"Barème kilométrique voitures {annee}"],
            ["Cases à fond crème : à corriger si le barème change. Le tableau des salariés se recalcule."],
            ["Puissance", "À partir de (CV)", "Taux 1 (premier seuil)", "Taux 2 (entre les seuils)",
             "Forfait ajouté au taux 2 (€)", "Taux 3 (au-delà)"],
            *[list(x) for x in BAREME],
            ["Premier seuil (km par an)", SEUIL_1], ["Second seuil (km par an)", SEUIL_2],
            ["Majoration électrique", MAJORATION], [SOURCE]]),
        _format(_zone(feuille, 1, 1, 0, 5), textFormat={"bold": True, "fontSize": 14}),
        _format(_zone(feuille, 3, 3, 0, 5), backgroundColor=NUIT, wrapStrategy="WRAP", verticalAlignment="MIDDLE",
                textFormat={"bold": True, "foregroundColor": BLANC}),
        _format(_zone(feuille, 4, 8, 1, 5), backgroundColor=SAISIE),
        _format(_zone(feuille, 9, 11, 1, 1), backgroundColor=SAISIE),
        *[_format(_zone(feuille, 4, 8, c, c), numberFormat=_nombre("0.000")) for c in (2, 3, 5)],
        _format(_zone(feuille, 4, 8, 4, 4), numberFormat=_nombre("#,##0")),
        _format(_zone(feuille, 9, 10, 1, 1), numberFormat=_nombre("#,##0")),
        _format(_zone(feuille, 11, 11, 1, 1), numberFormat={"type": "PERCENT", "pattern": "0%"}),
        _largeur(feuille, 0, 0, 200), _largeur(feuille, 1, 5, 130),
    ]


def requetes_tableau(annee: int, feuille: int, salaries: list[tuple[str, str]]) -> list[dict]:
    fin = L_DEBUT - 1 + max(LIGNES, len(salaries))
    total = ["" for _ in range(NB_COL)]
    total[NOM], total[ELEC] = f"Indemnités kilométriques {annee}", "Total"
    for c in [KM_AN, IND_AN, *range(KM, IND + 12)]:
        total[c] = f"=SUM({lettre(c)}{L_DEBUT}:{lettre(c)})"
    groupes = ["" for _ in range(NB_COL)]
    groupes[NOM] = "À remplir : cases à fond crème"
    groupes[KM], groupes[IND] = "Km professionnels du mois", "Indemnité du mois (calculée)"
    groupes[TAUX_1], groupes[CUMUL] = "Barème appliqué", "Indemnité cumulée depuis janvier"
    return [
        {"addSheet": {"properties": {"sheetId": feuille, "title": page_tableau(annee), "gridProperties": {
            "rowCount": fin, "columnCount": NB_COL, "frozenRowCount": L_ENTETE, "frozenColumnCount": 1}}}},
        _valeurs(feuille, 1, [total, groupes, titres()]),
        *_lignes_salaries(feuille, annee, L_DEBUT, fin),
        *([_valeurs(feuille, L_DEBUT, [list(x) for x in salaries], texte=True)] if salaries else []),
        _format(_zone(feuille, 1, 1, 0, NB_COL - 1), textFormat={"bold": True}),
        _format(_zone(feuille, 1, 1, NOM, NOM), textFormat={"bold": True, "fontSize": 12}, wrapStrategy="WRAP"),
        _format(_zone(feuille, 1, 1, KM_AN, IND + 11), numberFormat=_nombre(F_KM)),
        _format(_zone(feuille, 1, 1, IND_AN, IND_AN), numberFormat=_nombre(F_EUROS)),
        _format(_zone(feuille, 1, 1, IND, IND + 11), numberFormat=_nombre(F_EUROS)),
        _format(_zone(feuille, 2, 2, 0, NB_COL - 1), backgroundColor=GRIS, textFormat={"italic": True}),
        _format(_zone(feuille, 3, 3, 0, NB_COL - 1), backgroundColor=NUIT, wrapStrategy="WRAP",
                verticalAlignment="MIDDLE", horizontalAlignment="CENTER",
                textFormat={"bold": True, "foregroundColor": BLANC}),
        _largeur(feuille, NOM, NOM, 190), _largeur(feuille, ENT, ENT, 160), _largeur(feuille, CV, KM_AN, 90),
        _largeur(feuille, IND_AN, IND_AN, 110), _largeur(feuille, KM, KM + 11, 75), _largeur(feuille, IND, IND + 11, 95),
        # Colonnes de calcul, à droite : regroupées (bouton « + » pour les voir)
        {"addDimensionGroup": {"range": {"sheetId": feuille, "dimension": "COLUMNS", "startIndex": TAUX_1, "endIndex": NB_COL}}},
        {"updateDimensionGroup": {"dimensionGroup": {"range": {"sheetId": feuille, "dimension": "COLUMNS",
                                                               "startIndex": TAUX_1, "endIndex": NB_COL},
                                                     "depth": 1, "collapsed": True}, "fields": "collapsed"}},
    ]


# --------------------------------------------------------------------------- lecture
@dataclass
class Ligne:
    ligne: int
    nom: str
    entreprise: str
    cv: float | None
    electrique: bool
    km: list[float]  # 12 mois
    indemnites: list[float | None]  # 12 mois ; None = pas calculée
    total: float | None

    @property
    def km_annee(self) -> float:
        return sum(self.km)

    @property
    def souci(self) -> str:
        if not self.km_annee:
            return ""
        if self.cv is None:
            return "chevaux fiscaux à remplir"
        if self.total is None or None in self.indemnites:
            return "formule effacée ou en erreur"
        return ""


@dataclass
class Tableau:
    annee: int
    feuille: int  # identifiant de la page (gid)
    lignes: list[Ligne] = field(default_factory=list)
    libres: list[int] = field(default_factory=list)  # lignes prêtes, encore vides
    fin: int = L_DEBUT - 1  # dernière ligne de la page
    col_nom: int = NOM
    col_ent: int = ENT
    colonnes: dict[str, int] = field(default_factory=dict)  # titre normalisé -> colonne
    deplacee: bool = False  # des colonnes ont été déplacées dans le Google Sheet


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and not vide(v) else None


def analyser(annee: int, feuille: int, grille: dict[tuple[int, int], Cellule], fin: int | None = None) -> Tableau:
    """Retrouve les colonnes par leur titre : en déplacer une dans le Google Sheet ne casse rien."""
    derniere = fin or max((r for r, _ in grille), default=0)
    entete = next((r for r in range(1, 11) if norm(grille.get((r, 0), Cellule()).valeur) == "salarie"), None)
    if entete is None:
        raise ValueError(f"Ligne de titres « Salarié » introuvable dans la page « {page_tableau(annee)} ».")
    col = {norm(cel.valeur): c for (r, c), cel in grille.items() if r == entete and not vide(cel.valeur)}
    manquants = [t for t in titres()[:TAUX_1] if norm(t) not in col]
    if manquants:
        raise ValueError(f"Colonnes introuvables dans la page « {page_tableau(annee)} » : {', '.join(manquants)}.")

    def val(r: int, titre: str) -> Any:
        return grille.get((r, col[norm(titre)]), Cellule()).valeur

    t = Tableau(annee, feuille, fin=derniere, col_nom=col["salarie"], col_ent=col["entreprise"], colonnes=col,
                deplacee=any(col[norm(x)] != c for c, x in enumerate(titres()[:TAUX_1])))
    for r in range(entete + 1, derniere + 1):
        km = [_num(val(r, f"Km {m}")) for m in MOIS]
        nom, ent, cv = val(r, "Salarié"), val(r, "Entreprise"), val(r, "Chevaux fiscaux")
        if vide(nom):
            if vide(ent) and vide(cv) and not any(km):
                t.libres.append(r)
                continue
            nom = f"Ligne {r} sans nom"
        t.lignes.append(Ligne(r, " ".join(str(nom).split()), config.canonique("" if vide(ent) else str(ent)), _num(cv),
                              norm(val(r, "Électrique")) == "oui", [x or 0.0 for x in km],
                              [_num(val(r, f"Indemnité {m}")) for m in MOIS], _num(val(r, "Indemnité année"))))
    return t


def de_entreprise(t: Tableau, nom: str) -> list[Ligne]:
    """Lignes de l'entreprise, plus celles dont l'entreprise n'est pas remplie."""
    return [x for x in t.lignes if not x.entreprise or config.meme_entreprise(x.entreprise, nom)]


def absents(t: Tableau | None, noms: list[str], entreprise: str) -> list[str]:
    """Salariés qui n'ont pas encore de ligne pour cette entreprise."""
    vus = {norm(x.nom) for x in de_entreprise(t, entreprise)} if t else set()
    return [n for n in dict.fromkeys(noms) if norm(n) and norm(n) not in vus]


class Indemnites:
    def __init__(self, cotisations: Cotisations):
        self._sh = cotisations._sh

    def _pages(self) -> dict[str, Any]:
        return {ws.title: ws for ws in self._sh.worksheets()}

    def lire(self, annee: int) -> Tableau | None:
        """Le tableau de l'année, ou None s'il n'est pas encore créé."""
        return self._lire(annee)[0]

    def _lire(self, annee: int) -> tuple[Tableau | None, dict[tuple[int, int], Cellule]]:
        ws = self._pages().get(page_tableau(annee))
        if ws is None:
            return None, {}
        rep = self._sh.fetch_sheet_metadata(params={
            "ranges": f"'{ws.title}'", "includeGridData": "true",
            "fields": "sheets(data(startRow,startColumn,rowData(values(formattedValue,effectiveValue,userEnteredValue))))"})
        feuilles = rep.get("sheets", [])
        grille = grille_depuis_api(feuilles[0]) if feuilles else {}
        return analyser(annee, ws.id, grille, ws.row_count), grille

    def enregistrer(self, annee: int, saisies: list[tuple[Ligne, dict[str, Any]]]) -> tuple[int, list[str]]:
        """Écrit les cases saisies ({titre de colonne: valeur}, None = vider la case). La page est relue juste avant :
        une ligne qui n'est plus celle du salarié, ou une case devenue formule, n'est pas touchée.
        Renvoie le nombre de cases écrites et les refus."""
        t, grille = self._lire(annee)
        if t is None:
            raise ValueError(f"La page « {page_tableau(annee)} » n'existe plus.")
        actuelles = {x.ligne: x for x in t.lignes}
        requetes, refus = [], []
        for x, valeurs in saisies:
            a = actuelles.get(x.ligne)
            if a is None or (norm(a.nom), norm(a.entreprise)) != (norm(x.nom), norm(x.entreprise)):
                refus.append(f"{x.nom} (sa ligne a bougé dans le Google Sheet)")
                continue
            for titre, v in valeurs.items():
                c = t.colonnes[norm(titre)]
                if grille.get((x.ligne, c), Cellule()).formule is not None:
                    refus.append(f"{x.nom}, {titre} (la case contient une formule)")
                else:
                    requetes.append(_valeurs(t.feuille, x.ligne, [[v]], c, True))
        if requetes:
            self._sh.batch_update({"requests": requetes})
        return len(requetes), refus

    def creer(self, annee: int, salaries: list[tuple[str, str]]) -> None:
        """Crée les deux pages d'un seul coup : tout est écrit, ou rien. Une page qui existe n'est jamais touchée."""
        pages = self._pages()
        if page_tableau(annee) in pages:
            raise ValueError(f"La page « {page_tableau(annee)} » existe déjà.")
        prises = {ws.id for ws in pages.values()}
        ids = (i for i in range(annee * 100, annee * 100 + 1000) if i not in prises)
        requetes = [] if page_bareme(annee) in pages else requetes_bareme(annee, next(ids))
        self._sh.batch_update({"requests": requetes + requetes_tableau(annee, next(ids), salaries)})

    def ajouter(self, annee: int, salaries: list[tuple[str, str]]) -> int:
        """Ajoute les salariés sur les premières lignes vides, après relecture ; agrandit la page s'il en manque."""
        t = self.lire(annee)
        if t is None:
            raise ValueError(f"La page « {page_tableau(annee)} » n'existe plus.")
        salaries = [(n, e) for n, e in salaries if absents(t, [n], e)]
        if not salaries:
            return 0
        libres, requetes = list(t.libres), []
        manque = len(salaries) - len(libres)
        if manque > 0:
            if t.deplacee:  # les formules des nouvelles lignes tomberaient dans les mauvaises colonnes
                raise ValueError("il n'y a plus assez de lignes vides, et des colonnes ont été déplacées. Dans le Google "
                                 "Sheet, recopiez la dernière ligne vers le bas, puis recommencez.")
            requetes.append({"appendDimension": {"sheetId": t.feuille, "dimension": "ROWS", "length": manque}})
            requetes += _lignes_salaries(t.feuille, annee, t.fin + 1, t.fin + manque)
            libres += range(t.fin + 1, t.fin + manque + 1)
        for (n, e), r in zip(salaries, libres):
            requetes += [_valeurs(t.feuille, r, [[n]], t.col_nom, True), _valeurs(t.feuille, r, [[e]], t.col_ent, True)]
        self._sh.batch_update({"requests": requetes})
        return len(salaries)
