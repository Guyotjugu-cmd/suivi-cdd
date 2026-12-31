"""Ventes importées d'Isanet Fact (export Excel ou CSV) : lecture du fichier, rangement, indicateurs.

L'application ne se connecte jamais à Isanet : elle lit le fichier que l'utilisateur a exporté.
Les colonnes sont reconnues par leur titre, quel que soit leur ordre.
"""
from __future__ import annotations

import csv
import io
import re
from collections import Counter, defaultdict
from datetime import date
from typing import Any

import config
from dossier import Registre, en_date, nombre, texte
from sheets import cle, vide

ONGLET_VENTES = config.PREFIXE_ONGLETS_APP + "Ventes"
ONGLET_ARTICLES = config.PREFIXE_ONGLETS_APP + "Articles vendus"
ONGLET_ECR_VENTES = config.PREFIXE_ONGLETS_APP + "Écritures ventes"
ONGLET_ECR_BANQUE = config.PREFIXE_ONGLETS_APP + "Écritures banque"
ONGLET_DEVIS = config.PREFIXE_ONGLETS_APP + "Devis"
ONGLET_CONTACTS = config.PREFIXE_ONGLETS_APP + "Contacts"
ONGLET_IMPORTS = config.PREFIXE_ONGLETS_APP + "Imports Isanet"  # fichiers déjà importés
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
CHAMPS_ECRITURE = {c: [] for c in ("Facture", "Date", "Compte", "Libellé", "Auxiliaire", "Débit", "Crédit")}
CHAMPS_DEVIS = {
    "Devis": ["=devis", "=numerodevis", "=ndevis"], "Client": ["=client"], "Contact": ["=alattentionde"], "Objet": ["objet"],
    "Date": ["=date", "datedevis"], "HT": ["totalht"], "TVA": ["montanttva", "totaltva"], "TTC": ["totalttc"],
    "Statut": ["statut"], "Commentaire": ["commentaire"]}
# L'IBAN et le BIC ne sont pas repris : ROTTA n'en a pas besoin.
CHAMPS_CONTACT = {
    "Id": ["=id"], "Nom": ["=nom"], "Type": ["=type"], "Prénom contact": ["contactprenom"], "Nom contact": ["contactnom"],
    "Téléphone": ["telephone"], "E-mail": ["email", "mail"], "Adresse": ["=adresse"], "Adresse 2": ["complement"],
    "Code postal": ["codepostal"], "Ville": ["ville"], "Pays": ["pays"], "SIRET": ["nsiret", "siret"],
    "N° TVA": ["ntva", "tvaintra"], "Commentaire": ["commentaire"], "Code auxiliaire": ["codeauxiliaire"], "CA": ["=ca"]}
CHAMPS_IMPORT = {c: [] for c in ("Id", "Fichier", "Importé le")}
REQUIS_DEVIS = {"Devis", "Client", "Date", "HT", "Statut"}
REQUIS_CONTACT = {"Id", "Nom", "SIRET", "Code auxiliaire"}
REQUIS_VENTE = {"Facture", "Client", "Date", "HT", "TTC"}
REQUIS_ARTICLE = {"Article", "Facture", "HT"}
DATES = {"Date", "Date règlement", "Échéance", "Importé le"}
NOMBRES = {"HT", "TVA", "TTC", "Acompte", "Restant dû", "Quantité", "PU", "Débit", "Crédit", "CA"}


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
                # une colonne absente de l'export reste vide : les calculs s'attendent à toutes les trouver
                out.append({c: en_date(v) if c in DATES else nombre(v) if c in NOMBRES else texte(v)
                            for c, v in ({c: None for c in champs} | brut).items()}
                           | {"_douteux": [c for c, v in brut.items() if not vide(v) and (
                               (c in DATES and en_date(v) is None) or (c in NOMBRES and nombre(v) is None))]})
            return out
    return None


