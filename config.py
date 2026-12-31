"""Configuration de l'application de suivi des salariés CDD.

Les réglages "techniques" (URL du Google Sheet, clés) se mettent dans le fichier .env.
Les noms de colonnes ci-dessous doivent correspondre aux en-têtes de votre Google Sheet
(la casse et les retours à la ligne dans l'en-tête n'ont pas d'importance).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

RACINE = Path(__file__).resolve().parent


def _charger_env(chemin: Path) -> None:
    """Lit un fichier .env très simple (CLE=valeur) sans dépendance externe."""
    if not chemin.exists():
        return
    for ligne in chemin.read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#") or "=" not in ligne:
            continue
        cle, valeur = ligne.split("=", 1)
        os.environ.setdefault(cle.strip(), valeur.strip().strip('"').strip("'"))


_charger_env(RACINE / ".env")


def _secrets() -> dict:
    """Secrets Streamlit (st.secrets), utilisés quand l'application est hébergée en ligne
    (Streamlit Community Cloud). Renvoie {} si aucun secret n'est configuré."""
    try:
        import streamlit as st

        return {k: st.secrets[k] for k in st.secrets}
    except Exception:  # noqa: BLE001 - pas de fichier secrets : on reste sur .env
        return {}


_SECRETS = _secrets()


def _reglage(cle: str, defaut: str = "") -> str:
    return (os.getenv(cle) or str(_SECRETS.get(cle, "")) or defaut).strip()


# --- Connexion -----------------------------------------------------------------
SHEET = _reglage("SHEET_URL_OU_ID")

_cred = Path(_reglage("GOOGLE_CREDENTIALS_FILE", "credentials.json"))
CREDENTIALS_FILE = str(_cred if _cred.is_absolute() else RACINE / _cred)
# En ligne : le contenu de credentials.json est collé dans les secrets, section [gcp_service_account]
# (ou collé tel quel entre ''' ''' dans le secret GOOGLE_CREDENTIALS_JSON, plus simple sur iPad).
GOOGLE_INFO: dict | None = None
if "gcp_service_account" in _SECRETS:
    GOOGLE_INFO = dict(_SECRETS["gcp_service_account"])
elif str(_SECRETS.get("GOOGLE_CREDENTIALS_JSON", "")).strip():
    GOOGLE_INFO = json.loads(str(_SECRETS["GOOGLE_CREDENTIALS_JSON"]))

# Mot de passe demandé à l'ouverture (fortement conseillé quand l'application est en ligne)
APP_PASSWORD = _reglage("APP_PASSWORD")

ANTHROPIC_API_KEY = _reglage("ANTHROPIC_API_KEY")
ANTHROPIC_MODEL = _reglage("ANTHROPIC_MODEL", "claude-sonnet-5-5")

# Second Google Sheet : simulation des cotisations salariales (page « Simulation »).
COTISATIONS_SHEET = _reglage("COTISATIONS_SHEET_URL")

# Google Drive (dépôt des factures et tickets) : adresse du script Apps Script et son jeton secret.
DRIVE_URL = _reglage("DRIVE_URL", "")
DRIVE_JETON = _reglage("DRIVE_JETON", "")

# Envoi de mails aux clients : adresse et jeton du second script Apps Script (mail_script/Mail.gs).
MAIL_URL = _reglage("MAIL_URL", "")
MAIL_JETON = _reglage("MAIL_JETON", "")

# Déconnexion automatique après ce nombre de minutes sans activité.
DELAI_INACTIVITE_MIN = int(_reglage("DELAI_INACTIVITE_MIN", "30") or 30)
# « Rester connecté sur cet appareil » : durée de validité, prolongée à chaque visite.
SESSION_JOURS = int(_reglage("SESSION_JOURS", "30") or 30)
# Utilisation locale sans mot de passe (à ne jamais activer en ligne).
SANS_MOT_DE_PASSE = _reglage("AUTORISER_SANS_MOT_DE_PASSE", "") == "1"

# Logo de la barre latérale : vide = logo ROTTA intégré (logos.py), ou une adresse https://...
LOGO_URL = _reglage("LOGO_URL", "")

# Onglets créés par l'application elle-même (fiches, factures) : ignorés par la lecture des tableaux de paie.
PREFIXE_ONGLETS_APP = "ROTTA - "

