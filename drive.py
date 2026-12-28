"""Envoi de documents (factures, tickets de caisse) vers Google Drive.

Le dépôt passe par un petit script Google Apps Script installé sur le compte Google de
l'utilisateur (voir drive_script/Code.gs) : les fichiers appartiennent à ce compte et
restent privés. L'application ne garde aucune copie : le fichier transite en mémoire,
en HTTPS, protégé par un jeton secret.
"""
from __future__ import annotations

import base64
import hashlib
import re
import unicodedata
from datetime import date

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from config import canonique, variantes

TAILLE_MAX = 20 * 1024 * 1024  # 20 Mo
EXTENSIONS = ["pdf", "jpg", "jpeg", "png", "heic", "heif", "webp"]
TYPES_DOCUMENT = ["Facture", "Ticket de caisse", "Note de frais", "Autre"]
MOIS = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août", "Septembre", "Octobre",
        "Novembre", "Décembre"]


class ErreurDrive(Exception):
    pass


def type_reel(contenu: bytes) -> str | None:
    """Type MIME d'après le contenu réel du fichier (et non son nom), ou None s'il n'est pas accepté."""
    if contenu.startswith(b"%PDF-"):
        return "application/pdf"
    if contenu.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if contenu.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if contenu[:4] == b"RIFF" and contenu[8:12] == b"WEBP":
        return "image/webp"
    if contenu[4:8] == b"ftyp" and contenu[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"heif", b"hevc"):
        return "image/heic"
    return None


EXTENSION_DE = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp",
                "image/heic": "heic"}


def propre(texte: str, longueur: int = 60) -> str:
    """Texte sûr pour un nom de fichier ou de dossier."""
    texte = unicodedata.normalize("NFC", str(texte))
    texte = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", texte)
    texte = re.sub(r"\s+", " ", texte).strip(" .")
    return texte[:longueur] or "document"


def nom_fichier(jour: date, nom: str, montant: float | None, mime: str, defaut: str = "Document") -> str:
    """« Intermarché (07-12-26) - 45,50 €.pdf » : le nom saisi (fournisseur), puis la date.

    Les « / » sont interdits dans un nom de fichier : la date s'écrit avec des tirets.
    """
    base = propre(nom, 80) if str(nom or "").strip() else propre(defaut, 40)
    texte = f"{base} ({jour:%d-%m-%y})"
    if montant:
        texte += " - " + f"{montant:.2f}".replace(".", ",") + " €"
    return texte + "." + EXTENSION_DE[mime]


def date_du_nom(nom: str) -> date | None:
    """Date écrite dans le nom d'un document (« Carrefour (01-12-26).pdf », « 2026-12-01 … »), si elle est
    plausible (pas d'année dans le futur lointain)."""
    nom = str(nom or "")
    trouve = re.search(r"(20\d\d)-(\d\d)-(\d\d)", nom)
    essais = [(int(trouve.group(1)), int(trouve.group(2)), int(trouve.group(3)))] if trouve else []
    for m in re.finditer(r"(?<!\d)(\d{1,2})[/\-:._ ](\d{1,2})[/\-:._ ](\d{4}|\d{2})(?!\d)", nom):
        a = int(m.group(3))
        essais.append((a + 2000 if a < 100 else a, int(m.group(2)), int(m.group(1))))
    for a, mo, j in essais:
        if 2015 <= a <= date.today().year + 1:
            try:
                return date(a, mo, j)
            except ValueError:
                continue
    return None


def classement(doc: dict) -> tuple[str, str]:
    """(Année, « MM - Mois ») d'une facture des archives : la date écrite dans son nom d'abord (c'est celle
    du document), sinon son dossier, sinon sa date d'ajout si le dossier indique une année impossible."""
    jour = date_du_nom(doc.get("nom", ""))
    if jour:
        return str(jour.year), f"{jour.month:02d} - {MOIS[jour.month - 1]}"
    annee, mois = str(doc.get("annee") or ""), str(doc.get("mois") or "")
    if annee.isdigit() and not (2015 <= int(annee) <= date.today().year + 1):
        d = str(doc.get("date", ""))
        if re.match(r"20\d\d-\d\d", d):
            return d[:4], f"{d[5:7]} - {MOIS[int(d[5:7]) - 1]}"
    return annee, mois


