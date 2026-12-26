"""Ventes importées d'Isanet Fact (export Excel ou CSV) : lecture du fichier, rangement, indicateurs.

L'application ne se connecte jamais à Isanet : elle lit le fichier que l'utilisateur a exporté.
Les colonnes sont reconnues par leur titre, quel que soit leur ordre.
"""
from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import date
from typing import Any

import config
from dossier import Registre, en_date, nombre, texte
from sheets import cle, vide

ONGLET_VENTES = config.PREFIXE_ONGLETS_APP + "Ventes"
ONGLET_ARTICLES = config.PREFIXE_ONGLETS_APP + "Articles vendus"
TAILLE_MAX = 20 * 1024 * 1024

# champ -> débuts de titre acceptés (sans accents ni espaces) ; « = » : titre exact.
CHAMPS_VENTE = {
    "Facture": ["=facture", "=numerofacture", "=nfacture"], "Devis": ["=devis"], "Id client": ["idclient"],
    "Client": ["=client", "=nomclient"], "E-mail": ["email", "mail"], "Objet": ["objet"], "Date": ["=date", "datefacture"],
    "HT": ["totalht"], "TVA": ["montanttva", "totaltva"], "TTC": ["totalttc"], "Acompte": ["acompte"],
    "Restant dû": ["restantdu"], "Date règlement": ["datereglement"], "Échéance": ["datedecheance", "dateecheance", "echeance"],
    "Statut": ["statut"], "Adresse": ["=adresseclient", "=adresse"], "Adresse 2": ["adresse2"],
    "Code postal": ["codepostal"], "Ville": ["ville"], "Pays": ["pays"]}
CHAMPS_ARTICLE = {
    "Article": ["=article"], "Référence": ["reference"], "Client": ["=client"], "Facture": ["=facture"],
    "Date": ["=date"], "Code comptable": ["codecomptable"], "Quantité": ["quantite"], "PU": ["=pu", "prixunitaire"],
    "Remise": ["remise"], "HT": ["totalht"], "TVA": ["totaltva", "montanttva"], "TTC": ["totalttc"]}
REQUIS_VENTE = {"Facture", "Client", "Date", "HT", "TTC"}
REQUIS_ARTICLE = {"Article", "Facture", "HT"}
DATES = {"Date", "Date règlement", "Échéance"}
NOMBRES = {"HT", "TVA", "TTC", "Acompte", "Restant dû", "Quantité", "PU"}


class ErreurImport(Exception):
    pass


# --------------------------------------------------------------------------- lecture du fichier
def _pages(nom: str, contenu: bytes) -> dict[str, list[list]]:
    if len(contenu) > TAILLE_MAX:
        raise ErreurImport("Fichier trop gros (20 Mo au maximum).")
    if contenu[:2] == b"PK":
        from openpyxl import load_workbook
        try:
            wb = load_workbook(io.BytesIO(contenu), data_only=True)
            return {ws.title: [list(l) for l in ws.iter_rows(values_only=True)] for ws in wb.worksheets}
        except Exception as e:  # noqa: BLE001
            raise ErreurImport("Ce fichier Excel est illisible. Refaites l'export dans Isanet.") from e
    if contenu[:4] == b"\xd0\xcf\x11\xe0":
        raise ErreurImport("Ancien format Excel (.xls) : enregistrez-le en .xlsx, ou exportez en CSV.")
    try:
        t = contenu.decode("utf-8-sig")
    except UnicodeDecodeError:
        t = contenu.decode("cp1252", errors="replace")
    premiere = t.split("\n", 1)[0]
    sep = max(";\t,", key=premiere.count)
    return {nom: list(csv.reader(io.StringIO(t), delimiter=sep))}


def _colonnes(entetes: list, champs: dict[str, list[str]]) -> dict[str, int]:
    titres = [cle(h) if not vide(h) else "" for h in entetes]
    out: dict[str, int] = {}
    for champ, debuts in champs.items():
        for d in debuts:
            j = next((j for j, t in enumerate(titres) if j not in out.values()
                      and (t == d[1:] if d[0] == "=" else t.startswith(d))), None)
            if j is not None:
                out[champ] = j
                break
    return out