# --- Colonnes de la feuille ----------------------------------------------------
COL_NOM = "Salarié"
COL_TYPE = "Type salarié"
COL_ACP = "ACP"
COL_JOURS = "Nombre Jours T"
COL_HJ = "heure / jours"
COL_HEURES = "Heure total"
COL_TAUX = "h * 9,74"
COL_GD = "GD"
COL_R = "R"
COL_GD_R = "GD + R"
COL_TRANSPORT = "Transport"
COL_EST = "Total Estimation"
COL_NET = "Net versé"
COL_BS = "Total BS Finale"
COL_SEM = "Nombre de semaine travailler"
COL_CONTRAT = "EN contrat"

COLONNES_CONNUES = [
    COL_NOM, COL_TYPE, COL_ACP, COL_JOURS, COL_HJ, COL_HEURES, COL_TAUX, COL_GD, COL_R,
    COL_GD_R, COL_TRANSPORT, COL_EST, COL_NET, COL_BS, COL_SEM, COL_CONTRAT,
]

# Autres façons d'écrire les en-têtes (accents, espaces et ponctuation ignorés).
ALIAS_ENTETES = {
    COL_TYPE: ["Type salarier", "Type de salarié", "Type contrat", "Type de contrat", "Type"],
    COL_ACP: ["Acompte", "Acomptes"],
    COL_JOURS: ["Nombre de jours", "Nb jours", "Jours"],
    COL_HJ: ["Heures / jour", "Heure / jour", "Heures par jour"],
    COL_HEURES: ["Heures total", "Total heures"],
    COL_BS: ["BS Finale", "Total BS Final"],
    COL_SEM: ["Nombre de semaines travaillées"],
    COL_GD: ["Grand déplacement", "Grand deplacement", "Indemnité GD"],
    COL_R: ["Repas", "Indemnité repas"],
    COL_GD_R: ["GD+R", "GD et R"],
    COL_TRANSPORT: ["Indemnité transport", "Indemnité de transport", "Transports"],
}

# Colonnes que l'application a le droit de MODIFIER (celles que vous saisissez à la main).
# Toutes les autres (Heure total, GD, R, Total Estimation...) sont lues mais
# jamais modifiées. Par sécurité, l'application refuse aussi d'écraser une formule.
COLONNES_EDITABLES = [COL_NOM, COL_TYPE, COL_ACP, COL_JOURS, COL_HJ, COL_NET, COL_BS, COL_SEM]

# Colonnes affichées par défaut dans la saisie et le détail (les autres sur demande).
COLONNES_PRINCIPALES = [COL_NOM, COL_TYPE, COL_ACP, COL_JOURS, COL_HJ, COL_HEURES, COL_GD, COL_R, COL_GD_R,
                        COL_TRANSPORT, COL_EST, COL_NET, COL_BS, COL_SEM]

# Colonnes en euros (pour l'affichage).
COLONNES_EUROS = {COL_ACP, COL_TAUX, COL_GD, COL_R, COL_GD_R, COL_TRANSPORT, COL_EST, COL_NET, COL_BS}

# Types proposés dans la liste déroulante (ceux déjà présents dans le Sheet s'ajoutent).
TYPES_SALARIE = ["Ouvrier Agri", "Bûcheron"]

# Colonnes de texte (toutes les autres sont lues comme des nombres si possible).
COLONNES_TEXTE = {COL_NOM, COL_TYPE, COL_CONTRAT}

# Écart (en %) entre "Total Estimation" et "Total BS Finale" au-delà duquel on alerte.
SEUIL_ECART_PCT = 10.0


# --- Noms d'entreprise -----------------------------------------------------------
# Un même nom écrit de plusieurs façons (faute de frappe dans le Google Sheet, ancien dossier du Drive) :
# l'application n'en montre qu'un, le bon, et regroupe tout ce qui a été classé sous les autres.
ALIAS_ENTREPRISES = {"RCN VITICOL": "RCN VITICOLE"}


def _cle_nom(nom: str) -> str:
    return " ".join(str(nom or "").split()).upper()


def canonique(nom: str) -> str:
    """Le bon nom de l'entreprise (« RCN VITICOL » → « RCN VITICOLE »), les autres noms inchangés."""
    propre = " ".join(str(nom or "").split())
    return ALIAS_ENTREPRISES.get(_cle_nom(propre), propre)


def variantes(nom: str) -> list[str]:
    """Le bon nom puis toutes ses anciennes écritures."""
    bon = canonique(nom)
    return [bon] + [a for a, b in ALIAS_ENTREPRISES.items() if _cle_nom(b) == _cle_nom(bon) and _cle_nom(a) != _cle_nom(bon)]


def meme_entreprise(a: str, b: str) -> bool:
    return _cle_nom(canonique(a)) == _cle_nom(canonique(b))
