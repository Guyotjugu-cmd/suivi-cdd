"""Dossier comptable : fiche de chaque entreprise, suivi des factures, contrôle du mois et export.

Tout est facultatif : une information inconnue reste vide et peut être ajoutée plus tard.
Les données sont rangées dans deux onglets du Google Sheet, créés au premier enregistrement
(« ROTTA - Fiches » et « ROTTA - Factures »). Ces onglets sont ignorés par la lecture des tableaux de paie.
L'application prépare le dossier ; elle ne tient pas la comptabilité.
"""
from __future__ import annotations

import io
import re
import unicodedata
from datetime import date, datetime, timedelta
from typing import Any, Callable

import config
import drive
from sheets import a1, cle, egal, to_float, valeur_pour_sheet, vide

ONGLET_FICHES = config.PREFIXE_ONGLETS_APP + "Fiches"
ONGLET_FACTURES = config.PREFIXE_ONGLETS_APP + "Factures"

REGIMES_TVA = ["Franchise en base", "Réel simplifié", "Réel normal mensuel", "Réel normal trimestriel",
               "Régime simplifié agricole", "Autre"]
CHAMPS_FICHE = ["Forme juridique", "SIRET", "N° TVA", "Régime de TVA", "Date de clôture", "Adresse", "Dirigeant",
                "E-mail", "Téléphone", "Expert-comptable", "E-mail expert-comptable", "Logiciel comptable",
                "Pièces attendues", "Notes"]
COLONNES_FICHE = ["Entreprise"] + CHAMPS_FICHE + ["Modifié le"]
# Champs utiles au dossier (les autres sont du confort) : sert seulement au compteur « x / n ».
CHAMPS_UTILES = ["Forme juridique", "SIRET", "Régime de TVA", "Date de clôture", "Adresse", "Dirigeant", "E-mail",
                 "Expert-comptable"]

MONTANTS = ["HT", "TVA", "TTC"]
CHAMPS_FACTURE = ["Sens", "Tiers", "N° facture", "Date", "HT", "TVA", "TTC", "Payée", "Notes", "TVA récupérable"]
COLONNES_FACTURE = ["Id", "Entreprise", "Document"] + CHAMPS_FACTURE + ["Modifié le"]


# --------------------------------------------------------------------------- petits outils
def nombre(v: Any) -> float | None:
    if vide(v):
        return None
    x = to_float(v)
    return None if x != x else round(x, 2)


def en_date(v: Any) -> date | None:
    """Date d'une case : date, « 2026-11-30 », « 30/11/2026 » ou numéro de jour de Google Sheets."""
    if vide(v) or isinstance(v, bool) or str(v) == "NaT":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        if isinstance(v, (int, float)):
            return date(1899, 12, 30) + timedelta(days=int(v)) if 30000 < v < 80000 else None
        s = str(v).strip()
        if m := re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", s):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})(?:[ T].*)?", s):
            return date(int(m[3]) + (2000 if len(m[3]) == 2 else 0), int(m[2]), int(m[1]))
    except (ValueError, OverflowError):
        pass
    return None


def texte(v: Any) -> str:
    if vide(v):
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def siret_douteux(s: str) -> str:
    """Message si le SIRET semble mal recopié, sinon "" (un SIRET vide est accepté)."""
    if not str(s or "").strip():
        return ""
    chiffres = re.sub(r"\s", "", str(s))
    if not re.fullmatch(r"\d{14}", chiffres):
        return "Un SIRET contient 14 chiffres."
    if chiffres.startswith("356000000"):  # La Poste : règle de contrôle différente
        return ""
    total = 0
    for i, c in enumerate(chiffres):
        n = int(c) * (2 if i % 2 == 0 else 1)
        total += n - 9 if n > 9 else n
    return "" if total % 10 == 0 else "Ce SIRET semble contenir une erreur de frappe."


def pieces(texte_: Any) -> list[str]:
    """Pièces attendues chaque mois : une par ligne."""
    return list(dict.fromkeys(l.strip() for l in str(texte_ or "").splitlines() if l.strip()))