def chemin(jour: date, entreprise: str) -> list[str]:
    """Dossiers : Année / 12 - Décembre / Entreprise."""
    return [str(jour.year), f"{jour.month:02d} - {MOIS[jour.month - 1]}", propre(entreprise, 40)]


def chemin_archive(jour: date, entreprise: str) -> list[str]:
    """Classement des factures : Entreprise / Factures / Année / 12 - Décembre."""
    return [propre(entreprise, 40), "Factures", str(jour.year), f"{jour.month:02d} - {MOIS[jour.month - 1]}"]


DOSSIER_ARCHIVES = "ROTTA – Archives"  # même nom que dans Code.gs
DOSSIER_ISANET = "Isanet"  # Entreprise / Isanet : exports et factures d'Isanet, hors du classement par mois


DOSSIER_A_CLASSER = "À classer"  # Entreprise / À classer : déposé à la main, l'agent propose où le ranger


def _nom_simple(nom: str) -> str:
    t = unicodedata.normalize("NFD", str(nom or "")).casefold()
    return " ".join("".join(c for c in t if unicodedata.category(c) != "Mn").split())


_AXES_A_PART = {_nom_simple(DOSSIER_ISANET): "isanet", _nom_simple(DOSSIER_A_CLASSER): "a_classer"}


def verifier_isanet(nom: str, contenu: bytes) -> tuple[str, str]:
    """(type MIME, extension) d'un fichier venu d'Isanet : Excel, CSV ou PDF ; sinon ErreurDrive."""
    if not contenu:
        raise ErreurDrive(f"« {nom} » est vide.")
    if len(contenu) > TAILLE_MAX:
        raise ErreurDrive(f"« {nom} » dépasse 20 Mo.")
    if contenu.startswith(b"%PDF-"):
        return "application/pdf", "pdf"
    if contenu.startswith(b"PK\x03\x04") and b"xl/" in contenu:
        return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"
    if str(nom).lower().endswith(".csv") and b"\x00" not in contenu:
        return "text/csv", "csv"
    raise ErreurDrive(f"« {nom} » n'est ni un Excel (.xlsx), ni un CSV, ni un PDF : refusé.")


def deposer_isanet(url: str, jeton: str, entreprise: str, nom: str, contenu: bytes) -> dict:
    """Fichier venu d'Isanet : uniquement dans les archives privées, Entreprise / Isanet, sous son nom d'origine."""
    entreprise = canonique(entreprise)
    mime, ext = verifier_isanet(nom, contenu)
    base = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", str(nom))
    return _appel(url, jeton, {"action": "deposer", "nom": f"{propre(base, 120)}.{ext}", "type": mime,
                               "entreprise": entreprise, "seulementArchive": True,
                               "archive": [propre(entreprise, 40), DOSSIER_ISANET],
                               "donnees": base64.b64encode(contenu).decode(), "empreinte": empreinte(contenu),
                               "description": f"Isanet · {entreprise}"}, 120)


def dossier_isanet(url: str, jeton: str, entreprise: str) -> str:
    """Adresse du dossier Isanet de l'entreprise sur le Drive ; il est créé s'il n'existe pas."""
    return _dossier_prive(url, jeton, entreprise, DOSSIER_ISANET)


def dossier_a_classer(url: str, jeton: str, entreprise: str) -> str:
    """Adresse du dossier « À classer » de l'entreprise (privé) ; il est créé s'il n'existe pas."""
    return _dossier_prive(url, jeton, entreprise, DOSSIER_A_CLASSER)


def _dossier_prive(url: str, jeton: str, entreprise: str, dossier: str) -> str:
    parent = ""
    for nom in (DOSSIER_ARCHIVES, propre(canonique(entreprise), 40), dossier):
        parent = creer_dossier(url, jeton, parent, nom).get("id", "")
        _id_valide(parent)
    return f"https://drive.google.com/drive/folders/{parent}"


