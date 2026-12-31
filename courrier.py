"""Envoi d'un mail avec pièces jointes depuis la boîte Google de l'utilisateur.

Le mail part par un petit script Google Apps Script installé sur son compte (mail_script/Mail.gs). Ce script peut
seulement envoyer : il ne lit pas la boîte mail, et ROTTA ne connaît jamais le mot de passe.
"""
from __future__ import annotations

import base64
import hashlib

import requests

from clients import email_valide

# Gmail limite un message à 25 Mo une fois les fichiers encodés, ce qui les grossit d'environ un tiers.
TAILLE_MAX = 18 * 1024 * 1024
PAR_LOT = 10  # clients par appel, pour rester loin de la durée limite du script


class ErreurCourrier(Exception):
    """`incertain` : la réponse s'est perdue, le mail est peut-être parti."""

    def __init__(self, message: str, incertain: bool = False):
        super().__init__(message)
        self.incertain = incertain


def envoyer(url: str, jeton: str, a: str, objet: str, message: str, pieces: list[tuple[str, str, bytes]], ref: str,
            cc: str = "") -> None:
    """`pieces` : (nom, type MIME, contenu). `ref` : la même pour un nouvel essai, le script n'envoie alors qu'une fois.
    `cc` : adresse en copie visible. L'action change de nom avec une copie : un ancien script, qui l'oublierait sans le
    dire, refuse alors le mail au lieu de l'envoyer sans copie."""
    if not email_valide(a):
        raise ErreurCourrier("L'adresse e-mail du client semble incorrecte.")
    if cc and not email_valide(cc):
        raise ErreurCourrier("L'adresse en copie semble incorrecte.")
    if not objet.strip() or not message.strip():
        raise ErreurCourrier("L'objet et le message ne peuvent pas être vides.")
    if not pieces or any(not c for _, _, c in pieces):
        raise ErreurCourrier("Un document est vide ou manquant.")
    if sum(len(c) for _, _, c in pieces) > TAILLE_MAX:
        raise ErreurCourrier("Les documents dépassent 18 Mo au total : envoyez-les en plusieurs fois.")
    _appeler(url, {
        "jeton": jeton, "action": "envoyerCopie" if cc else "envoyer", "ref": ref, "a": a, "cc": cc,
        "objet": " ".join(objet.split()), "message": message,
        "pieces": [{"nom": n, "type": t or "application/octet-stream", "donnees": base64.b64encode(c).decode()}
                   for n, t, c in pieces]})


def reference(ref: str, a: str) -> str:
    """Référence du mail d'un destinataire : la même à chaque nouvel essai du même envoi."""
    return hashlib.sha256(f"{ref}|{a.lower()}".encode()).hexdigest()[:24]


def envoyer_newsletter(url: str, jeton: str, expediteur: str, objet: str, prete, clients: list[tuple[str, str]]) -> dict[str, dict]:
    """`clients` : (adresse, référence), au plus PAR_LOT. Un mail séparé par client. Renvoie l'état de chaque référence."""
    if any(not email_valide(a) for a, _ in clients):
        raise ErreurCourrier("Une adresse e-mail semble incorrecte.")
    rep = _appeler(url, {
        "jeton": jeton, "action": "newsletter", "expediteur": expediteur, "objet": " ".join(objet.split()), "lien": url,
        "html": prete.corps, "texte": prete.texte,
        "images": [{"cid": c, "type": t, "donnees": d} for c, t, d in prete.images],
        "clients": [{"a": a, "ref": r} for a, r in clients]})
    return {e["ref"]: e for e in rep.get("etats", [])}


def desinscrits(url: str, jeton: str) -> tuple[set[str], int]:
    """(adresses désinscrites en minuscules, nombre de newsletters qui peuvent encore partir aujourd'hui)."""
    rep = _appeler(url, {"jeton": jeton, "action": "desinscrits"})
    return {str(a).lower() for a in rep.get("adresses", [])}, int(rep.get("reste", 0))


def desinscrire(url: str, jeton: str, a: str) -> None:
    _appeler(url, {"jeton": jeton, "action": "desinscrire", "a": a})


def _appeler(url: str, charge: dict) -> dict:
    if not url.startswith("https://script.google.com/"):
        raise ErreurCourrier("L'adresse du script mail est invalide (elle doit commencer par https://script.google.com/).")
    try:
        r = requests.post(url, timeout=120, json=charge)
        r.raise_for_status()
        rep = r.json()
    except requests.ConnectTimeout as e:
        raise ErreurCourrier("La boîte mail est injoignable, rien n'est parti. Réessayez dans un instant.") from e
    except requests.RequestException as e:
        raise ErreurCourrier("La boîte mail n'a pas confirmé l'envoi.", incertain=True) from e
    except ValueError as e:
        raise ErreurCourrier("La boîte mail a donné une réponse inattendue. Vérifiez le déploiement du script "
                             "(accès « Tout le monde »).", incertain=True) from e
    if rep.get("ok") is not True:
        if rep.get("erreur") == "action inconnue":
            raise ErreurCourrier("Rien n'est parti : le script mail est une ancienne version, remplacez-le par le nouveau Mail.gs."
                                 + (" Sinon, décochez la copie." if charge.get("cc") else ""))
        raise ErreurCourrier(f"Le mail n'est pas parti : {rep.get('erreur', 'erreur inconnue')}.")
    return rep
