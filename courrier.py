"""Envoi d'un mail avec pièces jointes depuis la boîte Google de l'utilisateur.

Le mail part par un petit script Google Apps Script installé sur son compte (mail_script/Mail.gs). Ce script peut
seulement envoyer : il ne lit pas la boîte mail, et ROTTA ne connaît jamais le mot de passe.
"""
from __future__ import annotations

import base64

import requests

from clients import email_valide

# Gmail limite un message à 25 Mo une fois les fichiers encodés, ce qui les grossit d'environ un tiers.
TAILLE_MAX = 18 * 1024 * 1024


class ErreurCourrier(Exception):
    """`incertain` : la réponse s'est perdue, le mail est peut-être parti."""

    def __init__(self, message: str, incertain: bool = False):
        super().__init__(message)
        self.incertain = incertain


def envoyer(url: str, jeton: str, a: str, objet: str, message: str, pieces: list[tuple[str, str, bytes]], ref: str) -> None:
    """`pieces` : (nom, type MIME, contenu). `ref` : la même pour un nouvel essai, le script n'envoie alors qu'une fois."""
    if not url.startswith("https://script.google.com/"):
        raise ErreurCourrier("L'adresse du script mail est invalide (elle doit commencer par https://script.google.com/).")
    if not email_valide(a):
        raise ErreurCourrier("L'adresse e-mail du client semble incorrecte.")
    if not objet.strip() or not message.strip():
        raise ErreurCourrier("L'objet et le message ne peuvent pas être vides.")
    if not pieces or any(not c for _, _, c in pieces):
        raise ErreurCourrier("Un document est vide ou manquant.")
    if sum(len(c) for _, _, c in pieces) > TAILLE_MAX:
        raise ErreurCourrier("Les documents dépassent 18 Mo au total : envoyez-les en plusieurs fois.")
    try:
        r = requests.post(url, timeout=120, json={
            "jeton": jeton, "action": "envoyer", "ref": ref, "a": a, "objet": " ".join(objet.split()), "message": message,
            "pieces": [{"nom": n, "type": t or "application/octet-stream", "donnees": base64.b64encode(c).decode()}
                       for n, t, c in pieces]})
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
        raise ErreurCourrier(f"Le mail n'est pas parti : {rep.get('erreur', 'erreur inconnue')}.")