TYPES_SALARIE = ["DPAE", "Contrat de travail", "Autre"]
TYPE_BULLETIN = "Bulletin de salaire"


def nom_salarie(type_doc: str, salarie: str, jour: date, mime: str) -> str:
    return f"{propre(type_doc, 30)} - {propre(salarie, 60)} ({jour:%d-%m-%y}).{EXTENSION_DE[mime]}"


def nom_bulletin(salarie: str, annee: int, mois: int) -> str:
    return f"{TYPE_BULLETIN} - {propre(salarie, 60)} ({mois:02d}-{annee}).pdf"


def deposer_salarie(url: str, jeton: str, entreprise: str, salarie: str, type_doc: str, jour: date, mime: str,
                    contenu: bytes) -> dict:
    """Document d'un salarié (DPAE, contrat) : uniquement dans les archives, Entreprise / Salariés / Nom."""
    entreprise = canonique(entreprise)
    nom = nom_salarie(type_doc, salarie, jour, mime)
    return _appel(url, jeton, {"action": "deposer", "nom": nom, "type": mime, "entreprise": entreprise,
                               "seulementArchive": True,
                               "archive": [propre(entreprise, 40), "Salariés", propre(salarie, 60)],
                               "donnees": base64.b64encode(contenu).decode(), "empreinte": empreinte(contenu),
                               "description": f"{type_doc} · {entreprise} · {salarie}"}, 120)


def deposer_bulletin(url: str, jeton: str, entreprise: str, salarie: str, annee: int, mois: int,
                     contenu: bytes) -> dict:
    """Bulletin de salaire (PDF) : uniquement dans les archives, Entreprise / Salariés / Nom,
    nommé « Bulletin de salaire - NOM (MM-AAAA).pdf »."""
    if type_reel(contenu) != "application/pdf":
        raise ErreurDrive("Les bulletins de salaire doivent être des PDF.")
    entreprise = canonique(entreprise)
    nom = nom_bulletin(salarie, annee, mois)
    return _appel(url, jeton, {"action": "deposer", "nom": nom, "type": "application/pdf", "entreprise": entreprise,
                               "seulementArchive": True,
                               "archive": [propre(entreprise, 40), "Salariés", propre(salarie, 60)],
                               "donnees": base64.b64encode(contenu).decode(), "empreinte": empreinte(contenu),
                               "description": f"{TYPE_BULLETIN} · {entreprise} · {salarie} · {annee}-{mois:02d}"},
                  120)


def classer(url: str, jeton: str, doc: dict, entreprise: str, type_doc: str, nom: str, jour: date,
            ttc: float | None = None, type_salarie: str = "") -> dict:
    """Range un document du dossier « À classer » : bon nom, bon dossier, puis l'original part à la corbeille du Drive
    (30 jours). L'original n'est retiré que si la copie est bien arrivée. `type_salarie` : « bulletin » ou « autre » pour
    un document de salarié (archives privées uniquement), vide pour une facture ou un ticket."""
    _, _, contenu = lire(url, jeton, doc["id"])
    mime = verifier(doc.get("nom", "document"), contenu)
    try:
        if type_salarie == "bulletin":
            if mime != "application/pdf":  # photo d'un bulletin
                import scan
                contenu = scan.en_pdf([scan.ouvrir(contenu)])
            rep = deposer_bulletin(url, jeton, entreprise, nom, jour.year, jour.month, contenu)
        elif type_salarie:
            rep = deposer_salarie(url, jeton, entreprise, nom, type_doc, jour, mime, contenu)
        else:
            rep = deposer(url, jeton, chemin(jour, entreprise), nom_fichier(jour, nom, ttc, mime, type_doc), mime, contenu,
                          description=f"{type_doc} · {canonique(entreprise)} · {nom}", entreprise=entreprise, jour=jour)
    except DoublonDrive as err:  # le même fichier est déjà rangé : on enlève seulement l'original
        rep = {"nom": err.nom, "url": err.url, "doublon": True}
    try:
        supprimer(url, jeton, doc["id"])
    except ErreurDrive as err:
        raise ErreurDrive(f"rangé, mais l'original est resté dans « {DOSSIER_A_CLASSER} » ({err})") from err
    return rep


