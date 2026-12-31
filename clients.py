"""Clients de chaque entreprise : une fiche contact par client, et le journal des documents qui leur sont envoyés.

Les fiches sont dans l'onglet « ROTTA - Clients » du Google Sheet, à part de l'onglet « ROTTA - Contacts » qui est
remplacé à chaque import d'Isanet. Un contact venu d'Isanet s'affiche aussi ; le modifier crée sa fiche ici.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import config
from dossier import Registre, texte
from sheets import cle

ONGLET_CLIENTS = config.PREFIXE_ONGLETS_APP + "Clients"
ONGLET_ENVOIS = config.PREFIXE_ONGLETS_APP + "Envois"
CHAMPS_CLIENT = ["Nom", "Contact", "E-mail", "Autres e-mails", "Téléphone", "Adresse", "Forme juridique", "SIRET", "N° TVA", "Notes"]
PROSPECT = "Prospect"  # valeur de la colonne Type ; vide pour un client
COLONNES_CLIENT = ["Id", "Entreprise", *CHAMPS_CLIENT, "Supprimée", "Modifié le", "Type", "Origine"]
COLONNES_ENVOI = ["Id", "Entreprise", "Id client", "Client", "E-mail", "Objet", "Documents", "Envoyé le", "Modifié le", "Campagne",
                  "État", "Suivi", "Copie à"]

# Champ de la fiche entreprise -> champ de la fiche client (les autres informations reprises vont dans les notes)
DEPUIS_FICHE = {"Dirigeant": "Contact", "E-mail": "E-mail", "Téléphone": "Téléphone", "Adresse": "Adresse",
                "Forme juridique": "Forme juridique", "SIRET": "SIRET", "N° TVA": "N° TVA"}
# Propres au suivi de l'entreprise : pas proposées d'office quand on reprend une fiche pour un client
PAS_D_OFFICE = {"Expert-comptable", "E-mail expert-comptable", "Logiciel comptable", "Pièces attendues", "Notes"}


def nouvel_id() -> str:
    return uuid.uuid4().hex[:12]


def maintenant() -> str:
    return datetime.now(ZoneInfo("Europe/Paris")).strftime("%Y-%m-%d %H:%M")


def email_valide(s: str) -> bool:
    """Une seule adresse, sans virgule ni retour à la ligne (jamais deux destinataires par erreur)."""
    return bool(re.fullmatch(r"[A-Za-z0-9._%+'\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+", str(s or "")))


def separer(s: str) -> list[str]:
    """Adresses écrites une par ligne, ou séparées par des virgules, points-virgules ou espaces ; sans doublon."""
    vues: dict[str, str] = {}
    for a in re.split(r"[\s,;]+", str(s or "")):
        if a:
            vues.setdefault(a.lower(), a)
    return list(vues.values())


def adresses(fiche: dict) -> list[str]:
    """Adresses utilisables d'une fiche, la principale d'abord. Les newsletters ne vont qu'à la principale."""
    return [a for a in separer(f"{fiche['E-mail']} {fiche.get('Autres e-mails', '')}") if email_valide(a)]


# --------------------------------------------------------------------------- Google Sheet
def charger(reg: Registre) -> tuple[list[dict], list[dict]]:
    """(fiches, envois) de toutes les entreprises, fiches supprimées comprises."""
    fiches, envois = reg.lire_tous([ONGLET_CLIENTS, ONGLET_ENVOIS])
    return ([{c: texte(l.get(c)) for c in COLONNES_CLIENT} for l in fiches if texte(l.get("Id"))],
            [{c: texte(l.get(c)) for c in COLONNES_ENVOI} for l in envois if texte(l.get("Id"))])


def enregistrer(reg: Registre, entreprise: str, id_: str, champs: dict) -> None:
    # la clé est l'entreprise ET l'identifiant : un numéro d'Isanet peut exister dans deux entreprises
    ligne = {"Id": id_, "Entreprise": config.canonique(entreprise), "Supprimée": "",
             **{c: v for c, v in champs.items() if c in (*CHAMPS_CLIENT, "Type", "Origine")}}
    reg.ecrire(ONGLET_CLIENTS, COLONNES_CLIENT, _identite, [ligne])


def supprimer(reg: Registre, entreprise: str, fiche: dict) -> None:
    """La ligne reste dans le Google Sheet, marquée « Supprimée » : elle est récupérable."""
    reg.ecrire(ONGLET_CLIENTS, COLONNES_CLIENT, _identite, [
        {"Id": fiche["Id"], "Entreprise": config.canonique(entreprise), "Nom": fiche["Nom"], "Supprimée": "Oui"}])