def _lignes(grille: list[list], champs: dict, requis: set) -> list[dict] | None:
    """Lignes d'une page si ses titres correspondent, sinon None."""
    for i, entetes in enumerate(grille[:10]):
        cols = _colonnes(entetes, champs)
        if requis <= set(cols):
            out = []
            for l in grille[i + 1:]:
                brut = {c: (l[j] if j < len(l) else None) for c, j in cols.items()}
                if all(vide(v) for v in brut.values()):
                    continue
                out.append({c: en_date(v) if c in DATES else nombre(v) if c in NOMBRES else texte(v)
                            for c, v in brut.items()}
                           | {"_douteux": [c for c, v in brut.items() if not vide(v) and (
                               (c in DATES and en_date(v) is None) or (c in NOMBRES and nombre(v) is None))]})
            return out
    return None


def lire_export(nom: str, contenu: bytes) -> dict:
    """{ventes, articles, sans_numero, illisibles, doubles, ignorees} à partir du fichier exporté."""
    ventes: list[dict] = []
    articles: list[dict] = []
    ignorees, trouve = [], False
    for page, grille in _pages(nom, contenu).items():
        # les articles d'abord : leur page a aussi les colonnes d'une facture
        if (l := _lignes(grille, CHAMPS_ARTICLE, REQUIS_ARTICLE)) is not None:
            articles += l
            trouve = True
        elif (l := _lignes(grille, CHAMPS_VENTE, REQUIS_VENTE)) is not None:
            ventes += l
            trouve = True
        else:
            ignorees.append(page)
    if not trouve:
        raise ErreurImport("Je ne reconnais pas ce fichier : aucune page n'a les colonnes FACTURE, CLIENT, DATE, "
                           "TOTAL HT et TOTAL TTC d'un export de factures Isanet.")
    illisibles = sorted({f"{x['Facture'] or '?'} ({', '.join(x['_douteux'])})" for x in ventes + articles
                         if x["_douteux"]})
    sans_numero = sum(1 for v in ventes if not v["Facture"])  # brouillons : pas encore des factures
    ventes = [v for v in ventes if v["Facture"]]
    articles = [a for a in articles if a["Facture"]]
    vus, doubles = set(), []
    for v in ventes:
        if v["Facture"] in vus:
            doubles.append(v["Facture"])
        vus.add(v["Facture"])
    for x in ventes + articles:
        x.pop("_douteux")
    return {"ventes": ventes, "articles": articles, "sans_numero": sans_numero, "illisibles": illisibles,
            "doubles": sorted(set(doubles)), "ignorees": ignorees}


# --------------------------------------------------------------------------- rangement dans le Google Sheet
def _stockable(x: dict, champs: dict) -> dict:
    def val(v):
        return v.isoformat() if isinstance(v, date) else "" if v is None else v
    return {c: val(x.get(c)) for c in champs}


def _meme(ent: Any, entreprise: str) -> bool:
    return config.meme_entreprise(texte(ent), entreprise)


def _ranger(reg: Registre, onglet: str, champs: dict, entreprise: str, lignes: list[dict], tout: bool) -> None:
    """Remplace les factures présentes dans l'import (toutes celles de l'entreprise si `tout`) et garde le reste."""
    colonnes = ["Entreprise", *champs]
    arrivent = {x["Facture"] for x in lignes}
    gardees = [l for l in reg.lire(onglet)
               if not (_meme(l.get("Entreprise"), entreprise) and (tout or texte(l.get("Facture")) in arrivent))]
    neuves = [{"Entreprise": config.canonique(entreprise), **_stockable(x, champs)} for x in lignes]
    reg.remplacer(onglet, colonnes, gardees + neuves)


def enregistrer(reg: Registre, entreprise: str, imp: dict, tout: bool = False) -> None:
    if imp["ventes"]:
        _ranger(reg, ONGLET_VENTES, CHAMPS_VENTE, entreprise, imp["ventes"], tout)
    if imp["articles"]:
        _ranger(reg, ONGLET_ARTICLES, CHAMPS_ARTICLE, entreprise, imp["articles"], tout)


def _relire(lignes: list[dict], champs: dict) -> list[dict]:
    return [{"Entreprise": config.canonique(texte(l.get("Entreprise"))),
             **{c: en_date(l.get(c)) if c in DATES else nombre(l.get(c)) if c in NOMBRES else texte(l.get(c))
                for c in champs}} for l in lignes]


def charger(reg: Registre) -> tuple[list[dict], list[dict]]:
    return _relire(reg.lire(ONGLET_VENTES), CHAMPS_VENTE), _relire(reg.lire(ONGLET_ARTICLES), CHAMPS_ARTICLE)


def de(lignes: list[dict], entreprise: str) -> list[dict]:
    return [l for l in lignes if _meme(l["Entreprise"], entreprise)]