# --------------------------------------------------------------------------- Google Sheet
class Registre:
    """Lignes « nom de colonne -> valeur » dans un onglet dont la première ligne porte les titres."""

    def __init__(self, tableur):
        self._sh = tableur

    def _onglet(self, titre: str):
        return next((w for w in self._sh.worksheets() if w.title == titre), None)

    @staticmethod
    def _analyser(valeurs: list[list]) -> tuple[list[str], list[dict]]:
        titres = [str(t).strip() for t in valeurs[0]] if valeurs else []
        lignes = []
        for i, l in enumerate(valeurs[1:], start=2):
            d = {t: (l[j] if j < len(l) else "") for j, t in enumerate(titres) if t}
            if any(not vide(v) for v in d.values()):
                lignes.append({**d, "_ligne": i})
        return titres, lignes

    def lire(self, titre: str) -> list[dict]:
        ws = self._onglet(titre)
        if ws is None:
            return []
        return self._analyser(ws.get_all_values(value_render_option="UNFORMATTED_VALUE"))[1]

    def lire_tous(self, titres: list[str]) -> list[list[dict]]:
        """Plusieurs onglets en une seule requête (sinon un par un)."""
        presents = {w.title for w in self._sh.worksheets()}
        voulus = [t for t in titres if t in presents]
        if not voulus:
            return [[] for _ in titres]
        try:
            rep = self._sh.values_batch_get(["'" + t.replace("'", "''") + "'" for t in voulus],
                                            params={"valueRenderOption": "UNFORMATTED_VALUE"})["valueRanges"]
            if len(rep) != len(voulus):
                raise ValueError("réponse incomplète")
            lus = {t: self._analyser(r.get("values", []))[1] for t, r in zip(voulus, rep)}
        except Exception:  # noqa: BLE001 - repli sûr : lecture onglet par onglet
            lus = {t: self.lire(t) for t in voulus}
        return [lus.get(t, []) for t in titres]

    def ecrire(self, titre: str, colonnes: list[str], identite: Callable[[dict], str], lignes: list[dict]) -> int:
        """Met à jour les lignes déjà présentes (même identité) et ajoute les autres. Seules les cases
        fournies et différentes sont écrites. Renvoie le nombre de lignes touchées."""
        if not lignes:
            return 0
        ws = self._onglet(titre)
        if ws is None:
            ws = self._sh.add_worksheet(title=titre, rows=1000, cols=max(26, len(colonnes)))
        valeurs = ws.get_all_values(value_render_option="UNFORMATTED_VALUE")  # relu juste avant d'écrire
        titres, presentes = self._analyser(valeurs)
        while titres and not titres[-1]:
            titres.pop()
        data = []
        for c in colonnes:
            if c not in titres:
                titres.append(c)
                data.append({"range": a1(1, len(titres)), "values": [[c]]})
        par_id = {}
        for l in presentes:
            par_id.setdefault(identite(l), l)
        suivante = max([1] + [l["_ligne"] for l in presentes]) + 1
        touchees = 0
        for l in lignes:
            avant = par_id.get(identite(l))
            changees = {c: v for c, v in l.items() if c in colonnes and c != "Modifié le"
                        and not egal((avant or {}).get(c), v)}
            if not changees:
                continue
            if avant is None:
                num, suivante = suivante, suivante + 1
                par_id[identite(l)] = {**l, "_ligne": num}
            else:
                num = avant["_ligne"]
            changees["Modifié le"] = date.today().isoformat()
            for c, v in changees.items():
                data.append({"range": a1(num, titres.index(c) + 1), "values": [[valeur_pour_sheet(v)]]})
            touchees += 1
        if touchees:
            if suivante > ws.row_count:
                ws.add_rows(suivante - ws.row_count + 200)
            # RAW : ce qui est tapé reste tel quel (un SIRET garde ses zéros, « =… » n'est pas une formule)
            ws.batch_update(data, value_input_option="RAW")
        return touchees

    def remplacer(self, titre: str, colonnes: list[str], lignes: list[dict]) -> None:
        """Réécrit tout l'onglet en une seule fois (import de fichiers)."""
        ws = self._onglet(titre)
        if ws is None:
            ws = self._sh.add_worksheet(title=titre, rows=max(1000, len(lignes) + 100), cols=max(26, len(colonnes)))
            avant = 0
        else:
            avant = len(ws.get_all_values(value_render_option="UNFORMATTED_VALUE"))
        grille = [colonnes] + [[valeur_pour_sheet(l.get(c)) for c in colonnes] for l in lignes]
        grille += [[""] * len(colonnes)] * (avant - len(grille))  # efface les anciennes lignes en trop
        if len(grille) > ws.row_count:
            ws.add_rows(len(grille) - ws.row_count + 200)
        ws.batch_update([{"range": f"A1:{a1(len(grille), len(colonnes))}", "values": grille}],
                        value_input_option="RAW")

    # -- fiches et factures ----------------------------------------------------------
    def fiches(self) -> dict[str, dict]:
        """Fiches par nom d'entreprise (orthographe corrigée)."""
        out: dict[str, dict] = {}
        for l in self.lire(ONGLET_FICHES):
            nom = config.canonique(texte(l.get("Entreprise")))
            if nom:
                f = {c: texte(l.get(c)) for c in CHAMPS_FICHE}
                if f["SIRET"].isdigit():
                    f["SIRET"] = f["SIRET"].zfill(14)
                if j := en_date(l.get("Date de clôture")) if isinstance(l.get("Date de clôture"), (int, float)) else None:
                    f["Date de clôture"] = f"{j:%d/%m}"
                out.setdefault(_cle_ent(nom), f)
        return out

    def enregistrer_fiche(self, entreprise: str, fiche: dict) -> int:
        ligne = {"Entreprise": config.canonique(entreprise), **{c: fiche.get(c, "") for c in CHAMPS_FICHE if c in fiche}}
        return self.ecrire(ONGLET_FICHES, COLONNES_FICHE, lambda l: _cle_ent(texte(l.get("Entreprise"))), [ligne])

    def factures(self) -> dict[str, dict]:
        """Informations saisies, par identifiant du document sur le Drive."""
        return {texte(l.get("Id")): l for l in self.lire(ONGLET_FACTURES) if texte(l.get("Id"))}

    def enregistrer_factures(self, lignes: list[dict]) -> int:
        return self.ecrire(ONGLET_FACTURES, COLONNES_FACTURE, lambda l: texte(l.get("Id")), lignes)