def _ecritures(grille: list[list], numeros: set[str]) -> list[dict] | None:
    """Pages « comptable-… » : pas de titres, les colonnes sont reconnues par leur contenu. Fin de ligne :
    débit, crédit, monnaie. Renvoie None si la page ne ressemble pas à des écritures."""
    lignes = [l for l in grille if any(not vide(v) for v in l)]
    if not lignes:
        return None
    n = max(len(l) for l in lignes)
    lignes = [l + [None] * (n - len(l)) for l in lignes]

    def trouver(test, seuil=0.9, sauf=()):
        for j in range(n):
            if j not in sauf and sum(1 for l in lignes if test(l[j])) >= seuil * len(lignes):
                return j
        return None
    monnaie = trouver(lambda v: bool(re.fullmatch(r"[A-Z]{3}", texte(v))))
    compte = trouver(lambda v: bool(re.fullmatch(r"[1-7]\d{5,9}", texte(v))))
    if monnaie is None or compte is None or monnaie < compte + 3:
        return None
    jour = trouver(lambda v: en_date(v) is not None, sauf=(compte,))
    piece = trouver(lambda v: texte(v) in numeros, 0.5, (compte,)) if numeros else None
    if piece is None:
        piece = trouver(lambda v: bool(re.fullmatch(r"[A-Za-z]+[\w/]*-?\d+", texte(v))), 0.9, (compte, compte + 1, jour))
    if jour is None or piece is None:
        return None
    return [{"Facture": texte(l[piece]), "Date": en_date(l[jour]), "Compte": texte(l[compte]),
             "Libellé": texte(l[compte + 1]), "Auxiliaire": texte(l[compte + 2]) if compte + 2 != piece else "",
             "Débit": nombre(l[monnaie - 2]), "Crédit": nombre(l[monnaie - 1])} for l in lignes if texte(l[piece])]


def lire_export(nom: str, contenu: bytes) -> dict:
    return lire_exports([(nom, contenu)])


def _derniere_version(lignes: list[dict]) -> tuple[list[dict], set[str]]:
    """Une facture présente dans plusieurs fichiers n'est gardée que dans le dernier (sinon elle compterait deux fois)."""
    par: dict[str, set[int]] = defaultdict(set)
    for l in lignes:
        par[l["Facture"]].add(l["_src"])
    return ([l for l in lignes if not l["Facture"] or l["_src"] == max(par[l["Facture"]])],
            {f for f, s in par.items() if f and len(s) > 1})


def lire_exports(fichiers: list[tuple[str, bytes]]) -> dict:
    """{ventes, articles, devis, contacts, écritures, …} à partir des fichiers exportés, lus ensemble. Du plus ancien
    au plus récent : si deux fichiers ont la même facture, c'est la dernière version qui compte."""
    pages = {}
    for i, (nom, contenu) in enumerate(fichiers):
        pages |= {(i, page): grille for page, grille in _pages(nom, contenu).items()}
    ventes: list[dict] = []
    articles: list[dict] = []
    devis: list[dict] = []
    contacts_: list[dict] = []
    ecr = {"ecr_ventes": [], "ecr_banque": []}
    sans_titres: dict[tuple[int, str], list[list]] = {}
    ignorees, trouve = [], False
    for page, grille in pages.items():
        # les articles d'abord : leur page a aussi les colonnes d'une facture
        if (l := _lignes(grille, CHAMPS_ARTICLE, REQUIS_ARTICLE)) is not None:
            articles += [x | {"_src": page[0]} for x in l]
            trouve = True
        elif (l := _lignes(grille, CHAMPS_VENTE, REQUIS_VENTE)) is not None:
            ventes += [x | {"_src": page[0]} for x in l]
            trouve = True
        elif (l := _lignes(grille, CHAMPS_DEVIS, REQUIS_DEVIS)) is not None:
            devis += l
            trouve = True
        elif (l := _lignes(grille, CHAMPS_CONTACT, REQUIS_CONTACT)) is not None:
            contacts_ += l
            trouve = True
        else:
            sans_titres[page] = grille
    ventes, remplacees = _derniere_version(ventes)
    articles, _ = _derniere_version(articles)
    numeros = {v["Facture"] for v in ventes if v["Facture"]}
    for page, grille in sans_titres.items():
        if l := _ecritures(grille, numeros):  # un compte 5… (banque) : ce sont des règlements
            ecr["ecr_banque" if any(e["Compte"][0] == "5" for e in l) else "ecr_ventes"] += [x | {"_src": page[0]} for x in l]
        else:
            ignorees.append(page[1])
    if not trouve:
        raise ErreurImport("Je ne reconnais pas ce fichier : aucune page n'a les colonnes FACTURE, CLIENT, DATE, "
                           "TOTAL HT et TOTAL TTC d'un export de factures Isanet, ni les titres d'un export de devis "
                           "ou de contacts.")
    tous = ventes + articles + devis + contacts_
    illisibles = sorted({f"{x.get('Facture') or x.get('Devis') or x.get('Nom') or '?'} ({', '.join(x['_douteux'])})"
                         for x in tous if x["_douteux"]})
    sans_numero = sum(1 for v in ventes if not v["Facture"])  # brouillons : pas encore des factures
    ventes = [v for v in ventes if v["Facture"]]
    articles = [a for a in articles if a["Facture"]]
    vus, doubles = set(), []
    for v in ventes:
        if v["Facture"] in vus:
            doubles.append(v["Facture"])
        vus.add(v["Facture"])
    # le même contact ou le même devis exporté deux fois ne compte qu'une fois (la dernière ligne lue)
    devis = list({d["Devis"]: d for d in devis if d["Devis"]}.values())
    contacts_ = list({c["Id"]: c for c in contacts_ if c["Id"] and c["Nom"]}.values())
    for x in ventes + articles + devis + contacts_:
        x.pop("_douteux")
    ecr = {k: _derniere_version(l)[0] for k, l in ecr.items()}
    for x in ventes + articles + ecr["ecr_ventes"] + ecr["ecr_banque"]:
        x.pop("_src")
    return {"remplacees": len(remplacees), "ventes": ventes, "articles": articles, "devis": devis, "contacts": contacts_, "sans_numero": sans_numero, "illisibles": illisibles,
            "doubles": sorted(set(doubles)), "ignorees": ignorees, **ecr}