# --------------------------------------------------------------------------- indicateurs
def comptee(v: dict) -> bool:
    """Un brouillon ou une facture annulée n'entre pas dans les totaux."""
    s = cle(v.get("Statut", ""))
    return not any(m in s for m in ("brouillon", "provisoire", "annul"))


def restant(v: dict) -> float:
    """Reste à encaisser : la colonne d'Isanet, sinon le TTC tant qu'aucun règlement n'est noté."""
    if v["Restant dû"] is not None:
        return v["Restant dû"]
    return 0.0 if v["Date règlement"] or cle(v.get("Statut", "")) in ("payee", "paye", "reglee") else v["TTC"] or 0.0


def somme(ventes: list[dict], champ: str) -> float:
    return round(sum(v[champ] or 0 for v in ventes), 2)


def en_retard(ventes: list[dict], jour: date | None = None) -> list[dict]:
    jour = jour or date.today()
    out = [{**v, "Reste": restant(v), "Jours": (jour - v["Échéance"]).days} for v in ventes
           if comptee(v) and v["Échéance"] and v["Échéance"] < jour and restant(v) > 0.01]
    return sorted(out, key=lambda v: -v["Jours"])


def indicateurs(ventes: list[dict], jour: date | None = None) -> dict:
    vs = [v for v in ventes if comptee(v)]
    restes = [restant(v) for v in vs]
    retard = en_retard(vs, jour)
    delais = [(v["Date règlement"] - v["Date"]).days for v in vs if v["Date"] and v["Date règlement"]
              and v["Date règlement"] >= v["Date"]]
    ttc = somme(vs, "TTC")
    return {"nb": len(vs), "ht": somme(vs, "HT"), "tva": somme(vs, "TVA"), "ttc": ttc,
            "encaisse": round(ttc - sum(restes), 2), "a_encaisser": round(sum(r for r in restes if r > 0), 2),
            "crediteur": round(-sum(r for r in restes if r < 0), 2), "nb_crediteur": sum(1 for r in restes if r < -0.01),
            "nb_retard": len(retard), "retard": round(sum(v["Reste"] for v in retard), 2),
            "delai": round(sum(delais) / len(delais)) if delais else None}


def par_client(ventes: list[dict]) -> list[dict]:
    g: dict[str, dict] = {}
    for v in ventes:
        if comptee(v):
            k = cle(v["Client"]) or v["Id client"]
            c = g.setdefault(k, {"Client": v["Client"] or "Sans nom", "HT": 0.0, "Factures": 0, "Reste": 0.0})
            c["HT"] += v["HT"] or 0
            c["Factures"] += 1
            c["Reste"] += restant(v)
    total = sum(c["HT"] for c in g.values())
    return sorted(({**c, "HT": round(c["HT"], 2), "Reste": round(c["Reste"], 2),
                    "Part": c["HT"] / total * 100 if total > 0 else 0.0} for c in g.values()), key=lambda c: -c["HT"])


def par_mois(ventes: list[dict], annee: int) -> list[float]:
    m = [0.0] * 12
    for v in ventes:
        if comptee(v) and v["Date"] and v["Date"].year == annee:
            m[v["Date"].month - 1] += v["HT"] or 0
    return [round(x, 2) for x in m]


def evolution(ventes: list[dict], annee: int, jour: date | None = None) -> tuple[float, float, date] | None:
    """(CA HT de l'année, CA HT de l'année d'avant sur la même période, fin de période), ou None."""
    jour = jour or date.today()
    fin = jour if annee == jour.year else date(annee, 12, 31)

    def ca(a: int) -> float:
        return somme([v for v in ventes if comptee(v) and v["Date"] and v["Date"].year == a
                      and (v["Date"].month, v["Date"].day) <= (fin.month, fin.day)], "HT")
    return (ca(annee), ca(annee - 1), fin) if ca(annee - 1) > 0 else None


def par_article(articles: list[dict], factures: set[str]) -> list[dict]:
    g: dict[str, dict] = {}
    for a in articles:
        if a["Facture"] in factures:
            x = g.setdefault(cle(a["Article"]) or "?", {"Article": a["Article"] or "Sans nom", "Quantité": 0.0, "HT": 0.0,
                                                        "_f": set()})
            x["Quantité"] += a["Quantité"] or 0
            x["HT"] += a["HT"] or 0
            x["_f"].add(a["Facture"])
    return sorted(({"Article": x["Article"], "Factures": len(x["_f"]), "Quantité": round(x["Quantité"], 2),
                    "HT": round(x["HT"], 2)} for x in g.values()), key=lambda x: -x["HT"])