def verifier(nom: str, contenu: bytes) -> str:
    """Contrôle taille et type ; renvoie le type MIME réel ou lève ErreurDrive."""
    if not contenu:
        raise ErreurDrive(f"« {nom} » est vide.")
    if len(contenu) > TAILLE_MAX:
        raise ErreurDrive(f"« {nom} » dépasse 20 Mo.")
    mime = type_reel(contenu)
    if mime is None:
        raise ErreurDrive(f"« {nom} » n'est pas un PDF ni une photo (JPG, PNG, HEIC, WEBP) : refusé.")
    return mime


class DoublonDrive(ErreurDrive):
    """Le même fichier est déjà sur le Drive (lien dans .url)."""

    def __init__(self, nom: str, url: str):
        super().__init__(f"déjà présent sur le Drive : {nom}")
        self.nom, self.url = nom, url


def empreinte(contenu: bytes) -> str:
    """Référence courte du contenu, notée dans la description du fichier sur le Drive."""
    return hashlib.sha256(contenu).hexdigest()[:16]


def _appel(url: str, jeton: str, donnees: dict, delai: int = 60) -> dict:
    if not url.startswith("https://script.google.com/"):
        raise ErreurDrive("Adresse du script Drive invalide (elle doit commencer par https://script.google.com/).")
    if donnees.get("entreprise") and donnees.get("action") not in ("archives", "config", "deplacer"):
        donnees = {**donnees, "entreprise": nom_pour_script(url, jeton, donnees["entreprise"])}
    try:
        r = requests.post(url, json={"jeton": jeton, **donnees}, timeout=delai)
        r.raise_for_status()
        rep = r.json()
    except requests.RequestException as e:
        raise ErreurDrive(f"Google Drive injoignable ({type(e).__name__}).") from e
    except ValueError as e:
        raise ErreurDrive("Réponse inattendue du script Drive : vérifiez son déploiement (accès « Tout le monde »).") from e
    if rep.get("doublon"):
        raise DoublonDrive(str(rep.get("nom", "")), str(rep.get("url", "")))
    if not rep.get("ok"):
        raise ErreurDrive(f"Refus du script Drive : {rep.get('erreur', 'erreur inconnue')}.")
    return rep


# ------------------------------------------------------------------ noms d'entreprise
# Le script Google range le dossier choisi de chaque entreprise sous son nom tel qu'il a été écrit
# (ex. « RCN VITICOL », la faute du Google Sheet). On lui envoie ce nom-là pour retrouver le dossier
# partagé, mais les archives sont classées sous le bon nom (« RCN VITICOLE »).
_CLES: dict = {"quand": 0.0, "noms": None}
_VERROU_CLES = threading.Lock()


def _retenir_cles(brut: dict) -> dict:
    """Mémorise les noms connus du script et renvoie la configuration rangée sous les bons noms."""
    noms, propre_c = {}, {}
    for cle, v in (brut or {}).items():
        bon = canonique(cle).upper()
        if bon not in noms or cle.upper() == bon:  # le bon nom l'emporte s'il existe aussi
            noms[bon] = cle
            propre_c[bon] = v
    with _VERROU_CLES:
        _CLES.update(quand=time.time(), noms=noms)
    return propre_c


def nom_pour_script(url: str, jeton: str, entreprise: str) -> str:
    """Nom sous lequel le script connaît le dossier partagé de cette entreprise (ou le bon nom)."""
    bon = canonique(entreprise)
    if len(variantes(bon)) == 1:
        return bon
    if _CLES["noms"] is None or time.time() - _CLES["quand"] > 600:
        try:
            config(url, jeton)
        except ErreurDrive:
            pass
    return (_CLES["noms"] or {}).get(bon.upper(), bon)