# --------------------------------------------------------------------------- rangement dans le Google Sheet
def _stockable(x: dict, champs: dict) -> dict:
    def val(v):
        return v.isoformat() if isinstance(v, date) else "" if v is None else v
    return {c: val(x.get(c)) for c in champs}


def _meme(ent: Any, entreprise: str) -> bool:
    return config.meme_entreprise(texte(ent), entreprise)


def _ranger(reg: Registre, onglet: str, champs: dict, entreprise: str, lignes: list[dict], tout: bool,
            aussi: set[str] = frozenset(), ident: str = "Facture") -> None:
    """Remplace les factures (ou devis, contacts : `ident`) présentes dans l'import (toutes celles de l'entreprise si `tout`) et garde le reste."""
    colonnes = ["Entreprise", *champs]
    arrivent = {x[ident] for x in lignes} | aussi
    gardees = [l for l in reg.lire(onglet)
               if not (_meme(l.get("Entreprise"), entreprise) and (tout or texte(l.get(ident)) in arrivent))]
    neuves = [{"Entreprise": config.canonique(entreprise), **_stockable(x, champs)} for x in lignes]
    reg.remplacer(onglet, colonnes, gardees + neuves)


RANGEMENTS = ((ONGLET_VENTES, CHAMPS_VENTE), (ONGLET_ARTICLES, CHAMPS_ARTICLE), (ONGLET_ECR_VENTES, CHAMPS_ECRITURE),
              (ONGLET_ECR_BANQUE, CHAMPS_ECRITURE), (ONGLET_DEVIS, CHAMPS_DEVIS), (ONGLET_CONTACTS, CHAMPS_CONTACT),
              (ONGLET_IMPORTS, CHAMPS_IMPORT))


def retirer(reg: Registre, entreprise: str) -> int:
    """Efface tout ce qui a été importé d'Isanet pour une entreprise. Les autres entreprises, les factures scannées
    et la fiche entreprise ne sont pas touchées. Renvoie le nombre de lignes retirées."""
    n = 0
    for onglet, champs in RANGEMENTS:
        avant = reg.lire(onglet)
        gardees = [l for l in avant if not _meme(l.get("Entreprise"), entreprise)]
        if len(gardees) < len(avant):
            reg.remplacer(onglet, ["Entreprise", *champs], gardees)
            n += len(avant) - len(gardees)
    return n