def contacts(ventes: list[dict]) -> list[dict]:
    """Un contact par client, avec les coordonnées de sa facture la plus récente."""
    out: dict[str, dict] = {}
    for v in sorted(ventes, key=lambda v: v["Date"] or date.min):
        c = out.setdefault(v["Id client"] or cle(v["Client"]), {})
        neuf = {"Client": v["Client"], "E-mail": v["E-mail"],
                "Adresse": " ".join(x for x in (v["Adresse"], v["Adresse 2"]) if x),
                "Code postal": v["Code postal"], "Ville": v["Ville"]}
        c.update({k: x for k, x in neuf.items() if x or k not in c})
    return sorted(out.values(), key=lambda c: c["Client"].casefold())


def points(ventes: list[dict], jour: date | None = None) -> list[tuple[str, str, str]]:
    """Points à vérifier, calculés (sans IA) : (niveau, étiquette, texte)."""
    from dossier import ecart

    k = indicateurs(ventes, jour)
    vs = [v for v in ventes if comptee(v)]
    out = []

    def eur(x):
        return f"{x:,.2f} €".replace(",", " ").replace(".", ",")

    if k["nb_retard"]:
        out.append(("warning", "RETARDS DE PAIEMENT", f"{k['nb_retard']} facture(s) échue(s), pour {eur(k['retard'])}."))
    if k["nb_crediteur"]:
        out.append(("warning", "TROP ENCAISSÉ OU AVOIRS",
                    f"{k['nb_crediteur']} facture(s) ou avoir(s) avec un reste négatif, pour {eur(k['crediteur'])}. "
                    "À vérifier : avoir pas encore utilisé, acompte ou règlement saisi deux fois."))
    clients = par_client(ventes)
    if clients and clients[0]["Part"] >= 25:
        out.append(("warning", "DÉPENDANCE À UN CLIENT",
                    f"{clients[0]['Client']} représente {clients[0]['Part']:.0f} % du chiffre d'affaires."))
    if n := sum(1 for v in vs if ecart(v)):
        out.append(("warning", "MONTANTS", f"{n} facture(s) où HT + TVA ne donne pas le TTC."))
    sans_tva = [v for v in vs if (v["HT"] or 0) > 0 and not v["TVA"]]
    if sans_tva:
        out.append(("info", "FACTURES SANS TVA", f"{len(sans_tva)} facture(s), pour {eur(somme(sans_tva, 'HT'))} HT. Normal "
                    "dans certains cas (autoliquidation, par exemple) : à faire confirmer par le cabinet."))
    if n := sum(1 for v in vs if restant(v) > 0.01 and not v["Échéance"]):
        out.append(("info", "SANS ÉCHÉANCE", f"{n} facture(s) à encaisser sans date d'échéance : leur retard ne peut "
                    "pas être suivi."))
    return out


def en_factures(ventes: list[dict], periode: tuple[int, int]) -> list[dict]:
    """Ventes d'un mois, au format des factures du dossier comptable (sans document joint)."""
    return [{"Id": "", "Document": "Isanet (pas de PDF joint)", "Url": "", "Sens": "Vente", "Tiers": v["Client"],
             "N° facture": v["Facture"], "Date": v["Date"], "HT": v["HT"], "TVA": v["TVA"], "TTC": v["TTC"],
             "Payée": restant(v) <= 0.01, "Notes": v["Objet"]}
            for v in ventes if comptee(v) and v["Date"] and (v["Date"].year, v["Date"].month) == periode]


def sans_doublon(scannees: list[dict], isanet: list[dict]) -> list[dict]:
    """Ventes d'Isanet qui n'ont pas déjà leur document scanné : même numéro, ou même montant le même jour."""
    numeros = {cle(f["N° facture"]) for f in scannees if f["Sens"] == "Vente" and f["N° facture"]}
    jours = defaultdict(int)
    for f in scannees:
        if f["Sens"] == "Vente" and not f["N° facture"] and f["Date"] and f["TTC"] is not None:
            jours[(f["Date"], f["TTC"])] += 1
    out = []
    for v in isanet:
        if cle(v["N° facture"]) in numeros:
            continue
        if jours[(v["Date"], v["TTC"])] > 0:
            jours[(v["Date"], v["TTC"])] -= 1
            continue
        out.append(v)
    return out