def deposer(url: str, jeton: str, dossiers: list[str], nom: str, mime: str, contenu: bytes,
            description: str = "", entreprise: str = "", jour: date | None = None) -> dict:
    entreprise = canonique(entreprise)
    return _appel(url, jeton, {"action": "deposer", "chemin": dossiers, "nom": nom, "type": mime,
                               "entreprise": entreprise, "annee": jour.year if jour else None,
                               "mois": jour.month if jour else None,
                               "donnees": base64.b64encode(contenu).decode(), "description": description,
                               "empreinte": empreinte(contenu),
                               "archive": chemin_archive(jour, entreprise) if jour and entreprise else []}, 120)


MAJ_SCRIPT = ("Le script Google doit être mis à jour (nouvelle version de Code.gs à coller dans Apps Script, "
              "puis Déployer → Gérer les déploiements → Nouvelle version).")


def renommer(url: str, jeton: str, id_fichier: str, nouveau_nom: str) -> str:
    """Renomme un document des archives (l'extension est gardée par le script). Renvoie le nouveau nom."""
    nom = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", str(nouveau_nom or ""))
    nom = re.sub(r"\s+", " ", nom).strip(" .")[:150]
    if not nom:
        raise ErreurDrive("Le nouveau nom est vide.")
    try:
        rep = _appel(url, jeton, {"action": "renommer", "id": _id_valide(id_fichier), "nom": nom})
    except ErreurDrive as err:
        if "action inconnue" in str(err):
            raise ErreurDrive("Le script Google doit être mis à jour pour pouvoir renommer (nouvelle version "
                              "de Code.gs à coller dans Apps Script, puis « Nouvelle version »).") from err
        raise
    return rep.get("nom", nom)


def supprimer(url: str, jeton: str, id_fichier: str) -> str:
    """Met le fichier à la corbeille du Drive (récupérable 30 jours). Renvoie son nom."""
    return _appel(url, jeton, {"action": "supprimer", "id": _id_valide(id_fichier)}).get("nom", "")


def _id_valide(id_fichier: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,}", id_fichier or ""):
        raise ErreurDrive("Identifiant de fichier invalide.")
    return id_fichier


def lire(url: str, jeton: str, id_fichier: str) -> tuple[str, str, bytes]:
    """(nom, type MIME, contenu) d'un document, pour l'afficher dans l'application."""
    rep = _appel(url, jeton, {"action": "lire", "id": _id_valide(id_fichier)}, 120)
    return rep.get("nom", ""), rep.get("type", ""), base64.b64decode(rep.get("donnees", ""))


def entreprises_archivees(url: str, jeton: str) -> list[str]:
    noms: list[str] = []
    for e in _appel(url, jeton, {"action": "archives", "entreprise": ""}).get("entreprises", []):
        bon = canonique(e)
        if bon and bon.upper() not in {n.upper() for n in noms}:
            noms.append(bon)
    return noms


def archives(url: str, jeton: str, entreprise: str) -> dict:
    """Archives d'une entreprise : {"fichiers": [id, nom, url, date, taille, type, description, axe
    ("factures", "salaries", "isanet" ou "a_classer"), annee, mois, salarie], "salaries": [noms des dossiers salariés]}."""
    noms = variantes(entreprise)
    if len(noms) == 1:
        reps = [_appel(url, jeton, {"action": "archives", "entreprise": noms[0]}, 120)]
    else:  # le bon dossier et ceux des anciennes écritures, lus en même temps puis regroupés
        with ThreadPoolExecutor(len(noms)) as pool:
            reps = list(pool.map(lambda n: _appel(url, jeton, {"action": "archives", "entreprise": n}, 120), noms))
    fichiers, vus, salaries = [], set(), []
    for rep in reps:
        for f in rep.get("fichiers", []):
            if f.get("id") not in vus:
                vus.add(f.get("id"))
                a_part = _AXES_A_PART.get(_nom_simple(f.get("annee", "")))
                if f.get("axe", "factures") == "factures" and a_part:  # pas des factures d'achat classées
                    f = {**f, "axe": a_part, "annee": "", "mois": ""}
                fichiers.append(f)
        for s_ in rep.get("salaries", []):
            if s_.upper() not in {x.upper() for x in salaries}:
                salaries.append(s_)
    if len(reps) > 1:
        fichiers.sort(key=lambda f: str(f.get("date", "")), reverse=True)
    return {"fichiers": fichiers, "salaries": salaries}