def _cle_ent(nom: str) -> str:
    return cle(config.canonique(nom))


def fiche_de(fiches: dict[str, dict], entreprise: str) -> dict:
    return fiches.get(_cle_ent(entreprise)) or {c: "" for c in CHAMPS_FICHE}


# --------------------------------------------------------------------------- factures
def tiers_du_nom(nom: str) -> str:
    """« Avia (01-12-26) - 45,50 €.pdf » -> « Avia » (proposition, à vérifier)."""
    s = re.sub(r"\.[A-Za-z0-9]{2,4}$", "", str(nom or ""))
    s = re.sub(r"\d+(?:[.,]\d{1,2})?\s*€", " ", s)
    s = re.sub(r"20\d\d-\d\d-\d\d|(?<!\d)\d{1,2}[/\-:._ ]\d{1,2}[/\-:._ ](?:\d{4}|\d{2})(?!\d)", " ", s)
    s = re.sub(r"\(\s*\)", " ", s)
    return re.sub(r"\s+", " ", s).strip(" -–_·.")


def facture(doc: dict, saisie: dict | None) -> dict:
    """Une facture : ce qui a été saisi, sinon ce que le nom du document permet de proposer."""
    if saisie:
        payee = cle(texte(saisie.get("Payée")))
        f = {"Sens": "Vente" if cle(texte(saisie.get("Sens"))) == "vente" else "Achat",
             "Tiers": texte(saisie.get("Tiers")), "N° facture": texte(saisie.get("N° facture")),
             "Date": en_date(saisie.get("Date")), **{m: nombre(saisie.get(m)) for m in MONTANTS},
             "Payée": True if payee == "oui" else False if payee == "non" else None,
             "Notes": texte(saisie.get("Notes")), "TVA récupérable": texte(saisie.get("TVA récupérable"))}
    else:
        f = {"Sens": "Achat", "Tiers": tiers_du_nom(doc.get("nom", "")), "N° facture": "",
             "Date": drive.date_du_nom(doc.get("nom", "")), "HT": None, "TVA": None,
             "TTC": drive.montant_du_nom(doc.get("nom", "")), "Payée": None, "Notes": "",
             "TVA récupérable": ""}
    return {"Id": doc.get("id", ""), "Document": doc.get("nom", ""), "Url": doc.get("url", ""), **f}


