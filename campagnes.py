"""Campagnes d'une entreprise : newsletter à ses clients ou prospection, prospects importés et résultats.

Les prospects sont des fiches de l'onglet « ROTTA - Clients » dont le Type est « Prospect ». Chaque mail est une ligne de
« ROTTA - Envois » qui porte le numéro de sa campagne. Les ouvertures ne sont pas suivies : la CNIL demande pour cela
l'accord de chaque destinataire, et le script mail ne le permet pas.
"""
from __future__ import annotations

import hashlib

import clients as cl
import config
import isanet
from dossier import Registre, texte
from sheets import cle

ONGLET_CAMPAGNES = config.PREFIXE_ONGLETS_APP + "Campagnes"
COLONNES = ["Id", "Entreprise", "Type", "Nom", "Expéditeur", "Objet", "Créée le", "Modifié le", "Message"]
NEWSLETTER, PROSPECTION = "Newsletter", "Prospection"
ECHEC = "Échec"
MAUVAISE = "Adresse incorrecte"
REFUS = "Pas intéressé"
REPONSES = ["A répondu", "Intéressé", REFUS]
SUIVIS = REPONSES + [MAUVAISE]
MAX_IMPORT = 2000

_TITRES = {"E-mail": ["e-mail", "email", "mail", "courriel", "adresse e-mail", "adresse email", "adresse mail"],
           "Nom": ["societe", "entreprise", "raison sociale", "=nom", "nom de l", "nom client", "client", "domaine", "exploitation"],
           "Contact": ["contact", "interlocuteur", "dirigeant", "responsable", "prenom"],
           "Téléphone": ["telephone", "tel", "portable", "mobile"],
           "Adresse": ["adresse", "ville", "commune"]}
_TITRES = {champ: [("=" if t[0] == "=" else "") + cle(t) for t in titres] for champ, titres in _TITRES.items()}


class ErreurImport(Exception):
    pass


def identifiant(entreprise: str, genre: str, origine: str, expediteur: str) -> str:
    """Le même message, du même expéditeur, aux mêmes contacts : la même campagne, reprise si elle a été coupée."""
    return hashlib.sha256("\0".join([cle(config.canonique(entreprise)), genre, origine, expediteur]).encode()).hexdigest()[:12]


# --------------------------------------------------------------------------- Google Sheet
def charger(reg: Registre) -> list[dict]:
    return [{c: texte(l.get(c)) for c in COLONNES} for l in reg.lire(ONGLET_CAMPAGNES) if texte(l.get("Id"))]


def creer(reg: Registre, entreprise: str, id_: str, genre: str, nom: str, expediteur: str, objet: str, deja: bool,
          message: str = "") -> None:
    reg.ecrire(ONGLET_CAMPAGNES, COLONNES, lambda l: texte(l.get("Id")), [{
        "Id": id_, "Entreprise": config.canonique(entreprise), "Type": genre, "Nom": nom, "Expéditeur": expediteur,
        "Objet": objet, "Message": message, **({} if deja else {"Créée le": cl.maintenant()})}])


def noter(reg: Registre, entreprise: str, id_: str, genre: str, objet: str, faits: list[tuple[dict, str, bool]]) -> None:
    """`faits` : (fiche, référence, parti) de chaque contact. Un nouvel essai réussi remplace l'échec."""
    reg.ecrire(cl.ONGLET_ENVOIS, cl.COLONNES_ENVOI, lambda l: texte(l.get("Id")), [{
        "Id": ref, "Entreprise": config.canonique(entreprise), "Id client": f["Id"], "Client": f["Nom"], "E-mail": f["E-mail"],
        "Objet": objet, "Documents": genre, "Campagne": id_, "État": "Envoyé" if parti else ECHEC,
        "Envoyé le": cl.maintenant()} for f, ref, parti in faits])


def noter_suivi(reg: Registre, ref: str, suivi: str) -> None:
    reg.ecrire(cl.ONGLET_ENVOIS, cl.COLONNES_ENVOI, lambda l: texte(l.get("Id")), [{"Id": ref, "Suivi": suivi}])


# --------------------------------------------------------------------------- prospects
def lire_fichier(nom: str, contenu: bytes, connus: set[str]) -> tuple[list[dict], dict[str, int]]:
    """(prospects à ajouter, lignes écartées par motif). `connus` : adresses déjà présentes, en minuscules."""
    try:
        pages = isanet._pages(nom, contenu)
    except isanet.ErreurImport as e:
        raise ErreurImport(str(e).replace(" Refaites l'export dans Isanet.", "")) from e
    for grille in pages.values():
        for i, titres in enumerate(grille[:10]):
            cols = isanet._colonnes(titres, _TITRES)
            if "E-mail" in cols:
                return _trier(grille[i + 1:], cols, connus)
    raise ErreurImport("Aucune colonne « E-mail » trouvée. Mettez un titre à chaque colonne : Nom, E-mail, Téléphone…")


def _trier(lignes: list[list], cols: dict[str, int], connus: set[str]) -> tuple[list[dict], dict[str, int]]:
    out, vus, ecartes = [], set(connus), {"sans adresse correcte": 0, "déjà dans ROTTA ou en double": 0}
    for l in lignes:
        v = {c: texte(l[j]) if j < len(l) else "" for c, j in cols.items()}
        if not any(v.values()):
            continue
        mail = v["E-mail"].lower()
        if not cl.email_valide(v["E-mail"]):
            ecartes["sans adresse correcte"] += 1
        elif mail in vus:
            ecartes["déjà dans ROTTA ou en double"] += 1
        else:
            vus.add(mail)
            out.append({**v, "Nom": v.get("Nom") or v["E-mail"]})
    if len(out) > MAX_IMPORT:
        raise ErreurImport(f"Ce fichier contient {len(out)} prospects. Importez-en {MAX_IMPORT} au maximum à la fois.")
    return out, ecartes


# --------------------------------------------------------------------------- résultats
def de(campagnes: list[dict], entreprise: str) -> list[dict]:
    """De la plus récente à la plus ancienne."""
    return sorted((c for c in campagnes if config.meme_entreprise(c["Entreprise"], entreprise)),
                  key=lambda c: c["Créée le"], reverse=True)


def resultats(envois: list[dict], id_: str, desinscrits: set[str] | None) -> dict:
    """Chiffres d'une campagne. `desinscrits` None : la liste n'a pas pu être lue."""
    lignes = [e for e in envois if e["Campagne"] == id_]
    partis = [e for e in lignes if e["État"] != ECHEC]
    return {"lignes": lignes, "envoyes": len(partis), "echecs": len(lignes) - len(partis),
            "reponses": sum(e["Suivi"] in REPONSES for e in partis), "interesses": sum(e["Suivi"] == "Intéressé" for e in partis),
            "mauvaises": sum(e["Suivi"] == MAUVAISE for e in partis),
            "desinscrits": None if desinscrits is None else sum(e["E-mail"].lower() in desinscrits for e in partis)}


def pourcent(n: int, total: int) -> str:
    return f"{100 * n / total:.1f}".rstrip("0").rstrip(".").replace(".", ",") + " %" if total else "–"


def a_eviter(envois: list[dict], genre: str) -> set[str]:
    """Adresses signalées incorrectes et, pour la prospection, celles qui ont dit non."""
    motifs = {MAUVAISE} | ({REFUS} if genre == PROSPECTION else set())
    return {e["E-mail"].lower() for e in envois if e["Suivi"] in motifs}