def reprendre(url: str, jeton: str, entreprise: str, maxi: int = 25) -> dict:
    """Archive un lot de documents déjà présents dans le dossier Drive de l'entreprise.
    Renvoie {copies, ignores, restants, total} ; rappeler tant que restants > 0."""
    return _appel(url, jeton, {"action": "reprendre", "entreprise": entreprise, "max": maxi}, 300)


def etat_sauvegarde(url: str, jeton: str, entreprise: str) -> dict:
    """{dossier, total, sauvegardes, nbManquants, manquants, auto} pour le dossier partagé de l'entreprise."""
    return _appel(url, jeton, {"action": "etat", "entreprise": entreprise}, 120)


def activer_auto(url: str, jeton: str) -> bool:
    """Active la sauvegarde automatique (toutes les 30 minutes) dans le script Google."""
    return bool(_appel(url, jeton, {"action": "activerAuto"}).get("auto"))


def montant_du_nom(nom: str) -> float | None:
    """« BOSSA (10-12-26) - 45,50 €.pdf » -> 45.5."""
    m = re.search(r"(\d+(?:,\d{1,2})?) €", nom or "")
    return float(m.group(1).replace(",", ".")) if m else None


def lister(url: str, jeton: str, maxi: int = 15) -> list[dict]:
    return _appel(url, jeton, {"action": "lister", "max": maxi}).get("fichiers", [])


def dossiers(url: str, jeton: str, parent: str = "") -> dict:
    """Sous-dossiers de `parent` (vide = Mon Drive + dossiers partagés avec moi)."""
    return _appel(url, jeton, {"action": "dossiers", "parent": parent})


def creer_dossier(url: str, jeton: str, parent: str, nom: str) -> dict:
    """Crée le sous-dossier `nom` dans `parent` (vide = racine de Mon Drive) ; réutilisé s'il existe.
    Renvoie {id, nom, existait}."""
    nom = re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", str(nom or ""))).strip(" .")[:100]
    if not nom:
        raise ErreurDrive("Donnez un nom au dossier.")
    try:
        rep = _appel(url, jeton, {"action": "creerDossier", "parent": _id_valide(parent) if parent else "",
                                  "nom": nom})
    except ErreurDrive as err:
        if "action inconnue" in str(err):
            raise ErreurDrive(MAJ_SCRIPT) from err
        raise
    return {**rep.get("dossier", {}), "existait": bool(rep.get("existait"))}


def deplacer(url: str, jeton: str, id_fichier: str, entreprise: str) -> dict:
    """Déplace un document des archives vers l'entreprise `entreprise` (même classement)."""
    entreprise = canonique(entreprise)
    if not entreprise:
        raise ErreurDrive("Choisissez l'entreprise de destination.")
    try:
        # nom du dossier d'archives (le bon nom), sans traduction vers l'ancien nom du script
        return _appel(url, jeton, {"action": "deplacer", "id": _id_valide(id_fichier), "entreprise": entreprise})
    except ErreurDrive as err:
        if "action inconnue" in str(err):
            raise ErreurDrive(MAJ_SCRIPT) from err
        raise


def choisir(url: str, jeton: str, entreprise: str, id_dossier: str) -> dict:
    """Mémorise le dossier de destination d'une entreprise (id vide = dossier par défaut)."""
    return _retenir_cles(_appel(url, jeton, {"action": "choisir", "entreprise": entreprise, "id": id_dossier})
                         .get("choix", {}))


def config(url: str, jeton: str) -> dict:
    """Dossiers choisis : {ENTREPRISE: {id, nom, entreprise}}."""
    return _retenir_cles(_appel(url, jeton, {"action": "config"}).get("choix", {}))