def periode(doc: dict, f: dict) -> tuple[int, int] | None:
    """Mois de la facture : sa date, sinon le mois où le document est classé."""
    if f["Date"]:
        return f["Date"].year, f["Date"].month
    annee, mois = drive.classement(doc)
    return (int(annee), int(mois[:2])) if str(annee).isdigit() and str(mois)[:2].isdigit() else None


def completer(f: dict) -> dict:
    """Calcule le troisième montant quand deux sont connus."""
    ht, tva, ttc = (nombre(f.get(m)) for m in MONTANTS)
    if ht is not None and tva is not None and ttc is None:
        ttc = round(ht + tva, 2)
    elif ht is not None and ttc is not None and tva is None:
        tva = round(ttc - ht, 2)
    elif tva is not None and ttc is not None and ht is None:
        ht = round(ttc - tva, 2)
    return {**f, "HT": ht, "TVA": tva, "TTC": ttc}


def ecart(f: dict) -> bool:
    """Vrai si HT + TVA ne donne pas le TTC (tolérance de 2 centimes pour les arrondis)."""
    ht, tva, ttc = (f.get(m) for m in MONTANTS)
    return None not in (ht, tva, ttc) and abs(ht + tva - ttc) > 0.021


def manque(f: dict) -> list[str]:
    return [c for c in ("Tiers", "Date", *MONTANTS) if vide(f.get(c))]


def etat(f: dict) -> str:
    if ecart(f):
        return "⚠️ HT + TVA ≠ TTC"
    m = manque(f)
    return "Manque : " + ", ".join(m) if m else "✅ Complète"


def ligne_a_enregistrer(entreprise: str, f: dict) -> dict:
    f = completer(f)
    return {"Id": f["Id"], "Entreprise": config.canonique(entreprise), "Document": f["Document"], "Sens": f["Sens"],
            "Tiers": texte(f["Tiers"]), "N° facture": texte(f["N° facture"]),
            "Date": f["Date"].isoformat() if f["Date"] else "", **{m: f[m] for m in MONTANTS},
            "Payée": "" if f["Payée"] is None else "Oui" if f["Payée"] else "Non", "Notes": texte(f["Notes"]),
            "TVA récupérable": texte(f.get("TVA récupérable"))}


def totaux(factures: list[dict], sens: str) -> dict[str, float]:
    return {m: round(sum(f[m] or 0 for f in factures if f["Sens"] == sens), 2) for m in MONTANTS}


# --------------------------------------------------------------------------- TVA des achats
RECUPERABLE = {"Oui": 1.0, "80 %": 0.8, "Non": 0.0}  # choix de l'utilisateur ; vide = pas encore décidé
_A_CONFIRMER = (
    ("Carburant : la part récupérable dépend du véhicule et du carburant",
     "avia|total|totalenergies|total energies|esso|shell|bp|elan|station|carburant|gazole|gasoil|diesel|essence|sp95|sp98"),
    ("Véhicule : dépend s'il est utilitaire ou de tourisme",
     "siligom|norauto|feu vert|speedy|midas|euromaster|garage|pneus?|hertz|europcar|avis|sixt|renault|peugeot|citroen"),
    ("Logement : souvent non récupérable pour le personnel et le dirigeant",
     "hotels?|hotellerie|hebergements?|ibis|booking|airbnb|gites?|camping|formule 1|premiere classe|campanile|b&b"),
    ("Cadeau : récupérable seulement sous conditions", "cadeaux?|fleuriste|parfumerie"))


