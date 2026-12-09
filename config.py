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

# Colonnes que l'application a le droit de MODIFIER (celles que vous saisissez à la main).
# Toutes les autres (Heure total, h * 9,74, GD, R, GD + R, Total Estimation...) sont
# des calculs de votre Google Sheet : l'application les LIT mais n'y touche jamais.
# -> Si l'une de ces colonnes est en réalité une formule chez vous, retirez-la d'ici.
#    (Par sécurité, l'application refuse aussi d'écraser toute cellule contenant une formule.)
COLONNES_EDITABLES = [
    COL_NOM, COL_TYPE, COL_ACP, COL_JOURS, COL_HJ, COL_TRANSPORT,
    COL_NET, COL_BS, COL_SEM, COL_CONTRAT,
]

# Colonnes de texte (toutes les autres sont lues comme des nombres si possible).
COLONNES_TEXTE = {COL_NOM, COL_TYPE, COL_CONTRAT}

# Écart (en %) entre "Total Estimation" et "Total BS Finale" au-delà duquel on alerte.
SEUIL_ECART_PCT = 10.0