def deja_ailleurs(imp: dict, entreprise: str, ventes: list[dict], devis: list[dict], contacts_: list[dict]) -> list[str]:
    """Autres entreprises qui ont déjà au moins la moitié de cet import : sans doute une erreur d'entreprise."""
    out = set()
    for lignes, connues, ident, nom in ((imp["ventes"], ventes, "Facture", "Client"), (imp["devis"], devis, "Devis", "Client"),
                                        (imp["contacts"], contacts_, "Id", "Nom")):
        arrivent = {(x[ident], cle(x[nom])) for x in lignes}
        par: dict[str, set] = defaultdict(set)
        for x in connues:
            if not _meme(x["Entreprise"], entreprise):
                par[x["Entreprise"]].add((x[ident], cle(x[nom])))
        out |= {e for e, l in par.items() if arrivent and len(arrivent & l) * 2 >= len(arrivent)}
    return sorted(out)


def enregistrer(reg: Registre, entreprise: str, imp: dict, tout: bool = False,
                fichiers: list[tuple[str, str]] = (), jour: date | None = None) -> None:
    """`fichiers` : (référence, nom) des fichiers lus, notés comme importés une fois tout le reste écrit."""
    if imp["ventes"]:
        _ranger(reg, ONGLET_VENTES, CHAMPS_VENTE, entreprise, imp["ventes"], tout)
    if imp["articles"]:
        _ranger(reg, ONGLET_ARTICLES, CHAMPS_ARTICLE, entreprise, imp["articles"], tout)
    if imp["devis"]:
        _ranger(reg, ONGLET_DEVIS, CHAMPS_DEVIS, entreprise, imp["devis"], tout, ident="Devis")
    if imp["contacts"]:
        _ranger(reg, ONGLET_CONTACTS, CHAMPS_CONTACT, entreprise, imp["contacts"], tout, ident="Id")
    # une facture du fichier sans écriture n'en a plus : ses anciennes lignes sont retirées
    factures = {v["Facture"] for v in imp["ventes"]}
    for k, onglet in (("ecr_ventes", ONGLET_ECR_VENTES), ("ecr_banque", ONGLET_ECR_BANQUE)):
        if imp[k]:
            _ranger(reg, onglet, CHAMPS_ECRITURE, entreprise, imp[k], tout, factures)
    if fichiers:
        _ranger(reg, ONGLET_IMPORTS, CHAMPS_IMPORT, entreprise, [
            {"Id": i, "Fichier": n, "Importé le": jour or date.today()} for i, n in dict(fichiers).items()], False, ident="Id")


def _relire(lignes: list[dict], champs: dict) -> list[dict]:
    return [{"Entreprise": config.canonique(texte(l.get("Entreprise"))),
             **{c: en_date(l.get(c)) if c in DATES else nombre(l.get(c)) if c in NOMBRES else texte(l.get(c))
                for c in champs}} for l in lignes]


def charger(reg: Registre) -> tuple[list[dict], ...]:
    """Ventes, articles, écritures de vente, écritures de banque, devis, contacts, fichiers importés."""
    lus = reg.lire_tous([onglet for onglet, _ in RANGEMENTS])
    return tuple(_relire(l, champs) for l, (_, champs) in zip(lus, RANGEMENTS))


def de(lignes: list[dict], entreprise: str) -> list[dict]:
    return [l for l in lignes if _meme(l["Entreprise"], entreprise)]


# --------------------------------------------------------------------------- fichiers du dossier Drive « Isanet »
def ref_fichier(doc: dict) -> str:
    """Référence d'un fichier du Drive : celle de son contenu s'il a été envoyé par ROTTA, sinon son identifiant."""
    m = re.search(r"Réf\. ROTTA ([a-f0-9]{16})", doc.get("description") or "")
    return m[1] if m else str(doc.get("id") or "")