def a_confirmer(f: dict, genre: str = "") -> str:
    """Pourquoi la TVA de cet achat n'est pas forcément récupérable ('' si rien de particulier)."""
    t = unicodedata.normalize("NFD", f"{f['Tiers']} {f['Document']} {f['Notes']}".lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    for raison, mots in _A_CONFIRMER:
        if re.search(rf"(?<![a-z0-9])(?:{mots})(?![a-z0-9])", t):
            return raison
    return "Ticket ou note de frais : une facture au nom de l'entreprise peut être nécessaire" \
        if cle(genre) in ("ticketdecaisse", "notedefrais") else ""


def tva_achats(achats: list[tuple[dict, str]]) -> dict:
    """TVA des factures d'achat [(facture, type de document)] : retenue (rien à signaler, ou choix de l'utilisateur),
    à confirmer, exclue. Un doublon possible n'est compté qu'une fois dans « retenue » et va « à confirmer »."""
    lignes, vues, sans = [], set(), 0
    for f, genre in achats:
        if f["Sens"] != "Achat":
            continue
        if f["TVA"] is None:
            sans += 1
            continue
        k = (cle(f["Tiers"]), f["Date"], f["TTC"])
        double = None not in k and bool(k[0]) and k in vues
        vues.add(k)
        choix = f.get("TVA récupérable") or ""
        raison = "" if choix in RECUPERABLE or not f["TVA"] else \
            "Doublon possible : même fournisseur, même date, même montant" if double else a_confirmer(f, genre)
        lignes.append({**f, "Raison": raison, "Retenue": 0.0 if raison else round(f["TVA"] * RECUPERABLE.get(choix, 1.0), 2)})
    par_mois: dict[tuple[int, int], float] = {}
    for l in lignes:
        if l["Date"]:
            m = (l["Date"].year, l["Date"].month)
            par_mois[m] = round(par_mois.get(m, 0.0) + l["Retenue"], 2)
    return {"lignes": lignes, "retenue": round(sum(l["Retenue"] for l in lignes), 2),
            "confirmer": round(sum(l["TVA"] for l in lignes if l["Raison"]), 2),
            "totale": round(sum(l["TVA"] for l in lignes), 2), "sans": sans, "par_mois": par_mois}


# --------------------------------------------------------------------------- contrôle du mois
def pieces_manquantes(attendues: list[str], factures: list[dict]) -> list[str]:
    """Pièces attendues dont le nom ne se retrouve ni dans un document du mois, ni dans son fournisseur."""
    textes = [cle(f"{f['Document']} {f['Tiers']}") for f in factures]
    return [p for p in attendues if cle(p) and not any(cle(p) in t for t in textes)]


def doublons(factures: list[dict]) -> list[str]:
    """Factures possiblement en double : même fournisseur, même date et même TTC."""
    vues: dict[tuple, dict] = {}
    out = []
    for f in factures:
        if f["TTC"] is None or not f["Date"] or not f["Tiers"]:
            continue
        k = (cle(f["Tiers"]), f["Date"], f["TTC"], cle(f["N° facture"]))
        if k in vues:
            out.append(f"{f['Tiers']} du {f['Date']:%d/%m/%Y}")
        vues[k] = f
    return out


def message_relance(entreprise: str, mois: str, manquantes: list[str]) -> str:
    return ("Bonjour,\n\n"
            f"Pour préparer le dossier comptable de {entreprise} ({mois}), il me manque :\n"
            + "\n".join(f"- {p}" for p in manquantes)
            + "\n\nPouvez-vous me les envoyer dès que possible ? Une photo lisible ou un PDF suffit.\n\nMerci.")


# --------------------------------------------------------------------------- export
def _cellule(ws, ligne: int, col: int, v: Any):
    c = ws.cell(ligne, col)
    if isinstance(v, str):
        c.value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", v)
        c.data_type = "s"  # jamais une formule, même si le texte commence par « = »
    else:
        c.value = v
    return c


def classeur_excel(entreprise: str, mois: str, fiche: dict, factures: list[dict], manquantes: list[str],
                    ecritures: list[dict] = ()) -> bytes:
    """Récapitulatif du mois : Achats, Ventes, À vérifier, Entreprise."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    wb.remove(wb.active)
    gras, fond = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="14284B")

    def feuille(titre: str, entetes: list[str], largeurs: list[int]):
        ws = wb.create_sheet(titre)
        for j, (h, l) in enumerate(zip(entetes, largeurs), start=1):
            c = _cellule(ws, 1, j, h)
            c.font, c.fill = gras, fond
            ws.column_dimensions[get_column_letter(j)].width = l
        ws.freeze_panes = "A2"
        return ws

    cols = ["Date", "Tiers", "N° facture", "HT", "TVA", "TTC", "Payée", "Document", "État", "Notes"]
    for titre, sens, tiers in (("Achats", "Achat", "Fournisseur"), ("Ventes", "Vente", "Client")):
        ws = feuille(titre, [tiers if c == "Tiers" else c for c in cols], [12, 28, 16, 12, 12, 12, 14, 44, 26, 30])
        liste = sorted((f for f in factures if f["Sens"] == sens), key=lambda f: (f["Date"] or date.max, f["Tiers"]))
        for i, f in enumerate(liste, start=2):
            payee = "Non renseigné" if f["Payée"] is None else "Oui" if f["Payée"] else "Non"
            for j, c in enumerate(cols, start=1):
                x = _cellule(ws, i, j, payee if c == "Payée" else etat(f) if c == "État" else f.get(c))
                if c == "Date":
                    x.number_format = "DD/MM/YYYY"
                elif c in MONTANTS:
                    x.number_format = '#,##0.00 "€"'
        if liste:
            n = len(liste) + 2
            _cellule(ws, n, 1, "Total").font = Font(bold=True)
            for j, c in enumerate(cols, start=1):
                if c in MONTANTS:
                    x = ws.cell(n, j, f"=SUM({get_column_letter(j)}2:{get_column_letter(j)}{n - 1})")
                    x.font, x.number_format = Font(bold=True), '#,##0.00 "€"'

    ws = feuille("À vérifier", ["Point", "Détail"], [30, 70])
    points = [("Pièce manquante", p) for p in manquantes]
    points += [(etat(f), f["Document"]) for f in factures if ecart(f) or manque(f)]
    points += [("Doublon possible", d) for d in doublons(factures)]
    for i, (p, d) in enumerate(points or [("Rien à signaler", "")], start=2):
        _cellule(ws, i, 1, p)
        _cellule(ws, i, 2, d)

    if ecritures:
        ce = ["Journal", "Date", "Facture", "Compte", "Libellé", "Auxiliaire", "Débit", "Crédit"]
        ws = feuille("Écritures Isanet", ce, [12, 12, 16, 12, 24, 14, 12, 12])
        for i, e in enumerate(ecritures, start=2):
            for j, c in enumerate(ce, start=1):
                x = _cellule(ws, i, j, e.get(c))
                x.number_format = "DD/MM/YYYY" if c == "Date" else "#,##0.00" if c in ("Débit", "Crédit") else "General"

    ws = feuille("Entreprise", ["Information", "Valeur"], [28, 60])
    for i, (k, v) in enumerate([("Entreprise", entreprise), ("Mois", mois)]
                               + [(c, fiche.get(c, "")) for c in CHAMPS_FICHE if c not in ("Pièces attendues", "Notes")],
                               start=2):
        _cellule(ws, i, 1, k)
        _cellule(ws, i, 2, v or "Non renseigné")
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def chemin_zip(f: dict, nom: str) -> str:
    """Place d'une pièce dans le dossier exporté : Achats/… ou Ventes/…"""
    return f"{'Ventes' if f['Sens'] == 'Vente' else 'Achats'}/{drive.propre(nom, 150)}"