def noter_envoi(reg: Registre, entreprise: str, fiche: dict, email: str, objet: str, documents: list[str],
                ref: str, copie: str = "") -> None:
    reg.ecrire(ONGLET_ENVOIS, COLONNES_ENVOI, lambda l: texte(l.get("Id")), [{
        "Id": ref, "Entreprise": config.canonique(entreprise), "Id client": fiche["Id"], "Client": fiche["Nom"],
        "E-mail": email, "Objet": objet, "Documents": "\n".join(documents), "Envoyé le": maintenant(),
        "Copie à": copie}])


def _identite(l: dict) -> str:
    return cle(config.canonique(texte(l.get("Entreprise")))) + "|" + texte(l.get("Id"))


# --------------------------------------------------------------------------- liste affichée
def _d_isanet(contacts: list[dict], factures: list[dict]) -> list[dict]:
    if contacts:
        return [{"Id": "isa-" + x["Id"], "Nom": x["Nom"], "Contact": f"{x['Prénom contact']} {x['Nom contact']}".strip(),
                 "E-mail": x["E-mail"], "Téléphone": x["Téléphone"], "SIRET": x["SIRET"], "N° TVA": x["N° TVA"],
                 "Adresse": _adresse(x["Adresse"], x["Adresse 2"], x["Code postal"], x["Ville"])} for x in contacts]
    return [{"Id": "vte-" + cle(x["Client"]), "Nom": x["Client"], "E-mail": x["E-mail"],
             "Adresse": _adresse(x["Adresse"], x["Code postal"], x["Ville"])} for x in factures if x["Client"]]


def _adresse(*morceaux: str) -> str:
    return " ".join(m for m in morceaux if m)


def de(fiches: list[dict], entreprise: str, contacts: list[dict] = (), factures: list[dict] = ()) -> list[dict]:
    """Clients d'une entreprise, par ordre alphabétique : ses fiches, puis les contacts d'Isanet qui n'en ont pas."""
    siennes = [f for f in fiches if config.meme_entreprise(f["Entreprise"], entreprise) and f["Type"] != PROSPECT]
    gardees = [{**f, "Isanet": False} for f in siennes if not f["Supprimée"]]
    ids, noms = {f["Id"] for f in siennes}, {cle(f["Nom"]) for f in gardees}
    for x in _d_isanet(list(contacts), list(factures)):
        if x["Id"] not in ids and cle(x["Nom"]) not in noms:
            gardees.append({**{c: "" for c in CHAMPS_CLIENT}, **x, "Isanet": True})
    return sorted(gardees, key=lambda f: f["Nom"].casefold())


def prospects_de(fiches: list[dict], entreprise: str) -> list[dict]:
    return sorted(({**f, "Isanet": False} for f in fiches if f["Type"] == PROSPECT and not f["Supprimée"]
                   and config.meme_entreprise(f["Entreprise"], entreprise)), key=lambda f: f["Nom"].casefold())


def ajouter_prospects(reg: Registre, entreprise: str, liste: list[dict], origine: str) -> None:
    reg.ecrire(ONGLET_CLIENTS, COLONNES_CLIENT, _identite, [
        {**{c: v for c, v in p.items() if c in CHAMPS_CLIENT}, "Id": nouvel_id(), "Entreprise": config.canonique(entreprise),
         "Type": PROSPECT, "Origine": origine} for p in liste])


def chercher(liste: list[dict], mots: str) -> list[dict]:
    m = [cle(x) for x in str(mots or "").split()]
    return [f for f in liste if all(x in cle(" ".join(f[c] for c in CHAMPS_CLIENT)) for x in m)]


def envois_de(envois: list[dict], entreprise: str, id_client: str) -> list[dict]:
    """Du plus récent au plus ancien."""
    return sorted((e for e in envois if e["Id client"] == id_client and e["État"] != "Échec" and config.meme_entreprise(e["Entreprise"], entreprise)),
                  key=lambda e: e["Envoyé le"], reverse=True)


def depuis_fiche(fiche: dict, champs: list[str]) -> dict:
    """Fiche client à partir des cases choisies de la fiche entreprise : rien n'est perdu, le reste va dans les notes."""
    out = {DEPUIS_FICHE[c]: fiche[c] for c in champs if c in DEPUIS_FICHE and fiche[c]}
    notes = [fiche[c] if c == "Notes" else f"{c} : {fiche[c]}" for c in champs if c not in DEPUIS_FICHE and fiche[c]]
    return {**out, **({"Notes": "\n".join(notes)} if notes else {})}