def lisible(doc: dict) -> bool:
    """Excel ou CSV : ROTTA sait en lire les données (un PDF est seulement classé)."""
    return str(doc.get("nom", "")).lower().endswith((".xlsx", ".csv")) or doc.get("type") in (
        "text/csv", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def a_importer(docs: list[dict], imports: list[dict]) -> list[dict]:
    """Exports déposés dans le dossier « Isanet » et pas encore importés, du plus ancien au plus récent."""
    faits = {i["Id"] for i in imports}
    return sorted((d for d in docs if d.get("axe") == "isanet" and d.get("id") and lisible(d)
                   and ref_fichier(d) not in faits), key=lambda d: str(d.get("date", "")))


def dernier_import(imports: list[dict]) -> date | None:
    return max((i["Importé le"] for i in imports if i["Importé le"]), default=None)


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


def coordonnees(fiches: list[dict], ventes: list[dict]):
    """Fonction (facture ou devis) -> (e-mail, téléphone) : la fiche contact d'abord, sinon l'e-mail des factures."""
    ids = {c["Id"]: c for c in fiches}
    noms = {cle(c["Nom"]): c for c in fiches}
    mails = {cle(v["Client"]): v["E-mail"] for v in ventes if v["E-mail"]}

    def trouver(x: dict) -> tuple[str, str]:
        k = cle(x["Client"])
        c = ids.get(x.get("Id client") or None) or noms.get(k) or {}
        return c.get("E-mail") or x.get("E-mail") or mails.get(k, ""), c.get("Téléphone", "")
    return trouver


def fiches_a_corriger(fiches: list[dict]) -> list[dict]:
    """Contacts dont le SIRET ou le n° de TVA manque ou semble faux (contrôle des chiffres, rien n'est vérifié en ligne)."""
    from dossier import siret_douteux

    out = []
    for c in fiches:
        siret, tva = "".join(c["SIRET"].split()), "".join(c["N° TVA"].split()).upper()
        pro = "particulier" not in cle(c["Type"])
        pb = []
        if not siret:
            pb += ["SIRET manquant"] if pro else []
        elif len(siret) == 9 and siret.isdigit():
            pb.append("SIREN (9 chiffres) à la place du SIRET (14)")
        elif d := siret_douteux(siret):
            pb.append(d.rstrip("."))
        if tva.startswith("FR"):
            if not re.fullmatch(r"FR[0-9A-Z]{2}\d{9}", tva):
                pb.append("N° de TVA incomplet")
            elif siret and tva[4:] != siret[:9]:
                pb.append("Le n° de TVA et le SIRET ne sont pas de la même entreprise")
            elif tva[2:4].isdigit() and int(tva[2:4]) != (12 + 3 * (int(tva[4:]) % 97)) % 97:
                pb.append("N° de TVA : erreur de frappe possible")
        if pb:
            out.append({"Client": c["Nom"], "À corriger": " ; ".join(pb), "SIRET": c["SIRET"], "N° TVA": c["N° TVA"]})
    return sorted(out, key=lambda x: x["Client"].casefold())


def etat_devis(d: dict, factures: set[str] = frozenset()) -> str:
    """Facturé, Accepté, Perdu, Brouillon ou En attente, d'après le statut d'Isanet et les factures liées."""
    s = cle(d["Statut"])
    if any(m in s for m in ("refus", "perdu", "annul", "rejet", "sanssuite", "expire")):
        return "Perdu"
    if d["Devis"] in factures or (s.startswith("factur") or "transform" in s):
        return "Facturé"
    if "brouillon" in s or "provisoire" in s:
        return "Brouillon"
    if any(m in s for m in ("accept", "sign", "valid", "gagn")) and not any(m in s for m in ("attente", "asign", "avalid", "non")):
        return "Accepté"
    return "En attente"


def suivi_devis(devis: list[dict], ventes: list[dict], jour: date | None = None) -> list[dict]:
    """Devis avec leur état et, pour ceux en attente, leur âge en jours (les plus gros montants d'abord)."""
    jour = jour or date.today()
    factures = {n for v in ventes if comptee(v) for n in re.split(r"[\s,;]+", v["Devis"]) if n}
    out = []
    for d in devis:
        etat = etat_devis(d, factures)
        out.append({**d, "État": etat, "Jours": (jour - d["Date"]).days if d["Date"] and etat == "En attente" else None})
    return sorted(out, key=lambda d: -(d["HT"] or 0))


def reglements(banque: list[dict]) -> list[dict]:
    """Mouvements du compte bancaire : encaissement positif, remboursement négatif."""
    return [{"Facture": e["Facture"], "Date": e["Date"], "Montant": round((e["Débit"] or 0) - (e["Crédit"] or 0), 2)}
            for e in banque if e["Compte"].startswith("5")]


def reglements_a_verifier(ventes: list[dict], banque: list[dict]) -> list[dict]:
    """Factures réglées au-delà de leur montant (l'écart le plus gros d'abord)."""
    ttc: dict[str, float] = defaultdict(float)
    client = {}
    for v in ventes:
        if comptee(v):
            ttc[v["Facture"]] += v["TTC"] or 0
            client[v["Facture"]] = v["Client"]
    par: dict[str, list[float]] = defaultdict(list)
    for r in reglements(banque):
        par[r["Facture"]].append(r["Montant"])
    out = []
    for f, montants in par.items():
        regle = round(sum(montants), 2)
        if f in ttc and regle > 0.01 and regle > ttc[f] + 0.01:
            deux = any(n > 1 for m, n in Counter(montants).items() if m > 0)
            out.append({"Client": client[f], "Facture": f, "TTC": round(ttc[f], 2), "Réglé": regle,
                        "En trop": round(regle - ttc[f], 2),
                        "Piste": "Même montant saisi plusieurs fois" if deux else "Montant réglé trop élevé"})
    return sorted(out, key=lambda x: -x["En trop"])


def regles_avant(ventes: list[dict], banque: list[dict]) -> list[dict]:
    """Règlements reçus avant la date de la facture."""
    dates = {v["Facture"]: v for v in ventes if comptee(v) and v["Date"]}
    out = [{"Client": dates[r["Facture"]]["Client"], "Facture": r["Facture"], "Règlement": r["Date"],
            "Date facture": dates[r["Facture"]]["Date"], "Avance": (dates[r["Facture"]]["Date"] - r["Date"]).days,
            "Montant": r["Montant"]} for r in reglements(banque)
           if r["Facture"] in dates and r["Date"] and r["Montant"] > 0 and r["Date"] < dates[r["Facture"]]["Date"]]
    return sorted(out, key=lambda x: -x["Avance"])


def desequilibres(ecritures: list[dict]) -> list[str]:
    """Factures dont le total des débits n'est pas égal au total des crédits."""
    s: dict[str, float] = defaultdict(float)
    for e in ecritures:
        s[e["Facture"]] += (e["Débit"] or 0) - (e["Crédit"] or 0)
    return sorted(f for f, x in s.items() if abs(x) > 0.02)


def _taux(libelle: str) -> float | None:
    """« TVA 5.5% » -> 5.5"""
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*%", libelle)
    return float(m[1].replace(",", ".")) if m else None


def tva_par_taux(ventes: list[dict], ecr_ventes: list[dict]) -> list[dict]:
    """[{Taux, Base HT, TVA, Part}] du plus gros au plus petit. Le taux vient des comptes 4457 des écritures ; la base en
    est déduite. Ce qui reste du HT facturé n'a pas de TVA. Sans écritures pour ces factures : liste vide."""
    nums = {v["Facture"] for v in ventes if comptee(v)}
    t: dict[str, float] = defaultdict(float)
    ht = 0.0
    for e in ecr_ventes:
        if e["Facture"] not in nums:
            continue
        montant = (e["Crédit"] or 0) - (e["Débit"] or 0)
        if e["Compte"].startswith("4457"):
            t[e["Libellé"] or e["Compte"]] += montant
        elif e["Compte"][:1] in ("7", "6"):
            ht += montant  # ventes, remises et escomptes déduits
    if not t and not ht:
        return []
    out = []
    for lib, tva in t.items():
        x = _taux(lib)
        out.append({"Taux": f"{x:g} %".replace(".", ",") if x else lib, "_taux": x, "Base HT": round(tva / x * 100, 2) if x else None,
                    "TVA": round(tva, 2)})
    if all(l["Base HT"] is not None for l in out):
        reste = round(ht - sum(l["Base HT"] for l in out), 2)
        if reste > max(1.0, 0.001 * abs(ht)):  # en dessous : arrondis
            out.append({"Taux": "Sans TVA", "_taux": 0.0, "Base HT": reste, "TVA": 0.0})
    total = sum(l["Base HT"] or 0 for l in out)
    for l in out:
        l["Part"] = (l["Base HT"] or 0) / total * 100 if total > 0 else 0.0
    return sorted(out, key=lambda l: -(l["Base HT"] or 0))


def tva_par_mois(ventes: list[dict], banque: list[dict], annee: int) -> dict[str, list[float]]:
    """TVA de l'année, mois par mois : « facturée » (date de facture) et « encaissée » (part de TVA de chaque règlement,
    au mois où il est reçu). Pour des services, c'est en principe l'encaissement qui compte, sauf option pour les débits."""
    facturee, encaissee = [0.0] * 12, [0.0] * 12
    ratio = {}
    for v in ventes:
        if not comptee(v):
            continue
        if v["Date"] and v["Date"].year == annee:
            facturee[v["Date"].month - 1] += v["TVA"] or 0
        if v["TTC"]:
            ratio[v["Facture"]] = (v["TVA"] or 0) / v["TTC"]
    for x in reglements(banque):
        if x["Date"] and x["Date"].year == annee and x["Facture"] in ratio:
            encaissee[x["Date"].month - 1] += x["Montant"] * ratio[x["Facture"]]
    return {"facturee": [round(x, 2) for x in facturee], "encaissee": [round(x, 2) for x in encaissee]}


def points(ventes: list[dict], jour: date | None = None, banque: list[dict] = ()) -> list[tuple[str, str, str]]:
    """Points à vérifier, calculés (sans IA) : (niveau, étiquette, texte)."""
    from dossier import ecart

    k = indicateurs(ventes, jour)
    vs = [v for v in ventes if comptee(v)]
    out = []

    def eur(x):
        return f"{x:,.2f} €".replace(",", " ").replace(".", ",")

    if k["nb_retard"]:
        out.append(("warning", "Retards de paiement", f"{k['nb_retard']} facture(s) échue(s), pour {eur(k['retard'])}."))
    trop = reglements_a_verifier(ventes, banque)
    if trop:
        out.append(("warning", "Factures trop réglées", f"{len(trop)} facture(s) réglée(s) au-delà de leur montant, pour "
                    f"{eur(sum(x['En trop'] for x in trop))}. Le détail est dans « Règlements »."))
    avant = [x for x in regles_avant(ventes, banque) if x["Avance"] > 30]
    if avant:
        out.append(("warning", "Réglées bien avant la facture",
                    f"{len(avant)} règlement(s) reçu(s) plus de 30 jours avant la facture. Si c'est un acompte, demandez au "
                    "cabinet s'il fallait une facture d'acompte et à quel mois déclarer la TVA."))
    if k["nb_crediteur"]:
        out.append(("warning", "Trop encaissé ou avoirs",
                    f"{k['nb_crediteur']} facture(s) ou avoir(s) avec un reste négatif, pour {eur(k['crediteur'])}. "
                    "À vérifier : avoir pas encore utilisé, acompte ou règlement saisi deux fois."))
    clients = par_client(ventes)
    if clients and clients[0]["Part"] >= 25:
        out.append(("warning", "Dépendance à un client",
                    f"{clients[0]['Client']} représente {clients[0]['Part']:.0f} % du chiffre d'affaires."))
    if n := sum(1 for v in vs if ecart(v)):
        out.append(("warning", "Montants", f"{n} facture(s) où HT + TVA ne donne pas le TTC."))
    sans_tva = [v for v in vs if (v["HT"] or 0) > 0 and not v["TVA"]]
    if sans_tva:
        out.append(("info", "Factures sans TVA", f"{len(sans_tva)} facture(s), pour {eur(somme(sans_tva, 'HT'))} HT. Normal "
                    "dans certains cas (autoliquidation, par exemple) : à faire confirmer par le cabinet."))
    if n := sum(1 for v in vs if restant(v) > 0.01 and not v["Échéance"]):
        out.append(("info", "Sans échéance", f"{n} facture(s) à encaisser sans date d'échéance : leur retard ne peut "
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
