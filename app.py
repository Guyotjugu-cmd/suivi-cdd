"""Suivi des salariés CDD – interface Streamlit reliée à votre Google Sheet.

Lancement :  streamlit run app.py
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
import re
import time
import html
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st



def _recharger_si_mis_a_jour() -> None:
    """Après une mise en ligne, Streamlit relit app.py mais peut garder en mémoire l'ancienne version des autres
    fichiers. Si un fichier .py a changé, on oublie tous les modules de l'application et ses mémoires."""
    fichiers = sorted(Path(__file__).resolve().parent.glob("*.py"))
    empreinte = tuple((f.name, f.stat().st_mtime_ns, f.stat().st_size) for f in fichiers)
    if getattr(sys, "_rotta_empreinte", None) == empreinte:
        return
    sys._rotta_empreinte = empreinte
    anciens = [f.stem for f in fichiers if f.stem in sys.modules]
    for m in anciens:
        sys.modules.pop(m, None)
    if anciens:
        st.cache_data.clear()
        st.cache_resource.clear()


_recharger_si_mis_a_jour()

import accueil as acc
import actualites as actu
import agent_ia
import animations
import drive
import config
import indicateurs as ind
import logos
import coins as coins_ui
import bulletins as bu
import clients as cl
import courrier
import newsletter as nl
import campagnes as cp
import idees
import modele_mail as mm
import tri
import cotisations as co
import indemnites as ik
import dossier as dc
import isanet as isa
import lecture as lec
import scan
import sheets
import telechargements

st.set_page_config(page_title="ROTTA · Suivi CDD", page_icon=logos.EMBLEME, layout="wide",
                   initial_sidebar_state="collapsed")
EMBLEME_B64 = base64.b64encode(logos.EMBLEME).decode()
LOGO_B64 = base64.b64encode(logos.LOGO_COULEUR).decode()

# Finitions de style (le thème principal est dans .streamlit/config.toml)
st.markdown(
    """
    <style>
    /* Style de ROTTA (voir DESIGN.md) : fond très clair, cartes blanches arrondies, bleu nuit et or du logo.
       L'or est réservé à l'action principale et à l'avancement. */
    :root { --nuit: #172A49; --or: #D6A03E; --bleu: #2A5C99; --vert: #17705F; --alerte: #B3292E; --texte: #4A4A4D;
        --gris: #65656B; --trait: #E6E5E9; --fond: #FAF9FB; }
    h1, h2, h3, h4, h5 { color: var(--nuit); }
    [data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"] { display: none; }
    [data-testid="stMainBlockContainer"] { max-width: 1100px; padding-top: 2.2rem; padding-bottom: 8.5rem; }
    /* Bandeau bleu nuit en haut de chaque page */
    .entete { display: flex; align-items: center; justify-content: space-between; gap: 0.4rem 1rem; flex-wrap: wrap;
        background: var(--nuit); border-radius: 8px; padding: 0.85rem 1.15rem; margin: 0 0 0.6rem 0; }
    .entete p { margin: 0; color: #FFFFFF; }
    .entete .titre { font-weight: 700; font-size: 1.4rem; line-height: 1.2; }
    .entete .date { font-size: 1rem; }
    .section { font-weight: 700; font-size: 1.2rem; line-height: 1.25; color: var(--nuit); margin: 1.2rem 0 0.4rem 0; }
    /* Accueil */
    .marque { display: flex; align-items: center; gap: 0.7rem; margin: 0; font-weight: 700; font-size: 1.2rem;
        letter-spacing: 0.02em; color: var(--nuit); }
    .marque img { width: 40px; height: auto; }
    .st-key-tete [data-testid="stSelectbox"] { max-width: 260px; margin-left: auto; }
    [class*="st-key-carte_"] { background: #FFFFFF; border: 1px solid #EFEEF1 !important; border-radius: 16px !important;
        padding: 1.25rem !important; }
    /* Streamlit remonte de 1rem ce qui suit un texte : pas dans les cartes ni dans les lignes touchables */
    [class*="st-key-carte_"] [data-testid="stMarkdownContainer"], .st-key-tete [data-testid="stMarkdownContainer"] {
        margin-bottom: 0 !important; }
    .titre-carte { margin: 0; font-weight: 700; font-size: 1.15rem; line-height: 1.3; color: var(--nuit); }
    .st-key-carte_action p { margin: 0; }
    .sur { color: var(--gris); }
    .st-key-carte_action .grand { font-weight: 700; color: var(--nuit); font-size: clamp(1.55rem, 4vw, 2.1rem); line-height: 1.15;
        margin: 0.3rem 0 0.5rem; text-wrap: balance; }
    .texte { color: var(--texte); font-size: 1.03rem; line-height: 1.45; max-width: 46ch; }
    .st-key-carte_action .stButton button { min-height: 52px; padding: 0 1.4rem; border: 0; border-radius: 10px;
        background: var(--or); color: var(--nuit); }
    .st-key-carte_action .stButton button p { font-weight: 700; font-size: 1.06rem; }
    .st-key-carte_action .stButton button:hover { background: #E4B453; color: var(--nuit); }
    .st-key-carte_action .stButton button:active { background: #C08D28; }
    .cadran { display: flex; align-items: center; gap: 1.25rem; }
    .cadran img { width: 146px; flex: none; }
    .cadran p { margin: 0; color: var(--gris); line-height: 1.4; }
    .cadran b { display: block; color: var(--texte); font-size: 1.7rem; line-height: 1.25; }
    .attente { height: 1.1rem; border-radius: 4px; background: #EBEAEE; margin: 0.8rem 0; }
    .attente:nth-of-type(2) { width: 70%; }
    /* Total du mois : le haut de la carte est bleu nuit, le détail est posé à cheval */
    .st-key-carte_total { padding: 0 !important; overflow: hidden;
        background: linear-gradient(var(--nuit) 180px, #FFFFFF 180px); }
    .total { padding: 1.25rem; }
    .total p { margin: 0; }
    .total .titre-carte { color: #FFFFFF; }
    .total .somme { color: #FFFFFF; text-align: center; margin-top: 0.3rem; }
    .total .somme b { display: block; font-size: 2.05rem; line-height: 1.25; }
    .total .detail { background: var(--fond); border-radius: 14px; box-shadow: 0 3px 8px rgba(42, 38, 39, 0.15);
        padding: 0.6rem 1.1rem; margin: 1.3rem 0.2rem 0; }
    .total .detail p { display: flex; justify-content: space-between; padding: 0.6rem 0; font-weight: 500; color: var(--texte); }
    /* Listes : chaque ligne se touche sur toute sa largeur (le vrai bouton est posé dessus, transparent) */
    [class*="st-key-rang_"] { position: relative; border-bottom: 1px solid var(--trait); gap: 0 !important; }
    .rang { display: flex; align-items: center; gap: 0.9rem; min-height: 68px; padding: 0.5rem 0; }
    .rang p { margin: 0; line-height: 1.35; }
    .rang .quoi { flex: 1; min-width: 0; }
    .rang .fort { font-weight: 500; font-size: 1.05rem; color: var(--nuit); }
    .rang .fin { color: var(--gris); font-size: 0.94rem; }
    .rang em { font-style: normal; font-weight: 500; color: var(--alerte); }
    .rang .droite { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
    .rang .droite .fort { font-weight: 700; color: var(--texte); }
    .rang .fleche { width: 9px; height: 9px; border: solid #97979D; border-width: 2px 2px 0 0; transform: rotate(45deg);
        margin-right: 5px; flex: none; }
    .actu { display: block; padding: 0.75rem 0; border-bottom: 1px solid var(--trait); text-decoration: none !important; }
    .actu:last-child { border-bottom: 0; }
    .actu span { display: block; line-height: 1.35; }
    .actu .fort { font-weight: 500; font-size: 1.05rem; color: var(--nuit); overflow-wrap: anywhere; }
    .actu .fin { margin-top: 0.15rem; color: var(--gris); font-size: 0.94rem; }
    .actu:hover .fort { text-decoration: underline; }
    .actu:active { background: rgba(23, 42, 73, 0.08); }
    .actu:focus-visible { outline: 3px solid var(--bleu); outline-offset: 2px; border-radius: 8px; }
    .st-key-carte_actus [data-testid="stButtonGroup"] button { min-height: 44px; }
    .jauge { height: 6px; border-radius: 3px; background: #E9E8EC; margin-top: 0.5rem; max-width: 170px; overflow: hidden; }
    .jauge i { display: block; height: 100%; background: var(--or); }
    .etapes { display: flex; gap: 0.5rem; list-style: none; margin: 0.2rem 0 0.6rem !important; padding: 0 !important; }
    .etapes li { flex: 1; margin: 0 !important; padding: 0.55rem 0 0; border-top: 3px solid var(--trait); color: var(--gris); font-size: 0.95rem; }
    .etapes li b { margin-right: 0.4rem; }
    .etapes li.faite { border-color: var(--nuit); }
    .etapes li.ici { border-color: var(--or); color: var(--nuit); font-weight: 700; }
    .st-key-carte_cocher [data-testid="stCheckbox"] label { min-height: 44px; width: 100%; padding: 0.35rem 0; }
    .contact { background: #FFFFFF; border: 1px solid var(--trait); border-radius: 16px; padding: 1.1rem 1.2rem; }
    .contact h3 { margin: 0 0 0.9rem; padding: 0; font-size: 1.35rem; font-weight: 700; color: var(--nuit); }
    .contact dl { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr)); gap: 0.9rem 1.5rem; margin: 0 !important; padding: 0 !important; }
    .contact dt { margin: 0 !important; padding: 0 !important; font-weight: 400; font-size: 0.92rem; color: var(--gris); }
    .contact dd { margin: 0.1rem 0 0 !important; padding: 0 !important; font-weight: 500; color: var(--nuit); overflow-wrap: anywhere; }
    [class*="st-key-rang_"] [data-testid="stElementContainer"]:has(.stButton) { position: absolute; inset: 0; width: 100% !important;
        height: 100% !important; }
    [class*="st-key-rang_"] .stButton, [class*="st-key-rang_"] .stButton > div { height: 100%; width: 100%; }
    [class*="st-key-rang_"] .stButton button { width: 100%; height: 100%; border: 0; border-radius: 8px; background: transparent;
        color: transparent !important; transform: none !important; translate: none !important; box-shadow: none !important; }
    [class*="st-key-rang_"] .stButton button:hover { background: rgba(23, 42, 73, 0.04); }
    [class*="st-key-rang_"] .stButton button:active { background: rgba(23, 42, 73, 0.12); }
    .st-key-pied button, .st-key-pied a { min-height: 48px; background: #FFFFFF; }
    .stButton button:focus-visible { outline: 3px solid var(--bleu); outline-offset: 2px; }

    /* Carte des chiffres (TVA) */
    .affiche { background: #FFFFFF; border: 1px solid #EFEEF1; border-radius: 16px; padding: 1.2rem 1.4rem 1.1rem; margin-bottom: 0.9rem; }
    .affiche .ligne-haut { display: flex; align-items: baseline; gap: 0.7rem; }
    .affiche .tag, .affiche .quoi { font-family: Ubuntu, sans-serif; font-weight: 700; font-size: 1.2rem; color: var(--nuit); }
    .affiche .corps { display: flex; justify-content: space-between; align-items: flex-end; gap: 1rem;
        margin-top: 0.9rem; flex-wrap: wrap; }
    .affiche .petit { margin: 0; color: var(--gris); font-size: 0.92rem; font-weight: 600; }
    .affiche .gros { margin: 0.1rem 0; font-family: Ubuntu, sans-serif; font-weight: 700;
        font-size: 2.4rem; color: var(--nuit); line-height: 1.1; }
    .affiche .moyen { margin: 0.1rem 0; font-family: Ubuntu, sans-serif; font-weight: 700;
        font-size: 1.7rem; color: var(--nuit); }
    .affiche .droite { text-align: right; }
    .affiche .detail { margin: 0; color: var(--gris); font-size: 0.95rem; }
    /* TVA : barre découpée par taux, puis une ligne par taux */
    .affiche .parts { display: flex; gap: 2px; height: 12px; margin-top: 1rem; border-radius: 99px; overflow: hidden; }
    .affiche .reste { margin: 0.9rem 0 0; padding-top: 0.7rem; border-top: 1px solid var(--trait); color: var(--gris); font-size: 0.95rem; }
    .affiche .reste b { color: var(--nuit); font-size: 1.1rem; }
    .affiche .taux { display: flex; flex-wrap: wrap; gap: 0.7rem 2rem; margin-top: 0.8rem; }
    .affiche .taux p { margin: 0; color: var(--gris); font-size: 0.92rem; }
    .affiche .taux b { color: var(--nuit); font-size: 1.05rem; }
    .affiche .taux i { display: inline-block; width: 11px; height: 11px; border-radius: 3px; margin-right: 0.45rem; }
    .tuile-detail { margin: 0; color: var(--gris); font-size: 0.92rem; }
    /* Cartes d'information */
    .carte-info { background: #FFFFFF; border: 1px solid #EFEEF1; border-radius: 12px; padding: 0.8rem 1rem; margin-bottom: 0.7rem; }
    .carte-info .tag-carte { font-weight: 700; font-size: 0.92rem; color: var(--alerte); }
    .carte-info.info .tag-carte { color: var(--bleu); }
    .carte-info.ok .tag-carte { color: var(--vert); }
    .carte-info p { margin: 0.15rem 0 0; color: var(--nuit); font-size: 1rem; overflow-wrap: anywhere; }
    .pastille { display: inline-block; font-size: 0.82rem; font-weight: 700;
        padding: 2px 10px; border-radius: 999px; margin-left: 8px; vertical-align: middle; }
    .pastille.ok { background: #DDF0EA; color: #14614F; }
    .pastille.manque { background: #FBE6DC; color: #9A330D; }
    .st-key-contexte { background: #FFFFFF; border: 1px solid #EFEEF1; border-radius: 12px;
        padding: 0.6rem 1rem 0.8rem; margin-bottom: 0.6rem; }
    /* Barre d'onglets : posée en bas, sur toute la largeur */
    .st-key-nav { position: fixed; bottom: 0; left: 0; width: 100%; z-index: 999990; background: #FFFFFF;
        border-top: 1px solid var(--trait); padding: 4px 8px; }
    .st-key-nav [data-testid="stHorizontalBlock"] { flex-wrap: nowrap !important; gap: 0 !important; max-width: 720px;
        width: 100%; margin: 0 auto; }
    .st-key-nav [data-testid="stColumn"] { min-width: 0 !important; width: auto !important; flex: 1 1 0 !important; }
    .st-key-nav button { height: 58px; border: 0 !important; background: transparent !important; box-shadow: none !important;
        color: var(--gris) !important; padding: 2px 0 !important; }
    .st-key-nav button > div > span { display: flex !important; flex-direction: column !important; align-items: center;
        gap: 2px !important; }
    .st-key-nav button > div > span > span:first-child { margin: 0 !important; }
    .st-key-nav button p { font-size: 0.8rem !important; font-weight: 600; white-space: nowrap; }
    .st-key-nav button [data-testid="stIconMaterial"] { font-size: 1.4rem !important; margin: 0 !important; width: 52px !important; min-width: 52px;
        height: 30px !important; line-height: 30px !important; border-radius: 9px; text-align: center; display: block; }
    .st-key-nav button[kind="primary"] { color: var(--nuit) !important; }
    .st-key-nav button[kind="primary"] p { font-weight: 700; }
    .st-key-nav button[kind="primary"] [data-testid="stIconMaterial"] { background: var(--nuit); color: #F0C772; }
    .st-key-nav button:active [data-testid="stIconMaterial"] { background: var(--trait); }
    .st-key-nav button:focus-visible { outline: 3px solid var(--bleu); outline-offset: -3px; }
    /* Chiffres */
    [data-testid="stMetric"] { background: #FFFFFF; border: 1px solid #EFEEF1 !important; border-radius: 12px; padding: 0.8rem 1rem; }
    [data-testid="stMetricLabel"] p { font-size: 0.95rem; color: var(--gris); }
    [data-testid="stMetricValue"] { color: var(--nuit); font-family: Ubuntu, sans-serif; font-weight: 700;
        font-size: clamp(1.25rem, 1.9vw, 1.75rem); }
    [data-baseweb="tab"] p { font-weight: 600; }
    [data-testid="stExpander"] details { background: #FFFFFF; border-radius: 10px; }
    [data-testid="stDataFrame"] { border-radius: 8px; overflow: hidden; }
    [class*="st-key-choix_vue_"] { margin-bottom: 0.4rem; }
    [class*="st-key-choix_vue_"] button { min-height: 46px; }
    .st-key-cotis_choix button { min-height: 44px; }
    [class*="st-key-choix_vue_"] button p { font-weight: 700; }

    /* Streamlit Cloud pose son logo et un rond en bas à droite (environ 47 px de haut), par-dessus l'application :
       quand l'écran est étroit, la barre garde cette hauteur libre sous ses boutons */
    @media (max-width: 1000px) {
        .st-key-nav { padding-bottom: 52px; }
        [data-testid="stMainBlockContainer"] { padding-bottom: 10rem !important; }
    }

    /* ---------------------------------------------------------------- téléphone */
    @media (max-width: 640px) {
        /* Cartes de document : la carte en entier, puis ses boutons côte à côte sur une ligne */
        [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] [class*="st-key-voir_"]) {
            flex-wrap: wrap !important; gap: .4rem !important; }
        [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] [class*="st-key-voir_"]) > [data-testid="stColumn"] {
            flex: 1 1 0 !important; min-width: 0 !important; width: auto !important; }
        [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] [class*="st-key-voir_"]) > [data-testid="stColumn"]:first-child {
            flex: 1 1 100% !important; }
        [data-testid="stMainBlockContainer"] { padding: 0.6rem 1.1rem 10rem !important; }
        .st-key-nav { padding-left: 2px; padding-right: 2px; }
        /* Clients : les quatre pages en carré, deux par ligne */
        .st-key-clients_partie button { flex: 1 1 45% !important; min-height: 44px; }
        .st-key-nav button p { font-size: clamp(0.65rem, 3vw, 0.75rem) !important; overflow: visible; text-overflow: clip; }
        /* Sept onglets : chacun prend la largeur de son nom, sinon « Documents » déborde sur son voisin */
        .st-key-nav [data-testid="stColumn"] { flex: 1 1 auto !important; min-width: 44px !important; }
        .st-key-nav button [data-testid="stIconMaterial"] { width: 42px !important; min-width: 42px; }
        .affiche .droite { text-align: left; }
        .st-key-tete [data-testid="stHorizontalBlock"] { flex-wrap: nowrap !important; }
        .st-key-tete [data-testid="stColumn"] { min-width: 0 !important; width: auto !important; flex: 1 1 0 !important; }
        .entete { padding: 0.75rem 1rem; }
        .entete .titre { font-size: 1.25rem; }
        [class*="st-key-carte_"]:not(.st-key-carte_total) { padding: 1.1rem !important; }
        .cadran img { width: 124px; }
        .section { font-size: 1.12rem; margin-top: 0.9rem; }
        .st-key-carte_entreprises [data-testid="stHorizontalBlock"], .st-key-carte_entreprises > div { gap: 0 !important; }
        /* boutons du bas de l'accueil : le premier sur toute la largeur, puis deux par ligne */
        .st-key-pied [data-testid="stColumn"]:first-child { flex-basis: 100% !important; }
        .st-key-pied [data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; gap: 0.5rem !important; }
        .st-key-pied [data-testid="stColumn"]:not(:first-child) { flex: 1 1 calc(50% - 0.25rem) !important; min-width: calc(50% - 0.25rem) !important;
            width: auto !important; }
        /* barre Entreprise / Mois : les deux choix côte à côte */
        .st-key-contexte { padding: 0.45rem 0.7rem 0.6rem; }
        .st-key-contexte [data-testid="stHorizontalBlock"] { flex-wrap: nowrap !important; gap: 0.5rem !important; }
        .st-key-contexte [data-testid="stColumn"] { min-width: 0 !important; width: auto !important;
            flex: 1 1 0 !important; }
        .st-key-contexte label p { font-size: 0.82rem !important; }
        /* cartes chiffres : deux par ligne, compactes */
        [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] [data-testid="stMetric"]) {
            flex-wrap: wrap !important; gap: 0.55rem !important; }
        [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] [data-testid="stMetric"]) > [data-testid="stColumn"] {
            min-width: calc(50% - 0.3rem) !important; width: calc(50% - 0.3rem) !important;
            flex: 1 1 calc(50% - 0.3rem) !important; }
        [data-testid="stMetric"] { padding: 0.6rem 0.75rem; }
        [data-testid="stMetricLabel"] p { font-size: 0.85rem; }
        [data-testid="stMetricValue"] { font-size: 1.2rem; }
        .affiche { padding: 0.9rem 1rem; }
        .affiche .gros { font-size: 1.9rem; }
        .affiche .moyen { font-size: 1.35rem; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)
# Animations (voir animations.py) : coupées si l'iPad demande « Réduire les animations ».
st.markdown(animations.CSS + telechargements.CSS, unsafe_allow_html=True)
with st.container(key="rotta_anim"):
    st.html(animations.JS, unsafe_allow_javascript=True)
    st.html(telechargements.JS, unsafe_allow_javascript=True)

# --------------------------------------------------------------------------- mot de passe
@st.cache_resource
def _tentatives() -> dict:
    """Échecs de connexion, partagés par toutes les sessions (anti force brute)."""
    return {"echecs": [], "verrou": threading.Lock()}


def _bloque() -> float:
    """Secondes restantes de blocage (10 échecs en 15 min bloquent 15 min), 0 sinon."""
    t = _tentatives()
    with t["verrou"]:
        maintenant = time.time()
        t["echecs"] = [x for x in t["echecs"] if maintenant - x < 900]
        return 900 - (maintenant - t["echecs"][-10]) if len(t["echecs"]) >= 10 else 0.0


def _echec() -> None:
    t = _tentatives()
    with t["verrou"]:
        t["echecs"].append(time.time())
    time.sleep(1.5)  # ralentit les essais automatiques


if not config.APP_PASSWORD and not config.SANS_MOT_DE_PASSE:
    st.error("Application verrouillée : aucun mot de passe n'est défini. Ajoutez APP_PASSWORD dans les Secrets.")
    st.stop()

# --------------------------------------------------------------------------- lectures du Google Sheet
@st.cache_resource(show_spinner="Connexion à Google Sheets…")
def get_classeur() -> sheets.Classeur:
    return sheets.Classeur.connecter(config.SHEET, config.GOOGLE_INFO or config.CREDENTIALS_FILE)


@st.cache_data(ttl=300, show_spinner="Lecture du Google Sheet…")
def get_tables(_classeur: sheets.Classeur, version: int) -> dict[str, sheets.Table]:
    return _classeur.tables()


@st.cache_data(ttl=300, show_spinner="Lecture des ventes…")
def get_ventes(_classeur: sheets.Classeur, version: int) -> tuple:
    return isa.charger(dc.Registre(_classeur.tableur))


@st.cache_data(ttl=300, show_spinner="Lecture du dossier comptable…")
def get_dossier(_classeur: sheets.Classeur, version: int) -> tuple[dict, dict]:
    reg = dc.Registre(_classeur.tableur)
    return reg.fiches(), reg.factures()


def relire_dossier() -> None:
    """Après un enregistrement : oublie les ventes, fiches et factures lues avant. La mémoire est partagée entre toutes
    les sessions, mais chacune compte ses versions depuis 0 : changer de version ne suffit pas à relire le Sheet."""
    get_ventes.clear()
    get_dossier.clear()
    st.session_state["dossier_version"] = st.session_state.get("dossier_version", 0) + 1


@st.cache_resource(ttl=300, show_spinner=False)
def prechauffer() -> threading.Thread:
    """Lit le Google Sheet en arrière-plan dès l'ouverture, y compris pendant l'écran de connexion : la première page
    s'affiche sans enchaîner les lectures. Rien n'est montré avant le mot de passe. Une fois toutes les 5 minutes
    au plus, pour toutes les sessions."""
    def lire() -> None:
        try:
            c = get_classeur()
            with ThreadPoolExecutor(2) as pool:
                pool.submit(get_tables, c, 0)
                pool.submit(get_ventes, c, 0)
        except Exception:  # noqa: BLE001 - la page refait la lecture et affiche l'erreur
            pass

    fil = threading.Thread(target=lire, name="prechauffage", daemon=True)
    fil.start()
    return fil


if config.SHEET and (config.GOOGLE_INFO is not None or Path(config.CREDENTIALS_FILE).exists()):
    prechauffer()


@st.cache_resource(show_spinner=False)
def get_actualites() -> actu.Actualites:
    return actu.Actualites()


get_actualites().rafraichir()  # en arrière-plan, au plus une fois toutes les 3 heures

# « Rester connecté sur cet appareil » : jeton signé gardé dans un cookie du navigateur.
# La clé dépend du mot de passe : changer APP_PASSWORD déconnecte tous les appareils.
COOKIE = "rotta_appareil"


def _signer(expire: int) -> str:
    cle = hashlib.sha256(b"rotta-appareil|" + config.APP_PASSWORD.encode()).digest()
    return hmac.new(cle, str(expire).encode(), hashlib.sha256).hexdigest()


def jeton_appareil(jours: int = config.SESSION_JOURS) -> str:
    expire = int(time.time()) + jours * 86400
    return f"{expire}.{_signer(expire)}"


def jeton_valide(jeton: str | None) -> bool:
    try:
        expire, signature = str(jeton).split(".", 1)
        return int(expire) > time.time() and hmac.compare_digest(signature, _signer(int(expire)))
    except (ValueError, TypeError):
        return False


def ecrire_cookie(valeur: str, secondes: int) -> None:
    """Pose (ou efface, secondes=0) le cookie de l'appareil."""
    st.html(f"<script>document.cookie = '{COOKIE}={valeur}; Max-Age={secondes}; Path=/; Secure; "
            "SameSite=Lax';</script>", unsafe_allow_javascript=True)


ss_ = st.session_state
if config.APP_PASSWORD and not ss_.get("connecte") and not ss_.get("sortie_volontaire"):
    try:
        cookie = st.context.cookies.get(COOKIE)
    except Exception:  # noqa: BLE001
        cookie = None
    if jeton_valide(cookie):
        ss_.clear()
        ss_["connecte"] = True
        ss_["appareil"] = True
        ss_["poser_cookie"] = True  # prolonge la validité (Safari limite les cookies à 7 jours sans visite)

# Déconnexion automatique après une période sans activité (sauf appareil mémorisé)
_maintenant = time.time()
if ss_.get("connecte") and not ss_.get("appareil") and \
        _maintenant - ss_.get("activite", _maintenant) > config.DELAI_INACTIVITE_MIN * 60:
    ss_.clear()
    ss_["deconnecte_inactivite"] = True
ss_["activite"] = _maintenant

if config.APP_PASSWORD and not st.session_state.get("connecte"):
    st.markdown(
        """<style>
        [data-testid="stAppViewContainer"] { background: #172A49; }
        [data-testid="stHeader"] { background: transparent; }
        .st-key-connexion { background: #FFFFFF; border-radius: 16px; padding: 2.4rem 2.2rem 1.8rem;
            max-width: 430px; margin: 7vh auto 0; }
        .st-key-connexion [data-testid="stForm"] { border: none; padding: 0; }
        .logo-connexion { text-align: center; }
        .logo-connexion img { width: 210px; max-width: 80%; }
        .logo-connexion .trait { width: 44px; height: 3px; background: #D6A03E; border-radius: 2px;
            margin: 1.2rem auto 0.8rem; }
        .logo-connexion p { margin: 0 0 1.2rem; color: #65656B; font-size: 1rem; }
        .pied-connexion { text-align: center; color: #C9D3E3; font-size: 0.9rem; margin-top: 1.4rem; }
        </style>""",
        unsafe_allow_html=True,
    )
    with st.container(key="connexion"):
        st.markdown(f'<div class="logo-connexion"><img src="data:image/png;base64,{LOGO_B64}" alt="ROTTA">'
                    '<div class="trait"></div><p>Espace paie, salariés CDD</p></div>', unsafe_allow_html=True)
        with st.form("form_connexion", border=False):
            # Identifiant + autocomplete : permet à Safari de proposer le mot de passe enregistré
            # dans « Mots de passe » (iCloud) et de le remplir avec Face ID / Touch ID.
            st.text_input("Identifiant", value="rotta", autocomplete="username", max_chars=60)
            mdp = st.text_input("Mot de passe", type="password", placeholder="Votre mot de passe",
                                autocomplete="current-password")
            rester = st.checkbox(f"Rester connecté sur cet appareil ({config.SESSION_JOURS} jours)", value=True,
                                 help="À ne cocher que sur votre iPad ou ordinateur personnel, protégé par "
                                      "Face ID / Touch ID ou un code.")
            ok = st.form_submit_button("Se connecter", type="primary", width="stretch", icon=":material/lock_open:")
        if st.session_state.pop("deconnecte_inactivite", False):
            st.info(f"Déconnecté après {config.DELAI_INACTIVITE_MIN} minutes d'inactivité.")
        reste = _bloque()
        if reste:
            st.error(f"Trop de tentatives. Réessayez dans {int(reste // 60) + 1} min.")
        elif ok:
            if hmac.compare_digest(mdp.encode(), config.APP_PASSWORD.encode()):
                st.session_state.clear()  # nouvelle session propre
                st.session_state["connecte"] = True
                st.session_state["activite"] = time.time()
                st.session_state["appareil"] = rester
                st.session_state["poser_cookie"] = rester
                st.rerun()
            _echec()
            st.error("Mot de passe incorrect.")
    if st.session_state.get("sortie_volontaire"):
        ecrire_cookie("", 0)  # oublie cet appareil
    st.markdown('<p class="pied-connexion">Accès réservé</p>', unsafe_allow_html=True)
    st.stop()

if st.session_state.pop("poser_cookie", False):
    ecrire_cookie(jeton_appareil(), config.SESSION_JOURS * 86400)

# --------------------------------------------------------------------------- connexion
if not config.SHEET:
    st.error("Renseignez SHEET_URL_OU_ID dans le fichier .env ou dans les secrets (voir LISEZMOI.md).")
    st.stop()
if config.GOOGLE_INFO is None and not Path(config.CREDENTIALS_FILE).exists():
    st.error(f"Identifiants Google introuvables : {config.CREDENTIALS_FILE} ou section [gcp_service_account] "
             "des secrets (voir LISEZMOI.md).")
    st.stop()


st.session_state.setdefault("version", 0)
st.session_state.setdefault("chat", [])
st.session_state.setdefault("api_msgs", [])
st.session_state.setdefault("propositions", [])


def actualiser() -> None:
    st.session_state["version"] += 1
    st.rerun()


try:
    classeur = get_classeur()
    tables = get_tables(classeur, st.session_state["version"])
except Exception as e:  # noqa: BLE001
    st.error(f"Connexion impossible : {e}")
    st.info("Vérifiez que le Google Sheet est partagé (rôle Éditeur) avec l'adresse e-mail du compte de service.")
    st.stop()

if not tables:
    st.warning(f"Aucun tableau avec une colonne « {config.COL_NOM} » n'a été trouvé dans le Google Sheet.")
    st.stop()

# --------------------------------------------------------------------------- mise en forme
C = config
EUROS = C.COLONNES_EUROS


AIDE_COLONNES = {C.COL_GD: "Indemnité de grand déplacement", C.COL_R: "Indemnité de repas",
                 C.COL_GD_R: "Grand déplacement + repas", C.COL_TRANSPORT: "Indemnité de transport"}
# Grand déplacement, Repas, Transport (palette vérifiée : lisible aussi pour les daltoniens).
COULEURS_GRAPHE = ["#C08A2E", "#2F6FB8", "#1E9E8C"]


def config_colonnes(colonnes: list[str], editables: list[str] | None = None, types: list[str] | None = None) -> dict:
    """Formats d'affichage : euros, heures, noms courts."""
    editables = editables or []
    cfg: dict = {}
    for col in colonnes:
        if col == C.COL_NOM:
            cfg[col] = st.column_config.TextColumn("Salarié", pinned=True, width="medium")
        elif col == C.COL_TYPE:
            cfg[col] = st.column_config.TextColumn("Type", help="Ex. : " + ", ".join(types or C.TYPES_SALARIE))
        elif col == C.COL_CONTRAT:
            cfg[col] = st.column_config.TextColumn("En contrat", width="small")
        elif col in EUROS:
            cfg[col] = st.column_config.NumberColumn(col, format="euro", width=110, step=0.01,
                                                     help=AIDE_COLONNES.get(col))
        elif col == C.COL_JOURS:
            cfg[col] = st.column_config.NumberColumn("Jours", format="%g", min_value=0, step=0.5)
        elif col == C.COL_HJ:
            cfg[col] = st.column_config.NumberColumn("Heures / jour", format="%g", min_value=0, step=0.5)
        elif col == C.COL_HEURES:
            cfg[col] = st.column_config.NumberColumn("Heures", format="%g h")
        elif col == C.COL_SEM:
            cfg[col] = st.column_config.NumberColumn("Semaines", format="%g", min_value=0, step=1)
    cfg["_ligne"] = None  # colonne technique masquée
    return cfg


def montrer_rapport(rapport: sheets.Rapport) -> None:
    for msg in rapport.conflits + rapport.ignorees:
        st.warning(msg)


@st.dialog("Nouvelle entreprise")
def fenetre_nouvelle_entreprise(tables_toutes: dict, onglets: list[str], courant: str) -> None:
    st.write("Ajoute un tableau vide pour la nouvelle entreprise, en bas de l'onglet du mois, avec les mêmes "
             "colonnes, formules et mise en forme qu'un tableau existant.")
    nom_e = st.text_input("Nom de l'entreprise", placeholder="Ex. : SCEA Les Vignes", max_chars=60)
    du_courant = [t.nom for t in tables_toutes.values() if t.onglet == courant]
    modele = st.selectbox("Copier la présentation de", du_courant,
                          help="Les colonnes et les formules de ce tableau sont reprises ; ses salariés ne le sont pas.")
    mois_e = st.multiselect("Dans les mois", onglets, default=[courant],
                            help="Les mois créés ensuite contiendront aussi l'entreprise.")
    nom_c = config.canonique(nom_e)
    if nom_c and any(config.meme_entreprise(t.nom, nom_c) for t in tables_toutes.values() if t.onglet in mois_e):
        st.warning(f"« {nom_c} » existe déjà dans un de ces mois : elle n'y sera pas ajoutée une deuxième fois.")
    if st.button("Créer l'entreprise", icon=":material/add_business:", type="primary", width="stretch",
                 disabled=not nom_c or not mois_e or modele is None):
        faits, problemes = [], []
        with st.spinner("Création dans le Google Sheet…"):
            for o in mois_e:
                modele_o = next((t for t in tables_toutes.values() if t.onglet == o and t.nom == modele),
                                next((t for t in tables_toutes.values() if t.onglet == o), None))
                if modele_o is None:
                    problemes.append(f"{o} : aucun tableau à copier")
                    continue
                try:
                    rapport = classeur.nouvelle_entreprise(o, modele_o.titre, nom_c)
                except Exception as err:  # noqa: BLE001
                    problemes.append(f"{o} : {err}")
                    continue
                (faits.append(o) if rapport.ok else problemes.extend(f"{o} : {c}" for c in rapport.conflits))
        for p_ in problemes:
            st.error(p_)
        if faits:
            st.session_state["version"] += 1
            st.session_state["entreprise"] = nom_c
            st.session_state["ent_ok"] = f"Entreprise « {nom_c} » ajoutée dans : {', '.join(faits)}."
            if not problemes:
                st.rerun()


@st.dialog("Nouveau mois")
def fenetre_nouveau_mois(onglets: list[str], courant: str) -> None:
    st.write("Duplique un mois existant (formules et mise en forme comprises), puis remet à zéro "
             "les cases de saisie de chaque tableau.")
    source = st.selectbox("Mois à dupliquer", onglets, index=onglets.index(courant))
    nom_nouveau = st.text_input("Nom du nouvel onglet", sheets.nom_mois_suivant(source), key=f"nom_{source}")
    mode = st.radio(
        "Que faut-il vider ?",
        ["Tout : salariés, types, acomptes, jours et heures",
         "Garder les salariés et leurs types ; vider acomptes, jours et heures"],
    )
    st.caption("Net versé et transport sont aussi remis à zéro. Les autres colonnes (MSA, notes…) sont copiées telles quelles.")
    if st.button("Créer le mois", icon=":material/add:", type="primary", width="stretch"):
        with st.spinner("Création dans le Google Sheet…"):
            try:
                rapport = classeur.nouveau_mois(source, nom_nouveau, garder_salaries=mode.startswith("Garder"))
            except Exception as err:  # noqa: BLE001
                st.error(f"Impossible de créer l'onglet : {err}")
                return
        if rapport.ok:
            st.session_state["onglet_a_ouvrir"] = " ".join(nom_nouveau.split())
            st.session_state["version"] += 1
            st.rerun()
        montrer_rapport(rapport)


# --------------------------------------------------------------------------- navigation
ss = st.session_state
onglets = list(dict.fromkeys(t.onglet for t in tables.values()))


@st.cache_resource
def _mois_auto() -> dict:
    return {"verrou": threading.Lock(), "essais": {}}  # partagé par toutes les sessions : un seul essai par heure


def creer_mois_du_calendrier() -> None:
    """Le mois du calendrier n'a pas d'onglet : il est créé à partir du plus récent, salariés compris."""
    a_creer = bu.mois_a_creer(onglets)
    if not a_creer:
        return
    source, nom_m = a_creer
    m = _mois_auto()
    with m["verrou"]:
        if time.time() - m["essais"].get(nom_m, 0) < 3600:
            return
        m["essais"][nom_m] = time.time()
        try:
            with st.spinner(f"Nouveau mois : création de « {nom_m} »…"):
                rapport = classeur.nouveau_mois(source, nom_m, garder_salaries=True)
            probleme = " ".join(rapport.conflits)
        except Exception as err:  # noqa: BLE001
            probleme = str(err)
    if probleme:
        ss["mois_auto_err"] = f"« {nom_m} » n'a pas pu être créé automatiquement : {probleme}"
        return
    get_tables.clear()
    ss["version"] += 1
    ss["onglet_a_ouvrir"] = nom_m
    ss["mois_auto_ok"] = (f"Nouveau mois : « {nom_m} » a été créé à partir de « {source} ». Les salariés et leurs types sont "
                          "repris ; jours, heures, acomptes, transport et net versé sont remis à zéro. Retirez ceux qui sont partis.")
    st.rerun()


creer_mois_du_calendrier()
a_ouvrir = ss.pop("onglet_a_ouvrir", None)
if a_ouvrir in onglets:
    ss["onglet"] = a_ouvrir
PERIODES = bu.periodes_onglets(onglets)  # {« BS Novembre »: (2026, 11), …}
if ss.get("onglet") not in onglets:  # à l'ouverture : le mois du calendrier, sinon le plus récent
    ce_mois = (date.today().year, date.today().month)
    ss["onglet"] = next((o for o, p in PERIODES.items() if p == ce_mois), onglets[-1])
onglet = ss["onglet"]
du_mois = {k: t for k, t in tables.items() if t.onglet == onglet}
noms = [t.nom for t in du_mois.values()]
if ss.get("entreprise") not in noms:
    ss["entreprise"] = noms[0]
nom = ss["entreprise"]
table = next(t for t in du_mois.values() if t.nom == nom)
cle = table.titre
page = ss.setdefault("page", "accueil")

types_connus = sorted(
    set(C.TYPES_SALARIE)
    | {v for t in tables.values() if C.COL_TYPE in t.colonnes for v in t.df[C.COL_TYPE] if not sheets.vide(v)}
)


def aller(nouvelle_page: str, **choix) -> None:
    ss.update(page=nouvelle_page, **choix)


# --------------------------------------------------------------------------- lectures du Drive en mémoire
# Le script Google met plusieurs secondes à répondre. Pour que l'application reste instantanée :
#  - ses réponses sont gardées en mémoire (pour toutes les sessions) et préparées dès l'ouverture ;
#  - ce qui est en mémoire s'affiche tout de suite, même un peu ancien, et se relit en arrière-plan ;
#  - les envois, renommages et suppressions partent en arrière-plan : la liste est mise à jour
#    immédiatement dans l'application, le Drive suit quelques secondes après.
LECTURES_DRIVE = {"ents": drive.entreprises_archivees, "config": drive.config, "docs": drive.archives,
                  "etat": drive.etat_sauvegarde}
DUREE_MEMOIRE_DRIVE = 15 * 60


@st.cache_resource
def _memoire_drive() -> dict:
    return {"donnees": {}, "en_cours": {}, "verrou": threading.Lock(), "generation": 0,
            "pool": ThreadPoolExecutor(4, thread_name_prefix="drive"),
            "envois": ThreadPoolExecutor(3, thread_name_prefix="envoi"),
            "provisoires": {},  # tâche -> (entreprise, document affiché en attendant le Drive)
            "surcharges": {},  # id -> nouveau nom (renommage en cours) ou None (suppression en cours)
            "taches": {}}  # tâche -> {libelle, etat, message, fin}


def _cle_drive(action: str, ent: str) -> tuple[str, str]:
    return action, C.canonique(ent).upper() if ent else ""


def _lire_drive(action: str, ent: str, generation: int):
    m = _memoire_drive()
    args = (ent,) if action in ("docs", "etat") else ()
    try:
        val = LECTURES_DRIVE[action](C.DRIVE_URL, C.DRIVE_JETON, *args)
        with m["verrou"]:
            if m["generation"] == generation:  # rien n'a été modifié pendant la lecture
                m["donnees"][_cle_drive(action, ent)] = (time.time(), val, generation)
            m.setdefault("pannes", set()).discard(_cle_drive(action, ent))
        return val
    except Exception:
        with m["verrou"]:
            m.setdefault("pannes", set()).add(_cle_drive(action, ent))  # l'accueil le signale
        raise
    finally:
        with m["verrou"]:
            m["en_cours"].pop((*_cle_drive(action, ent), generation), None)


def _tache_drive(action: str, ent: str = "", ancien_accepte: bool = False):
    """(valeur, None) si elle est en mémoire, sinon (None, lecture en cours). Avec ancien_accepte, une
    valeur un peu ancienne est rendue tout de suite et une relecture part en arrière-plan."""
    m = _memoire_drive()
    ent = C.canonique(ent) if ent else ""
    with m["verrou"]:
        v = m["donnees"].get(_cle_drive(action, ent))
        if v and v[2] == m["generation"] and time.time() - v[0] < DUREE_MEMOIRE_DRIVE:
            return v[1], None
        cle_t = (*_cle_drive(action, ent), m["generation"])
        fut = m["en_cours"].get(cle_t)
        if fut is None:
            fut = m["pool"].submit(_lire_drive, action, ent, m["generation"])
            m["en_cours"][cle_t] = fut
        if v and ancien_accepte:
            return v[1], None
    return None, fut


def _vue(action: str, ent: str, val):
    """Ajoute à la liste des documents ce qui est en cours d'envoi, de renommage ou de suppression."""
    if action != "docs" or not isinstance(val, dict):
        return val
    m = _memoire_drive()
    cle_e = _cle_drive("docs", ent)[1]
    with m["verrou"]:
        provisoires = [dict(d) for e, d in m["provisoires"].values() if e == cle_e]
        surcharges = dict(m["surcharges"])
    if not provisoires and not surcharges:
        return val
    fichiers = []
    for d in val.get("fichiers", []):
        if d.get("id") in surcharges:
            if surcharges[d["id"]] is None:
                continue
            d = {**d, "nom": surcharges[d["id"]]}
        fichiers.append(d)
    return {**val, "fichiers": provisoires + fichiers}


def lu(action: str, ent: str = ""):
    """Lecture du Drive (« ents », « config », « docs », « etat ») : réponse récente, sinon on attend."""
    val, fut = _tache_drive(action, ent)
    return _vue(action, ent, val if fut is None else fut.result())


def lu_vite(action: str, ent: str = ""):
    """Comme lu, mais rend tout de suite ce qui est en mémoire (relu en arrière-plan) : on n'attend
    que la toute première fois."""
    val, fut = _tache_drive(action, ent, ancien_accepte=True)
    return _vue(action, ent, val if fut is None else fut.result())


def deja_lu(action: str, ent: str = ""):
    """Ce qui est en mémoire, sans jamais attendre (None si rien) ; une relecture part si besoin."""
    val, _ = _tache_drive(action, ent, ancien_accepte=True)
    return None if val is None else _vue(action, ent, val)


def en_panne(action: str, ent: str = "") -> bool:
    """La dernière lecture a échoué (le Drive n'a pas répondu)."""
    m = _memoire_drive()
    with m["verrou"]:
        return _cle_drive(action, C.canonique(ent) if ent else "") in m.get("pannes", ())


def precharger_drive(ent: str) -> None:
    """Lance en arrière-plan les lectures de l'onglet Archives, sans attendre."""
    for action, e in (("ents", ""), ("config", ""), ("docs", ent), ("etat", ent)):
        _tache_drive(action, e)


def oublier_drive() -> None:
    """Après une modification sur le Drive : ce qui est en mémoire reste affiché, mais sera relu."""
    m = _memoire_drive()
    with m["verrou"]:
        m["generation"] += 1
    for k in ("archives_docs", "etat_sauvegarde", "archives_entreprises", "derniers_docs"):
        st.session_state.pop(k, None)


def memoriser(action: str, ent: str, val) -> None:
    """Range une réponse toute fraîche du Drive (ex. après un changement de dossier) : pas besoin de relire."""
    m = _memoire_drive()
    with m["verrou"]:
        m["donnees"][_cle_drive(action, ent)] = (time.time(), val, m["generation"])


def _modifier_docs(fn) -> None:
    """Applique fn(liste des fichiers) à toutes les listes de documents en mémoire (verrou pris)."""
    m = _memoire_drive()
    for cle_d, (t, val, g) in list(m["donnees"].items()):
        if cle_d[0] == "docs" and isinstance(val, dict):
            m["donnees"][cle_d] = (t, {**val, "fichiers": fn(cle_d[1], list(val.get("fichiers", [])))}, g)


def _executer(tache: str, libelle: str, travail, apres=None) -> None:
    """Travail Drive en arrière-plan ; apres(résultat) met la mémoire à jour (verrou pris)."""
    m = _memoire_drive()
    try:
        res = travail()
        etat, message = "ok", (res if isinstance(res, str) else "")
    except drive.DoublonDrive as err:
        res, etat = None, "doublon"
        message = f"« {libelle} » est déjà sur le Drive : [{err.nom}]({err.url}). Non renvoyé (pas de doublon)."
    except (drive.ErreurDrive, scan.ErreurScan) as err:
        res, etat, message = None, "erreur", f"« {libelle} » : {err}"
    except Exception as err:  # noqa: BLE001 - l'erreur est montrée à l'utilisateur
        res, etat, message = None, "erreur", f"« {libelle} » : erreur inattendue ({type(err).__name__})."
    with m["verrou"]:
        m["provisoires"].pop(tache, None)
        if apres is not None:
            try:
                apres(res if etat == "ok" else None)
            except Exception:  # noqa: BLE001 - la relecture du Drive corrigera
                pass
        m["generation"] += 1  # tout sera relu depuis le Drive, en arrière-plan
        m["taches"][tache].update(etat=etat, message=message, fin=time.time())


def lancer(libelle: str, travail, apres=None, provisoire: tuple[str, dict] | None = None,
           texte_ok: str = "", maj_dossier: bool = False) -> str:
    """Démarre un travail Drive en arrière-plan et rend la main tout de suite. `maj_dossier` : le travail écrit aussi
    des montants dans le Google Sheet, à relire ensuite."""
    m = _memoire_drive()
    tache = hashlib.sha256(f"{time.time()}|{libelle}|{id(travail)}".encode()).hexdigest()[:16]
    with m["verrou"]:
        for k in [k for k, t in m["taches"].items() if t.get("fin") and time.time() - t["fin"] > 3600]:
            m["taches"].pop(k, None)
        m["taches"][tache] = {"libelle": libelle, "etat": "en_cours", "message": "", "fin": None,
                              "texte_ok": texte_ok, "maj_dossier": maj_dossier}
        if provisoire:
            ent_p, doc_p = provisoire
            m["provisoires"][tache] = (_cle_drive("docs", ent_p)[1],
                                       {"id": "", "en_cours": True, "archive": True, **doc_p})
    st.session_state.setdefault("mes_taches", []).append(tache)
    m["envois"].submit(_executer, tache, libelle, travail, apres)
    return tache


def doc_depose(ent: str, doc: dict):
    """Fonction « apres » d'un envoi : le document arrive dans la liste en mémoire sans relire le Drive."""
    def apres(rep_):
        if not rep_:
            return
        id_a = rep_.get("archiveId") or ""
        if not id_a:
            return  # ancien script : la relecture du Drive l'ajoutera
        nouveau = {"date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "taille": 0, "salarie": "",
                   "annee": "", "mois": "", "axe": "factures", **doc,
                   "id": id_a, "nom": rep_.get("nom") or doc.get("nom", ""),
                   "url": rep_.get("archiveUrl") or rep_.get("url", "")}
        cle_e = _cle_drive("docs", ent)[1]
        _modifier_docs(lambda e, fs: ([nouveau] + [f for f in fs if f.get("id") != id_a]) if e == cle_e else fs)
    return apres


def renommer_vite(doc: dict, nouveau: str) -> None:
    """Le nouveau nom s'affiche tout de suite ; le Drive est renommé en arrière-plan."""
    m = _memoire_drive()
    id_d, ancien = doc.get("id", ""), doc.get("nom", "")
    base, point, ext = ancien.rpartition(".")
    nom_aff = f"{' '.join(nouveau.split())}.{ext}" if point and ext.isalnum() and len(ext) <= 5 else nouveau.strip()
    with m["verrou"]:
        m["surcharges"][id_d] = nom_aff

    def travail():
        return drive.renommer(C.DRIVE_URL, C.DRIVE_JETON, id_d, nouveau)

    def apres(nom_final):
        m["surcharges"].pop(id_d, None)
        if nom_final:
            _modifier_docs(lambda e, fs: [{**f, "nom": nom_final} if f.get("id") == id_d else f for f in fs])

    lancer(ancien, travail, apres, texte_ok=f"« {ancien} » renommé en « {nom_aff} ».")


def deplacer_vite(doc: dict, cible: str) -> None:
    """Le document passe tout de suite dans l'autre entreprise ; le Drive le déplace en arrière-plan."""
    m = _memoire_drive()
    id_d, cible = doc.get("id", ""), C.canonique(cible)
    cle_cible = _cle_drive("docs", cible)[1]
    vu = {k: v for k, v in doc.items() if k not in ("entreprise", "en_cours")}
    with m["verrou"]:
        m["surcharges"][id_d] = None  # disparaît de l'entreprise actuelle

    def apres(rep):
        m["surcharges"].pop(id_d, None)
        if rep is not None:
            _modifier_docs(lambda e, fs: ([vu] + [f for f in fs if f.get("id") != id_d]) if e == cle_cible
                           else [f for f in fs if f.get("id") != id_d])

    lancer(doc.get("nom", ""), lambda: drive.deplacer(C.DRIVE_URL, C.DRIVE_JETON, id_d, cible), apres,
           provisoire=(cible, {**vu, "id": ""}), texte_ok=f"« {doc.get('nom', '')} » déplacé vers {cible}.")


def supprimer_vite(doc: dict) -> None:
    """Le document disparaît tout de suite de la liste ; il part à la corbeille du Drive en arrière-plan."""
    m = _memoire_drive()
    id_d = doc.get("id", "")
    with m["verrou"]:
        m["surcharges"][id_d] = None

    def apres(nom_sup):
        m["surcharges"].pop(id_d, None)
        if nom_sup is not None:
            _modifier_docs(lambda e, fs: [f for f in fs if f.get("id") != id_d])

    lancer(doc.get("nom", ""), lambda: drive.supprimer(C.DRIVE_URL, C.DRIVE_JETON, id_d) or doc.get("nom", ""),
           apres, texte_ok=f"« {doc.get('nom', '')} » a été mis à la corbeille du Drive.")


def suivi_taches() -> None:
    """Petit bandeau des envois en cours ; rafraîchi chaque seconde tant qu'il y en a."""
    m = _memoire_drive()
    mes = st.session_state.get("mes_taches", [])
    with m["verrou"]:
        en_cours = any(m["taches"].get(t, {}).get("etat") == "en_cours" for t in mes)

    @st.fragment(run_every=1.0 if en_cours else None)
    def bandeau():
        with m["verrou"]:
            taches = [(t, dict(m["taches"][t])) for t in st.session_state.get("mes_taches", []) if t in m["taches"]]
        attente = [x for _, x in taches if x["etat"] == "en_cours"]
        finies = [(t, x) for t, x in taches if x["etat"] != "en_cours"]
        if attente:
            st.markdown(
                f'<div class="carte-info info envoi-en-cours"><span class="tag-carte">Google Drive</span><p>'
                f'{pluriel(len(attente), "document")} en cours… Vous pouvez continuer : '
                + html.escape(", ".join(x["libelle"] for x in attente[:4])) + ("…" if len(attente) > 4 else "")
                + "</p></div>", unsafe_allow_html=True)
        for t, x in finies:
            st.session_state["mes_taches"].remove(t)
            if x["etat"] == "ok":
                st.toast(x.get("texte_ok") or f"Envoyé : {x['message'] or x['libelle']}", icon=":material/check_circle:")
            else:
                st.session_state.setdefault("erreurs_taches", []).append(x["message"])
        if any(x.get("maj_dossier") for _, x in finies):
            relire_dossier()
        if finies and not attente:
            st.rerun()  # toute la page se met à jour (listes, compteurs) et le suivi s'arrête

    if mes:
        bandeau()
    for err in st.session_state.get("erreurs_taches", []):
        st.error(err, icon=":material/error:")
    if st.session_state.get("erreurs_taches") and st.button("J'ai compris", key="effacer_erreurs_taches",
                                                             type="tertiary", icon=":material/close:"):
        st.session_state.pop("erreurs_taches", None)
        st.rerun()


PAGES = [
    ("accueil", "Accueil", ":material/home:"),
    ("saisie", "Saisie", ":material/edit_note:"),
    ("dash", "Salaires", ":material/payments:"),
    ("docs", "Documents", ":material/upload_file:"),
    ("clients", "Clients", ":material/contacts:"),
    ("archives", "Classeur", ":material/folder_managed:"),
    ("ia", "Assistant", ":material/smart_toy:"),
]
# Onglets qui regroupent deux pages : le choix s'affiche en haut de l'écran, le dernier utilisé est retenu.
VUES = {"dash": {"dash": ":material/table_chart: Tableau", "cotis": ":material/calculate: Cotisations"},
        "archives": {"archives": ":material/inventory_2: Archives", "dossier": ":material/menu_book: Dossier comptable"}}
groupe = next((g for g, v in VUES.items() if page in v), None)
if groupe:
    ss[f"vue_{groupe}"] = page
if C.DRIVE_URL and C.DRIVE_JETON:
    precharger_drive(ss.get(f"archive_ent_{nom}") or nom)  # l'onglet Archives s'ouvrira sans attendre
with st.container(key="nav"):
    for col, (p, libelle, icone) in zip(st.columns(len(PAGES), gap=None), PAGES):
        col.button(libelle, icon=icone, key=f"nav_{p}", on_click=aller, args=(ss.get(f"vue_{p}", p),), width="stretch",
                   type="primary" if p in (page, groupe) else "tertiary")
if groupe:
    ss[f"choix_vue_{groupe}"] = page
    st.segmented_control("Partie de l'onglet", list(VUES[groupe]), key=f"choix_vue_{groupe}", format_func=VUES[groupe].get,
                         label_visibility="collapsed", width="stretch",
                         on_change=lambda: aller(ss[f"choix_vue_{groupe}"] or page))


def _choisir(champ: str, cle_widget: str) -> None:
    if ss.get(cle_widget):
        ss[champ] = ss[cle_widget]


def barre_contexte(mois: bool = True) -> None:
    """Choix de l'entreprise et du mois, en haut de chaque onglet."""
    with st.container(key="contexte"):
        c1, c2 = st.columns([3, 2]) if mois else (st.container(), None)
        k_ent, k_mois = f"ctx_ent_{onglet}_{nom}", f"ctx_mois_{onglet}"
        c1.selectbox("Entreprise", noms, index=noms.index(nom), key=k_ent, on_change=_choisir,
                     args=("entreprise", k_ent))
        if mois:
            c2.selectbox("Mois de l'activité", onglets, index=onglets.index(onglet), key=k_mois, on_change=_choisir,
                         args=("onglet", k_mois))


def pluriel(n: int, mot: str) -> str:
    return f"{n} {mot}{'s' if n > 1 else ''}"


def entete(titre: str, sous: str = "") -> None:
    """Bandeau bleu nuit en haut de page : titre à gauche, date (ou mois) à droite."""
    st.markdown(f'<div class="entete"><p class="titre">{html.escape(titre)}</p>'
                + (f'<p class="date">{html.escape(sous)}</p>' if sous else "") + "</div>", unsafe_allow_html=True)


def section(titre: str) -> None:
    st.markdown(f'<p class="section">{html.escape(titre)}</p>', unsafe_allow_html=True)


JOURS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
MOIS_COURTS = ["JANV", "FÉVR", "MARS", "AVR", "MAI", "JUIN", "JUIL", "AOÛT", "SEPT", "OCT", "NOV", "DÉC"]
auj = date.today()
AUJOURDHUI = f"{JOURS[auj.weekday()]} {auj.day}{'er' if auj.day == 1 else ''} {sheets.MOIS[auj.month - 1]}"


@st.cache_data(ttl=300, show_spinner="Lecture des clients…")
def get_clients(_classeur: sheets.Classeur, version: int) -> tuple[list[dict], list[dict]]:
    return cl.charger(dc.Registre(_classeur.tableur))


@st.cache_data(ttl=300, show_spinner="Lecture des campagnes…")
def get_campagnes(_classeur: sheets.Classeur, version: int) -> list[dict]:
    return cp.charger(dc.Registre(_classeur.tableur))


@st.cache_data(ttl=3600, show_spinner="Lecture du logo et de la photo…")
def get_images_mail(_classeur: sheets.Classeur) -> dict[str, dict[str, str]]:
    return mm.charger_images(dc.Registre(_classeur.tableur))


def _sans_md(s: str) -> str:
    """Texte affiché tel quel dans un libellé, où Streamlit lit le Markdown."""
    s = re.sub(r"([\\`*_{}\[\]()#+\-.!~$:<>|])", r"\\\1", s)
    return s.replace("@", "\u2060@")  # signe invisible : sinon l'adresse devient un lien qui ouvre l'app Mail


def _jour_fr(s: str) -> str:
    """« 2026-12-29 18:54 » → « le 29/12/2026 »."""
    return f"le {s[8:10]}/{s[5:7]}/{s[:4]}" if len(s) >= 10 else ""


def donnees_mois(tabs: dict) -> pd.DataFrame:
    morceaux = [t.df.assign(Tableau=t.nom) for t in tabs.values()]
    return pd.concat(morceaux, ignore_index=True) if morceaux else pd.DataFrame(columns=[C.COL_NOM, "_ligne"])


def carte(genre: str, tag: str, texte_: str) -> None:
    st.markdown(f'<div class="carte-info {genre}"><span class="tag-carte">{html.escape(tag)}</span>'
                f'<p>{html.escape(texte_)}</p></div>', unsafe_allow_html=True)


def il_y_a(jour: date) -> str:
    n = (date.today() - jour).days
    return "aujourd'hui" if n <= 0 else "hier" if n == 1 else f"il y a {n} jours"


def euros(v: float) -> str:
    return f"{v:,.2f} €".replace(",", " ").replace(".", ",")


# --------------------------------------------------------------------------- accueil
if C.DRIVE_URL and C.DRIVE_JETON:
    suivi_taches()  # envois Drive en arrière-plan : en cours, réussis, erreurs

def cadran(faits: int, total: int) -> str:
    """Boussole d'avancement : un trait par salarié (60 au plus), dorés quand le BS est finalisé. Renvoie une image."""
    n = min(total, 60) or 24
    dores = round(faits / total * n) if total else 0
    traits = "".join(
        f'<line x1="100" y1="{4 if i < dores else 9}" x2="100" y2="26" transform="rotate({i * 360 / n:.2f} 100 100)" '
        f'stroke="{"#D6A03E" if i < dores else "#D6D5DA"}" stroke-width="{min(8, 170 / n) if i < dores else min(5, 110 / n):.1f}"/>'
        for i in range(n))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><circle cx="100" cy="100" r="66" fill="none" '
           f'stroke="#E8EAED" stroke-width="2"/>{traits}<g transform="rotate({max(dores - 0.5, 0) * 360 / n:.1f} 100 100)">'
           '<path d="M100 42 113 100H87Z" fill="#D6A03E"/><path d="M100 158 87 100h26Z" fill="#fff" stroke="#8D8D93" '
           'stroke-width="3" stroke-linejoin="round"/><circle cx="100" cy="100" r="8" fill="#fff" stroke="#172A49" '
           'stroke-width="4"/></g></svg>')
    return (f'<img alt="{faits} BS finalisés sur {total}" src="data:image/svg+xml;base64,'
            f'{base64.b64encode(svg.encode()).decode()}">')


def titre_carte(titre: str) -> None:
    st.markdown(f'<p class="titre-carte">{html.escape(titre)}</p>', unsafe_allow_html=True)


def ligne_touchable(cle_: str, contenu: str, libelle: str, **bouton) -> None:
    """Ligne d'une liste : toute sa surface est un bouton (transparent, posé dessus) que VoiceOver lit avec `libelle`."""
    with st.container(key=f"rang_{cle_}"):
        st.markdown(f'<div class="rang">{contenu}</div>', unsafe_allow_html=True)
        st.button(libelle, key=f"aller_{cle_}", width="stretch", **bouton)


NB_ACTUS = 5


def bloc_actualites() -> None:
    """Carte « Actualités ». Un fragment : changer de thème ou attendre les sites ne relance pas la page."""
    a = get_actualites()

    @st.fragment(run_every=2.0 if a.en_cours else None)
    def carte_actus(attendait: bool) -> None:
        if attendait and not a.en_cours:
            st.rerun()  # lecture finie : la page se redessine et arrête de vérifier
        titre_carte("Actualités du Grand Est")
        if a.articles is None:
            if a.en_cours:
                st.markdown('<div class="attente"></div>' * 3, unsafe_allow_html=True)
                return
            st.markdown('<p class="texte">Les sites d\'actualités ne répondent pas pour le moment.</p>',
                        unsafe_allow_html=True)
            if st.button("Réessayer", key="relire_actus", icon=":material/refresh:"):
                a.rafraichir(force=True)
                st.rerun()
            return
        theme = st.pills("Thème des actualités", actu.THEMES, key="actus_theme", label_visibility="collapsed")
        choisis = [x for x in a.articles if not theme or theme in x["themes"]]

        def lignes(articles: list[dict]) -> None:
            st.markdown("".join(
                f'<a class="actu" href="{html.escape(x["lien"])}" target="_blank" rel="noopener noreferrer">'
                f'<span class="fort">{html.escape(x["titre"])}</span><span class="fin">{html.escape(x["source"])}, '
                f'{x["date"].day}{"er" if x["date"].day == 1 else ""} {sheets.MOIS[x["date"].month - 1]}</span></a>'
                for x in articles), unsafe_allow_html=True)

        if choisis:
            lignes(choisis[:NB_ACTUS])
        else:
            st.markdown('<p class="texte">Aucune actualité récente sur ce thème.</p>', unsafe_allow_html=True)
        if len(choisis) > NB_ACTUS:
            with st.expander(f"Voir la suite ({len(choisis) - NB_ACTUS})"):
                lignes(choisis[NB_ACTUS:])
        if a.muets and not a.en_cours:
            st.caption("Sans réponse à la dernière lecture : " + ", ".join(a.muets) + ".")

    with st.container(border=True, key="carte_actus"):
        carte_actus(a.en_cours)


if page == "accueil":
    with st.container(key="tete"):
        g_t, d_t = st.columns([1, 1], vertical_alignment="center")
        g_t.markdown(f'<p class="marque"><img src="data:image/png;base64,{EMBLEME_B64}" alt="">ROTTA</p>',
                     unsafe_allow_html=True)
        ss["mois_accueil"] = onglet
        d_t.selectbox("Mois affiché", onglets, key="mois_accueil", label_visibility="collapsed",
                      on_change=lambda: ss.update(onglet=ss["mois_accueil"] or onglet))
    entete("Accueil", AUJOURDHUI)
    for cle_m, affiche in (("mois_auto_ok", st.success), ("mois_auto_err", st.warning), ("ent_ok", st.success)):
        if msg := ss.pop(cle_m, None):
            affiche(msg, icon=":material/info:" if affiche is st.warning else ":material/check_circle:")
    tout = donnees_mois(du_mois)
    km = ind.kpis(tout)
    sal = ind.salaries(tout)
    avec_bs = int((pd.to_numeric(sal.get(C.COL_BS, pd.Series(dtype=float)), errors="coerce").fillna(0) > 0).sum())

    # « À faire » est rempli en dernier : la page s'affiche sans attendre les lectures
    attente = '<div class="attente"></div>' * 3
    zone_note = st.container()
    haut_g, haut_d = st.columns(2)
    with haut_g.container(border=True, key="carte_action", height="stretch"):
        zone_action = st.empty()
        zone_action.markdown(f'<p class="sur">Recherche des choses à faire…</p>{attente}', unsafe_allow_html=True)
    with haut_d.container(border=True, key="carte_bs", height="stretch"):
        titre_carte("Bulletins finalisés")
        st.markdown(f'<div class="cadran">{cadran(avec_bs, len(sal))}<p><b>{avec_bs} sur {len(sal)}</b>'
                    f'{html.escape(onglet)}</p></div>', unsafe_allow_html=True)
    bas_g, bas_d = st.columns(2)
    with bas_g.container(border=True, key="carte_suite", height="stretch"):
        titre_carte("Ensuite")
        zone_suite = st.empty()
        zone_suite.markdown(attente, unsafe_allow_html=True)
    with bas_d.container(border=True, key="carte_total", height="stretch"):
        lignes_t = [("Salariés", str(km["nb_salaries"])), ("Heures", ind.fmt_nb(km["heures"], 0)),
                    ("Acomptes", ind.fmt_eur(km["acp"], 0)), ("Indemnités", ind.fmt_eur(km["indemnites"], 0))]
        st.markdown(f'<div class="total"><p class="titre-carte">Total du mois</p><p class="somme">Estimation'
                    f'<b>{ind.fmt_eur(km["estimation"], 0)}</b></p><div class="detail">'
                    + "".join(f"<p><span>{a}</span><b>{b}</b></p>" for a, b in lignes_t) + "</div></div>",
                    unsafe_allow_html=True)

    with st.container(border=True, key="carte_entreprises"):
        titre_carte("Entreprises")
        for i, t in enumerate(du_mois.values()):
            if i % 2 == 0:
                cols_e = st.columns(2, gap="large")
            k = ind.kpis(t.df)
            n_e = k["nb_salaries"]
            faits_e = n_e - len(acc.sans_bs(t))
            with cols_e[i % 2]:
                ligne_touchable(
                    f"ent_{i}",
                    f'<div class="quoi"><p class="fort">{html.escape(t.nom)}</p><div class="jauge">'
                    f'<i style="width:{faits_e / n_e * 100 if n_e else 0:.0f}%"></i></div></div><div class="droite">'
                    f'<p class="fort">{ind.fmt_eur(k["estimation"], 0)}</p>'
                    f'<p class="fin">{faits_e} BS sur {n_e}, {ind.fmt_nb(k["heures"], 0)} h</p></div>',
                    f"Ouvrir {t.nom}", on_click=aller, args=("dash",), kwargs={"entreprise": t.nom})

    bloc_actualites()

    with st.expander("Comparer les mois", icon=":material/calendar_month:"):
        lignes_m = []
        for o in reversed(onglets):
            tabs_o = {k_: t for k_, t in tables.items() if t.onglet == o}
            k = ind.kpis(donnees_mois(tabs_o))
            lignes_m.append({"Mois": o, "Entreprises": len(tabs_o), "Salariés": k["nb_salaries"], "Heures": k["heures"],
                             "Estimation": k["estimation"], "BS finale": k["bs_finale"]})
        st.dataframe(pd.DataFrame(lignes_m), hide_index=True, width="stretch", column_config={
            "Heures": st.column_config.NumberColumn(format="%g h"),
            **{x: st.column_config.NumberColumn(format="euro") for x in ("Estimation", "BS finale")}})
        st.caption("Le mois en cours se crée tout seul le 1er, avec les salariés du mois précédent. Utilisez ce bouton "
                   "seulement pour préparer un mois à l'avance.")
        if st.button("Préparer un mois à l'avance", icon=":material/calendar_add_on:", width="stretch"):
            fenetre_nouveau_mois(onglets, onglets[-1])

    with st.container(key="pied"):
        a = st.columns(4 if config.APP_PASSWORD else 3)
        if a[0].button("Ajouter une entreprise", icon=":material/add_business:", key="btn_nouvelle_ent", width="stretch",
                       help="Ajoute son tableau vide dans le mois affiché."):
            fenetre_nouvelle_entreprise(tables, onglets, onglet)
        if a[1].button("Actualiser", icon=":material/refresh:", width="stretch"):
            relire_dossier()
            actualiser()
        a[2].link_button("Google Sheet", classeur.url, icon=":material/open_in_new:", width="stretch")
        if config.APP_PASSWORD and a[3].button("Se déconnecter", icon=":material/logout:", width="stretch",
                                               help="Ferme la session et oublie cet appareil."):
            st.session_state.clear()
            st.session_state["sortie_volontaire"] = True  # ne pas se reconnecter avec l'ancien cookie
            st.rerun()

    # ---- À faire : la première action en grand, les autres dans « Ensuite »
    ventes_a, devis_a, imports_a, ventes_lues = [], [], [], True
    try:
        toutes_a = get_ventes(classeur, ss.setdefault("dossier_version", 0))
        ventes_a, devis_a, imports_a = toutes_a[0], toutes_a[4], toutes_a[6]
    except Exception:  # noqa: BLE001 - l'accueil s'affiche quand même
        ventes_lues = False
    docs_a, drive_muet, drive_en_lecture = {}, False, []
    if C.DRIVE_URL and C.DRIVE_JETON:
        for t in du_mois.values():  # sans jamais attendre le Drive
            muet_t = en_panne("docs", t.nom)  # avant deja_lu, qui relance une lecture
            docs_a[t.nom] = deja_lu("docs", t.nom)
            if docs_a[t.nom] is None:
                drive_muet = drive_muet or muet_t
                if not muet_t:
                    drive_en_lecture.append(t.nom)
    per_a = PERIODES.get(onglet)
    prec_a = None
    if per_a:
        prec_a = max((o for o, p in PERIODES.items() if p < per_a), key=PERIODES.get, default=None)
    liste_a = acc.a_faire(onglet, list(du_mois.values()), [t for t in tables.values() if t.onglet == prec_a],
                          PERIODES.get(prec_a), docs_a, ventes_a, devis_a, periode=per_a, imports=imports_a)

    with zone_note:
        if drive_muet:
            st.warning("Le Drive ne répond pas : les documents à classer et les DPAE ne sont pas tous vérifiés. "
                       "Le reste est à jour.", icon=":material/cloud_off:")
            if st.button("Réessayer", key="relire_drive", icon=":material/refresh:"):
                oublier_drive()
                st.rerun()
        if not ventes_lues:
            st.warning("Les ventes Isanet n'ont pas pu être lues : les retards de paiement ne sont pas affichés.",
                       icon=":material/info:")

    with zone_action.container():
        if liste_a:
            x = liste_a[0]
            st.markdown(f'<p class="sur">À faire en premier</p><p class="grand">{html.escape(x["titre"])}</p>'
                        f'<p class="texte"><b>{html.escape(x["entreprise"])}.</b> {html.escape(x["texte"])}</p>',
                        unsafe_allow_html=True)
            st.button(x["bouton"], key="faire_0", type="primary", icon=":material/arrow_forward:", icon_position="right",
                      on_click=aller, args=(x["page"],), kwargs=x["choix"])
        elif drive_en_lecture or drive_muet or not ventes_lues:
            st.markdown('<p class="grand">Rien à faire pour l\'instant</p><p class="texte">Tout n\'a pas encore pu être '
                        'vérifié.</p>', unsafe_allow_html=True)
        else:
            st.markdown('<p class="grand">Tout est en ordre</p><p class="texte">Rien à faire pour ce mois. La prochaine '
                        'action s\'affichera ici.</p>', unsafe_allow_html=True)

    def ligne_action(i: int, x: dict) -> None:
        urgent = ', <em>urgent</em>' if x["poids"] == acc.URGENT else ""
        ligne_touchable(f"faire_{i}", f'<div class="quoi"><p class="fort">{html.escape(x["titre"])}</p>'
                        f'<p class="fin">{html.escape(x["entreprise"])}{urgent}</p></div><i class="fleche"></i>',
                        f'{x["bouton"]} : {x["titre"]}, {x["entreprise"]}', on_click=aller, args=(x["page"],),
                        kwargs=x["choix"])

    with zone_suite.container():
        for i, x in enumerate(liste_a[1:5], start=1):
            ligne_action(i, x)
        if len(liste_a) > 5:
            with st.expander(f"Voir la suite ({len(liste_a) - 5})"):
                for i, x in enumerate(liste_a[5:], start=5):
                    ligne_action(i, x)
        if len(liste_a) < 2:
            st.markdown('<p class="texte">Rien d\'autre à faire.</p>', unsafe_allow_html=True)
        if drive_en_lecture:
            st.caption("Lecture des documents du Drive en cours…")

    if drive_en_lecture:
        @st.fragment(run_every=2.0)
        def attendre_drive() -> None:
            """Complète la liste dès que le Drive a répondu pour toutes les entreprises (ou qu'il est en panne)."""
            if all(deja_lu("docs", n) is not None or en_panne("docs", n) for n in drive_en_lecture):
                st.rerun()

        attendre_drive()


def pages_apercu(contenu: bytes, mime: str, maxi: int = 15) -> list[bytes]:
    """Pages d'un PDF ou d'une photo, en images JPEG pour les afficher (rien n'est écrit sur disque)."""
    import io

    images = []
    if mime == "application/pdf" or contenu[:5] == b"%PDF-":
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(contenu)
        for k in range(min(len(pdf), maxi)):
            images.append(pdf[k].render(scale=1.6).to_pil())
        pdf.close()
    else:
        images.append(scan.ouvrir(contenu))
    sortie = []
    for img in images:
        img.thumbnail((1600, 1600))
        b = io.BytesIO()
        img.convert("RGB").save(b, "JPEG", quality=82)
        sortie.append(b.getvalue())
    return sortie


@st.dialog("Document", width="large")
def fenetre_document(doc: dict) -> None:
    vu = ss.get("doc_vu")
    if not vu or vu[0] != doc.get("id"):
        try:
            with st.spinner("Ouverture du document…"):
                nom_d, mime_d, contenu_d = drive.lire(C.DRIVE_URL, C.DRIVE_JETON, doc.get("id", ""))
                ss["doc_vu"] = vu = (doc.get("id"), nom_d, mime_d, contenu_d, 
                                          pages_apercu(contenu_d, mime_d) if contenu_d[:5] == b"%PDF-"
                                          or mime_d.startswith("image/") else [])
        except drive.ErreurDrive as err:
            st.error(str(err))
            return
        except Exception:  # noqa: BLE001 - fichier illisible
            st.error("Aperçu impossible pour ce fichier : ouvrez-le dans Google Drive.")
            st.link_button("Ouvrir dans Google Drive", doc.get("url", ""), icon=":material/open_in_new:")
            return
    _, nom_d, mime_d, contenu_d, images = vu
    st.markdown(f"**{html.escape(nom_d)}**")
    if doc.get("description"):
        st.caption(doc["description"].split("\n")[0])
    b1, b2 = st.columns(2)
    b1.download_button("Télécharger", contenu_d, file_name=nom_d, mime=mime_d, icon=":material/download:",
                       width="stretch")
    b2.link_button("Ouvrir dans Google Drive", doc.get("url", ""), icon=":material/open_in_new:", width="stretch")
    if not images:
        st.caption("Pas d'aperçu pour un fichier Excel ou CSV : téléchargez-le ou ouvrez-le dans Google Drive.")
    for k, img in enumerate(images, 1):
        st.image(img, caption=f"Page {k}" if len(images) > 1 else None, width=760)


@st.dialog("Supprimer ce document ?")
def fenetre_suppression(doc: dict) -> None:
    st.markdown(f"**{html.escape(doc.get('nom', ''))}**")
    st.caption("Dossier : " + (doc.get("dossier") or (f"Archives / Salariés / {doc.get('salarie', '')}"
                                                       if doc.get("axe") == "salaries"
                                                       else "Archives / Isanet" if doc.get("axe") == "isanet"
                                                       else "Archives / À classer" if doc.get("axe") == "a_classer"
                                                       else f"Archives / {doc.get('annee', '')} / {doc.get('mois', '')}")))
    if doc.get("axe") == "salaries":
        st.write("Ce document du salarié part dans la **corbeille** de votre Google Drive : "
                 "il reste récupérable pendant 30 jours.")
    elif doc.get("axe") == "isanet":
        st.write("Le fichier part dans la **corbeille** de votre Google Drive (récupérable 30 jours). Les ventes déjà "
                 "importées dans ROTTA restent en place.")
    elif doc.get("archive"):
        st.write("La **copie d'archive** (dans votre Drive, non partagée) part à la corbeille. "
                 "Le document envoyé au dossier de l'entreprise n'est pas touché. Récupérable pendant 30 jours.")
    else:
        st.write("Le fichier part dans la **corbeille** de Google Drive : il reste récupérable pendant 30 jours. "
                 "Il disparaît aussi pour les personnes avec qui le dossier est partagé. "
                 "Sa copie dans les Archives est conservée.")
    c1, c2 = st.columns(2)
    if c1.button("Annuler", width="stretch"):
        st.rerun()
    if c2.button("Supprimer", type="primary", icon=":material/delete:", width="stretch"):
        supprimer_vite(doc)  # disparaît tout de suite ; la corbeille du Drive suit en arrière-plan
        if ss.get("derniers_docs"):
            ss["derniers_docs"] = [d for d in ss["derniers_docs"] if d.get("id") != doc.get("id")]
        st.rerun()


@st.dialog("Déplacer vers une autre entreprise")
def fenetre_deplacer(doc: dict) -> None:
    actuelle = doc.get("entreprise", "")
    autres = [e for e in ss.get("archives_ents_liste", []) if not config.meme_entreprise(e, actuelle)]
    st.markdown(f"**{html.escape(doc.get('nom', ''))}**")
    st.caption(f"Actuellement dans les archives de {actuelle}. Il garde son classement "
               + ("(Salariés › " + html.escape(str(doc.get('salarie', ''))) + ")" if doc.get("axe") == "salaries"
                  else "(Isanet)" if doc.get("axe") == "isanet" else f"({doc.get('annee', '')} › {str(doc.get('mois', '')).split(' - ')[-1]})")
               + ". Seule la copie de vos archives est déplacée : le dossier partagé n'est pas touché.")
    cible = st.selectbox("Vers l'entreprise", autres, index=None, placeholder="Choisissez…",
                         accept_new_options=True, key="deplacer_cible")
    c1, c2 = st.columns(2)
    if c1.button("Annuler", width="stretch", key="dep_annuler"):
        st.rerun()
    if c2.button("Déplacer", type="primary", icon=":material/drive_file_move:", width="stretch", key="dep_ok",
                 disabled=not (cible or "").strip() or config.meme_entreprise(cible or "", actuelle)):
        deplacer_vite(doc, cible)
        st.rerun()


@st.dialog("Renommer le document")
def fenetre_renommer(doc: dict) -> None:
    ancien = doc.get("nom", "")
    base, point, ext = ancien.rpartition(".")
    if not point or not (1 <= len(ext) <= 5) or not ext.isalnum():
        base, ext = ancien, ""
    st.caption(f"Nom actuel : {ancien}")
    nouveau = st.text_input("Nouveau nom", value=base, max_chars=150,
                            help="L'extension" + (f" (.{ext})" if ext else "") + " est gardée automatiquement. "
                                 "Seule la copie de vos archives est renommée : le dossier partagé n'est pas touché.")
    if ext:
        st.caption(f"Le document s'appellera : **{html.escape((nouveau or '').strip())}.{ext}**")
    c1, c2 = st.columns(2)
    if c1.button("Annuler", width="stretch", key="ren_annuler"):
        st.rerun()
    if c2.button("Renommer", type="primary", icon=":material/edit:", width="stretch", key="ren_ok",
                 disabled=not (nouveau or "").strip() or (nouveau or "").strip() == base):
        renommer_vite(doc, nouveau)  # nouveau nom affiché tout de suite ; le Drive suit en arrière-plan
        st.rerun()


def carte_document(d: dict, cle_: str, detail: str) -> None:
    if d.get("en_cours"):
        detail = "Envoi en cours · " + detail
    if d.get("archive") and d.get("id"):  # documents des archives : renommables et déplaçables
        l1, l4, l5, l2, l3 = st.columns([11, 1.3, 1.3, 1.3, 1.3], vertical_alignment="center")
        if l4.button("", icon=":material/edit:", key=f"ren_{cle_}", help="Renommer ce document", width="stretch"):
            fenetre_renommer(d)
        if d.get("entreprise") and l5.button("", icon=":material/drive_file_move:", key=f"dep_{cle_}",
                                             help="Déplacer vers une autre entreprise", width="stretch"):
            fenetre_deplacer(d)
    else:
        l1, l2, l3 = st.columns([11, 1.3, 1.3], vertical_alignment="center")
    l1.markdown(
        f'<div class="carte-info info"><span class="tag-carte">{html.escape(detail)}</span>'
        f'<p><a href="{html.escape(d.get("url", ""), quote=True)}" target="_blank" rel="noopener">'
        f'{html.escape(d.get("nom", ""))}</a> · {html.escape(str(d.get("date", ""))[:10])}</p></div>',
        unsafe_allow_html=True,
    )
    if d.get("id"):
        if l2.button("", icon=":material/visibility:", key=f"voir_{cle_}", help="Voir le document", width="stretch"):
            fenetre_document(d)
        if l3.button("", icon=":material/delete:", key=f"sup_{cle_}", help="Supprimer ce document", width="stretch"):
            fenetre_suppression(d)


def envoyer_doc_salarie(ent: str, salarie: str, type_doc: str, jour: date, fichier) -> tuple[bool, str]:
    """Classe la DPAE / le contrat d'un salarié dans les Archives. Renvoie (réussi, message)."""
    try:
        contenu = fichier.getvalue()
        mime = drive.verifier(fichier.name, contenu)
    except drive.ErreurDrive as err:
        return False, str(err)
    ent = C.canonique(ent)
    nom_d = drive.nom_salarie(type_doc, salarie, jour, mime)
    doc = {"nom": nom_d, "type": mime, "taille": len(contenu), "axe": "salaries", "salarie": drive.propre(salarie, 60),
           "description": f"{type_doc} · {ent} · {salarie}"}
    lancer(nom_d, lambda: drive.deposer_salarie(C.DRIVE_URL, C.DRIVE_JETON, ent, salarie, type_doc, jour, mime,
                                                contenu),
           doc_depose(ent, doc), provisoire=(ent, doc), texte_ok=f"{type_doc} de {salarie} classée : {nom_d}")
    return True, f"{type_doc} de {salarie} : envoi vers les Archives en cours (vous pouvez continuer)."


@st.dialog("Archiver l'historique")
def fenetre_reprise(ent: str) -> None:
    dossier = (ss.get("drive_config") or {}).get(ent.strip().upper())
    if not dossier:
        st.warning(f"Aucun dossier Drive n'est choisi pour « {ent} ». Choisissez-le d'abord dans l'onglet "
                   "Documents (« Changer de dossier »).")
        return
    st.markdown(f"Les factures et tickets **déjà présents** dans le dossier **📂 {html.escape(dossier['nom'])}** "
                f"(et ses sous-dossiers) vont être **copiés** dans Archives › {html.escape(ent)} › Factures, "
                "classés par année et par mois d'après la date écrite dans leur nom.")
    st.caption("Les originaux ne sont ni déplacés ni modifiés. Un document déjà archivé n'est pas copié une "
               "deuxième fois : vous pouvez relancer sans risque. Seuls les PDF et les photos sont repris.")
    if st.button("Lancer l'archivage", type="primary", icon=":material/inventory_2:", width="stretch"):
        barre = st.progress(0.0, text="Recherche des documents…")
        copies = ignores = 0
        total = None
        while True:
            try:
                lot = drive.reprendre(C.DRIVE_URL, C.DRIVE_JETON, ent, 25)
            except drive.ErreurDrive as err:
                st.error(str(err))
                break
            copies += lot.get("copies", 0)
            ignores += lot.get("ignores", 0)
            total = total or lot.get("total", 0)
            restants = lot.get("restants", 0)
            fait = (total - restants) / total if total else 1.0
            barre.progress(min(fait, 1.0), text=f"{copies} document(s) archivé(s)… {restants} restant(s)")
            if restants <= 0 or lot.get("copies", 0) + lot.get("ignores", 0) == 0:
                break
        ss.pop("archives_docs", None)
        oublier_drive()
        ss.pop("archives_entreprises", None)
        ss.pop("etat_sauvegarde", None)
        ss["doc_salarie_ok"] = (f"Historique de {ent} archivé : {copies} document(s) copié(s)"
                                + (f", {ignores} déjà présent(s) ou trop lourd(s)" if ignores else "") + ".")
        st.rerun()


@st.dialog("Document du salarié")
def fenetre_doc_salarie(ent: str, salarie: str) -> None:
    st.markdown(f"**{html.escape(salarie)}** · {html.escape(ent)}")
    st.caption("Classé uniquement dans vos Archives (Entreprise › Salariés › nom), jamais dans le dossier partagé.")
    type_doc = st.segmented_control("Type", drive.TYPES_SALARIE, default="DPAE", key="ds_type") or "DPAE"
    jour = st.date_input("Date du document", value=date.today(), format="DD/MM/YYYY", key="ds_jour")
    fichier = st.file_uploader("Fichier (PDF ou photo)", type=drive.EXTENSIONS, key="ds_fichier")
    if st.button("Classer le document", type="primary", icon=":material/cloud_upload:", width="stretch",
                 disabled=fichier is None):
        ok, msg = envoyer_doc_salarie(ent, salarie, type_doc, jour, fichier)
        if ok:
            ss["doc_salarie_ok"] = msg
            st.rerun()
        st.error(msg)


def genre_doc(d: dict) -> str:
    return (d.get("description") or "").split(" · ")[0].split("\n")[0]


def drive_non_relie() -> None:
    st.markdown(
        '<div class="carte-info info"><span class="tag-carte">Google Drive non relié</span>'
        "<p>Pour envoyer vos factures et tickets sur votre Drive, installez le script ROTTA sur votre compte "
        "Google puis ajoutez <b>DRIVE_URL</b> et <b>DRIVE_JETON</b> dans les Secrets de l'application "
        "(voir le guide).</p></div>",
        unsafe_allow_html=True,
    )


if page == "docs":
    entete("Documents", AUJOURDHUI)
    barre_contexte()
    ss.setdefault("choix_vue_docs", "archive")  # peut aussi être choisi par un bouton d'une autre page
    vue_docs = st.segmented_control(
        "Où va le document ?", ["archive", "classer", "dossier"], key="choix_vue_docs", required=True, width="stretch",
        label_visibility="collapsed",
        format_func={"archive": ":material/inventory_2: Document archive", "classer": ":material/move_to_inbox: À classer",
                     "dossier": ":material/menu_book: Document dossier"}.get) or "archive"
    st.caption(f"Déposez vos documents en vrac dans le dossier « {drive.DOSSIER_A_CLASSER} » : ROTTA les lit et vous propose où "
               "les ranger." if vue_docs == "classer" else
               "Factures d'achat, tickets et notes de frais : envoyés sur le Drive et classés dans les Archives."
               if vue_docs == "archive" else
               f"Fichiers d'Isanet pour {nom} : ventes, devis, contacts et factures PDF. Ils alimentent le Dossier comptable.")

if page == "docs" and vue_docs == "archive":
    if not (C.DRIVE_URL and C.DRIVE_JETON):
        st.markdown(
            '<div class="carte-info info"><span class="tag-carte">Google Drive non relié</span>'
            "<p>Pour envoyer vos factures et tickets sur votre Drive, installez le script ROTTA sur votre compte "
            "Google puis ajoutez <b>DRIVE_URL</b> et <b>DRIVE_JETON</b> dans les Secrets de l'application "
            "(voir le guide).</p></div>",
            unsafe_allow_html=True,
        )
    else:
        st.caption("Les fichiers sont envoyés dans le dossier Google Drive choisi pour l'entreprise, et une copie "
                   "est classée dans vos Archives (votre Drive, non partagé). L'application n'en garde aucune copie.")
        try:
            ss["drive_config"] = lu_vite("config")
        except drive.ErreurDrive as err:
            st.error(str(err))
            ss["drive_config"] = {}
        config_drive = ss["drive_config"]

        @st.dialog("Choisir le dossier Drive", width="large")
        def fenetre_dossier(entreprise: str) -> None:
            pile = ss.setdefault("pile_dossiers", [])
            parent = pile[-1]["id"] if pile else ""
            memo_d = ss.setdefault("cache_dossiers", {})  # navigation instantanée dans les dossiers déjà vus
            try:
                if parent not in memo_d:
                    with st.spinner("Lecture des dossiers…"):
                        memo_d[parent] = drive.dossiers(C.DRIVE_URL, C.DRIVE_JETON, parent)
                rep = memo_d[parent]
            except drive.ErreurDrive as err:
                st.error(str(err))
                return
            st.caption(f"Dossier où ranger les documents de « {entreprise} ». Chaque document va dans le "
                       "sous-dossier de son mois s'il existe (ex. « Décembre »), sinon dans ce dossier. Il vous en "
                       "manque un ? Créez-le avec « Nouveau dossier ici ».")
            st.markdown("**" + " › ".join(["Drive"] + [html.escape(p["nom"]) for p in pile]) + "**")
            haut = st.columns(2)
            if pile:
                haut[0].button("Remonter", icon=":material/arrow_upward:", width="stretch",
                               on_click=lambda: ss["pile_dossiers"].pop())
                if haut[1].button(f"Utiliser ce dossier", icon=":material/check:", type="primary", width="stretch"):
                    try:
                        ss["drive_config"] = drive.choisir(C.DRIVE_URL, C.DRIVE_JETON, entreprise, pile[-1]["id"])
                        oublier_drive()
                        memoriser("config", "", ss["drive_config"])
                    except drive.ErreurDrive as err:
                        st.error(str(err))
                        return
                    ss.pop("pile_dossiers", None)
                    st.rerun()
            with st.popover("Nouveau dossier ici", icon=":material/create_new_folder:", width="stretch",
                            key=f"pop_dossier_{parent or 'racine'}"):
                st.caption("Créé dans « " + (pile[-1]["nom"] if pile else "Mon Drive") + " ». Ex. : « Décembre », "
                           "« 2027 », « Factures RCN ».")
                nom_dos = st.text_input("Nom du dossier", max_chars=100, key=f"nouveau_dossier_{parent}")
                if st.button("Créer le dossier", icon=":material/add:", type="primary", width="stretch",
                             disabled=not (nom_dos or "").strip(), key=f"creer_dossier_{parent}"):
                    try:
                        cree = drive.creer_dossier(C.DRIVE_URL, C.DRIVE_JETON, parent, nom_dos)
                    except drive.ErreurDrive as err:
                        st.error(str(err))
                    else:
                        memo_d.pop(parent, None)  # la liste de ce dossier sera relue
                        ss["pile_dossiers"].append({"id": cree["id"], "nom": cree["nom"]})  # on entre dedans
                        ss["dossier_cree"] = (f"Le dossier « {cree['nom']} » existait déjà : vous êtes dedans."
                                              if cree.get("existait") else f"Dossier « {cree['nom']} » créé.")
                        st.rerun(scope="fragment")  # la fenêtre reste ouverte
            if msg_d := ss.pop("dossier_cree", None):
                st.success(msg_d + " Touchez « Utiliser ce dossier » pour y ranger les documents.",
                           icon=":material/create_new_folder:")
            sous = rep.get("sous", [])
            if not sous:
                st.caption("Aucun sous-dossier ici.")
            groupes = [("", sous)] if pile else [("Partagés avec moi", [d for d in sous if d.get("partage")]),
                                                  ("Mon Drive", [d for d in sous if not d.get("partage")])]
            for titre, liste in groupes:
                if titre and liste:
                    st.markdown(f"<p class='tuile-detail' style='margin-top:.6rem'>{titre}</p>",
                                unsafe_allow_html=True)
                for d in liste:
                    st.button(d["nom"], key=f"dossier_{d['id']}", icon=":material/folder:", width="stretch",
                              on_click=lambda d=d: ss["pile_dossiers"].append({"id": d["id"], "nom": d["nom"]}))
            if config_drive.get(entreprise.strip().upper()):
                st.divider()
                if st.button("Revenir au dossier par défaut (ROTTA – Comptabilité)", type="tertiary",
                             icon=":material/restart_alt:"):
                    ss["drive_config"] = drive.choisir(C.DRIVE_URL, C.DRIVE_JETON, entreprise, "")
                    oublier_drive()
                    memoriser("config", "", ss["drive_config"])
                    ss.pop("pile_dossiers", None)
                    st.rerun()

        ss.setdefault("depot_n", 0)
        with st.container(border=True, key="choix_depot"):
            type_doc = st.segmented_control("Type de document", drive.TYPES_DOCUMENT, default="Facture",
                                            key="type_doc") or "Facture"
            c1, c2, c3 = st.columns([2, 1.3, 1.2])
            entreprises = list(dict.fromkeys([t.nom for t in tables.values()] + ["ROTTA", "Autre"]))
            ent = c1.selectbox("Entreprise", entreprises,
                               index=entreprises.index(nom) if nom in entreprises else 0, accept_new_options=True)
            ent = C.canonique(ent) or "Autre"
            jour = c2.date_input("Date du document", value=date.today(), format="DD/MM/YYYY")
            montant = c3.number_input("Montant TTC (€)", min_value=0.0, step=0.01, value=None,
                                      placeholder="facultatif", key=f"montant_{ss['depot_n']}")
            note = st.text_input("Nom du fichier : fournisseur ou magasin",
                                 placeholder="Ex. : Intermarché, Avia, BOSSA…", max_chars=80,
                                 key=f"note_{ss['depot_n']}",
                                 help="Le fichier sera nommé ainsi, suivi de la date : « Intermarché (07-12-26).pdf ». "
                                      "Vide : le type de document est utilisé.")
            choix = config_drive.get(str(ent).strip().upper())
            d1, d2 = st.columns([3, 1.2], vertical_alignment="center")
            d1.markdown(
                "<p class='tuile-detail'>Dossier de destination</p><p style='margin:0;font-weight:600'>"
                + (html.escape(choix["nom"]) + " <span class='tuile-detail'>(ou son sous-dossier du mois)</span>" if choix
                   else "ROTTA – Comptabilité › année › mois › " + html.escape(str(ent)))
                + "</p>", unsafe_allow_html=True)
            if d2.button("Changer de dossier", icon=":material/drive_folder_upload:", width="stretch"):
                ss["pile_dossiers"] = []
                ss.pop("cache_dossiers", None)
                fenetre_dossier(str(ent))
            mode = st.segmented_control("Comment ajouter le document ?", ["Fichier", "Scanner"], default="Fichier",
                                        key="mode_depot", format_func=lambda m: {"Fichier": ":material/attach_file: Fichier",
                                                                                 "Scanner": ":material/photo_camera: Scanner"}[m]) or "Fichier"
            a_envoyer = []  # (nom d'origine, contenu)
            if mode == "Fichier":
                fichiers = st.file_uploader("Fichiers (PDF ou photos, 20 Mo max chacun)", type=drive.EXTENSIONS,
                                            accept_multiple_files=True, key=f"depot_{ss['depot_n']}")
                a_envoyer = [(f.name, f.getvalue()) for f in fichiers or []]
                libelle = "Envoyer sur le Drive"
            else:
                st.markdown(
                    "<p class='tuile-detail'>1. Touchez « Browse files » puis <b>Prendre une photo</b> (une photo par "
                    "page ; vous pouvez en ajouter plusieurs). 2. Vérifiez le cadre doré : <b>déplacez les 4 coins avec "
                    "le doigt</b> s'il ne suit pas les bords du document. 3. Envoyez : tout est réuni en un seul PDF."
                    "</p>", unsafe_allow_html=True)
                photos = st.file_uploader("Pages à scanner", type=["jpg", "jpeg", "png", "heic", "heif", "webp"],
                                          accept_multiple_files=True, key=f"scan_{ss['depot_n']}")
                rendu = st.segmented_control("Rendu", scan.RENDUS, default=scan.RENDUS[0], key="scan_rendu_v2") \
                    or scan.RENDUS[0]
                etat_scan = ss.setdefault("scan_etat", {})  # empreinte -> {rot, coins, trouve, v}
                pages_photo = []
                for ph in photos or []:
                    contenu = ph.getvalue()
                    if len(contenu) > drive.TAILLE_MAX:
                        st.caption(f"⚠️ « {ph.name} » : photo trop lourde (20 Mo max), ignorée.")
                        continue
                    pages_photo.append((hashlib.sha256(contenu).hexdigest()[:20], contenu))
                if pages_photo:
                    n_pages = len(pages_photo)
                    choix_p = 0
                    if n_pages > 1:
                        choix_p = st.segmented_control(
                            "Page à vérifier", list(range(n_pages)), default=0, key=f"scan_page_{ss['depot_n']}",
                            format_func=lambda k: f"Page {k + 1}") or 0
                        choix_p = min(choix_p, n_pages - 1)
                    empreinte_p, contenu_p = pages_photo[choix_p]
                    et_p = etat_scan.setdefault(empreinte_p, {"rot": 0, "coins": None, "trouve": False, "v": 0})
                    try:
                        photo_p = scan.ouvrir(contenu_p, et_p["rot"])
                        if et_p["coins"] is None:
                            with st.spinner("Recherche des bords du document…"):
                                trouves = scan.detecter(photo_p)
                            et_p["trouve"] = trouves is not None
                            et_p["coins"] = trouves or [[0.06, 0.06], [0.94, 0.06], [0.94, 0.94], [0.06, 0.94]]
                    except scan.ErreurScan as err:
                        st.error(str(err))
                        photo_p = None
                    if photo_p is not None:
                        if et_p["trouve"]:
                            st.caption("✅ Bords trouvés automatiquement. Ajustez les coins si besoin.")
                        else:
                            st.caption("👉 Bords non trouvés : placez les 4 coins dorés sur les coins du document.")
                        e1, e2 = st.columns([3, 2])
                        with e1:
                            et_p["coins"] = coins_ui.editeur_coins(
                                scan.jpeg(photo_p, 1100), et_p["coins"], f"{empreinte_p}_{et_p['rot']}_{et_p['v']}")
                            r1, r2, r3, r4 = st.columns(4)
                            if r1.button("", icon=":material/rotate_left:", help="Pivoter à gauche",
                                         key=f"rg_{empreinte_p}", width="stretch"):
                                et_p.update(rot=(et_p["rot"] - 90) % 360, coins=None, v=et_p["v"] + 1)
                                st.rerun()
                            if r2.button("", icon=":material/rotate_right:", help="Pivoter à droite",
                                         key=f"rd_{empreinte_p}", width="stretch"):
                                et_p.update(rot=(et_p["rot"] + 90) % 360, coins=None, v=et_p["v"] + 1)
                                st.rerun()
                            if r3.button("Auto", icon=":material/auto_fix_high:", help="Détecter à nouveau les bords",
                                         key=f"ra_{empreinte_p}", width="stretch"):
                                et_p.update(coins=None, v=et_p["v"] + 1)
                                st.rerun()
                            if r4.button("Entière", icon=":material/fullscreen:", help="Garder la photo entière",
                                         key=f"re_{empreinte_p}", width="stretch"):
                                et_p.update(coins=[list(c) for c in scan.TOUT], trouve=True, v=et_p["v"] + 1)
                                st.rerun()
                        with e2:
                            st.markdown("<p class='tuile-detail'>Résultat</p>", unsafe_allow_html=True)
                            memo = ss.setdefault("scan_memo", {})
                            cle_memo = (empreinte_p, et_p["rot"], str(et_p["coins"]), rendu)
                            if cle_memo not in memo:
                                if len(memo) > 12:
                                    memo.clear()
                                with st.spinner("Préparation de la page…"):
                                    page_p, _ = scan.traiter(contenu_p, rendu, et_p["coins"], et_p["rot"])
                                memo[cle_memo] = scan.apercu(page_p, 900)
                            st.image(memo[cle_memo], width="stretch")
                    if n_pages > 1:
                        st.caption(f"{n_pages} pages : vérifiez chacune avec « Page à vérifier ». Les pages non "
                                   "ouvertes utilisent la détection automatique.")
                    a_envoyer = [("scan.pdf", b"")]  # le PDF est fabriqué au moment de l'envoi
                libelle = "Envoyer le scan (PDF)"
            envoyer = st.button(libelle, icon=":material/cloud_upload:", type="primary",
                                width="stretch", disabled=not a_envoyer)
        if envoyer and a_envoyer:
            # L'envoi part en arrière-plan : la page rend la main tout de suite (le PDF du scan est
            # fabriqué pendant l'envoi) et le document apparaît déjà dans les Archives.
            if mode == "Scanner":
                pages_x = [(c, dict(etat_scan.get(e) or {"rot": 0, "coins": None})) for e, c in pages_photo]

                def fabriquer(pages_x=pages_x, rendu=rendu):
                    return scan.en_pdf([scan.traiter(c, rendu, et.get("coins"), et.get("rot", 0))[0]
                                        for c, et in pages_x])
                a_envoyer = [("scan.pdf", fabriquer)]
            erreurs, n_envoi = [], 0
            vus = set()  # même fichier choisi deux fois dans le même envoi
            description = f"{type_doc} · {ent}" + (f" · {note}" if note else "")
            for nom_origine, contenu in a_envoyer:
                try:
                    if callable(contenu):
                        mime = "application/pdf"
                    else:
                        if drive.empreinte(contenu) in vus:
                            continue
                        vus.add(drive.empreinte(contenu))
                        mime = drive.verifier(nom_origine, contenu)
                except drive.ErreurDrive as err:
                    erreurs.append(str(err))
                    continue
                nom_f = drive.nom_fichier(jour, note, montant, mime, type_doc)
                doc_f = {"nom": nom_f, "type": mime, "taille": 0 if callable(contenu) else len(contenu),
                         "axe": "factures", "annee": str(jour.year),
                         "mois": f"{jour.month:02d} - {drive.MOIS[jour.month - 1]}", "description": description}

                def travail(contenu=contenu, mime=mime, nom_f=nom_f):
                    octets = contenu() if callable(contenu) else contenu
                    return drive.deposer(C.DRIVE_URL, C.DRIVE_JETON, drive.chemin(jour, ent), nom_f, mime, octets,
                                         description=description, entreprise=ent, jour=jour)
                lancer(nom_f, travail, doc_depose(ent, doc_f), provisoire=(ent, doc_f), texte_ok=f"Envoyé : {nom_f}")
                n_envoi += 1
            ss["depot_resultat"] = (n_envoi, erreurs)
            ss.pop("derniers_docs", None)
            if n_envoi:
                ss["depot_n"] += 1  # vide la zone de dépôt
                ss.pop("scan_memo", None)  # efface les pages scannées de la mémoire
                ss.pop("scan_etat", None)
            st.rerun()
        n_envoi, erreurs = ss.pop("depot_resultat", (0, []))
        if n_envoi:
            st.success(f"{pluriel(n_envoi, 'document')} en cours d'envoi vers le Drive : vous pouvez continuer, "
                       "ils sont déjà visibles dans les Archives.", icon=":material/cloud_upload:")
        for err in erreurs:
            st.error(err, icon=":material/error:")

        section("Derniers documents")
        if nom_sup := ss.pop("suppression_ok", None):
            st.success(f"« {nom_sup} » a été mis à la corbeille du Drive.", icon=":material/delete:")
        if st.button("Afficher / actualiser la liste" if ss.get("derniers_docs") is not None
                     else "Afficher les derniers documents", icon=":material/folder_open:") \
                or ss.pop("relire_docs", False):
            try:
                ss["derniers_docs"] = [d for d in drive.lister(C.DRIVE_URL, C.DRIVE_JETON, 40)
                                       if not str(d.get("dossier", "")).endswith(
                                           ("/ " + drive.DOSSIER_ISANET, "/ " + drive.DOSSIER_A_CLASSER))][:20]
            except drive.ErreurDrive as err:
                st.error(str(err))
        if ss.get("derniers_docs") == []:
            st.caption("Aucun document trouvé dans les dossiers de l'application.")
        for i, d in enumerate(ss.get("derniers_docs") or []):
            carte_document(d, f"d{i}", d.get("dossier", "") or "DRIVE")


# --------------------------------------------------------------------------- agent « À classer »
class LotMontants:
    """Montants des documents rangés ensemble : écrits en une seule fois dans le Google Sheet par le dernier terminé."""

    def __init__(self, nombre: int, registre_l: dc.Registre):
        self.reste, self.registre, self.lignes, self.verrou = nombre, registre_l, [], threading.Lock()

    def fini(self, ligne: dict | None) -> None:
        with self.verrou:
            self.reste -= 1
            if ligne:
                self.lignes.append(ligne)
            if self.reste or not self.lignes:
                return
            try:
                self.registre.enregistrer_factures(self.lignes)
            except Exception as err:  # noqa: BLE001 - les documents, eux, sont bien rangés
                raise drive.ErreurDrive("les documents sont rangés, mais la TVA n'a pas pu être enregistrée. Relisez-la dans "
                                        "Dossier comptable › TVA des achats.") from err


def classer_vite(doc: dict, ent: str, type_doc: str, qui: str, jour: date, montants_f: dict | None, notes: str,
                 lot: LotMontants) -> None:
    """Range un document en arrière-plan ; il quitte tout de suite la liste « À classer »."""
    m = _memoire_drive()
    id_d, prive = doc["id"], type_doc in tri.TYPES_SALARIE
    genre_s = "" if not prive else "bulletin" if type_doc == bu.TYPE else "autre"
    ttc = (montants_f or {}).get("TTC")
    ext = doc.get("nom", "").rpartition(".")[2][:5]
    if genre_s == "bulletin":
        nom_f = drive.nom_bulletin(qui, jour.year, jour.month)
        description = f"{type_doc} · {ent} · {qui} · {jour.year}-{jour.month:02d}"
    elif prive:
        nom_f = drive.nom_salarie(type_doc, qui, jour, "application/pdf")
        description = f"{type_doc} · {ent} · {qui}"
    else:
        nom_f = drive.nom_fichier(jour, qui, ttc, "application/pdf", type_doc)
        description = f"{type_doc} · {ent} · {qui}"
    if genre_s != "bulletin" and ext.isalnum():
        nom_f = nom_f[:-3] + ext.lower()
    doc_f = {"nom": nom_f, "type": doc.get("type", ""), "taille": doc.get("taille", 0), "description": description,
             **({"axe": "salaries", "salarie": drive.propre(qui, 60)} if prive else
                {"axe": "factures", "annee": str(jour.year), "mois": f"{jour.month:02d} - {drive.MOIS[jour.month - 1]}"})}
    with m["verrou"]:
        m["surcharges"][id_d] = None

    def travail():
        try:
            rep = drive.classer(C.DRIVE_URL, C.DRIVE_JETON, doc, ent, type_doc, qui, jour, ttc, genre_s)
        except Exception as err:
            try:
                lot.fini(None)  # les autres documents du lot ne doivent pas attendre celui-ci
            except drive.ErreurDrive as err_m:
                raise drive.ErreurDrive(f"{err} De plus, {err_m}") from err
            raise
        lot.fini(dc.ligne_a_enregistrer(ent, {
            "Id": rep["archiveId"], "Document": rep.get("nom") or nom_f, "Sens": "Achat", "Tiers": qui, "N° facture": "",
            "Date": jour, "Payée": None, "Notes": notes, "TVA récupérable": "", **montants_f})
            if montants_f and rep.get("archiveId") else None)
        return rep

    ajouter = doc_depose(ent, doc_f)

    def apres(rep):
        m["surcharges"].pop(id_d, None)
        if rep is not None:
            _modifier_docs(lambda e, fs: [f for f in fs if f.get("id") != id_d])
            ajouter(rep)

    lancer(doc.get("nom", ""), travail, apres, provisoire=(ent, doc_f), texte_ok=f"Rangé : {nom_f}", maj_dossier=True)


if page == "docs" and vue_docs == "classer" and not (C.DRIVE_URL and C.DRIVE_JETON):
    drive_non_relie()
elif page == "docs" and vue_docs == "classer":
    docs_c: dict = {}
    try:
        with st.spinner("Lecture du dossier « À classer »…"):
            docs_c = lu_vite("docs", nom)
    except drive.ErreurDrive as err:
        st.error(str(err))
    vrac = [d for d in docs_c.get("fichiers", []) if d.get("axe") == "a_classer" and d.get("id")]
    lus_c = ss.setdefault("tri_lu", {})  # identifiant -> proposition de l'agent

    with st.container(border=True, key="dossier_vrac"):
        g, d_ = st.columns([3, 2], vertical_alignment="center")
        g.markdown(f"<p class='tuile-detail'>Dossier sur votre Drive (privé)</p><p style='margin:0;font-weight:600'>"
                   f"{html.escape(drive.DOSSIER_ARCHIVES)} › {html.escape(nom)} › {drive.DOSSIER_A_CLASSER}</p>",
                   unsafe_allow_html=True)
        adresses_c = ss.setdefault("adresse_vrac", {})
        zone_c = d_.empty()
        if nom not in adresses_c and zone_c.button("Ouvrir le dossier" if vrac else "Créer le dossier", width="stretch",
                                                   icon=":material/create_new_folder:", key="tri_dossier",
                                                   type="secondary" if vrac else "primary"):
            try:
                with st.spinner("Préparation du dossier…"):
                    adresses_c[nom] = drive.dossier_a_classer(C.DRIVE_URL, C.DRIVE_JETON, nom)
            except drive.ErreurDrive as err:
                st.error(str(err))
        if nom in adresses_c:
            zone_c.link_button("Voir sur Google Drive", adresses_c[nom], icon=":material/open_in_new:", width="stretch")
        a_lire_c = [d for d in vrac if d["id"] not in lus_c]
        lot_c = a_lire_c[:8]
        b1, b2 = st.columns([3, 2])
        lire_c = b1.button((f"Lire {pluriel(len(lot_c), 'document')}"
                            + (f" sur {len(a_lire_c)}" if len(a_lire_c) > len(lot_c) else "")) if lot_c else
                           "Tout est lu" if vrac else "Aucun document à classer", type="primary" if lot_c else "secondary",
                           icon=":material/document_scanner:", width="stretch", disabled=not lot_c, key="tri_lire")
        if b2.button("Actualiser", icon=":material/refresh:", width="stretch", key="tri_actu",
                     help="Après avoir ajouté des documents dans le dossier."):
            oublier_drive()
            try:
                with st.spinner("Lecture du Drive…"):
                    lu("docs", nom)
            except drive.ErreurDrive as err:
                st.error(str(err))
            else:
                st.rerun()
        with st.expander("Comment y mettre mes fichiers depuis l'iPhone ou l'iPad ?", icon=":material/help:"):
            st.markdown("1. Dans l'app **Fichiers**, touchez **…** puis **Sélectionner**, et choisissez vos documents.\n"
                        "2. Touchez **Partager**, puis **Drive**.\n"
                        f"3. Choisissez le dossier **{drive.DOSSIER_ARCHIVES} › {nom} › {drive.DOSSIER_A_CLASSER}**, puis "
                        "**Importer**.\n4. Revenez ici et touchez **Actualiser**.")

    ents_c = list(dict.fromkeys([t.nom for t in tables.values()] + [nom]))

    def salaries_de(ent_: str) -> list[str]:
        """Salariés connus de l'entreprise : tous les mois du tableau, puis les dossiers des archives."""
        noms_: dict[str, str] = {}
        for t in tables.values():
            if C.meme_entreprise(t.nom, ent_):
                for n_ in t.salaries[C.COL_NOM]:
                    noms_.setdefault(sheets.norm(n_), " ".join(str(n_).split()))
        for n_ in (deja_lu("docs", ent_) or {}).get("salaries", []):
            noms_.setdefault(sheets.norm(n_), n_)
        return [n_ for k, n_ in noms_.items() if k]

    saisies_c: dict = {}
    try:
        saisies_c = get_dossier(classeur, ss.setdefault("dossier_version", 0))[1]
    except Exception:  # noqa: BLE001 - seulement utile pour reconnaître les fournisseurs
        pass
    classes_c = [dc.facture(d, saisies_c.get(d["id"])) for d in docs_c.get("fichiers", [])
                 if d.get("id") and d.get("axe", "factures") == "factures"]

    if lire_c and lot_c:
        connus_c = {}
        for x in [f["Tiers"] for f in classes_c] + [dc.texte(s_.get("Tiers")) for s_ in saisies_c.values()]:
            if dc.cle(x):
                connus_c.setdefault(dc.cle(x), x)
        nous_c = [v for e in ents_c for v in C.variantes(e)] + ["ROTTA"]
        sal_c, connus_l = salaries_de(nom), list(connus_c.values())
        barre = st.progress(0.0, "Lecture en cours…")

        def lire_doc(d):
            try:
                contenu = drive.lire(C.DRIVE_URL, C.DRIVE_JETON, d["id"])[2]
                drive.verifier(d["nom"], contenu)
            except drive.ErreurDrive as err:
                return {**tri._vide(d["nom"], str(err)), "refus": True}
            return tri.analyser(d["nom"], contenu, sal_c, connus_l, nous_c, drive.montant_du_nom(d["nom"]))
        with ThreadPoolExecutor(2) as pool:
            futurs = {pool.submit(lire_doc, d): d for d in lot_c}
            for n_, fut in enumerate(as_completed(futurs), start=1):
                d = futurs[fut]
                try:
                    lus_c[d["id"]] = fut.result()
                except Exception:  # noqa: BLE001 - un document illisible n'arrête pas les autres
                    lus_c[d["id"]] = tri._vide(d["nom"], "Document illisible.")
                barre.progress(n_ / len(lot_c), f"{n_} sur {len(lot_c)}")
        st.rerun()

    prop = [(d, lus_c[d["id"]]) for d in vrac if d["id"] in lus_c]
    if prop:
        deja_c = {(dc.cle(f["Tiers"]), f["Date"], f["TTC"]) for f in classes_c if f["TTC"]}

        def doublon(r_) -> bool:
            return bool(r_["TTC"]) and (dc.cle(r_["nom"]), r_["date"], r_["TTC"]) in deja_c
        prop.sort(key=lambda x: ([tri.PRET, tri.A_VERIFIER, tri.A_COMPLETER].index(x[1]["etat"]), x[0]["nom"].casefold()))
        section("Propositions de l'agent")
        nb_c = {e: sum(1 for _, r_ in prop if r_["etat"] == e) for e in (tri.PRET, tri.A_VERIFIER, tri.A_COMPLETER)}
        st.markdown(f"**{pluriel(len(prop), 'document')}** · " + " · ".join(f"{n_} {e}" for e, n_ in nb_c.items() if n_))
        st.caption("Rien n'est rangé sans votre accord. Vérifiez chaque ligne, corrigez si besoin (deux touchers sur la case), "
                   "puis cochez « Ranger ».")
        tab_p = pd.DataFrame([{
            "Ranger": r_["etat"] == tri.PRET and not doublon(r_), "Voir": d.get("url") or None,
            "Type": r_["type"], "Nom": r_["nom"], "Date": r_["date"],
            "TTC": r_["TTC"], "TVA": r_["TVA"], "HT": r_["HT"], "État": r_["etat"],
            "À savoir": ("Déjà rangé ? Même nom, même date, même montant. " if doublon(r_) else "") + r_["detail"],
            "Fichier": d["nom"], "Entreprise": nom} for d, r_ in prop])
        tab_p["Date"] = pd.to_datetime(tab_p["Date"])
        for m_ in dc.MONTANTS:
            tab_p[m_] = pd.to_numeric(tab_p[m_], errors="coerce").astype(float)
        ed_p = st.data_editor(
            tab_p, hide_index=True, num_rows="fixed", width="stretch", disabled=["État", "Voir", "À savoir", "Fichier"],
            key=f"tri_tab_{ss.setdefault('tri_n', 0)}_" + hashlib.sha1("|".join(d["id"] for d, _ in prop).encode()).hexdigest()[:12],
            column_config={
                "Ranger": st.column_config.CheckboxColumn("Ranger", width=95),
                "Type": st.column_config.SelectboxColumn("Type", options=tri.TYPES, required=True),
                "Nom": st.column_config.TextColumn("Fournisseur ou salarié", max_chars=60),
                "Date": st.column_config.DateColumn("Date", format="DD/MM/YYYY"),
                **{m_: st.column_config.NumberColumn(m_, format="%.2f €", min_value=0.0) for m_ in dc.MONTANTS},
                "Voir": st.column_config.LinkColumn("Voir", display_text="Ouvrir", width="small"),
                "Entreprise": st.column_config.SelectboxColumn("Entreprise", options=ents_c, required=True)})
        pretes, soucis = [], []
        for i, (d, r_) in enumerate(prop):
            l = ed_p.iloc[i]
            if not bool(l["Ranger"]):
                continue
            qui, jour_c, ent_c = dc.texte(l["Nom"]), dc.en_date(l["Date"]), C.canonique(dc.texte(l["Entreprise"]) or nom)
            type_c = dc.texte(l["Type"])
            if r_.get("refus"):
                soucis.append(f"{d['nom']} : ce type de fichier ne peut pas être rangé ici (PDF ou photo seulement).")
                continue
            if not qui or not jour_c:
                soucis.append(f"{d['nom']} : écrivez " + " et ".join(
                    ([] if qui else ["le nom"]) + ([] if jour_c else ["la date"])) + ".")
                continue
            if type_c in tri.TYPES_SALARIE:
                exact = next((n_ for n_ in salaries_de(ent_c) if sheets.norm(n_) == sheets.norm(qui)), None)
                if not exact:
                    soucis.append(f"{d['nom']} : « {qui} » n'est pas un salarié connu de {ent_c}. Écrivez son nom comme dans "
                                  "le tableau.")
                    continue
                pretes.append((d, ent_c, type_c, exact, jour_c, None, ""))
                continue
            f = dc.completer({m_: dc.nombre(l[m_]) for m_ in dc.MONTANTS})
            if dc.ecart(f):
                juste = lec.corriger(*(f[m_] for m_ in dc.MONTANTS))
                soucis.append(f"{d['nom']} : HT {euros(f['HT'])} + TVA {euros(f['TVA'])} ne donne pas {euros(f['TTC'])}."
                              + (f" Avec un taux de {juste[3]:g} %, ce serait HT {euros(juste[0])}, TVA {euros(juste[1])}, TTC "
                                 f"{euros(juste[2])}." if juste else " Vérifiez, ou effacez la TVA et le HT."))
                continue
            if r_["sans_tva"] and f["TVA"] is None:
                f.update(TVA=0.0, HT=f["TTC"])
            montants_c = {m_: f[m_] for m_ in dc.MONTANTS} if f["TVA"] is not None else \
                {"HT": None, "TVA": None, "TTC": f["TTC"]} if f["TTC"] is not None else None
            pretes.append((d, ent_c, type_c, qui, jour_c, montants_c, r_["nature"]))
        for x in soucis:
            st.warning(x, icon=":material/edit:")
        partages = {}
        for _, e_, t_, *_ in pretes:
            choix_e = (deja_lu("config") or {}).get(e_.upper())
            if t_ not in tri.TYPES_SALARIE and choix_e:
                partages[e_] = choix_e["nom"]
        for e_, dos_ in partages.items():
            st.caption(f"📂 Comme d'habitude, les factures et tickets de {e_} vont aussi dans le dossier « {dos_} ». Les documents "
                       "de salariés restent dans vos archives privées.")
        b1, b2 = st.columns([3, 2])
        if b1.button(f"Ranger {pluriel(len(pretes), 'document')}", type="primary", icon=":material/auto_awesome_motion:",
                     width="stretch", disabled=not pretes, key="tri_ranger"):
            lot_m = LotMontants(len(pretes), dc.Registre(classeur.tableur))
            for d, *reste_c in pretes:
                classer_vite(d, *reste_c, lot_m)
                lus_c.pop(d["id"], None)
            ss["tri_ok"] = f"{pluriel(len(pretes), 'document')} en cours de rangement : vous pouvez continuer."
            st.rerun()
        if b2.button("Relire ces documents", icon=":material/refresh:", width="stretch", key="tri_relire"):
            for d, _ in prop:
                lus_c.pop(d["id"], None)
            ss["tri_n"] += 1
            st.rerun()
    if msg := ss.pop("tri_ok", None):
        st.success(msg + " Les originaux partent dans la corbeille du Drive, où ils restent 30 jours.",
                   icon=":material/check_circle:")
    carte("info", "Comment ça marche", "Tout est lu dans ROTTA : rien n'est envoyé à une IA. Bulletins, DPAE et contrats vont "
          "uniquement dans vos archives privées, au nom du salarié. Relisez toujours les tickets abîmés.")


# --------------------------------------------------------------------------- documents du dossier (Isanet)
if page == "docs" and vue_docs == "dossier":
    zone_msg = st.empty()  # place réservée : la page ne se décale pas quand le message disparaît
    if msg := ss.pop("dossier_ok", None):
        zone_msg.success(msg, icon=":material/check_circle:")
    relie = bool(C.DRIVE_URL and C.DRIVE_JETON)
    ss.setdefault("isa_n", 0)
    v_d = ss.setdefault("dossier_version", 0)
    try:
        toutes_isa = get_ventes(classeur, v_d)
    except Exception as err:  # noqa: BLE001
        st.error(f"Lecture des ventes impossible : {err}")
        st.stop()
    ventes_e, articles_e, ecr_v, ecr_b, devis_e, fiches_e, imports_e = (isa.de(x, nom) for x in toutes_isa)
    registre = dc.Registre(classeur.tableur)
    fichiers_isa: list[dict] = []
    if relie:
        try:
            with st.spinner("Lecture du dossier Isanet…"):
                fichiers_isa = [{**d, "archive": True, "entreprise": nom} for d in lu_vite("docs", nom).get("fichiers", [])
                                if d.get("axe") == "isanet"]
        except drive.ErreurDrive as err:
            st.error(str(err))

    def envoyer_isanet(fichiers: list[tuple[str, bytes]]) -> None:
        """Range les fichiers dans le dossier Isanet du Drive, en arrière-plan."""
        for nom_f, contenu in fichiers:
            doc_f = {"nom": nom_f, "type": drive.verifier_isanet(nom_f, contenu)[0], "taille": len(contenu), "axe": "isanet",
                     "description": f"Isanet · {nom}\nRéf. ROTTA {drive.empreinte(contenu)}"}
            lancer(nom_f, lambda n_=nom_f, c_=contenu, e_=nom: drive.deposer_isanet(C.DRIVE_URL, C.DRIVE_JETON, e_, n_, c_),
                   doc_depose(nom, doc_f), provisoire=(nom, doc_f), texte_ok=f"Rangé dans Isanet : {nom_f}")

    # --- le dossier sur le Drive, et ce qui y attend
    if relie:
        with st.container(border=True, key="dossier_isanet"):
            g, d_ = st.columns([3, 2], vertical_alignment="center")
            g.markdown(f"<p class='tuile-detail'>Dossier sur votre Drive (privé)</p><p style='margin:0;font-weight:600'>"
                       f"{html.escape(drive.DOSSIER_ARCHIVES)} › {html.escape(nom)} › {drive.DOSSIER_ISANET}</p>",
                       unsafe_allow_html=True)
            adresses = ss.setdefault("adresse_isanet", {})
            zone_lien = d_.empty()
            if nom not in adresses and zone_lien.button("Ouvrir ou créer le dossier" if not fichiers_isa else "Ouvrir le dossier",
                                                        icon=":material/create_new_folder:", width="stretch", key="isa_dossier"):
                try:
                    with st.spinner("Préparation du dossier…"):
                        adresses[nom] = drive.dossier_isanet(C.DRIVE_URL, C.DRIVE_JETON, nom)
                except drive.ErreurDrive as err:
                    st.error(str(err))
            if nom in adresses:
                zone_lien.link_button("Voir sur Google Drive", adresses[nom], icon=":material/open_in_new:", width="stretch")
            st.caption("Vous pouvez y déposer vos exports directement depuis l'application Google Drive : ROTTA les trouve et "
                       "vous propose de les importer.")
            neufs = isa.a_importer(fichiers_isa, imports_e)
            b1, b2 = st.columns([3, 2])
            if b1.button(f"Lire {pluriel(len(neufs), 'nouveau fichier').replace('nouveau fichiers', 'nouveaux fichiers')}"
                         if neufs else "Aucun nouveau fichier", icon=":material/sync:", width="stretch", key="isa_lire",
                         type="primary" if neufs else "secondary", disabled=not neufs):
                try:
                    with st.spinner("Lecture des fichiers…"), ThreadPoolExecutor(4) as pool:
                        contenus = list(pool.map(lambda d: drive.lire(C.DRIVE_URL, C.DRIVE_JETON, d["id"])[2], neufs))
                except drive.ErreurDrive as err:
                    st.error(str(err))
                else:
                    ss["isa_drive"] = (nom, [(d["nom"], c_, isa.ref_fichier(d)) for d, c_ in zip(neufs, contenus)])
            if b2.button("Actualiser", icon=":material/refresh:", width="stretch", key="isa_actu"):
                oublier_drive()
                with st.spinner("Lecture du dossier Isanet…"):
                    try:
                        lu("docs", nom)
                    except drive.ErreurDrive as err:
                        st.error(str(err))
                    else:
                        st.rerun()
    else:
        st.caption("Google Drive n'est pas relié : les données seront importées, mais les fichiers ne seront pas rangés.")

    # --- dépôt depuis l'appareil
    # « isa_attente » : exports déposés mais pas encore enregistrés, gardés si on change de page entre-temps
    fichiers_i = st.file_uploader(f"Ajouter des fichiers d'Isanet pour {nom}", type=["xlsx", "csv", "pdf"],
                                  key=f"isa_{nom}_{ss['isa_n']}", accept_multiple_files=True,
                                  on_change=lambda: ss.pop("isa_attente", None),
                                  help="Exports Excel ou CSV (factures avec toutes les pages, devis, contacts) : lus par "
                                       "ROTTA. Factures en PDF : rangées dans le dossier, sans lecture des montants.")
    deposes, pdf_i, lus_i = [], [], []  # à lire puis ranger ; à ranger seulement ; (nom, contenu, référence)
    for x in fichiers_i or []:
        contenu = x.getvalue()
        try:
            ext_i = drive.verifier_isanet(x.name, contenu)[1]
        except drive.ErreurDrive as err:
            st.error(str(err))
            continue
        (pdf_i if ext_i == "pdf" else deposes).append((x.name, contenu))
    choisis_ici = bool(deposes)  # visibles dans le cadre de dépôt, où une croix les retire
    if deposes:
        ss["isa_attente"] = (nom, deposes)
    elif not fichiers_i and ss.get("isa_attente") and ss["isa_attente"][0] == nom:
        deposes = ss["isa_attente"][1]
    if deposes:
        lus_i = [(n_, c_, drive.empreinte(c_)) for n_, c_ in deposes]
    elif ss.get("isa_drive") and ss["isa_drive"][0] == nom:
        lus_i = ss["isa_drive"][1]
    if pdf_i:
        if not relie:
            st.warning("Les PDF ne peuvent pas être rangés : Google Drive n'est pas relié.")
        elif st.button(f"Ranger {pluriel(len(pdf_i), 'facture')} PDF dans le dossier Isanet", icon=":material/cloud_upload:",
                       width="stretch", key="isa_pdf", type="secondary" if deposes else "primary"):
            envoyer_isanet(pdf_i)
            if not deposes:
                ss["isa_n"] += 1
            ss["dossier_ok"] = f"{pluriel(len(pdf_i), 'facture')} PDF en cours d'envoi dans le dossier Isanet."
            st.rerun()
    if lus_i:
        try:
            imp = isa.lire_exports([(n_, c_) for n_, c_, _ in lus_i])
        except isa.ErreurImport as err:
            st.error(str(err))
            st.caption("Fichier(s) lu(s) : " + ", ".join(n_ for n_, *_ in lus_i))
            imp = None
        if not choisis_ici and st.button("Annuler cette lecture", icon=":material/close:", type="tertiary", key="isa_annuler"):
            ss.pop("isa_drive", None)
            ss.pop("isa_attente", None)
            st.rerun()
        if imp:
            k_i = isa.indicateurs(imp["ventes"])
            st.warning(f"Rien n'est encore enregistré. Vérifiez les chiffres, puis appuyez sur « Enregistrer pour {nom} » "
                       "plus bas.", icon=":material/save:")
            if not choisis_ici:
                st.caption("Fichier(s) lu(s) : " + ", ".join(n_ for n_, *_ in lus_i))
            st.markdown(f"**À vérifier avant d'enregistrer pour {html.escape(nom)}**")
            if imp["ventes"]:
                c = st.columns(3)
                c[0].metric("Factures", k_i["nb"])
                c[1].metric("Facturé HT", euros(k_i["ht"]))
                c[2].metric("Facturé TTC", euros(k_i["ttc"]))
                st.caption("Comparez avec « Totaux » dans le Dashboard d'Isanet, sur la même période : les montants "
                           f"doivent être proches. {pluriel(len(imp['articles']), 'ligne')} d'articles.")
            if imp["devis"]:
                att_i = [d for d in isa.suivi_devis(imp["devis"], imp["ventes"] or ventes_e)
                         if d["État"] == "En attente"]
                st.markdown(f"**{len(imp['devis'])} devis**, dont {len(att_i)} en attente pour "
                            f"{euros(isa.somme(att_i, 'HT'))} HT.")
            if imp["contacts"]:
                ca_i = isa.somme(imp["contacts"], "CA")
                st.markdown(f"**{pluriel(len(imp['contacts']), 'contact')}**, chiffre d'affaires total "
                            f"{euros(ca_i)} HT.")
                if imp["ventes"] and abs(ca_i - k_i["ht"]) > 1:
                    st.warning(f"Le chiffre d'affaires des contacts et celui des factures ont {euros(abs(ca_i - k_i['ht']))} "
                               "d'écart. Les deux exports ne couvrent peut-être pas la même période.")
            if imp["ecr_banque"]:
                regl_i = isa.reglements(imp["ecr_banque"])
                st.caption(f"{pluriel(len(regl_i), 'règlement')} pour {euros(sum(x['Montant'] for x in regl_i))} : à "
                           "comparer avec « Règlements · Ventes » dans Isanet.")
            if des := isa.desequilibres(imp["ecr_ventes"]) + isa.desequilibres(imp["ecr_banque"]):
                st.warning(f"{pluriel(len(des), 'facture')} avec un débit différent du crédit dans les pages "
                           "comptables, à signaler au cabinet : " + ", ".join(des[:8]))
            hors = len(imp["ventes"]) - k_i["nb"]
            if imp["sans_numero"] or hors:
                st.info(f"Hors des totaux : {imp['sans_numero']} sans numéro (non importées) et {hors} en "
                        "brouillon ou annulées.")
            if imp["remplacees"]:
                st.info(f"{pluriel(imp['remplacees'], 'facture')} dans plusieurs fichiers : seule la version du dernier "
                        f"fichier compte (« {lus_i[-1][0]} »).")
            if imp["doubles"]:
                st.warning("Numéros présents plusieurs fois dans le fichier : "
                           + ", ".join(imp["doubles"][:8]) + ". Toutes les lignes sont comptées.")
            if imp["illisibles"]:
                st.warning(f"{len(imp['illisibles'])} ligne(s) avec une date ou un montant illisible, laissé "
                           "vide : " + ", ".join(imp["illisibles"][:5]))
            if imp["ignorees"]:
                st.caption("Pages non utilisées pour l'instant : " + ", ".join(imp["ignorees"]) + ".")
            if ailleurs := isa.deja_ailleurs(imp, nom, toutes_isa[0], toutes_isa[4], toutes_isa[5]):
                st.error(f"Attention : ces données sont déjà enregistrées pour {', '.join(ailleurs)}. Êtes-vous sûr "
                         f"qu'elles sont bien à {nom} ?", icon=":material/warning:")
            tout_i = st.toggle("Ces exports sont complets : retirer de ROTTA ce qui n'y est plus",
                               key=f"isa_tout_{ss['isa_n']}",
                               disabled=not (ventes_e or devis_e or fiches_e),
                               help="Ne touche que ce qui est dans vos fichiers : un export de contacts "
                                    "ne retire aucune facture.")
            if st.button(f"Enregistrer pour {nom}", type="primary", icon=":material/save:", width="stretch",
                         key="isa_enr", disabled=not any(imp[x] for x in ("ventes", "articles", "devis", "contacts"))):
                try:
                    with st.spinner("Enregistrement…"):
                        isa.enregistrer(registre, nom, imp, tout_i, [(r_, n_) for n_, _, r_ in lus_i])
                except Exception as err:  # noqa: BLE001
                    st.error(f"Enregistrement impossible : {err}")
                else:
                    relire_dossier()
                    ss["isa_n"] += 1
                    ss.pop("isa_drive", None)
                    ss.pop("isa_attente", None)
                    if relie:
                        envoyer_isanet(deposes + pdf_i)
                    ss["dossier_ok"] = f"Import de {nom} enregistré : " + ", ".join(
                        t_ for n_, t_ in ((len(imp["ventes"]), pluriel(len(imp["ventes"]), "facture")),
                                          (len(imp["devis"]), f"{len(imp['devis'])} devis"),
                                          (len(imp["contacts"]), pluriel(len(imp["contacts"]), "contact"))) if n_) + "."
                    st.rerun()

    # --- ce qui est déjà rangé
    if relie:
        section(f"Dossier Isanet · {pluriel(len(fichiers_isa), 'fichier')}")
        if dernier_i := isa.dernier_import(imports_e):
            st.caption(f"Dernier import de {nom} : {il_y_a(dernier_i)}.")
        if not fichiers_isa:
            st.caption("Le dossier est vide pour l'instant.")
        ss.setdefault("archives_ents_liste", noms)
        faits_i = {i_["Id"]: i_["Importé le"] for i_ in imports_e}
        for d in sorted(fichiers_isa, key=lambda d: str(d.get("date", "")) or "9", reverse=True)[:40]:
            quand_i = faits_i.get(isa.ref_fichier(d))
            etat_i = (f"✅ Importé le {quand_i:%d/%m/%Y}" if quand_i else "À importer" if isa.lisible(d) else
                      "Facture PDF" if str(d.get("nom", "")).lower().endswith(".pdf") else
                      "Non lu : déposez plutôt le fichier Excel (.xlsx) ou CSV")
            carte_document(d, f"i{d.get('id') or d['nom']}", etat_i)
        if len(fichiers_isa) > 40:
            st.caption("Les 40 plus récents sont affichés. Les autres sont sur le Drive.")
    contenu_i = [t_ for n_, t_ in ((len(ventes_e), pluriel(len(ventes_e), "facture")), (len(devis_e), f"{len(devis_e)} devis"),
                                   (len(fiches_e), pluriel(len(fiches_e), "contact")),
                                   (len(articles_e), pluriel(len(articles_e), "ligne") + " d'articles"),
                                   (len(ecr_v) + len(ecr_b), pluriel(len(ecr_v) + len(ecr_b), "écriture"))) if n_]
    if contenu_i:
        with st.expander(f"Mauvais fichier ? Retirer l'import de {nom}", icon=":material/delete:"):
            st.markdown(f"Sera effacé de ROTTA pour **{html.escape(nom)}** : {', '.join(contenu_i)}.")
            st.caption("Rien ne change dans Isanet, ni pour les autres entreprises. Les documents, les salariés et la fiche "
                       "entreprise restent en place. Pour revenir en arrière, il suffit de redéposer le fichier. S'il est sur "
                       "le Drive, supprimez-le aussi de la liste ci-dessus, ou déplacez-le vers la bonne entreprise.")
            sur_i = st.checkbox(f"Oui, je veux retirer l'import de {nom}", key=f"isa_sur_{nom}_{v_d}")
            if st.button(f"Retirer l'import de {nom}", icon=":material/delete:", width="stretch", key="isa_ret",
                         disabled=not sur_i):
                try:
                    with st.spinner("Suppression…"):
                        isa.retirer(registre, nom)
                except Exception as err:  # noqa: BLE001
                    st.error(f"Suppression impossible : {err}")
                else:
                    relire_dossier()
                    ss["dossier_ok"] = f"Import Isanet de {nom} retiré."
                    st.rerun()



# --------------------------------------------------------------------------- archives
if page == "archives":
    entete("Archives", AUJOURDHUI)
    barre_contexte()
    if not (C.DRIVE_URL and C.DRIVE_JETON):
        drive_non_relie()
    else:
        st.caption("Vos archives, dans « ROTTA – Archives » sur votre Drive (non partagé), classées par entreprise : "
                   "les factures et tickets, les documents des salariés (DPAE, contrats) et les bulletins de salaire.")
        if ren := ss.pop("renommage_ok", None):
            st.success(f"« {ren[0]} » renommé en « {ren[1]} ».", icon=":material/edit:")
        if nom_sup := ss.pop("suppression_ok", None):
            st.success(f"« {nom_sup} » a été mis à la corbeille du Drive.", icon=":material/delete:")
        if msg := ss.pop("doc_salarie_ok", None):
            st.success(msg, icon=":material/check_circle:")
        ss.pop("relire_docs", None)
        # Tout s'affiche depuis la mémoire, sans attendre le Drive (relu en arrière-plan). On n'attend
        # qu'à la toute première ouverture, avec les lectures lancées en même temps.
        ent_prevue = ss.get(f"archive_ent_{nom}") or nom
        premieres = [f for _, f in (_tache_drive(a_, e_, ancien_accepte=True)
                                    for a_, e_ in (("ents", ""), ("config", ""), ("docs", ent_prevue)))
                     if f is not None]
        if premieres:
            with st.spinner("Lecture des archives…"):
                for f in premieres:
                    try:
                        f.result()
                    except Exception:  # noqa: BLE001 - l'erreur est montrée plus bas
                        pass
        try:
            ents_drive = lu_vite("ents")
        except drive.ErreurDrive as err:
            st.error(str(err))
            ents_drive = []
        try:
            ss["drive_config"] = lu_vite("config")
        except drive.ErreurDrive:
            ss["drive_config"] = {}
        ents: list[str] = []
        for e in noms + ents_drive:
            if e and e.upper() not in {x.upper() for x in ents}:
                ents.append(e)
        a1, a2 = st.columns([5, 1.4], vertical_alignment="bottom")
        defaut = next((e for e in ents if e.upper() == str(nom).upper()), ents[0])
        ent_a = a1.pills("Dossier d'archives", ents, default=defaut, key=f"archive_ent_{nom}") or defaut
        if a2.button("Actualiser", icon=":material/refresh:", width="stretch"):
            oublier_drive()
            ss["archives_frais"] = True
            st.rerun()
        try:
            if ss.pop("archives_frais", False):
                with st.spinner("Lecture des archives…"):
                    docs_val = lu("docs", ent_a)
            else:
                docs_val = lu_vite("docs", ent_a)
        except drive.ErreurDrive as err:
            st.error(str(err))
            docs_val = {"fichiers": [], "salaries": []}
        tous_docs = [dict(d) for d in docs_val.get("fichiers", [])]  # copies : la mémoire est partagée
        cache = {ent_a: {**docs_val, "fichiers": tous_docs}}
        ss["archives_ents_liste"] = ents
        for d in tous_docs:
            d["archive"] = True
            d["entreprise"] = ent_a
            d["genre"] = (d.get("description") or "").split(" · ")[0].split("\n")[0] or "Autre"
            if d.get("axe", "factures") == "factures":
                d["annee"], d["mois"] = drive.classement(d)
        ss.setdefault("archive_axe", "factures")  # peut aussi être choisi par un bouton de l'accueil
        axe = st.segmented_control("Partie", ["factures", "salaries", "bulletins"], key="archive_axe",
                                   format_func={"factures": ":material/receipt_long: Factures et tickets",
                                                "salaries": ":material/badge: Salariés · DPAE et contrats",
                                                "bulletins": ":material/payments: Bulletins de salaire"}.get) or "factures"

        if axe == "factures":
            if ss["drive_config"].get(ent_a.strip().upper()):
                # la vérification (lente) se fait en arrière-plan : la page ne l'attend jamais
                val_et, fut_et = _tache_drive("etat", ent_a, ancien_accepte=True)
                et = val_et or {}
                if val_et is None and fut_et is not None and fut_et.done() and fut_et.exception():
                    et = {"erreur": str(fut_et.exception())}
                if not et:
                    st.caption("🔄 Vérification de la sauvegarde en cours…")
                elif et.get("erreur"):
                    st.caption(f"Vérification de la sauvegarde impossible : {et['erreur']}")
                elif et.get("dossier"):
                    dossier_p = html.escape(str(et["dossier"]))
                    if not et.get("nbManquants"):
                        st.markdown(
                            f'<div class="carte-info ok"><span class="tag-carte">Sauvegarde à jour</span><p>Les '
                            f'<b>{et.get("total", 0)}</b> document(s) du dossier partagé « {dossier_p} » sont tous '
                            "copiés dans vos archives. Ils restent ici même si la comptable les supprime du "
                            "dossier partagé.</p></div>", unsafe_allow_html=True)
                    else:
                        noms_m = ", ".join(html.escape(x) for x in et.get("manquants", [])[:8])
                        st.markdown(
                            f'<div class="carte-info warning"><span class="tag-carte">À sauvegarder</span><p>'
                            f'<b>{et["nbManquants"]}</b> document(s) du dossier partagé « {dossier_p} » ne sont pas '
                            f"encore dans vos archives : {noms_m}{'…' if et['nbManquants'] > 8 else ''}</p></div>",
                            unsafe_allow_html=True)
                    b1, b2 = st.columns(2)
                    if b1.button("Archiver maintenant" if et.get("nbManquants") else "Vérifier / archiver à nouveau",
                                 icon=":material/history:", width="stretch",
                                 type="primary" if et.get("nbManquants") else "secondary"):
                        fenetre_reprise(ent_a)
                    if et.get("auto"):
                        b2.markdown("<p class='tuile-detail' style='margin-top:.6rem'>🔄 Sauvegarde automatique active : "
                                    "toutes les 30 minutes, ce qui arrive dans le dossier partagé (par vous, le client "
                                    "ou la comptable) est copié ici.</p>", unsafe_allow_html=True)
                    elif b2.button("Activer la sauvegarde automatique", icon=":material/autorenew:", width="stretch"):
                        try:
                            drive.activer_auto(C.DRIVE_URL, C.DRIVE_JETON)
                            ss["etat_sauvegarde"] = {}
                            st.rerun()
                        except drive.ErreurDrive as err:
                            st.error(f"{err} — Dans Apps Script, choisissez la fonction « activerArchivageAuto » "
                                     "puis ▶ Exécuter, et acceptez l'autorisation.")
            docs = [d for d in tous_docs if d.get("axe", "factures") == "factures"]
            annees = sorted({d["annee"] for d in docs if d.get("annee")}, reverse=True)
            with st.container(border=True):
                f1, f2 = st.columns([1, 3])
                annee = f1.selectbox("Année", ["Toutes"] + annees, index=1 if annees else 0)
                recherche = f2.text_input("Rechercher", placeholder="Nom du fournisseur, magasin…")
                docs_a = [d for d in docs if annee == "Toutes" or d.get("annee") == annee]
                mois_dispo = sorted({d["mois"] for d in docs_a if d.get("mois")}, reverse=True)
                m1, m2 = st.columns([3, 2])
                mois_a = m1.pills("Mois", mois_dispo, selection_mode="multi", key=f"archive_mois_{ent_a}_{annee}",
                                  format_func=lambda m: m.split(" - ")[-1])
                genres = sorted({d["genre"] for d in docs})
                genres_a = m2.pills("Type", genres, selection_mode="multi", key=f"archive_type_{ent_a}")
            choisis = [
                d for d in docs_a
                if (not mois_a or d.get("mois") in mois_a)
                and (not genres_a or d["genre"] in genres_a)
                and (not recherche or recherche.lower() in d.get("nom", "").lower()
                     or recherche.lower() in (d.get("description") or "").lower())
            ]
            montants = [drive.montant_du_nom(d.get("nom", "")) for d in choisis]
            k1, k2, k3 = st.columns(3)
            k1.metric("Documents", len(choisis))
            k2.metric("Montant indiqué", f"{sum(m for m in montants if m):,.2f} €".replace(",", " ").replace(".", ","))
            k3.metric("Sans montant", sum(1 for m in montants if not m))
            if not choisis:
                st.caption("Aucun document pour ces filtres. Les factures et tickets envoyés depuis l'onglet "
                           "Documents sont classés ici.")
            groupes: dict[str, list[dict]] = {}
            for d in sorted(choisis, key=lambda x: (x.get("annee", ""), x.get("mois", ""), x.get("date", "")),
                            reverse=True):
                groupes.setdefault(f"{d.get('mois', '').split(' - ')[-1]} {d.get('annee', '')}".strip()
                                   or "Sans date", []).append(d)
            for titre, liste in groupes.items():
                section(f"{titre} · {pluriel(len(liste), 'document')}")
                for d in liste:
                    taille = f"{(d.get('taille') or 0) / 1024:,.0f} Ko".replace(",", " ")
                    carte_document(d, f"a{d['id']}", f"{d['genre']} · {taille}")

        elif axe == "bulletins":
            ss.setdefault("bul_n", 0)
            ss.setdefault("bul_analyse", {})
            # Salariés de l'entreprise : mois choisi en haut d'abord, puis tous les autres mois et les dossiers.
            vus_b: dict[str, str] = {}
            du_mois_b = [str(n).strip() for t in du_mois.values() if t.nom.upper() == ent_a.upper()
                         for n in t.salaries[C.COL_NOM]]
            tous_mois_b = sorted({str(n).strip() for t in tables.values() if t.nom.upper() == ent_a.upper()
                                  for n in t.salaries[C.COL_NOM]} | set(cache[ent_a]["salaries"]), key=str.casefold)
            for x in du_mois_b + tous_mois_b:
                if x and sheets.norm(x) not in vus_b:
                    vus_b[sheets.norm(x)] = x
            noms_b = list(vus_b.values())
            periode_onglet = PERIODES.get(onglet)
            buls = [d for d in tous_docs if d.get("axe") == "salaries" and d["genre"] == bu.TYPE]
            for d in buls:
                d["periode"] = bu.periode_du_nom(d.get("nom", "")) or bu.periode_de_description(
                    d.get("description", "")) or (int(str(d.get("date", ""))[:4] or 0),
                                                   int(str(d.get("date", ""))[5:7] or 0))

            st.caption("Les bulletins (PDF) sont classés dans vos Archives privées, dans le dossier de chaque "
                       "salarié (Entreprise › Salariés › Nom). Ils ne vont jamais dans le dossier partagé.")
            with st.expander("Importer des bulletins de salaire", icon=":material/upload_file:",
                             expanded=not buls):
                fichiers_b = st.file_uploader("Bulletins (PDF) · vous pouvez en choisir plusieurs à la fois",
                                              type=["pdf"], accept_multiple_files=True, key=f"bul_{ss['bul_n']}")
                if fichiers_b:
                    options_p = bu.periodes_recentes(36)
                    lignes_b = []
                    for f in fichiers_b:
                        contenu_b = f.getvalue()
                        h = hashlib.sha256(contenu_b).hexdigest()[:20]
                        if h not in ss["bul_analyse"]:
                            texte_b = bu.texte_pdf(contenu_b) + "\n" + f.name
                            ss["bul_analyse"][h] = (bu.detecter_salarie(texte_b, noms_b),
                                                    bu.detecter_periode(texte_b) or periode_onglet)
                        sal_b, per_b = ss["bul_analyse"][h]
                        if per_b and per_b not in options_p:
                            options_p.append(per_b)
                        lignes_b.append({"Fichier": f.name, "Salarié": sal_b,
                                         "Mois": bu.libelle(per_b) if per_b else None, "_h": h})
                    st.caption("Le salarié et le mois sont reconnus d'après le contenu du PDF : vérifiez-les "
                               "et corrigez si besoin (touchez deux fois une case).")
                    choix_b = st.data_editor(
                        pd.DataFrame(lignes_b), hide_index=True, width="stretch", num_rows="fixed",
                        key=f"bul_tab_{ss['bul_n']}_{len(lignes_b)}",
                        column_order=["Fichier", "Salarié", "Mois"],
                        column_config={
                            "Fichier": st.column_config.TextColumn(disabled=True),
                            "Salarié": st.column_config.SelectboxColumn(options=noms_b, required=True),
                            "Mois": st.column_config.SelectboxColumn(options=[bu.libelle(p) for p in options_p],
                                                                     required=True),
                        })
                    manque_b = int(choix_b["Salarié"].isna().sum() + choix_b["Mois"].isna().sum())
                    if manque_b:
                        st.warning("Choisissez le salarié et le mois de chaque bulletin (cases vides).")
                    if st.button(f"Classer {pluriel(len(fichiers_b), 'bulletin')}", type="primary",
                                 icon=":material/cloud_upload:", width="stretch", disabled=bool(manque_b)):
                        par_libelle = {bu.libelle(p): p for p in options_p}
                        for f, (_, ligne) in zip(fichiers_b, choix_b.iterrows()):
                            annee_b, mois_b = par_libelle[ligne["Mois"]]
                            sal_b, contenu_b = ligne["Salarié"], f.getvalue()
                            nom_b = drive.nom_bulletin(sal_b, annee_b, mois_b)
                            doc_b = {"nom": nom_b, "type": "application/pdf", "taille": len(contenu_b),
                                     "axe": "salaries", "salarie": drive.propre(sal_b, 60),
                                     "description": f"{bu.TYPE} · {ent_a} · {sal_b} · {annee_b}-{mois_b:02d}"}
                            lancer(nom_b, lambda e=ent_a, s_=sal_b, a_=annee_b, m_=mois_b, c=contenu_b:
                                   drive.deposer_bulletin(C.DRIVE_URL, C.DRIVE_JETON, e, s_, a_, m_, c),
                                   doc_depose(ent_a, doc_b), provisoire=(ent_a, doc_b), texte_ok=f"Classé : {nom_b}")
                        ss["bul_n"] += 1
                        ss["doc_salarie_ok"] = (f"{pluriel(len(fichiers_b), 'bulletin')} en cours de classement : "
                                                "ils apparaissent déjà dans la liste, vous pouvez continuer.")
                        st.rerun()
            for e_b in ss.pop("bul_erreurs", []):
                st.error(e_b)

            section("Bulletins classés")
            periodes_b = sorted({d["periode"] for d in buls}, reverse=True)
            options_f = ["tous"] + periodes_b
            defaut_f = periode_onglet if periode_onglet in periodes_b else "tous"
            g1, g2 = st.columns([2, 3], vertical_alignment="bottom")
            filtre_p = g1.selectbox("Mois de paie", options_f, index=options_f.index(defaut_f),
                                    format_func=lambda p: "Tous les mois" if p == "tous" else bu.libelle(p),
                                    key=f"bul_mois_{ent_a}_{onglet}")
            cherche_b = g2.text_input("Rechercher un salarié", placeholder="Nom…", key="bul_cherche")
            vus_liste = [d for d in buls if (filtre_p == "tous" or d["periode"] == filtre_p)
                         and (not cherche_b or cherche_b.casefold() in str(d.get("salarie", "")).casefold())]
            m1, m2 = st.columns(2)
            m1.metric("Bulletins", len(vus_liste))
            if filtre_p != "tous" and filtre_p == periode_onglet and du_mois_b:
                ont = {sheets.norm(d.get("salarie", "")) for d in buls if d["periode"] == filtre_p}
                sans = [x for x in dict.fromkeys(du_mois_b) if x and sheets.norm(x) not in ont]
                m2.metric(f"Salariés de {onglet} sans bulletin", len(sans))
                if sans:
                    st.markdown(" ".join(f'<span class="pastille manque">{html.escape(x)}</span>' for x in sans),
                                unsafe_allow_html=True)

            if vus_liste:
                cle_zip = f"{ent_a}|{filtre_p}|{cherche_b}|" + ",".join(sorted(d["id"] for d in vus_liste))
                pret = ss.get("bul_zip")
                if pret and pret[0] == cle_zip:
                    st.download_button(f"Enregistrer le ZIP ({pluriel(len(vus_liste), 'bulletin')})", pret[1],
                                       file_name=pret[2], mime="application/zip", type="primary",
                                       icon=":material/download:", width="stretch")
                elif st.button(f"Exporter {pluriel(len(vus_liste), 'bulletin')} (ZIP)", icon=":material/folder_zip:",
                               width="stretch", disabled=len(vus_liste) > 120,
                               help="Télécharge les bulletins affichés dans un seul fichier ZIP (120 au maximum)."):
                    with st.spinner("Préparation du ZIP…"):
                        def lire_b(d):
                            nom_l, _, contenu_l = drive.lire(C.DRIVE_URL, C.DRIVE_JETON, d["id"])
                            return (nom_l or d["nom"], contenu_l)
                        try:
                            with ThreadPoolExecutor(4) as pool:
                                contenus = list(pool.map(lire_b, vus_liste))
                        except drive.ErreurDrive as err:
                            st.error(str(err))
                        else:
                            suffixe = "tous" if filtre_p == "tous" else f"{filtre_p[1]:02d}-{filtre_p[0]}"
                            ss["bul_zip"] = (cle_zip, bu.zip_de(contenus),
                                             f"Bulletins {drive.propre(ent_a, 40)} {suffixe}.zip")
                            st.rerun()
            else:
                st.caption("Aucun bulletin classé" + ("" if filtre_p == "tous" else f" pour {bu.libelle(filtre_p)}")
                           + ".")
            for per in sorted({d["periode"] for d in vus_liste}, reverse=True):
                section(bu.libelle(per) if per[0] else "Sans date")
                for d in sorted([x for x in vus_liste if x["periode"] == per],
                                key=lambda x: str(x.get("salarie", "")).casefold()):
                    carte_document(d, f"b{d['id']}", str(d.get("salarie", "")) or bu.TYPE)

        else:
            # salariés du tableau de cette entreprise pour le mois choisi en haut (comme l'onglet Saisie)
            # + ceux qui ont déjà un dossier de documents
            du_tableau = next((list(t.salaries[C.COL_NOM]) for t in du_mois.values() if t.nom.upper() == ent_a.upper()),
                              [])
            noms_sal: dict[str, str] = {}  # même liste et même ordre que l'onglet Saisie
            for x in [str(n).strip() for n in du_tableau]:
                if x and sheets.norm(x) not in noms_sal:
                    noms_sal[sheets.norm(x)] = x
            autres = {sheets.norm(x): x for x in cache[ent_a]["salaries"] if sheets.norm(x) not in noms_sal}
            docs_sal: dict[str, list[dict]] = {}
            for d in tous_docs:
                if d.get("axe") == "salaries":
                    docs_sal.setdefault(sheets.norm(d.get("salarie", "")), []).append(d)
            avec = {k for k, v in docs_sal.items() if any(x["genre"] == "DPAE" for x in v)}
            st.caption(f"Salariés de « {ent_a} » en {onglet} : la même liste que l'onglet Saisie. "
                       "Changez le mois en haut de la page pour voir un autre mois.")
            k1, k2, k3 = st.columns(3)
            k1.metric("Salariés", len(noms_sal))
            k2.metric("DPAE classées", len(avec & set(noms_sal)))
            k3.metric("DPAE manquantes", len(set(noms_sal) - avec))
            f1, f2 = st.columns([3, 2], vertical_alignment="bottom")
            recherche = f1.text_input("Rechercher un salarié", placeholder="Nom…")
            manquantes = f2.toggle("Seulement les DPAE manquantes")

            def carte_salarie(k: str, salarie: str) -> None:
                h = hashlib.sha1(k.encode()).hexdigest()[:10]
                with st.container(border=True, key=f"sal_{h}"):
                    t1, t2 = st.columns([5, 2], vertical_alignment="center")
                    etat = ('<span class="pastille ok">DPAE ✓</span>' if k in avec
                            else '<span class="pastille manque">DPAE manquante</span>')
                    t1.markdown(f"<p style='margin:0;font-weight:700;font-size:1.05rem'>{html.escape(salarie)} "
                                f"{etat}</p>", unsafe_allow_html=True)
                    if t2.button("Ajouter un document", icon=":material/upload_file:", key=f"ajdoc_{h}",
                                 width="stretch"):
                        fenetre_doc_salarie(ent_a, salarie)
                    for d in sorted(docs_sal.get(k, []), key=lambda x: x.get("date", ""), reverse=True):
                        carte_document(d, f"s{d['id']}", d["genre"])

            if not noms_sal:
                st.caption("Aucun salarié pour cette entreprise dans ce mois.")
            for k, salarie in noms_sal.items():
                if (recherche and recherche.casefold() not in salarie.casefold()) or (manquantes and k in avec):
                    continue
                carte_salarie(k, salarie)
            if autres:
                with st.expander(f"Autres salariés avec des documents (absents de {onglet}) · {len(autres)}",
                                 icon=":material/history:"):
                    for k, salarie in sorted(autres.items(), key=lambda kv: kv[1].casefold()):
                        if not recherche or recherche.casefold() in salarie.casefold():
                            carte_salarie(k, salarie)



# --------------------------------------------------------------------------- dossier comptable, et onglet Clients
if page in ("dossier", "clients"):
    entete("Clients" if page == "clients" else "Dossier comptable", AUJOURDHUI)
    barre_contexte(mois=page == "dossier")
    # place réservée : quand le message disparaît, la page ne se décale pas (sinon les volets ouverts se referment)
    zone_msg = st.empty()
    if msg := ss.pop("dossier_ok", None):
        zone_msg.success(msg, icon=":material/check_circle:")
    ss.setdefault("dossier_version", 0)
    v_d = ss["dossier_version"]
    try:
        fiches_d, saisies_d = get_dossier(classeur, v_d)
        toutes_isa = get_ventes(classeur, v_d)
    except Exception as err:  # noqa: BLE001
        st.error(f"Lecture {'des clients' if page == 'clients' else 'du dossier comptable'} impossible : {err}")
        st.stop()
    fiche_d = dc.fiche_de(fiches_d, nom)
    ventes_e, articles_e, ecr_v, ecr_b, devis_e, fiches_e, imports_e = (isa.de(x, nom) for x in toutes_isa)
    registre = dc.Registre(classeur.tableur)
    if vers := ss.pop("clients_vers", None):  # le choix de la page se change avant l'affichage des boutons
        ss["clients_partie"] = vers
    if ss.get("dossier_partie") in ("clients", "campagnes"):  # anciennes pages, passées dans l'onglet Clients
        del ss["dossier_partie"]
    if page == "clients":
        ss.setdefault("clients_partie", "clients")
        partie = st.segmented_control(
            "Partie", ["clients", "nouvelle", "resultats", "prospects"], key="clients_partie", required=True,
            label_visibility="collapsed", width="stretch", format_func={
                "clients": ":material/contacts: Fiches", "nouvelle": ":material/campaign: Campagne",
                "resultats": ":material/bar_chart: Résultats", "prospects": ":material/person_search: Prospects"}.get)
    else:
        ss.setdefault("dossier_partie", "factures")  # peut aussi être choisi par un bouton de l'accueil
        partie = st.segmented_control(
            "Partie", ["factures", "tva", "ventes", "fiche", "envoi"], key="dossier_partie",
            format_func={"factures": ":material/receipt_long: Factures du mois", "tva": ":material/percent: TVA des achats",
                         "ventes": ":material/trending_up: Ventes Isanet", "fiche": f":material/domain: Coordonnées de {nom}",
                         "envoi": ":material/outbox: Contrôle et envoi"}.get) or "factures"

    def clients_modifies(message: str) -> None:
        get_clients.clear()
        ss["dossier_ok"] = message
        st.rerun()

    @st.dialog("Fiche client")
    def fenetre_client(f: dict | None, connus: list[dict]) -> None:
        avant = f or {c: "" for c in cl.CHAMPS_CLIENT}
        id_ = f["Id"] if f else "nouveau"
        with st.form(f"client_{id_}", border=False):
            v = {"Nom": st.text_input("Nom du client", avant["Nom"], key=f"cl_nom_{id_}"),
                 "E-mail": st.text_input("E-mail", avant["E-mail"], key=f"cl_mail_{id_}",
                                         help="L'adresse principale : factures et newsletters."),
                 "Autres e-mails": st.text_area("Autres e-mails", avant["Autres e-mails"], key=f"cl_mails_{id_}", height=90,
                                                placeholder="Une adresse par ligne",
                                                help="Pour les factures et documents. Les newsletters n'y sont pas envoyées."),
                 "Contact": st.text_input("Personne à contacter", avant["Contact"], key=f"cl_contact_{id_}"),
                 "Téléphone": st.text_input("Téléphone", avant["Téléphone"], key=f"cl_tel_{id_}"),
                 "Adresse": st.text_input("Adresse", avant["Adresse"], key=f"cl_adr_{id_}"),
                 "Forme juridique": st.text_input("Forme juridique", avant["Forme juridique"], key=f"cl_forme_{id_}"),
                 "SIRET": st.text_input("SIRET", avant["SIRET"], key=f"cl_siret_{id_}"),
                 "N° TVA": st.text_input("N° TVA", avant["N° TVA"], key=f"cl_tva_{id_}"),
                 "Notes": st.text_area("Notes", avant["Notes"], key=f"cl_notes_{id_}")}
            ok = st.form_submit_button("Enregistrer la fiche", type="primary", icon=":material/save:", width="stretch")
        if not ok:
            return
        v = {k: x.strip() for k, x in v.items()}
        v["SIRET"] = "".join(v["SIRET"].split())
        autres_m = [a for a in cl.separer(v["Autres e-mails"]) if a.lower() != v["E-mail"].lower()]
        v["Autres e-mails"] = "\n".join(autres_m)
        faux = [a for a in autres_m if not cl.email_valide(a)]
        if not v["Nom"]:
            st.error("Écrivez le nom du client.")
        elif faux:
            st.error(f"Adresse incorrecte dans « Autres e-mails » : {faux[0]}")
        elif v["E-mail"] and not cl.email_valide(v["E-mail"]):
            st.error("L'adresse principale semble incorrecte. Mettez-en une seule, et les autres dans « Autres e-mails ».")
        elif any(sheets.cle(x["Nom"]) == sheets.cle(v["Nom"]) and x["Id"] != id_ for x in connus):
            st.error(f"« {v['Nom']} » a déjà une fiche. Ouvrez-la pour la modifier.")
        else:
            id_final = id_ if f else cl.nouvel_id()
            try:
                with st.spinner("Enregistrement…"):
                    cl.enregistrer(registre, nom, id_final, v)
            except Exception as err:  # noqa: BLE001
                st.error(f"Enregistrement impossible : {err}")
            else:
                ss["client_ouvert"] = (nom, id_final)
                clients_modifies(f"Fiche de {v['Nom']} enregistrée.")

    @st.dialog("Supprimer cette fiche client ?")
    def fenetre_suppr_client(f: dict) -> None:
        st.markdown(f"**{html.escape(f['Nom'])}**")
        st.write("La fiche ne s'affichera plus dans ROTTA. Les documents ne sont pas touchés.")
        c1, c2 = st.columns(2)
        if c1.button("Annuler", width="stretch", key="cl_sup_non"):
            st.rerun()
        if c2.button("Supprimer", type="primary", icon=":material/delete:", width="stretch", key="cl_sup_oui"):
            try:
                cl.supprimer(registre, nom, f)
            except Exception as err:  # noqa: BLE001
                st.error(f"Suppression impossible : {err}")
            else:
                ss.pop("client_ouvert", None)
                clients_modifies(f"Fiche de {f['Nom']} supprimée.")

    @st.dialog("Déplacer vers une fiche client")
    def fenetre_reprendre_fiche() -> None:
        """Coordonnées d'un client saisies par erreur dans la fiche de l'entreprise."""
        remplies = [c for c in dc.CHAMPS_FICHE if fiche_d[c]]
        client = st.text_input("Nom du client", key="rep_nom", placeholder="Nom de l'entreprise cliente").strip()
        choisis = st.multiselect("Informations à déplacer", remplies, key="rep_champs",
                                 default=[c for c in remplies if c not in cl.PAS_D_OFFICE],
                                 format_func=lambda c: f"{c} : {fiche_d[c][:40]}", placeholder="Choisissez…")
        st.caption(f"Elles seront écrites dans la fiche du client, puis retirées des coordonnées de {nom}. "
                   f"Enlevez de la liste ce qui appartient vraiment à {nom}.")
        c1, c2 = st.columns(2)
        copier = c1.button("Copier seulement", width="stretch", key="rep_copier", disabled=not choisis)
        deplacer = c2.button("Déplacer", type="primary", icon=":material/move_item:", width="stretch", key="rep_ok",
                             disabled=not choisis)
        if not (copier or deplacer):
            return
        if not client:
            st.error("Écrivez le nom du client.")
            return
        try:
            with st.spinner("Enregistrement…"):
                actuelle = dc.fiche_de(registre.fiches(), nom)  # relue : jamais une version ancienne
                if any(actuelle[c] != fiche_d[c] for c in choisis):
                    st.error("La fiche a changé entre-temps. Touchez « Actualiser » sur l'Accueil, puis recommencez.")
                    return
                existantes, _ = cl.charger(registre)
                if any(sheets.cle(x["Nom"]) == sheets.cle(client)
                       for x in cl.de(existantes, nom, fiches_e, isa.contacts(ventes_e))):
                    st.error(f"« {client} » a déjà une fiche dans les clients de {nom}.")
                    return
                id_final = cl.nouvel_id()
                cl.enregistrer(registre, nom, id_final, {**cl.depuis_fiche(actuelle, choisis), "Nom": client})
                get_clients.clear()
                if deplacer:  # seulement une fois la fiche client écrite
                    registre.enregistrer_fiche(nom, {c: "" for c in choisis})
        except Exception as err:  # noqa: BLE001
            st.error(f"Tout n'a pas pu être enregistré : {err}. Rien n'est perdu, vérifiez les deux pages.")
            return
        relire_dossier()
        ss.pop("fiche_modif", None)
        ss["client_ouvert"] = (nom, id_final)
        aller("clients", clients_vers="clients")
        clients_modifies(f"Fiche de {client} créée"
                         + (f", et retirée des coordonnées de {nom}." if deplacer else "."))

    @st.dialog("Adresse mail de l'entreprise")
    def fenetre_mail_entreprise(ent: str, actuelle: str) -> None:
        with st.form("form_mail_ent", border=False):
            adr = st.text_input(f"E-mail de {ent}", actuelle, key=f"cc_adr_{sheets.cle(ent)}").strip()
            st.caption(f"Elle sera enregistrée dans les coordonnées de {ent}.")
            ok = st.form_submit_button("Enregistrer", type="primary", icon=":material/save:", width="stretch")
        if not ok:
            return
        if not cl.email_valide(adr):
            st.error("Cette adresse e-mail semble incorrecte. Mettez une seule adresse.")
            return
        try:
            with st.spinner("Enregistrement…"):
                registre.enregistrer_fiche(ent, {"E-mail": adr})
        except Exception as err:  # noqa: BLE001
            st.error(f"Enregistrement impossible : {err}")
            return
        get_dossier.clear()
        st.rerun()

    @st.dialog("Ajouter un e-mail")
    def fenetre_autre_mail(f: dict) -> None:
        with st.form("form_autre_mail", border=False):
            adr = st.text_input(f"Autre e-mail de {f['Nom']}", key=f"am_{f['Id']}_{len(cl.adresses(f))}").strip()
            st.caption("Il sera enregistré dans la fiche du client.")
            ok = st.form_submit_button("Ajouter", type="primary", icon=":material/add:", width="stretch")
        if not ok:
            return
        if not cl.email_valide(adr):
            st.error("Cette adresse e-mail semble incorrecte. Mettez une seule adresse.")
            return
        if adr.lower() in {a.lower() for a in cl.adresses(f)}:
            st.error("Cette adresse est déjà dans la fiche.")
            return
        champs = {c: f[c] for c in cl.CHAMPS_CLIENT}  # complets : un contact d'Isanet n'a pas encore sa fiche ici
        try:
            with st.spinner("Enregistrement…"):
                cl.enregistrer(registre, nom, f["Id"], {**champs, "Autres e-mails": f"{f['Autres e-mails']}\n{adr}".strip()})
        except Exception as err:  # noqa: BLE001
            st.error(f"Enregistrement impossible : {err}")
            return
        get_clients.clear()
        st.rerun()

    def choix_destinataires(f: dict, k: str) -> list[str]:
        """Adresses de la fiche qui recevront le document, toutes cochées d'office."""
        connues = cl.adresses(f)
        if len(connues) == 1:
            vers = connues
            st.markdown(f"Envoyer à **{html.escape(connues[0])}**")
        else:
            st.markdown("Envoyer à")
            vers = [a for a in connues if st.checkbox(_sans_md(a), value=True, key=f"env_a_{k}_{a.lower()}")]
        if st.button("Ajouter un e-mail", icon=":material/add:", key=f"env_plus_{k}"):
            fenetre_autre_mail(f)
        return vers

    def choix_copie(f: dict, k: str, vers: list[str]) -> str:
        """Entreprise en copie visible du mail, cochée d'office. Renvoie son adresse, ou "" sans copie."""
        if not st.checkbox("Mettre l'entreprise en copie (CC)", value=True, key=f"env_cc_{k}"):
            return ""
        g, d_ = st.columns([3, 2], vertical_alignment="bottom")
        ent = g.selectbox("Entreprise en copie", noms, index=noms.index(nom), key=f"env_cc_ent_{k}")
        adr = dc.fiche_de(fiches_d, ent)["E-mail"]
        if d_.button("Modifier son adresse" if adr else "Ajouter son adresse", icon=":material/alternate_email:",
                     width="stretch", key=f"env_cc_adr_{k}"):
            fenetre_mail_entreprise(ent, adr)
        if not cl.email_valide(adr):
            st.warning(f"L'adresse mail de {ent} " + ("semble incorrecte" if adr else "n'est pas encore enregistrée")
                       + ". Sans elle, le mail partira sans copie.")
            return ""
        if adr.lower() in {a.lower() for a in vers}:
            st.warning(f"L'adresse enregistrée pour {ent} est celle du client : aucune copie ne partira. Corrigez-la.")
            return ""
        try:
            autres = [x["Nom"] for x in get_clients(classeur, v_d)[0]
                      if not x["Supprimée"] and adr.lower() in {a.lower() for a in cl.adresses(x)}]
        except Exception:  # noqa: BLE001 - simple contrôle
            autres = []
        if autres:
            st.warning(f"{adr} est aussi l'adresse du client {autres[0]}. Vérifiez que c'est bien celle de {ent}.")
        st.caption(f"{ent} recevra une copie à {adr}. Le client verra cette adresse.")
        return adr

    @st.dialog("Envoyer ce mail ?")
    def fenetre_envoi(f: dict, objet: str, message: str, docs: list[dict], fichiers: list, copie: str,
                      vers: list[str]) -> None:
        noms_p = [d["nom"] for d in docs] + [x.name for x in fichiers]
        st.markdown(f"**À :** {html.escape(', '.join(vers))}  \n**Copie (CC) :** {html.escape(copie) or 'aucune'}  \n"
                    f"**Objet :** {html.escape(objet)}")
        st.markdown("**" + ("Document joint" if len(noms_p) == 1 else "Documents joints") + " :**")
        for n in noms_p:
            st.text(n)
        st.caption(("Chaque adresse reçoit son propre mail. " + ("La copie part avec le premier. " if copie else "")
                    if len(vers) > 1 else "") + "Un mail envoyé ne peut pas être repris.")
        c1, c2 = st.columns(2)
        if c1.button("Annuler", width="stretch", key="env_non"):
            st.rerun()
        if not c2.button("Envoyer", type="primary", icon=":material/send:", width="stretch", key="env_oui"):
            return
        ref = ss.setdefault("env_ref", cl.nouvel_id())  # gardée pour un nouvel essai : un seul mail part
        partis = ss.setdefault("env_partis", {}).setdefault(ref, [])  # déjà reçus lors d'un essai interrompu

        def noter() -> bool:
            try:
                cl.noter_envoi(registre, nom, f, ", ".join(partis), objet, noms_p, ref, copie)
            except Exception:  # noqa: BLE001 - le mail, lui, est bien parti
                return False
            get_clients.clear()
            return True
        try:
            with st.spinner("Envoi du mail…"):
                pieces = []
                for d in docs:
                    nom_l, mime_l, contenu_l = drive.lire(C.DRIVE_URL, C.DRIVE_JETON, d["id"])
                    pieces.append((nom_l or d["nom"], mime_l, contenu_l))
                pieces += [(x.name, x.type, x.getvalue()) for x in fichiers]
                for i, a in enumerate(vers):  # un mail par adresse ; une seule copie, avec le premier
                    if a not in partis:
                        courrier.envoyer(C.MAIL_URL, C.MAIL_JETON, a, objet, message, pieces, courrier.reference(ref, a),
                                         copie if i == 0 else "")
                        partis.append(a)
        except drive.ErreurDrive as err:
            st.error(f"Le mail n'est pas parti, un document n'a pas pu être lu : {err}")
            return
        except courrier.ErreurCourrier as err:
            if partis:
                noter()
                reste = [a for a in vers if a not in partis]
                st.error(f"Mail envoyé à {', '.join(partis)}, mais pas confirmé pour {', '.join(reste)}. {err} Touchez "
                         "« Envoyer » pour réessayer : ceux qui l'ont reçu ne le recevront pas deux fois.")
            else:
                st.error(str(err) + (" Regardez dans les messages envoyés de votre boîte mail avant de recommencer."
                                     if err.incertain else ""))
            return
        ss.pop("env_ref", None)
        ss.pop("env_partis", None)
        ss["env_n"] = ss.get("env_n", 0) + 1  # vide le formulaire
        suite = "" if noter() else " Il n'a pas pu être noté dans l'historique de ROTTA : ne le renvoyez pas."
        ss["mail_ok"] = f"Mail envoyé à {f['Nom']} ({', '.join(vers)})" + (f", copie à {copie}" if copie else "") + f".{suite}"  # affiché là où l'on vient d'appuyer
        st.rerun()

    def vue_envoi_client(f: dict) -> None:
        section("Envoyer un document par mail")
        if msg_m := ss.pop("mail_ok", None):
            st.success(msg_m, icon=":material/check_circle:")
        if not (C.MAIL_URL and C.MAIL_JETON):
            carte("info", "Boîte mail pas encore reliée", "Il reste à relier votre boîte mail à ROTTA pour envoyer d'ici. En "
                  "attendant, ouvrez le document dans les Archives, téléchargez-le et partagez-le avec l'app Mail.")
            return
        if not cl.adresses(f):
            carte("warning", "Adresse e-mail manquante" if not f["E-mail"] else "Adresse e-mail à corriger",
                  "Touchez « Modifier la fiche » et écrivez l'adresse du client.")
            return
        docs = []
        if C.DRIVE_URL and C.DRIVE_JETON:
            try:
                with st.spinner("Lecture des archives…"):  # jamais les documents des salariés
                    docs = [d for d in lu_vite("docs", nom).get("fichiers", [])
                            if d.get("id") and d.get("axe", "factures") != "salaries"]
            except drive.ErreurDrive as err:
                st.warning(f"{err} Vous pouvez joindre un fichier de votre appareil.")
        k_c = sheets.cle(f["Nom"])
        docs.sort(key=lambda d: str(d.get("date", "")), reverse=True)
        docs.sort(key=lambda d: k_c not in sheets.cle(d["nom"]))  # ceux au nom du client d'abord
        par_id = {d["id"]: d for d in docs}
        k = f"{f['Id']}_{ss.get('env_n', 0)}"
        choix = st.selectbox(f"Document de {nom}", list(par_id), index=None, key=f"env_doc_{k}",
                             placeholder="Choisissez la facture…",
                             format_func=lambda i: par_id[i]["nom"] if i in par_id else "Document retiré")
        fichiers = st.file_uploader("Ajouter un fichier de votre appareil", accept_multiple_files=True, key=f"env_fic_{k}",
                                    type=["pdf", "jpg", "jpeg", "png", "heic", "xlsx", "csv", "docx"])
        vers = choix_destinataires(f, k)
        objet = st.text_input("Objet", f"Facture de {f['Nom']}"[:200], key=f"env_obj_{k}", max_chars=200)
        message = st.text_area("Message", f"Bonjour,\n\nVeuillez trouver ci-joint la facture de {nom}.\n\nCordialement,\n{nom}",
                               key=f"env_msg_{k}", height=190)
        copie = choix_copie(f, k, vers)
        docs_c = [par_id[choix]] if choix in par_id else []
        if st.button("Vérifier et envoyer", type="primary", icon=":material/send:", width="stretch", key=f"env_ok_{k}",
                     disabled=not vers or not (docs_c or fichiers) or not objet.strip() or not message.strip()):
            contenu_env = (k, tuple(vers), copie, objet, message, choix, tuple((x.name, x.size) for x in fichiers or []))
            if ss.get("env_pour") != contenu_env:  # un autre mail : nouvelle référence
                ss["env_pour"] = contenu_env
                ss.pop("env_ref", None)
            fenetre_envoi(f, objet, message, docs_c, fichiers or [], copie, vers)

    # ------------------------------------------------------------------ campagnes : newsletter et prospection
    def etat_mail(frais: bool = False) -> tuple[set[str], int]:
        """(adresses désinscrites, envois encore possibles aujourd'hui), relu au bout d'une minute."""
        lu = ss.get("cp_etat")
        if frais or not lu or time.time() - lu[0] > 60:
            with st.spinner("Lecture des désinscriptions…"):
                lu = ss["cp_etat"] = (time.time(), courrier.desinscrits(C.MAIL_URL, C.MAIL_JETON))
        return lu[1]

    def champ_garde(widget, label: str, cle_: str, defaut: str = "", **k) -> str:
        """Champ dont le texte reste quand on change de page (sinon Streamlit l'oublie)."""
        if cle_ not in ss:
            ss[cle_] = ss.get(cle_ + "_copie", defaut)
        ss[cle_ + "_copie"] = widget(label, key=cle_, **k)
        return ss[cle_ + "_copie"]

    @st.dialog("Lancer cette campagne ?")
    def fenetre_campagne(b: dict, pretes: dict[str, nl.Prete], vers: list[dict], id_c: str, existe: bool) -> None:
        genre, exp, objet, origine = b["genre"], b["exp"], b["objet"].strip(), origine_de(b)
        a_garder = {"mail": origine, "texte": b["message"]}.get(b["mode"], "")  # relu par « Continuer l'envoi »
        mot = "prospect" if genre == cp.PROSPECTION else "client"
        st.markdown(f"**De la part de :** {html.escape(exp)}  \n**Objet :** {html.escape(objet)}  \n"
                    f"**À :** {pluriel(len(vers), mot)} de {html.escape(nom)}")
        st.text(", ".join(f["Nom"] for f in vers[:15]) + (f" et {len(vers) - 15} autres" if len(vers) > 15 else ""))
        st.caption("Chacun reçoit son propre mail et ne voit pas les autres adresses. Un mail envoyé ne peut pas être repris.")
        c1, c2 = st.columns(2)
        if c1.button("Annuler", width="stretch", key="cp_non"):
            st.rerun()
        if not c2.button("Envoyer", type="primary", icon=":material/send:", width="stretch", key="cp_oui"):
            return
        try:  # avant le premier mail : sinon les résultats n'auraient pas de campagne où se ranger
            cp.creer(registre, nom, id_c, genre, objet, exp, objet, existe, a_garder)
        except Exception as err:  # noqa: BLE001
            st.error(f"La campagne n'a pas pu être enregistrée, rien n'est parti : {err}")
            return
        refs = {f["Id"]: nl.reference(origine, exp, f["E-mail"]) for f in vers}
        compte = {"envoye": 0, "desinscrit": 0, "limite": 0, "erreur": 0}
        rates, arret, non_notes, traites = [], "", False, 0
        barre = st.progress(0.0, "Envoi en cours, gardez cette page ouverte…")
        lots = []
        for source in pretes:  # le bas du mail dit d'où vient l'adresse : un lot par provenance
            groupe = [f for f in vers if f.get("Origine", "") == source] if genre == cp.PROSPECTION else vers
            lots += [(pretes[source], groupe[i:i + courrier.PAR_LOT]) for i in range(0, len(groupe), courrier.PAR_LOT)]
        for prete, lot in lots:
            try:
                etats = courrier.envoyer_newsletter(C.MAIL_URL, C.MAIL_JETON, exp, objet, prete,
                                                    [(f["E-mail"], refs[f["Id"]]) for f in lot])
            except courrier.ErreurCourrier as err:
                arret = str(err)
                break
            faits = []
            for f in lot:
                etat = etats.get(refs[f["Id"]], {}).get("etat", "erreur")
                etat = etat if etat in compte else "erreur"
                compte[etat] += 1
                if etat in ("envoye", "erreur"):
                    faits.append((f, refs[f["Id"]], etat == "envoye"))
                if etat == "erreur":
                    rates.append(f["Nom"])
            if faits:
                try:
                    cp.noter(registre, nom, id_c, genre, objet, faits)
                except Exception:  # noqa: BLE001 - les mails, eux, sont bien partis
                    non_notes = True
            traites += len(lot)
            barre.progress(min(1.0, traites / len(vers)), "Envoi en cours, gardez cette page ouverte…")
            if compte["limite"]:
                break
        n = compte["envoye"]
        suite = ("ouvrez cette campagne dans « Résultats » et touchez « Continuer l'envoi »." if a_garder else
                 "reprenez le même fichier.") + " Ceux qui l'ont déjà reçue seront écartés."
        ss["cp_bilan"] = {
            "ok": f"Campagne envoyée à {pluriel(n, mot)}. Les chiffres sont dans « Résultats »." if n else "",
            "alertes": [a for a in (
                "La limite d'envoi du jour est atteinte. Demain, " + suite if compte["limite"] else "",
                f"{arret} L'envoi s'est arrêté là. Pour finir, dans les 6 heures : " + suite if arret else "",
                f"Désinscrits entre-temps, donc sans mail : {compte['desinscrit']}." if compte["desinscrit"] else "",
                "Échec pour : " + ", ".join(rates) + "." if rates else "",
                "Des envois n'ont pas pu être notés dans ROTTA. Ne renvoyez pas ce message."
                if non_notes else "") if a]}
        get_clients.clear()
        get_campagnes.clear()
        ss.pop("cp_etat", None)
        recommencer(b)
        st.rerun()

    def montrer_bilan() -> None:
        if bilan := ss.pop("cp_bilan", None):
            if bilan["ok"]:
                st.success(bilan["ok"], icon=":material/check_circle:")
            for a in bilan["alertes"]:
                st.warning(a)

    def brouillon() -> dict:
        """La campagne en préparation de cette entreprise. `v` change quand ROTTA remplit les champs à votre place."""
        b = ss.setdefault(f"cp_b_{nom}", {})
        for c, v in {"etape": 1, "genre": cp.NEWSLETTER, "mode": "", "objet": "", "fichier": "", "nom_fichier": "", "mentions": {},
                     "exp": nom, "choisis": set(), "v": 0, **mm.vide()}.items():
            b.setdefault(c, v)
        return b

    def champ_b(b: dict, c: str, widget, label: str, **k) -> str:
        """Champ relié au brouillon : son contenu reste d'une étape à l'autre."""
        k_c = f"cpb_{c}_{nom}_{b['v']}"
        ss.setdefault(k_c, b[c])
        b[c] = widget(label, key=k_c, **k)
        return b[c]

    def remplir(b: dict, **valeurs) -> None:
        b.update(valeurs)
        b["v"] += 1

    def a_l_etape(b: dict, etape: int) -> None:
        b["etape"] = etape

    def recommencer(b: dict) -> None:
        remplir(b, **mm.vide(), etape=1, mode="", objet="", fichier="", nom_fichier="", mentions={}, choisis=set())

    # « mode » : « mail » (mis en page par ROTTA), « fichier » (HTML), « texte » (campagnes d'avant la mise en page)
    def origine_de(b: dict) -> str:
        """Ce qui distingue ce message d'un autre : sert à ne pas l'envoyer deux fois à la même adresse."""
        if b["mode"] == "mail":
            return mm.garder(b)
        return b["fichier"] if b["mode"] == "fichier" else nl.depuis_texte(
            b["message"], b["exp"] if b["genre"] == cp.NEWSLETTER else "")

    def page_de(b: dict) -> str:
        if b["mode"] != "mail":
            return origine_de(b)
        try:
            images = mm.images_de(get_images_mail(classeur), b["exp"])
        except Exception as err:  # noqa: BLE001 - jamais un mail sans son logo à cause d'une panne passagère
            raise nl.ErreurNewsletter(f"Le logo et la photo n'ont pas pu être lus. Réessayez dans un instant. ({err})") from err
        return mm.composer(b, b["exp"], dc.fiche_de(fiches_d, b["exp"]), images, auj)

    @st.dialog("Logo et photo")
    def fenetre_images(exp: str) -> None:
        actuelles = mm.images_de(get_images_mail(classeur), exp)
        st.caption(f"Ils seront gardés pour tous les prochains mails de {exp}. Vous pouvez aussi choisir une newsletter HTML : ROTTA y "
                   "prend le logo et la photo.")
        genres_f = ["png", "jpg", "jpeg", "heic", "heif", "webp", "html", "htm"]
        choisis = {}
        for role in (mm.LOGO, mm.PHOTO):
            choisis[role] = st.file_uploader(role, type=genres_f, key=f"img_{role}_{sheets.cle(exp)}_{ss.get('img_n', 0)}")
            if actuelles.get(role) and not choisis[role]:
                st.image(base64.b64decode(actuelles[role].split(",", 1)[1]), width=160)
        retirer = [role for role in (mm.LOGO, mm.PHOTO) if actuelles.get(role) and not choisis[role]
                   and st.checkbox(f"Retirer {'le logo' if role == mm.LOGO else 'la photo'}", key=f"img_non_{role}_{ss.get('img_n', 0)}")]
        if not st.button("Enregistrer", type="primary", icon=":material/save:", width="stretch", key="img_ok",
                         disabled=not (retirer or any(choisis.values()))):
            return
        try:
            with st.spinner("Enregistrement…"):
                nouvelles = dict.fromkeys(retirer, "")
                for f in choisis.values():  # la newsletter d'abord : une image choisie à part passe avant
                    if f and f.name.lower().endswith((".html", ".htm")):
                        nouvelles.update(mm.depuis_page(nl.lire(f.getvalue())))
                for role, f in choisis.items():
                    if f and not f.name.lower().endswith((".html", ".htm")):
                        nouvelles[role] = mm.reduire(f.getvalue(), role)
                for role, donnees in nouvelles.items():
                    mm.enregistrer_image(registre, exp, role, donnees)
        except (mm.ErreurImage, nl.ErreurNewsletter) as err:
            st.error(str(err))
            return
        except Exception as err:  # noqa: BLE001
            st.error(f"Enregistrement impossible : {err}")
            return
        finally:
            get_images_mail.clear()
        ss["img_n"] = ss.get("img_n", 0) + 1
        st.rerun()

    def etapes(b: dict, mot: str) -> None:
        noms_e = ("Message", f"{mot.capitalize()}s", "Envoi")
        st.html('<ol class="etapes">' + "".join(
            f'<li class="{"faite" if i < b["etape"] else "ici" if i == b["etape"] else ""}"'
            f'{" aria-current=step" if i == b["etape"] else ""}><b>{i}</b>{n}</li>' for i, n in enumerate(noms_e, 1)) + "</ol>")

    def etape_idees(b: dict, camps: list[dict]) -> None:
        """Rien n'est encore écrit : ROTTA propose des sujets, ou on part de zéro ou d'un fichier."""
        prospection = b["genre"] == cp.PROSPECTION
        deja = [c["Objet"] for c in camps if c["Créée le"][:4] == str(auj.year)]
        k_i = f"cp_idees_{nom}_{b['genre']}"
        section("Les idées de ROTTA")
        propositions = ss.get(k_i) or idees.de_saison(nom, prospection, auj, deja)
        st.caption("Touchez une idée pour ouvrir le brouillon. Vous pourrez tout modifier." if not ss.get(k_i) else
                   "Brouillons rédigés par l'assistant. Relisez-les : vous pourrez tout modifier.")
        with st.container(border=True, key="carte_idees"):
            for i, p in enumerate(propositions):
                ligne_touchable(f"idee_{i}", f'<div class="quoi"><p class="fort">{html.escape(p["titre"])}</p>'
                                f'<p class="fin">{html.escape(p["pourquoi"])}</p></div><i class="fleche"></i>',
                                f"Utiliser l'idée {p['titre']}", on_click=remplir, args=(b,),
                                kwargs={**p["mail"], "mode": "mail", "objet": p["objet"], "mentions": {}})
        if C.ANTHROPIC_API_KEY:
            sujet = st.text_input("Un sujet en tête ? (facultatif)", key=f"cp_sujet_{nom}", max_chars=300,
                                  placeholder="Ex. : deux équipes libres en février pour la taille")
            if st.button("Me proposer 3 brouillons", icon=":material/auto_awesome:", width="stretch", key="cp_proposer"):
                import anthropic
                try:
                    with st.spinner("L'assistant rédige, cela peut prendre une minute…"):
                        ss[k_i] = idees.proposer(anthropic.Anthropic(api_key=C.ANTHROPIC_API_KEY), nom, prospection, sujet, auj, deja)
                except idees.ErreurIdees as err:
                    st.error(str(err))
                else:
                    st.rerun()
            st.caption("Le nom de l'entreprise, votre sujet et vos anciens objets sont envoyés à l'assistant (Anthropic). Vos contacts, "
                       "jamais.")
        section("Ou partir de votre message")
        st.button("Écrire moi-même", icon=":material/edit:", width="stretch", key="cp_ecrire", on_click=remplir, args=(b,),
                  kwargs={**mm.vide(), "mode": "mail", "message": "Bonjour,\n\n", "objet": "", "mentions": {}})
        fic = st.file_uploader("Utiliser un fichier HTML", type=["html", "htm"], key=f"cp_fichier_{nom}_{b['v']}")
        if fic:
            try:
                page_f = nl.lire(fic.getvalue())
            except nl.ErreurNewsletter as err:
                st.error(str(err))
                return
            remplir(b, mode="fichier", fichier=page_f, nom_fichier=fic.name, objet=nl.titre(page_f), mentions={})
            st.rerun()

    def preparer_mail(b: dict, liste_p: list[dict]) -> dict[str, nl.Prete]:
        """Le mail final, un par provenance des adresses. Lève ErreurNewsletter s'il reste quelque chose à compléter."""
        page_n = nl.completer(page_de(b), b["mentions"])
        sources = sorted({p["Origine"] for p in liste_p}) if b["genre"] == cp.PROSPECTION else []
        return {s: nl.preparer(page_n, b["exp"], f"Message professionnel. Votre adresse vient de : {s}." if s else "")
                for s in sources or [""]}

    def champs_mail(b: dict) -> None:
        """Les textes d'un mail mis en page, dans l'ordre où ils y apparaissent."""
        champ_b(b, "titre", st.text_input, "Grand titre", max_chars=120)
        champ_b(b, "message", st.text_area, "Message", height=200, max_chars=4000)
        with st.expander("Les trois points", icon=":material/view_column:", expanded=any("[" in b[f"p{i}t"] for i in (1, 2, 3))):
            st.caption("Laissez vide ce que vous ne voulez pas dans le mail.")
            champ_b(b, "inter", st.text_input, "Titre de la rubrique", max_chars=120)
            for i in (1, 2, 3):
                champ_b(b, f"p{i}t", st.text_input, f"Point {i}", max_chars=60)
                champ_b(b, f"p{i}x", st.text_area, f"Texte du point {i}", height=80, max_chars=300)
        champ_b(b, "fin", st.text_area, "Phrase de fin", height=80, max_chars=600)
        champ_b(b, "bouton", st.text_input, "Texte du bouton", max_chars=50, help="Il ouvre une réponse à l'adresse e-mail des "
                "coordonnées de l'entreprise. Vide : pas de bouton.")

    def etape_message(b: dict, liste_p: list[dict], mot: str) -> None:
        if b["exp"] not in noms:
            b["exp"] = nom
        # iPad et ordinateur : les textes à gauche, le mail à droite. iPhone : le mail sous les textes.
        g, d_ = st.columns([1, 1], gap="medium") if b["mode"] == "mail" else (st.container(), st.container())
        with g:
            if b["mode"] == "fichier":
                st.markdown(f"**Fichier :** {html.escape(b['nom_fichier'])}")
            champ_b(b, "exp", st.selectbox, "Envoyer au nom de", options=noms)
            champ_b(b, "objet", st.text_input, "Objet du mail", max_chars=200)
            if b["mode"] == "mail":
                champs_mail(b)
            elif b["mode"] == "texte":
                champ_b(b, "message", st.text_area, "Message", height=320, max_chars=8000)
        if b["mode"] == "mail":  # le nom de l'expéditeur est déjà en haut et en bas du mail
            dit = " ".join([b["objet"], *(b[c] for c in mm.CHAMPS)])
            if autres := [n for n in noms if n != b["exp"] and nl.parle_de(dit, n)]:
                st.warning(f"Le message cite {', '.join(autres)} alors qu'il part au nom de {b['exp']}.")
        elif not nl.parle_de(b["fichier"] if b["mode"] == "fichier" else b["message"], b["exp"]):
            st.warning(f"Le message ne cite pas {b['exp']}. Vérifiez qu'il est bien au bon nom.")
        try:
            page = page_de(b)
        except nl.ErreurNewsletter as err:
            st.error(str(err))
            return
        manque = nl.a_completer(page)
        if manque and b["mode"] != "fichier":
            g.info("Remplacez dans vos textes : " + ", ".join(manque), icon=":material/edit:")
        elif manque:
            for i, m in enumerate(manque):
                k_m = f"cpb_m{i}_{nom}_{b['v']}"
                ss.setdefault(k_m, b["mentions"].get(m, ""))
                b["mentions"][m] = st.text_input(f"À compléter : {m.strip('[]')}", key=k_m)
        with d_:
            if b["mode"] == "mail":
                st.markdown("**Votre mail**")
                if st.button("Logo et photo", icon=":material/image:", width="stretch", key="cp_images"):
                    fenetre_images(b["exp"])
                fiche_x = dc.fiche_de(fiches_d, b["exp"])
                if vides := [c.lower() for c in ("Adresse", "Téléphone", "E-mail") if not fiche_x[c]]:
                    st.caption(f"En bas du mail, il manque : {', '.join(vides)}. À remplir dans Classeur › Dossier comptable › "
                               f"Coordonnées de {b['exp']}.")
                st.iframe(nl.apercu(page), height=760)
            else:
                with st.expander("Voir le mail", icon=":material/visibility:", expanded=b["mode"] == "fichier"):
                    st.iframe(nl.apercu(nl.completer(page, b["mentions"])), height=600 if b["mode"] == "fichier" else 420)
        pret = bool(b["objet"].strip() and (b["mode"] == "fichier" or b["message"].strip()))
        try:
            preparer_mail(b, liste_p)
        except nl.ErreurNewsletter as err:
            pret = False
            if not manque:
                st.error(str(err))
        c2, c1 = st.columns([2, 1])  # sur iPhone, l'action principale vient en premier
        c1.button("Changer d'idée", icon=":material/undo:", width="stretch", key="cp_changer", on_click=recommencer, args=(b,))
        c2.button(f"Choisir les {mot}s", type="primary", icon=":material/arrow_forward:", width="stretch", key="cp_vers_2",
                  on_click=a_l_etape, args=(b, 2), disabled=not pret)

    def tri_contacts(b: dict, liste_c: list[dict], liste_p: list[dict], envois_c: list[dict],
                     non: set[str]) -> tuple[dict[str, dict], list[tuple[str, str]]]:
        """(contacts à qui on peut écrire, contacts écartés avec la raison)."""
        prospection, origine = b["genre"] == cp.PROSPECTION, origine_de(b)
        refs_faites = {e["Id"] for e in envois_c if e["État"] != cp.ECHEC}
        evites = cp.a_eviter([e for e in envois_c if C.meme_entreprise(e["Entreprise"], nom)], b["genre"])
        deja_clients = {f["E-mail"].lower() for f in liste_c if f["E-mail"]} if prospection else set()
        possibles, ecartes, vus = {}, [], set()
        for f in liste_p if prospection else liste_c:
            mail = f["E-mail"].lower()
            motif = ("pas d'adresse e-mail" if not mail else "adresse e-mail à corriger" if not cl.email_valide(f["E-mail"])
                     else "désinscrit" if mail in non else "déjà client" if mail in deja_clients
                     else "adresse fausse ou refus" if mail in evites
                     else "a déjà reçu ce message" if nl.reference(origine, b["exp"], mail) in refs_faites
                     else "même adresse qu'un autre contact" if mail in vus else "")
            if motif:
                ecartes.append((f["Nom"], motif))
            else:
                vus.add(mail)
                possibles[f["Id"]] = f
        return possibles, ecartes

    def etape_contacts(b: dict, possibles: dict[str, dict], ecartes: list[tuple[str, str]], mot: str) -> None:
        b["choisis"] &= set(possibles)
        if possibles:
            mots = st.text_input(f"Rechercher un {mot}", placeholder="Nom, ville, e-mail…", key=f"cp_cherche_{nom}")
            trouves = cl.chercher(list(possibles.values()), mots)
            ids = {f["Id"] for f in trouves}

            def cocher(tout: bool) -> None:
                b["choisis"] = b["choisis"] | ids if tout else b["choisis"] - ids
                for i in ids:
                    ss[f"cpc_{i}"] = tout

            def basculer(i: str) -> None:
                (b["choisis"].add if ss[f"cpc_{i}"] else b["choisis"].discard)(i)

            c1, c2 = st.columns(2)
            c1.button("Tout cocher", icon=":material/select_all:", width="stretch", key="cp_tout", on_click=cocher, args=(True,),
                      disabled=ids <= b["choisis"])
            c2.button("Tout décocher", icon=":material/deselect:", width="stretch", key="cp_rien", on_click=cocher, args=(False,),
                      disabled=not ids & b["choisis"])
            with st.container(border=True, key="carte_cocher"):
                for f in trouves[:100]:
                    ss[f"cpc_{f['Id']}"] = f["Id"] in b["choisis"]
                    st.checkbox(f"**{_sans_md(f['Nom'])}**  \n{_sans_md(f['E-mail'])}", key=f"cpc_{f['Id']}", on_change=basculer,
                                args=(f["Id"],), width="stretch")
            if len(trouves) > 100:
                st.caption(f"100 affichés sur {len(trouves)}. Précisez la recherche pour voir les autres.")
        else:
            st.info(f"Aucun {mot} à qui envoyer ce message."
                    + (" Ajoutez-les dans « Prospects »." if mot == "prospect" else ""), icon=":material/contacts:")
        if ecartes:
            with st.expander(f"Non proposés ({len(ecartes)})", icon=":material/person_off:"):
                for n_, motif in ecartes[:100]:
                    st.text(f"{n_} : {motif}")
        n = len(b["choisis"])
        c2, c1 = st.columns([2, 1])  # sur iPhone, l'action principale vient en premier
        c1.button("Message", icon=":material/arrow_back:", width="stretch", key="cp_vers_1", on_click=a_l_etape, args=(b, 1))
        c2.button(f"Continuer avec {pluriel(n, mot)}" if n else f"Cochez au moins un {mot}", type="primary",
                  icon=":material/arrow_forward:", width="stretch", key="cp_vers_3", on_click=a_l_etape, args=(b, 3), disabled=not n)

    def etape_envoi(b: dict, possibles: dict[str, dict], camps: list[dict], liste_p: list[dict], reste: int, mot: str) -> None:
        vers = [possibles[i] for i in possibles if i in b["choisis"]]
        try:
            pretes = preparer_mail(b, liste_p)
        except nl.ErreurNewsletter as err:
            st.error(str(err))
            pretes = {}
        infos = {"De la part de": b["exp"], "Objet": b["objet"], pluriel(len(vers), mot).capitalize():
                 ", ".join(f["Nom"] for f in vers[:12]) + (f" et {len(vers) - 12} autres" if len(vers) > 12 else "")}
        st.html('<div class="contact"><dl>' + "".join(f"<div><dt>{html.escape(k)}</dt><dd>{html.escape(v)}</dd></div>"
                                                      for k, v in infos.items()) + "</dl></div>")
        if b["exp"] != nom:
            st.caption(f"Ce sont des {mot}s de {nom}. Ils doivent savoir pourquoi {b['exp']} leur écrit.")
        section("L'essayer sur vous")
        moi = champ_garde(st.text_input, "Votre adresse e-mail", "cp_moi").strip()
        if st.button("M'envoyer un essai", icon=":material/outgoing_mail:", width="stretch", key="cp_essai",
                     disabled=not moi or not pretes):
            if not cl.email_valide(moi):
                st.error("Cette adresse e-mail semble incorrecte.")
            else:
                ref_e = cl.nouvel_id()
                try:
                    with st.spinner("Envoi de l'essai…"):
                        etat = courrier.envoyer_newsletter(C.MAIL_URL, C.MAIL_JETON, b["exp"], f"[Essai] {b['objet']}",
                                                           next(iter(pretes.values())), [(moi, ref_e)]).get(ref_e, {}).get("etat")
                except courrier.ErreurCourrier as err:
                    st.error(str(err))
                else:
                    ss.pop("cp_etat", None)
                    if etat == "envoye":
                        st.success(f"Essai envoyé à {moi}. Regardez-le sur votre téléphone avant de continuer.")
                    else:
                        st.error({"desinscrit": "Cette adresse est désinscrite.",
                                  "limite": "La limite d'envoi du jour est atteinte."}.get(etat, "L'essai n'est pas parti."))
        section(f"Envoyer aux {mot}s")
        if len(vers) > reste:
            st.warning(f"Votre boîte mail peut encore envoyer {pluriel(reste, 'mail')} aujourd'hui : les autres seront à envoyer demain, "
                       "depuis « Résultats »." if reste else "La limite d'envoi du jour est atteinte, revenez demain.")
        id_c = cp.identifiant(nom, b["genre"], origine_de(b), b["exp"])
        c2, c1 = st.columns([2, 1])  # sur iPhone, l'action principale vient en premier
        c1.button(f"{mot.capitalize()}s", icon=":material/arrow_back:", width="stretch", key="cp_retour_2", on_click=a_l_etape, args=(b, 2))
        if c2.button(f"Envoyer à {pluriel(len(vers), mot)}", type="primary", icon=":material/send:", width="stretch", key="cp_ok",
                     disabled=not vers or not pretes or not reste):
            fenetre_campagne(b, pretes, vers, id_c, any(c["Id"] == id_c for c in camps))

    def vue_nouvelle_campagne(liste_c: list[dict], liste_p: list[dict], envois_c: list[dict], camps: list[dict]) -> None:
        b = brouillon()
        montrer_bilan()
        prospection = b["genre"] == cp.PROSPECTION
        mot = "prospect" if prospection else "client"
        etapes(b, mot)
        if not b["mode"]:
            choix_g = st.segmented_control(
                "Pour qui ?", [cp.NEWSLETTER, cp.PROSPECTION], default=b["genre"], key=f"cp_genre_{nom}_{b['v']}", required=True,
                width="stretch", format_func={cp.NEWSLETTER: "Mes clients", cp.PROSPECTION: "Des prospects"}.get)
            if choix_g != b["genre"]:
                b["genre"] = choix_g
                st.rerun()
            if prospection:
                st.caption("Écrivez seulement à des professionnels, pour un service utile à leur métier. ROTTA ajoute en bas du mail "
                           "d'où vient leur adresse et un lien pour refuser.")
            etape_idees(b, camps)
            return
        if b["etape"] == 1:
            etape_message(b, liste_p, mot)
            return
        if not (C.MAIL_URL and C.MAIL_JETON):
            non, reste = set(), 0
        else:
            try:
                non, reste = etat_mail()
            except courrier.ErreurCourrier as err:
                st.error(f"La liste des désinscrits n'a pas pu être lue, donc rien ne peut partir. {err}")
                st.button("Message", icon=":material/arrow_back:", key="cp_vers_1", on_click=a_l_etape, args=(b, 1))
                return
        possibles, ecartes = tri_contacts(b, liste_c, liste_p, envois_c, non)
        if b["etape"] == 2:
            etape_contacts(b, possibles, ecartes, mot)
        elif not (C.MAIL_URL and C.MAIL_JETON):
            carte("info", "Boîte mail pas encore reliée", "Le message est prêt. Il reste à relier votre boîte mail à ROTTA pour "
                  "l'envoyer.")
            st.button(f"{mot.capitalize()}s", icon=":material/arrow_back:", key="cp_retour_2", on_click=a_l_etape, args=(b, 2))
        else:
            etape_envoi(b, possibles, camps, liste_p, reste, mot)

    def vue_resultats(envois_c: list[dict], camps: list[dict]) -> None:
        if not camps:
            st.info("Aucune campagne envoyée pour l'instant.", icon=":material/bar_chart:")
            return
        non = None
        if C.MAIL_URL and C.MAIL_JETON:
            try:
                non = etat_mail()[0]
            except courrier.ErreurCourrier as err:
                st.warning(f"Les désinscriptions n'ont pas pu être lues. {err}")
        ouverte = next((c for c in camps if ss.get("cp_ouverte") == c["Id"]), None)
        if not ouverte:
            with st.container(border=True, key="carte_campagnes"):
                for i, c in enumerate(camps[:60]):
                    r = cp.resultats(envois_c, c["Id"], non)
                    detail = " · ".join((c["Type"], _jour_fr(c["Créée le"]), pluriel(r["envoyes"], "envoyé"),
                                         pluriel(r["reponses"], "réponse")))
                    ligne_touchable(f"campagne_{i}", f'<div class="quoi"><p class="fort">{html.escape(c["Nom"])}</p>'
                                    f'<p class="fin">{html.escape(detail)}</p></div><i class="fleche"></i>',
                                    f"Ouvrir les résultats de {c['Nom']}", on_click=ss.update, kwargs={"cp_ouverte": c["Id"]})
            return
        if st.button("Toutes les campagnes", icon=":material/arrow_back:", key="cp_retour"):
            ss.pop("cp_ouverte", None)
            st.rerun()
        r = cp.resultats(envois_c, ouverte["Id"], non)
        section(ouverte["Nom"])
        st.caption(f"{ouverte['Type']} au nom de {ouverte['Expéditeur']}, {_jour_fr(ouverte['Créée le'])}. Objet : {ouverte['Objet']}")
        c1, c2, c3 = st.columns(3)
        c1.metric("Envoyés", r["envoyes"])
        c2.metric("Réponses", r["reponses"])
        c3.metric("Taux de réponse", cp.pourcent(r["reponses"], r["envoyes"]))
        c1, c2, c3 = st.columns(3)
        c1.metric("Intéressés", r["interesses"])
        c2.metric("Désinscrits", "–" if r["desinscrits"] is None else r["desinscrits"],
                  help="Destinataires de cette campagne qui sont désinscrits aujourd'hui.")
        c3.metric("Échecs et adresses fausses", r["echecs"] + r["mauvaises"])
        st.caption("Les réponses arrivent dans votre boîte mail, que ROTTA ne lit pas : notez-les ici. Les ouvertures ne sont pas "
                   "suivies : la CNIL demande en principe l'accord de chaque destinataire.")

        if ouverte["Message"] and st.button("Continuer l'envoi", icon=":material/forward_to_inbox:", width="stretch",
                                            key="cp_continuer", help="Envoyer ce même message à d'autres contacts."):
            textes = mm.relire(ouverte["Message"])
            remplir(brouillon(), **({**mm.vide(), "message": ouverte["Message"]} if textes is None else textes),
                    etape=2, genre=ouverte["Type"], mode="texte" if textes is None else "mail", objet=ouverte["Objet"],
                    exp=ouverte["Expéditeur"], mentions={}, choisis=set())
            ss["clients_vers"] = "nouvelle"
            st.rerun()

        section("Noter une réponse")
        partis = {e["Id"]: e for e in r["lignes"] if e["État"] != cp.ECHEC}
        if msg_s := ss.pop("cp_note", None):
            st.success(msg_s, icon=":material/check_circle:")
        qui = st.selectbox("Qui ?", list(partis), index=None, key=f"cp_qui_{ouverte['Id']}", placeholder="Choisissez…",
                           format_func=lambda i: f"{partis[i]['Client']} ({partis[i]['E-mail']})" if i in partis else "")
        if qui in partis:
            avant = partis[qui]["Suivi"]
            quoi = st.pills("Résultat", cp.SUIVIS, default=avant if avant in cp.SUIVIS else None, key=f"cp_quoi_{qui}")
            if st.button("Enregistrer", type="primary", icon=":material/save:", width="stretch", key="cp_noter",
                         disabled=(quoi or "") == avant):
                try:
                    cp.noter_suivi(registre, qui, quoi or "")
                except Exception as err:  # noqa: BLE001
                    st.error(f"Enregistrement impossible : {err}")
                else:
                    get_clients.clear()
                    ss["cp_note"] = f"{partis[qui]['Client']} : {quoi or 'résultat retiré'}."
                    st.rerun()

        section("Détail")
        st.dataframe(pd.DataFrame([{
            "Contact": e["Client"], "E-mail": e["E-mail"], "État": e["État"] or "Envoyé",
            "Résultat": e["Suivi"] or ("Désinscrit" if non and e["E-mail"].lower() in non else ""), "Date": e["Envoyé le"]}
            for e in sorted(r["lignes"], key=lambda e: e["Client"].casefold())]), hide_index=True, width="stretch")

    @st.dialog("Ajouter des prospects")
    def fenetre_prospects(liste_c: list[dict], liste_p: list[dict]) -> None:
        connus = {f["E-mail"].lower() for f in [*liste_c, *liste_p] if f["E-mail"]}
        mode = st.segmented_control("Comment ?", ["un", "fichier"], default="un", required=True, key="pr_mode", width="stretch",
                                    format_func={"un": "Un par un", "fichier": "Fichier Excel ou CSV"}.get)
        nouveaux: list[dict] = []
        if mode == "un":
            v = {"Nom": st.text_input("Entreprise", key="pr_nom").strip(), "E-mail": st.text_input("E-mail", key="pr_mail").strip(),
                 "Contact": st.text_input("Personne à contacter", key="pr_contact").strip(),
                 "Téléphone": st.text_input("Téléphone", key="pr_tel").strip()}
            if v["E-mail"] and not cl.email_valide(v["E-mail"]):
                st.error("Cette adresse e-mail semble incorrecte.")
            elif v["E-mail"].lower() in connus:
                st.error("Cette adresse est déjà dans vos clients ou vos prospects.")
            elif v["Nom"] and v["E-mail"]:
                nouveaux = [v]
        else:
            st.caption("La première ligne donne les titres des colonnes. « E-mail » est obligatoire ; « Entreprise », « Contact », "
                       "« Téléphone » et « Adresse » sont reconnus.")
            fic = st.file_uploader("Votre fichier", type=["xlsx", "csv"], key="pr_fichier")
            if fic:
                try:
                    nouveaux, ecartes = cp.lire_fichier(fic.name, fic.getvalue(), connus)
                except cp.ErreurImport as err:
                    st.error(str(err))
                else:
                    motifs = ", ".join(f"{n_} {t_}" for t_, n_ in ecartes.items() if n_)
                    st.info(f"{pluriel(len(nouveaux), 'prospect')} à ajouter." + (f" Lignes écartées : {motifs}." if motifs else ""))
                    if nouveaux:
                        st.dataframe(pd.DataFrame(nouveaux[:5]), hide_index=True, width="stretch")
        source = st.text_input("D'où viennent ces adresses ?", key="pr_origine", max_chars=120,
                               placeholder="Le site internet de votre entreprise",
                               help="Obligatoire : vos prospects ont le droit de le savoir. ROTTA l'écrit en bas du mail.").strip()
        if st.button("Ajouter", type="primary", icon=":material/person_add:", width="stretch", key="pr_ok",
                     disabled=not nouveaux or not source):
            try:
                with st.spinner("Enregistrement…"):
                    cl.ajouter_prospects(registre, nom, nouveaux, source.rstrip("."))
            except Exception as err:  # noqa: BLE001
                st.error(f"Enregistrement impossible : {err}")
            else:
                for c_ in ("pr_nom", "pr_mail", "pr_contact", "pr_tel", "pr_fichier"):
                    ss.pop(c_, None)
                clients_modifies(f"{pluriel(len(nouveaux), 'prospect')} ajouté{'s' if len(nouveaux) > 1 else ''}.")

    @st.dialog("Prospect")
    def fenetre_prospect(f: dict) -> None:
        st.markdown(f"**{html.escape(f['Nom'])}**")
        for c in ("Contact", "E-mail", "Téléphone", "Adresse"):
            if f[c]:
                st.text(f"{c} : {f[c]}")
        st.caption(f"Adresse trouvée : {f['Origine']}")
        gagne = st.button("Devenu client", type="primary", icon=":material/handshake:", width="stretch", key="pr_client")
        retire = st.button("Supprimer ce prospect", icon=":material/delete:", width="stretch", key="pr_sup")
        if not (gagne or retire):
            return
        try:
            if gagne:
                cl.enregistrer(registre, nom, f["Id"], {"Type": ""})
            else:
                cl.supprimer(registre, nom, f)
        except Exception as err:  # noqa: BLE001
            st.error(f"Enregistrement impossible : {err}")
        else:
            clients_modifies(f"{f['Nom']} est maintenant dans les clients de {nom}." if gagne else f"{f['Nom']} supprimé.")

    def vue_prospects(liste_c: list[dict], liste_p: list[dict]) -> None:
        if st.button("Ajouter des prospects", type="primary", icon=":material/person_add:", width="stretch", key="pr_ajouter"):
            fenetre_prospects(liste_c, liste_p)
        if not liste_p:
            st.info(f"Aucun prospect pour {nom}.", icon=":material/person_search:")
            return
        mots = st.text_input("Rechercher un prospect", placeholder="Nom, ville, e-mail…", key=f"pr_cherche_{nom}")
        trouves = cl.chercher(liste_p, mots)
        st.caption(pluriel(len(trouves), "prospect") + (". Précisez la recherche pour voir les autres." if len(trouves) > 60 else ""))
        with st.container(border=True, key="carte_prospects"):
            for i, x in enumerate(trouves[:60]):
                detail = " · ".join(t_ for t_ in (x["E-mail"], x["Téléphone"]) if t_)
                ligne_touchable(f"prospect_{i}", f'<div class="quoi"><p class="fort">{html.escape(x["Nom"])}</p>'
                                f'<p class="fin">{html.escape(detail)}</p></div><i class="fleche"></i>', f"Ouvrir {x['Nom']}",
                                on_click=ss.update, kwargs={"pr_ouvert": x["Id"]})
        ouvert = ss.pop("pr_ouvert", None)
        if choisi := next((p for p in liste_p if p["Id"] == ouvert), None):
            fenetre_prospect(choisi)

    def vue_campagnes(vue: str) -> None:
        try:
            toutes_c, envois_c = get_clients(classeur, v_d)
            camps = cp.de(get_campagnes(classeur, v_d), nom)
        except Exception as err:  # noqa: BLE001
            st.error(f"Lecture des campagnes impossible : {err}")
            return
        liste_c = cl.de(toutes_c, nom, fiches_e, isa.contacts(ventes_e))
        liste_p = cl.prospects_de(toutes_c, nom)
        if vue == "resultats":
            vue_resultats(envois_c, camps)
        elif vue == "prospects":
            vue_prospects(liste_c, liste_p)
        else:
            vue_nouvelle_campagne(liste_c, liste_p, envois_c, camps)
        if vue != "nouvelle" and C.MAIL_URL and C.MAIL_JETON:
            with st.expander("Désinscrire quelqu'un qui vous l'a demandé", icon=":material/unsubscribe:"):
                adr = st.text_input("Son adresse e-mail", key="cp_adr_non").strip()
                if st.button("Désinscrire", key="cp_desinscrire", width="stretch", disabled=not adr):
                    if not cl.email_valide(adr):
                        st.error("Cette adresse e-mail semble incorrecte.")
                    else:
                        try:
                            courrier.desinscrire(C.MAIL_URL, C.MAIL_JETON, adr)
                        except courrier.ErreurCourrier as err:
                            st.error(str(err))
                        else:
                            ss.pop("cp_etat", None)
                            clients_modifies(f"{adr} ne recevra plus de campagne.")

    def vue_clients() -> None:
        try:
            toutes_c, envois_c = get_clients(classeur, v_d)
        except Exception as err:  # noqa: BLE001
            st.error(f"Lecture des clients impossible : {err}")
            return
        liste = cl.de(toutes_c, nom, fiches_e, isa.contacts(ventes_e))
        ouvert = ss.get("client_ouvert")
        f = next((x for x in liste if ouvert == (nom, x["Id"])), None)
        if f:
            if st.button(f"Tous les clients de {nom}", icon=":material/arrow_back:", key="cl_retour"):
                ss.pop("client_ouvert", None)
                st.rerun()
            lignes = "".join(f"<div><dt>{html.escape(c)}</dt><dd>{html.escape(f[c]).replace(chr(10), '<br>')}</dd></div>"
                             for c in cl.CHAMPS_CLIENT[1:] if f[c])
            st.html(f'<div class="contact"><h3>{html.escape(f["Nom"])}</h3><dl>{lignes}</dl></div>')
            if f["Isanet"]:
                st.caption("Coordonnées venues d'Isanet. Si vous les modifiez ici, ROTTA garde votre version.")
            c1, c2 = st.columns([2, 1])
            if c1.button("Modifier la fiche", icon=":material/edit:", width="stretch", key="cl_modifier"):
                fenetre_client(f, liste)
            if c2.button("Supprimer", icon=":material/delete:", width="stretch", key="cl_supprimer"):
                fenetre_suppr_client(f)
            if doute := dc.siret_douteux(f["SIRET"]):
                st.warning(f"{doute} Vérifiez-le sur un document officiel.")
            vue_envoi_client(f)
            if faits := cl.envois_de(envois_c, nom, f["Id"]):
                section("Déjà envoyé")
                st.dataframe(pd.DataFrame([{"Envoyé le": e["Envoyé le"], "Documents": e["Documents"].replace("\n", ", "),
                                            "À": e["E-mail"], "Copie à": e["Copie à"], "Objet": e["Objet"]} for e in faits]),
                             hide_index=True, width="stretch", column_config={
                                 "Envoyé le": st.column_config.DatetimeColumn(format="DD/MM/YYYY HH:mm")})
            return
        if liste and st.button("Envoyer une newsletter", icon=":material/campaign:", width="stretch", key="nl_ouvrir"):
            ss["clients_vers"] = "nouvelle"
            st.rerun()
        if st.button("Ajouter un client", type="primary", icon=":material/person_add:", width="stretch", key="cl_ajouter"):
            fenetre_client(None, liste)
        if not liste:
            st.info(f"Aucun client de {nom} pour l'instant.", icon=":material/contacts:")
            return
        mots = st.text_input("Rechercher un client", placeholder="Nom, ville, e-mail…", key=f"cl_cherche_{nom}")
        trouves = cl.chercher(liste, mots)
        st.caption(pluriel(len(trouves), "client") + (". Précisez la recherche pour voir les autres." if len(trouves) > 60 else ""))
        with st.container(border=True, key="carte_clients"):
            for i, x in enumerate(trouves[:60]):
                detail = " · ".join(t_ for t_ in (x["E-mail"], x["Téléphone"]) if t_) or "Ni e-mail ni téléphone"
                ligne_touchable(f"client_{i}", f'<div class="quoi"><p class="fort">{html.escape(x["Nom"])}</p>'
                                f'<p class="fin">{html.escape(detail)}</p></div><i class="fleche"></i>',
                                f"Ouvrir la fiche de {x['Nom']}", on_click=ss.update,
                                kwargs={"client_ouvert": (nom, x["Id"])})

    def vue_tva_achats(toutes_f: list[tuple[dict, dict]]) -> None:
        """TVA récupérable d'après les factures d'achat des Archives : calcul, lecture automatique, choix par facture."""
        def annee_de(d, f):
            p = dc.periode(d, f)
            return p[0] if p else None
        annees_f = sorted({a for d, f in toutes_f if (a := annee_de(d, f))}, reverse=True) or [date.today().year]
        ss.setdefault(f"tva_annee_{nom}", annees_f[0])
        if ss[f"tva_annee_{nom}"] not in annees_f:
            ss[f"tva_annee_{nom}"] = annees_f[0]
        an_f = st.segmented_control("Année", annees_f, key=f"tva_annee_{nom}", required=True)
        achats_f = [(d, f) for d, f in toutes_f if f["Sens"] == "Achat" and annee_de(d, f) == an_f]
        r_t = dc.tva_achats([(f, genre_doc(d)) for d, f in achats_f])
        c = st.columns(3)
        c[0].metric("TVA récupérable estimée", euros(r_t["retenue"]))
        c[1].metric("À confirmer", euros(r_t["confirmer"]), help="Carburant, véhicules, logement, tickets, doublons : la règle "
                                                                 "dépend du cas. Pas compté dans l'estimation.")
        c[2].metric("Achats sans TVA connue", f"{r_t['sans']} / {len(achats_f)}")
        if not achats_f:
            st.info(f"Aucune facture d'achat de {nom} dans les Archives pour {an_f}.", icon=":material/receipt_long:")
            return

        # --- lecture automatique
        lues = ss.setdefault("tva_lue", {})  # identifiant du document -> montants lus, en attente de validation
        a_lire = [(d, f) for d, f in achats_f if f["TVA"] is None and d["id"] not in lues]
        section("Lire la TVA dans les factures")
        if not lec.ocr_disponible():
            st.warning("La lecture des photos n'est pas encore installée sur le serveur : seuls les PDF avec du texte seront "
                       "lus. Dans Streamlit, faites « Reboot app » une fois.")
        lot = a_lire[:8]
        if a_lire:
            st.caption("ROTTA ouvre chaque document et y cherche HT, TVA et TTC. Tout se passe dans l'application : rien n'est "
                       "envoyé à une IA. Vous vérifiez avant d'enregistrer.")
            if st.button(f"Lire {pluriel(len(lot), 'facture')}" + (f" sur {len(a_lire)}" if len(a_lire) > len(lot) else ""),
                         type="primary", icon=":material/document_scanner:", width="stretch", key="tva_lire"):
                barre = st.progress(0.0, "Lecture en cours…")

                def lire_un(d, f):
                    try:
                        return lec.lire(drive.lire(C.DRIVE_URL, C.DRIVE_JETON, d["id"])[2], f["TTC"])
                    except drive.ErreurDrive as err:
                        return {"HT": None, "TVA": None, "TTC": f["TTC"], "etat": lec.NON_LU, "detail": str(err)}
                with ThreadPoolExecutor(2) as pool:
                    futurs = {pool.submit(lire_un, d, f): d["id"] for d, f in lot}
                    for n_, fut in enumerate(as_completed(futurs), start=1):
                        try:
                            lues[futurs[fut]] = fut.result()
                        except Exception:  # noqa: BLE001 - un document illisible n'arrête pas les autres
                            lues[futurs[fut]] = {"HT": None, "TVA": None, "TTC": None, "etat": lec.NON_LU,
                                                 "detail": "Document illisible."}
                        barre.progress(n_ / len(lot), f"{n_} sur {len(lot)}")
                st.rerun()
        elif r_t["sans"] == 0:
            st.caption("La TVA de toutes ces factures est connue.")

        attente = [(d, f, lues[d["id"]]) for d, f in achats_f if f["TVA"] is None and d["id"] in lues]
        if attente:
            attente.sort(key=lambda x: ([lec.A_VERIFIER, lec.SUR, lec.RELEVE, lec.NON_LU].index(x[2]["etat"]), x[1]["Tiers"].casefold()))
            nb_e = {e: sum(1 for x in attente if x[2]["etat"] == e) for e in (lec.SUR, lec.A_VERIFIER, lec.RELEVE, lec.NON_LU)}
            st.markdown(f"**À valider : {len(attente)}** · " + " · ".join(f"{n_} {e}" for e, n_ in nb_e.items() if n_))
            st.caption("Seules les lignes cochées sont enregistrées. Celles à vérifier ne sont pas cochées : ouvrez le document, "
                       "corrigez si besoin (deux touchers sur la case), puis cochez « Garder ». « Sans TVA » sert aux documents "
                       "sans TVA à récupérer, comme un relevé de banque : ils ne seront plus proposés.")
            tab_v = pd.DataFrame([{
                "Garder": l["etat"] == lec.SUR, "Sans TVA": l["etat"] == lec.RELEVE, "Tiers": f["Tiers"], "TVA": l["TVA"],
                "TTC": l["TTC"] if l["TTC"] is not None else f["TTC"], "HT": l["HT"], "Lecture": l["etat"],
                "Voir": f["Url"] or None, "Date": f["Date"],
                "Détail": (f"{l['nature']} · " if l.get("nature") else "") + l["detail"]} for d, f, l in attente])
            tab_v["Date"] = pd.to_datetime(tab_v["Date"])
            for m_ in dc.MONTANTS:
                tab_v[m_] = pd.to_numeric(tab_v[m_], errors="coerce").astype(float)
            ed_v = st.data_editor(
                tab_v, hide_index=True, num_rows="fixed", width="stretch", disabled=["Lecture", "Voir", "Détail"],
                key=f"tva_val_{ss.setdefault('tva_val_n', 0)}_" + hashlib.sha1("|".join(d["id"] for d, *_ in attente).encode()).hexdigest()[:12],
                column_config={
                    "Garder": st.column_config.CheckboxColumn("Garder", width=105),
                    "Sans TVA": st.column_config.CheckboxColumn("Sans TVA", width=120),
                    "Tiers": st.column_config.TextColumn("Fournisseur"),
                    **{m_: st.column_config.NumberColumn(m_, format="%.2f €", step=0.01) for m_ in dc.MONTANTS},
                    "Voir": st.column_config.LinkColumn("Voir", display_text="Ouvrir", width="small"),
                    "Date": st.column_config.DateColumn("Date", format="DD/MM/YYYY")})
            gardees, refus = [], []
            for i, (d, f, l) in enumerate(attente):
                r_ = ed_v.iloc[i]
                if l.get("nature") and l["nature"].casefold() not in f["Notes"].casefold():
                    f = {**f, "Notes": f"{l['nature']} · {f['Notes']}".strip(" ·")}  # sert à « À confirmer »
                if bool(r_["Sans TVA"]):
                    total_ = dc.nombre(r_["TTC"])
                    gardees.append({**f, "Tiers": dc.texte(r_["Tiers"]), "Date": dc.en_date(r_["Date"]), "HT": total_, "TVA": 0.0,
                                    "TTC": total_})
                    continue
                if not bool(r_["Garder"]):
                    continue
                neuf = dc.completer({**f, "Tiers": dc.texte(r_["Tiers"]), "Date": dc.en_date(r_["Date"]),
                                     **{m_: dc.nombre(r_[m_]) for m_ in dc.MONTANTS}})
                (refus if neuf["TVA"] is None or dc.ecart(neuf) else gardees).append(neuf)
            corrigees = []
            for f in refus:
                qui = f["Tiers"] or f["Document"]
                if juste := lec.corriger(*(f[m_] for m_ in dc.MONTANTS)):
                    corrigees.append({**f, **dict(zip(dc.MONTANTS, juste[:3]))})
                    faux = next(m_ for m_, x in zip(dc.MONTANTS, juste) if abs(x - f[m_]) > 0.021)
                    bon = euros(corrigees[-1][faux])
                    st.warning(f"**{html.escape(qui)}** : {faux} {euros(f[faux])} ne va pas avec les deux autres montants. Avec "
                               f"un taux de {juste[3]:g} %, ce serait **{bon}**. Un chiffre est peut-être effacé sur le "
                               "document.".replace(".5 %", ",5 %"), icon=":material/calculate:")
                elif f["TVA"] is None:
                    st.warning(f"**{html.escape(qui)}** : écrivez la TVA, ou cochez « Sans TVA ».")
                else:
                    st.warning(f"**{html.escape(qui)}** : HT {euros(f['HT'])} + TVA {euros(f['TVA'])} = "
                               f"{euros(f['HT'] + f['TVA'])}, et non {euros(f['TTC'])}. Vérifiez les trois montants.")
            if corrigees:
                corrige_ok = st.checkbox(f"Oui, corriger {pluriel(len(corrigees), 'montant')} comme proposé ci-dessus",
                                         key="tva_corriger_" + "_".join(f["Id"][-6:] for f in corrigees))
                if corrige_ok:
                    gardees += corrigees
            b1, b2 = st.columns([3, 2])
            if b1.button(f"Enregistrer {pluriel(len(gardees), 'facture')}", type="primary", icon=":material/save:",
                         width="stretch", disabled=not gardees, key="tva_enr"):
                try:
                    with st.spinner("Enregistrement…"):
                        registre.enregistrer_factures([dc.ligne_a_enregistrer(nom, f) for f in gardees])
                except Exception as err:  # noqa: BLE001
                    st.error(f"Enregistrement impossible : {err}")
                else:
                    for f in gardees:
                        lues.pop(f["Id"], None)
                    relire_dossier()
                    ss["dossier_ok"] = f"TVA enregistrée pour {pluriel(len(gardees), 'facture')}."
                    st.rerun()
            if b2.button("Relire ces documents", icon=":material/refresh:", width="stretch", key="tva_relire"):
                for d, *_ in attente:
                    lues.pop(d["id"], None)
                ss["tva_val_n"] += 1
                st.rerun()

        # --- résultat
        if r_t["lignes"]:
            section(f"TVA récupérable estimée · {an_f}")
            st.dataframe(pd.DataFrame([{
                "Période": bu.libelle((an_f, m_)), "TVA récupérable": r_t["par_mois"][(an_f, m_)],
                "À confirmer": round(sum(l["TVA"] for l in r_t["lignes"] if l["Raison"] and l["Date"]
                                         and l["Date"].month == m_), 2)}
                for m_ in range(1, 13) if (an_f, m_) in r_t["par_mois"]]), hide_index=True, width="stretch",
                column_config={x: st.column_config.NumberColumn(x, format="euro") for x in ("TVA récupérable", "À confirmer")})
            if sans_date := sum(1 for l in r_t["lignes"] if not l["Date"]):
                st.caption(f"{pluriel(sans_date, 'facture')} sans date : comptée(s) dans le total, pas dans un mois.")
            with st.expander(f"Choisir facture par facture ({len(r_t['lignes'])})", icon=":material/rule:",
                             expanded=bool(r_t["confirmer"])):
                st.caption("Oui : toute la TVA. 80 % : en partie. Non : rien. Vide : ROTTA la compte, sauf s'il y a une raison "
                           "de vérifier. Remplissez d'après la réponse du cabinet.")
                lignes_c = sorted(r_t["lignes"], key=lambda l: (not l["Raison"], l["Tiers"].casefold()))
                tab_c = pd.DataFrame([{"Fournisseur": l["Tiers"], "TVA": l["TVA"], "Récupérable": l["TVA récupérable"] or None,
                                       "À vérifier": l["Raison"], "Date": l["Date"], "Voir": l["Url"] or None} for l in lignes_c])
                tab_c["Date"] = pd.to_datetime(tab_c["Date"])
                ed_c = st.data_editor(
                    tab_c, hide_index=True, num_rows="fixed", width="stretch",
                    key=f"tva_choix_{nom}_{an_f}_{v_d}", disabled=["Fournisseur", "TVA", "À vérifier", "Date", "Voir"],
                    column_config={
                        "TVA": st.column_config.NumberColumn("TVA", format="%.2f €"),
                        "Récupérable": st.column_config.SelectboxColumn("Récupérable", options=list(dc.RECUPERABLE)),
                        "Date": st.column_config.DateColumn("Date", format="DD/MM/YYYY"),
                        "Voir": st.column_config.LinkColumn("Voir", display_text="Ouvrir", width="small")})
                changes = [{**l, "TVA récupérable": x} for l, x in zip(lignes_c, map(dc.texte, ed_c["Récupérable"]))
                           if x != l["TVA récupérable"]]
                if st.button(f"Enregistrer {pluriel(len(changes), 'choix').replace('choixs', 'choix')}", type="primary",
                             icon=":material/save:", width="stretch", disabled=not changes, key="tva_choix_enr"):
                    try:
                        with st.spinner("Enregistrement…"):
                            registre.enregistrer_factures([dc.ligne_a_enregistrer(nom, l) for l in changes])
                    except Exception as err:  # noqa: BLE001
                        st.error(f"Enregistrement impossible : {err}")
                    else:
                        relire_dossier()
                        ss["dossier_ok"] = "Choix enregistrés."
                        st.rerun()
        carte("info", "Estimation, pas une déclaration",
              "Le mois est celui de la date de la facture. Pour des services, la TVA se récupère en principe quand la facture est "
              "payée. Le cabinet confirme ce qui est récupérable et pour quel mois.")

    if partie == "fiche" and any(fiche_d[c] for c in cl.DEPUIS_FICHE):
        if st.button(f"Ce sont les coordonnées d'un client de {nom} ? Les déplacer", icon=":material/move_item:",
                     key="fiche_vers_client", width="stretch"):
            fenetre_reprendre_fiche()

    if partie == "fiche":
        remplis = sum(1 for c in dc.CHAMPS_UTILES if fiche_d[c])
        st.caption(f"Tout est facultatif : laissez vide ce que vous ne connaissez pas encore, vous le compléterez plus "
                   f"tard. {remplis} information(s) principale(s) sur {len(dc.CHAMPS_UTILES)} renseignée(s).")
        with st.form(f"fiche_{nom}_{v_d}"):
            def champ(col, c: str, **kw) -> str:
                return col.text_input(c, fiche_d[c], key=f"fi_{c}_{nom}_{v_d}", **kw)

            saisie_f: dict[str, str] = {}
            section("Entreprise")
            g, d_ = st.columns(2)
            saisie_f["Forme juridique"] = champ(g, "Forme juridique", placeholder="SASU, SARL, EARL…")
            saisie_f["SIRET"] = champ(d_, "SIRET", placeholder="14 chiffres")
            saisie_f["N° TVA"] = champ(g, "N° TVA", placeholder="FR…")
            regimes = [""] + dc.REGIMES_TVA + ([fiche_d["Régime de TVA"]] if fiche_d["Régime de TVA"]
                                              and fiche_d["Régime de TVA"] not in dc.REGIMES_TVA else [])
            saisie_f["Régime de TVA"] = d_.selectbox(
                "Régime de TVA", regimes, index=regimes.index(fiche_d["Régime de TVA"]),
                format_func=lambda x: x or "Je ne sais pas encore", key=f"fi_regime_{nom}_{v_d}")
            saisie_f["Date de clôture"] = champ(g, "Date de clôture", placeholder="31/12")
            saisie_f["Adresse"] = champ(d_, "Adresse")
            section("Contacts")
            g, d_ = st.columns(2)
            saisie_f["Dirigeant"] = champ(g, "Dirigeant")
            saisie_f["Téléphone"] = champ(d_, "Téléphone")
            saisie_f["E-mail"] = champ(g, "E-mail")
            saisie_f["Expert-comptable"] = champ(d_, "Expert-comptable", placeholder="Nom du cabinet")
            saisie_f["E-mail expert-comptable"] = champ(g, "E-mail expert-comptable")
            saisie_f["Logiciel comptable"] = champ(d_, "Logiciel comptable", placeholder="Celui du cabinet")
            section("Pièces attendues chaque mois")
            saisie_f["Pièces attendues"] = st.text_area(
                "Une pièce par ligne", fiche_d["Pièces attendues"], key=f"fi_pieces_{nom}_{v_d}",
                placeholder="Orange\nAvia\nRelevé bancaire",
                help="Écrivez le nom tel qu'il apparaît dans vos documents. L'application vous dira chaque mois "
                     "ce qui n'est pas arrivé.")
            saisie_f["Notes"] = st.text_area("Notes", fiche_d["Notes"], key=f"fi_notes_{nom}_{v_d}")
            ok_f = st.form_submit_button("Enregistrer la fiche", type="primary", icon=":material/save:",
                                         width="stretch")
        if ok_f:
            saisie_f = {k: v.strip() for k, v in saisie_f.items()}
            saisie_f["SIRET"] = "".join(saisie_f["SIRET"].split())
            try:
                with st.spinner("Enregistrement…"):
                    registre.enregistrer_fiche(nom, saisie_f)
            except Exception as err:  # noqa: BLE001
                st.error(f"Enregistrement impossible : {err}")
            else:
                relire_dossier()
                ss["dossier_ok"] = f"Fiche de {nom} enregistrée."
                st.rerun()
        if doute := dc.siret_douteux(fiche_d["SIRET"]):
            st.warning(f"{doute} Vérifiez-le sur un document officiel.")

    elif partie == "ventes":
        g, d_ = st.columns([3, 2], vertical_alignment="center")
        dernier_i = isa.dernier_import(imports_e)
        nb_neufs = 0
        if C.DRIVE_URL and C.DRIVE_JETON:
            try:  # sans attendre le Drive
                nb_neufs = len(isa.a_importer((deja_lu("docs", nom) or {}).get("fichiers", []), imports_e))
            except drive.ErreurDrive:
                pass
        g.caption(" · ".join(x for x in (f"Dernier import : {il_y_a(dernier_i)}" if dernier_i else "",
                                         f"{pluriel(nb_neufs, 'fichier')} à importer sur le Drive" if nb_neufs else "") if x)
                  or "Les chiffres viennent des exports d'Isanet.")
        en_attente = next((x[1] for x in (ss.get("isa_attente"), ss.get("isa_drive")) if x and x[0] == nom), [])
        if en_attente:
            st.warning(f"{pluriel(len(en_attente), 'export')} lu{'s' if len(en_attente) > 1 else ''} mais pas encore "
                       f"enregistré{'s' if len(en_attente) > 1 else ''} pour {nom} : les tableaux ne changent qu'après "
                       "« Enregistrer ».", icon=":material/save:")
        d_.button("Vérifier et enregistrer l'export" if en_attente else "Importer un export Isanet",
                  icon=":material/upload_file:", width="stretch", key="isa_vers_docs",
                  type="primary" if en_attente or nb_neufs or not (ventes_e or devis_e or fiches_e) else "secondary",
                  on_click=aller, args=("docs",), kwargs={"choix_vue_docs": "dossier"})

        EUR_V = lambda *cols: {x: st.column_config.NumberColumn(x, format="euro") for x in cols}  # noqa: E731
        coord_v = isa.coordonnees(fiches_e, ventes_e)

        def vue_devis(annee) -> None:
            tous_dv = isa.suivi_devis([d for d in devis_e if annee == "Toutes" or (d["Date"] and d["Date"].year == annee)],
                                      ventes_e)
            if not tous_dv:
                st.caption("Aucun devis pour cette période." if devis_e else
                           "Aucun devis importé. Exportez la liste des devis d'Isanet, puis « Importer un export Isanet ».")
                return
            st.dataframe(pd.DataFrame([{"État": e, "Devis": len(l), "HT": isa.somme(l, "HT")} for e in (
                "En attente", "Accepté", "Facturé", "Perdu", "Brouillon") if (l := [d for d in tous_dv if d["État"] == e])]),
                hide_index=True, width="stretch", column_config=EUR_V("HT"))
            st.markdown("##### En attente")
            att = [d for d in tous_dv if d["État"] == "En attente"]
            if att:
                vieux = [d for d in att if (d["Jours"] or 0) > 30]
                st.caption(f"{len(att)} devis pour {euros(isa.somme(att, 'HT'))} HT, dont {len(vieux)} de plus de 30 jours. "
                           "Les plus gros d'abord.")
                st.dataframe(pd.DataFrame([{
                    "Client": d["Client"], "HT": d["HT"], "Âge": d["Jours"], "Devis": d["Devis"], "Objet": d["Objet"],
                    "Statut Isanet": d["Statut"], "Téléphone": coord_v(d)[1], "E-mail": coord_v(d)[0]} for d in att]),
                    hide_index=True, width="stretch",
                    column_config={"Âge": st.column_config.NumberColumn(format="%d j"), **EUR_V("HT")})
            else:
                st.caption("Aucun.")
            with st.expander("Tous les devis"):
                st.dataframe(pd.DataFrame([{"Date": d["Date"], "Devis": d["Devis"], "Client": d["Client"], "HT": d["HT"],
                                            "TTC": d["TTC"], "État": d["État"], "Statut Isanet": d["Statut"],
                                            "Commentaire": d["Commentaire"]} for d in tous_dv]),
                             hide_index=True, width="stretch", column_config={
                                 "Date": st.column_config.DateColumn(format="DD/MM/YYYY"), **EUR_V("HT", "TTC")})

        def vue_contacts() -> None:
            if fiches_e:
                liste = [{"Client": x["Nom"], "Contact": f"{x['Prénom contact']} {x['Nom contact']}".strip(),
                          "Téléphone": x["Téléphone"], "E-mail": x["E-mail"],
                          "Adresse": " ".join(t_ for t_ in (x["Adresse"], x["Adresse 2"]) if t_),
                          "Code postal": x["Code postal"], "Ville": x["Ville"], "SIRET": x["SIRET"], "N° TVA": x["N° TVA"]}
                         for x in sorted(fiches_e, key=lambda x: x["Nom"].casefold())]
                corr = isa.fiches_a_corriger(fiches_e)
                muets = [x for x in fiches_e if not any(coord_v({"Client": x["Nom"], "Id client": x["Id"]}))]
                if muets:
                    carte("warning", "Sans e-mail ni téléphone", f"{pluriel(len(muets), 'contact')} sur {len(fiches_e)}. "
                          "Impossible de les relancer depuis ces fiches : complétez-les dans Isanet.")
                if corr:
                    with st.expander(f"Numéros à corriger dans Isanet ({len(corr)})", icon=":material/edit_note:"):
                        st.dataframe(pd.DataFrame(corr), hide_index=True, width="stretch")
            else:
                liste = isa.contacts(ventes_e)
            cherche_v = st.text_input("Rechercher un contact", placeholder="Nom, ville…", key="isa_contact")
            cts = [x for x in liste if not cherche_v or cherche_v.casefold() in " ".join(x.values()).casefold()]
            st.caption(f"{pluriel(len(cts), 'contact')}" + (", d'après l'export des contacts." if fiches_e else
                       ", d'après les factures. Un client jamais facturé n'y est pas."))
            if cts:
                st.dataframe(pd.DataFrame(cts), hide_index=True, width="stretch")

        if not ventes_e:
            st.info(f"Aucune vente importée pour {nom} pour l'instant.", icon=":material/receipt_long:")
            if devis_e or fiches_e:
                o_dc = st.tabs(["Devis", "Contacts"])
                with o_dc[0]:
                    vue_devis("Toutes")
                with o_dc[1]:
                    vue_contacts()
        else:
            annees_v = sorted({v["Date"].year for v in ventes_e if v["Date"]}, reverse=True)
            an_v = st.segmented_control("Année", ["Toutes"] + annees_v, default=annees_v[0] if annees_v else "Toutes",
                                        key=f"isa_annee_{nom}") or "Toutes"
            vs = ventes_e if an_v == "Toutes" else [v for v in ventes_e if v["Date"] and v["Date"].year == an_v]
            k_v = isa.indicateurs(vs)
            c = st.columns(4)
            c[0].metric("Facturé HT", ind.fmt_eur(k_v["ht"], 0))
            c[1].metric("Encaissé TTC", ind.fmt_eur(k_v["encaisse"], 0))
            c[2].metric("À encaisser TTC", ind.fmt_eur(k_v["a_encaisser"], 0))
            c[3].metric("En retard TTC", ind.fmt_eur(k_v["retard"], 0))
            infos = [pluriel(k_v["nb"], "facture")]
            if k_v["delai"] is not None:
                infos.append(f"payées en {pluriel(k_v['delai'], 'jour')} en moyenne")
            st.caption(" · ".join(infos) + " · le détail de la TVA a son onglet.")
            if an_v != "Toutes" and (ev := isa.evolution(ventes_e, an_v)):
                diff_v = (ev[0] - ev[1]) / ev[1] * 100
                carte("ok" if diff_v >= 0 else "warning", f"Évolution au {ev[2]:%d/%m}",
                      f"{ind.fmt_eur(ev[0], 0)} HT, contre {ind.fmt_eur(ev[1], 0)} sur la même période en {an_v - 1} "
                      f"({diff_v:+.0f} %).")
            taux_v = isa.tva_par_taux(vs, ecr_v)
            annees_tva = annees_v if an_v == "Toutes" else [an_v]
            tva_an = {a: isa.tva_par_mois(ventes_e, ecr_b, a) for a in annees_tva}
            encaissee_v = round(sum(sum(m["encaissee"]) for m in tva_an.values()), 2)

            # TVA des achats : documents archivés + montants enregistrés dans « TVA des achats »
            docs_t = None
            if C.DRIVE_URL and C.DRIVE_JETON:
                try:  # sans attendre le Drive
                    docs_t = deja_lu("docs", nom)
                except drive.ErreurDrive:
                    pass
            if docs_t is not None:
                paires_t = [(dc.facture(d, saisies_d.get(d["id"])), genre_doc(d)) for d in docs_t.get("fichiers", [])
                            if d.get("id") and d.get("axe", "factures") == "factures"]
            else:
                paires_t = [(dc.facture({"id": i_, "nom": dc.texte(x.get("Document"))}, x), "") for i_, x in saisies_d.items()
                            if config.meme_entreprise(dc.texte(x.get("Entreprise")), nom)]
            calcul_t = dc.tva_achats([(f, g_) for f, g_ in paires_t if f["Date"] and f["Date"].year in annees_tva])
            tva_ach, connus_t = calcul_t["retenue"], len(calcul_t["lignes"])
            tva_due, nom_due = (encaissee_v, "encaissée") if ecr_b else (k_v["tva"], "facturée")

            def carte_tva() -> None:
                """TVA facturée, encaissée, récupérable sur les achats, et répartition du chiffre d'affaires par taux."""
                teintes = COULEURS_GRAPHE + ["#6B7A93", "#A9B4C6"]
                couleur = {l["Taux"]: ("#A9B4C6" if l["_taux"] == 0 else teintes[i % 4]) for i, l in enumerate(taux_v)}
                barre = "".join(f'<div style="width:{l["Part"]:.2f}%;background:{couleur[l["Taux"]]}"></div>'
                                for l in taux_v if l["Part"] > 0)
                lignes_t = "".join(
                    f'<p><i style="background:{couleur[l["Taux"]]}"></i><b>{html.escape(l["Taux"])}</b> · {l["Part"]:.0f} % des '
                    f'ventes<br>{ind.fmt_eur(l["Base HT"] or 0, 0)} HT'
                    + (f' → <b>{ind.fmt_eur(l["TVA"], 0)}</b> de TVA' if l["TVA"] else "") + "</p>" for l in taux_v)
                milieu = (f'<div><p class="petit">TVA encaissée</p><p class="moyen">{ind.fmt_eur(encaissee_v, 0)}'
                          '</p><p class="detail">déjà payée par les clients</p></div>') if ecr_b else ""
                sous = ([f"sur {pluriel(connus_t, 'achat')}"] if connus_t else ["aucune TVA d'achat enregistrée"])
                if calcul_t["confirmer"]:
                    sous.append(f"+ {ind.fmt_eur(calcul_t['confirmer'], 0)} à confirmer")
                droite = (f'<div class="droite"><p class="petit">TVA récupérable estimée</p><p class="moyen">'
                          f'{ind.fmt_eur(tva_ach, 0) if connus_t else "—"}</p><p class="detail">{" · ".join(sous)}</p></div>')
                reste = (f'<p class="reste">TVA {nom_due} − TVA récupérable = <b>{ind.fmt_eur(tva_due - tva_ach, 0)}</b> '
                         'environ, à faire confirmer par le cabinet</p>') if connus_t else ""
                st.markdown(
                    f'''<div class="affiche"><div class="ligne-haut"><span class="tag">TVA</span>
                      <span class="quoi">{"Toutes les années" if an_v == "Toutes" else an_v}</span></div>
                      <div class="corps"><div><p class="petit">TVA facturée</p><p class="gros">{ind.fmt_eur(k_v["tva"], 0)}</p>
                        <p class="detail">sur {ind.fmt_eur(k_v["ht"], 0)} HT de ventes</p></div>{milieu}{droite}</div>{reste}
                      <div class="parts">{barre}</div><div class="taux">{lignes_t}</div></div>''', unsafe_allow_html=True)

            def vue_tva() -> None:
                carte_tva()
                if not taux_v:
                    st.caption("Le détail par taux vient de la page « comptable-vente » de l'export : réimportez le fichier "
                               "Isanet avec toutes ses pages.")
                if not ecr_b:
                    st.caption("La TVA encaissée vient de la page « comptable-banque » de l'export.")
                a_t = annees_tva[0]
                g, d_ = st.columns([3, 2], vertical_alignment="bottom")
                g.markdown(f"##### Période par période · {a_t}")
                pas = d_.segmented_control("Découpage", ["Mois", "Trimestre"], default="Mois", key="tva_pas",
                                           label_visibility="collapsed") or "Mois"
                m_t = {**tva_an[a_t], "recuperable": [calcul_t["par_mois"].get((a_t, i + 1), 0.0) for i in range(12)]}
                if pas == "Mois":
                    noms_t = [m.capitalize() for m in MOIS_COURTS]
                    f_t, e_t, r_t = m_t["facturee"], m_t["encaissee"], m_t["recuperable"]
                else:
                    noms_t = [f"T{i + 1}" for i in range(4)]
                    f_t, e_t, r_t = ([round(sum(m_t[x][i:i + 3]), 2) for i in range(0, 12, 3)]
                                     for x in ("facturee", "encaissee", "recuperable"))
                tab_t = pd.DataFrame({"Période": noms_t, "Facturée": f_t, "Encaissée": e_t, "Récupérable": r_t})
                tab_t["Différence"] = (tab_t["Encaissée" if ecr_b else "Facturée"] - tab_t["Récupérable"]).round(2)
                teinte_t = {"Facturée": "#6B7A93", "Encaissée": "#1E9E8C", "Récupérable": "#D9694A"}
                series = ["Facturée"] + (["Encaissée"] if ecr_b else []) + (["Récupérable"] if connus_t else [])
                st.bar_chart(tab_t, x="Période", y=series, color=[teinte_t[x] for x in series], stack=False, sort=False,
                             x_label="", y_label="€ de TVA", height=260)
                with st.expander("Voir les montants", icon=":material/table_rows:"):
                    cols_t = series + (["Différence"] if connus_t else [])
                    st.dataframe(tab_t[["Période", *cols_t]], hide_index=True, width="stretch", column_config=EUR_V(*cols_t))
                    if connus_t:
                        st.caption(f"Différence = TVA {nom_due} − TVA récupérable estimée. Un achat est compté au mois de sa facture.")
                carte("info", "Ce n'est pas une déclaration",
                      (f"{pluriel(connus_t, 'achat')} avec une TVA connue, {calcul_t['sans']} sans, et "
                       f"{euros(calcul_t['confirmer'])} de TVA à confirmer, pas encore déduits. " if connus_t else
                       "Aucune TVA d'achat n'est connue : ouvrez « TVA des achats » pour la lire dans vos factures. ")
                      + "Pour des services, la TVA est en principe due quand le client paie, sauf option « débits ». Le cabinet "
                        "confirme la règle suivie et les montants à déclarer.")
                reduits = [l for l in taux_v if l["_taux"] and l["_taux"] < 20]
                if reduits:
                    carte("warning", "Taux réduit à faire confirmer",
                          " ; ".join(f"{ind.fmt_eur(l['Base HT'], 0)} HT facturés à {l['Taux']}" for l in reduits)
                          + ". Demandez au cabinet si ce taux convient bien aux travaux concernés.")

            o_v = st.tabs(["Vue d'ensemble", "TVA", "Retards", "Règlements", "Devis", "Clients", "Articles", "Contacts"])
            clients_v = isa.par_client(vs)
            with o_v[0]:
                if an_v == "Toutes":
                    st.markdown("##### Facturé HT par année")
                    g_v = pd.DataFrame({"Période": [str(a) for a in reversed(annees_v)],
                                        "HT": [sum(isa.par_mois(ventes_e, a)) for a in reversed(annees_v)]})
                else:
                    st.markdown(f"##### Facturé HT par mois · {an_v}")
                    g_v = pd.DataFrame({"Période": [m.capitalize() for m in MOIS_COURTS],
                                        "HT": isa.par_mois(ventes_e, an_v)})
                st.bar_chart(g_v, x="Période", y="HT", color=COULEURS_GRAPHE[0], sort=False, x_label="", y_label="€ HT",
                             height=260)
                carte_tva()
                st.markdown("##### Points à vérifier")
                pts = isa.points(vs, banque=ecr_b)
                for niveau, tag, t_ in pts:
                    carte(niveau, tag, t_)
                if not pts:
                    carte("ok", "Rien à signaler", "Aucun point particulier sur ces factures.")
            with o_v[1]:
                vue_tva()
            with o_v[2]:
                rets = isa.en_retard(vs)
                if not rets:
                    st.caption("Aucune facture échue à encaisser.")
                else:
                    st.dataframe(pd.DataFrame([{"Client": r["Client"], "Facture": r["Facture"], "Échéance": r["Échéance"],
                                                "Retard": r["Jours"], "Reste": r["Reste"], "Téléphone": coord_v(r)[1],
                                                "E-mail": coord_v(r)[0]} for r in rets]),
                                 hide_index=True, width="stretch", column_config={
                                     "Échéance": st.column_config.DateColumn(format="DD/MM/YYYY"),
                                     "Retard": st.column_config.NumberColumn(format="%d j"), **EUR_V("Reste")})
            with o_v[3]:
                nums_r = {v["Facture"] for v in vs}
                regl = [x for x in isa.reglements(ecr_b) if x["Facture"] in nums_r]
                if not regl:
                    st.caption("Aucun règlement importé. Ils viennent de la page « comptable-banque » de l'export.")
                else:
                    st.caption(f"{pluriel(len(regl), 'règlement')} pour {euros(sum(x['Montant'] for x in regl))}, d'après la page "
                               "« comptable-banque ».")
                    st.markdown("##### Réglées au-delà de leur montant")
                    trop = isa.reglements_a_verifier(vs, ecr_b)
                    if trop:
                        st.dataframe(pd.DataFrame(trop), hide_index=True, width="stretch",
                                     column_config=EUR_V("TTC", "Réglé", "En trop"))
                    else:
                        st.caption("Aucune.")
                    st.markdown("##### Réglées avant la date de la facture")
                    avant_r = isa.regles_avant(vs, ecr_b)
                    if avant_r:
                        st.dataframe(pd.DataFrame(avant_r), hide_index=True, width="stretch", column_config={
                            "Règlement": st.column_config.DateColumn(format="DD/MM/YYYY"),
                            "Date facture": st.column_config.DateColumn(format="DD/MM/YYYY"),
                            "Avance": st.column_config.NumberColumn(format="%d j"), **EUR_V("Montant")})
                    else:
                        st.caption("Aucune.")
            with o_v[4]:
                vue_devis(an_v)
            with o_v[5]:
                top = clients_v[:10]
                if top:
                    st.bar_chart(pd.DataFrame(top), x="Client", y="HT", horizontal=True, sort="-HT",
                                 color=COULEURS_GRAPHE[0], x_label="", y_label="€ HT", height=max(160, 36 * len(top)))
                    if len(clients_v) > 10:
                        st.caption(f"Les 10 premiers sur {len(clients_v)} clients. Tous sont dans la liste ci-dessous.")
                    st.dataframe(pd.DataFrame(clients_v), hide_index=True, width="stretch", column_config={
                        "Part": st.column_config.NumberColumn("Part du CA", format="%.1f %%"),
                        "Reste": st.column_config.NumberColumn("Reste TTC", format="euro"), **EUR_V("HT")})
            with o_v[6]:
                arts = isa.par_article(articles_e, {v["Facture"] for v in vs if isa.comptee(v)})
                if arts:
                    st.dataframe(pd.DataFrame(arts), hide_index=True, width="stretch", column_config={
                        "Quantité": st.column_config.NumberColumn(format="%g"), **EUR_V("HT")})
                else:
                    st.caption("Aucun article importé pour ces factures.")
            with o_v[7]:
                vue_contacts()

    elif partie == "clients":
        vue_clients()

    elif page == "clients":
        vue_campagnes(partie)

    elif not (C.DRIVE_URL and C.DRIVE_JETON):
        drive_non_relie()
    else:
        try:
            with st.spinner("Lecture des archives…"):
                docs_d = [d for d in lu_vite("docs", nom).get("fichiers", [])
                          if d.get("axe", "factures") == "factures"]
        except drive.ErreurDrive as err:
            st.error(str(err))
            st.stop()
        en_envoi = sum(1 for d in docs_d if not d.get("id"))
        toutes = [(d, dc.facture(d, saisies_d.get(d["id"]))) for d in docs_d if d.get("id")]
        periodes_d = {dc.periode(d, f) for d, f in toutes} - {None}
        per_onglet = PERIODES.get(onglet)
        choix_p = sorted(periodes_d | set(bu.periodes_recentes(12)) | ({per_onglet} if per_onglet else set()),
                         reverse=True)
        defaut_p = per_onglet or choix_p[0]
        per = defaut_p if partie == "tva" else st.selectbox(
            "Mois du dossier", choix_p, index=choix_p.index(defaut_p), format_func=bu.libelle,
            key=f"dossier_mois_{nom}_{onglet}")
        fact = sorted((f for d, f in toutes if dc.periode(d, f) == per),
                      key=lambda f: (f["Date"] or date.max, f["Tiers"].casefold()))
        fact_isa = isa.sans_doublon(fact, isa.en_factures(ventes_e, per))
        sans_mois = sum(1 for d, f in toutes if dc.periode(d, f) is None)
        if en_envoi:
            st.caption(f"⏳ {pluriel(en_envoi, 'document')} en cours d'envoi : à compléter dans un instant.")
        if sans_mois:
            st.warning(f"{pluriel(sans_mois, 'document')} sans date dans les archives : ajoutez la date dans le nom "
                       "(Classeur › Archives, bouton Renommer) pour les retrouver ici.")

        if partie == "tva":
            vue_tva_achats(toutes)
        elif partie == "factures":
            achats, ventes = dc.totaux(fact, "Achat"), dc.totaux(fact + fact_isa, "Vente")
            k = st.columns(4)
            k[0].metric("Factures", len(fact))
            k[1].metric("À compléter", sum(1 for f in fact if dc.manque(f) or dc.ecart(f)))
            k[2].metric("Achats TTC", euros(achats["TTC"]))
            k[3].metric("Ventes TTC", euros(ventes["TTC"]))
            if fact_isa:
                st.caption(f"Ventes : {pluriel(len(fact_isa), 'facture')} d'Isanet comprise{'s' if len(fact_isa) > 1 else ''} "
                           "dans le total. Leur détail est dans « Ventes Isanet ».")
            if not fact:
                st.info(f"Aucun document de {nom} pour {bu.libelle(per)}. Celles envoyées depuis l'onglet Documents "
                        "apparaîtront ici toutes seules.", icon=":material/receipt_long:")
            else:
                st.caption("Le fournisseur, la date et le TTC sont proposés d'après le nom du document : vérifiez-les. "
                           "Avec deux montants, le troisième se calcule à l'enregistrement. "
                           "Touchez deux fois une case pour écrire ; Vente et Payée se cochent d'un seul toucher.")
                tab_f = pd.DataFrame([{
                    "Voir": f["Url"] or None, "Tiers": f["Tiers"], "Date": f["Date"], "TTC": f["TTC"], "TVA": f["TVA"],
                    "HT": f["HT"], "Vente": f["Sens"] == "Vente", "Payée": f["Payée"], "État": dc.etat(f),
                    "N° facture": f["N° facture"], "Notes": f["Notes"]} for f in fact])
                tab_f["Date"] = pd.to_datetime(tab_f["Date"])
                tab_f["Payée"] = tab_f["Payée"].astype("boolean")
                for m_ in dc.MONTANTS:
                    tab_f[m_] = pd.to_numeric(tab_f[m_], errors="coerce").astype(float)
                num_eur = {m_: st.column_config.NumberColumn(m_, format="%.2f €", step=0.01) for m_ in dc.MONTANTS}
                edite_f = st.data_editor(
                    tab_f, hide_index=True, num_rows="fixed", width="stretch",
                    key=f"fact_{nom}_{per}_{v_d}_{hashlib.sha1('|'.join(f['Id'] for f in fact).encode()).hexdigest()[:10]}",
                    disabled=["Voir", "État"],
                    column_config={
                        "Voir": st.column_config.LinkColumn("Voir", display_text="Ouvrir", width="small"),
                        "Tiers": st.column_config.TextColumn("Fournisseur / client", width="medium"),
                        "Date": st.column_config.DateColumn("Date", format="DD/MM/YYYY"), **num_eur,
                        "Vente": st.column_config.CheckboxColumn(
                            "Vente", help="Coché = facture faite à un client. Décoché = achat."),
                        "Payée": st.column_config.CheckboxColumn(
                            "Payée", help="Vide = pas renseigné. Un toucher : payée. Un autre : pas payée."),
                        "État": st.column_config.TextColumn("État", help="Mis à jour après l'enregistrement")})
                a_ecrire = []
                for i, f in enumerate(fact):
                    r_ = edite_f.iloc[i]
                    neuf = {**f, "Tiers": dc.texte(r_["Tiers"]), "Date": dc.en_date(r_["Date"]),
                            **{m_: dc.nombre(r_[m_]) for m_ in dc.MONTANTS},
                            "Sens": "Vente" if bool(r_["Vente"]) else "Achat",
                            "Payée": None if pd.isna(r_["Payée"]) else bool(r_["Payée"]),
                            "N° facture": dc.texte(r_["N° facture"]), "Notes": dc.texte(r_["Notes"])}
                    if neuf != f:
                        a_ecrire.append(dc.ligne_a_enregistrer(nom, neuf))
                if st.button(f"Enregistrer {pluriel(len(a_ecrire), 'facture')}" if a_ecrire
                             else "Aucune modification à enregistrer", type="primary", icon=":material/save:",
                             width="stretch", disabled=not a_ecrire, key="fact_enr"):
                    try:
                        with st.spinner("Enregistrement…"):
                            registre.enregistrer_factures(a_ecrire)
                    except Exception as err:  # noqa: BLE001
                        st.error(f"Enregistrement impossible : {err}")
                    else:
                        relire_dossier()
                        ss["dossier_ok"] = f"Enregistré : {pluriel(len(a_ecrire), 'facture')}."
                        st.rerun()

        else:
            attendues = dc.pieces(fiche_d["Pièces attendues"])
            manquantes_d = dc.pieces_manquantes(attendues, fact)
            incompletes = [f for f in fact if dc.manque(f) or dc.ecart(f)]
            doubles = dc.doublons(fact)

            section(f"Contrôle · {bu.libelle(per)}")
            if not attendues:
                carte("info", "Pièces attendues", "Pas encore de liste. Ajoutez-la dans les coordonnées de l'entreprise quand vous la "
                      "connaîtrez : l'application vous dira alors ce qui manque chaque mois.")
            elif manquantes_d:
                carte("warning", "Pièces manquantes", ", ".join(manquantes_d))
            else:
                carte("ok", "Pièces attendues : complet", f"Les {len(attendues)} pièces attendues sont arrivées.")
            if not fact:
                carte("info", "Factures", "Aucune facture pour ce mois.")
            elif incompletes:
                carte("warning", "Factures à compléter",
                      f"{len(incompletes)} sur {len(fact)} : " + ", ".join(f["Tiers"] or f["Document"]
                                                                          for f in incompletes[:8])
                      + ("…" if len(incompletes) > 8 else ""))
            else:
                carte("ok", "Factures : complet", f"{pluriel(len(fact), 'facture')} avec toutes leurs informations.")
            if doubles:
                carte("warning", "Doublon possible", ", ".join(doubles))
            if manquantes_d:
                section("Message de relance")
                st.caption("Touchez l'icône de copie en haut à droite, puis collez-le dans un e-mail ou un SMS.")
                st.code(dc.message_relance(nom, bu.libelle(per), manquantes_d), language=None, wrap_lines=True)

            if fact_isa:
                carte("info", "Ventes Isanet", f"{pluriel(len(fact_isa), 'facture')} pour "
                      f"{euros(dc.totaux(fact_isa, 'Vente')['TTC'])} TTC, dans l'Excel. Leurs PDF ne sont pas joints : "
                      "ils restent dans Isanet.")

            section("Dossier pour l'expert-comptable")
            st.caption("Un fichier ZIP avec un récapitulatif Excel (achats, ventes, points à vérifier, fiche de "
                       "l'entreprise) et les factures rangées dans Achats et Ventes. Les documents des salariés n'y sont "
                       "pas. Vous pouvez le préparer même s'il est incomplet.")
            cle_dz = hashlib.sha256(repr((nom, per, v_d, sorted(fiche_d.items()), fact, fact_isa, len(ecr_v), len(ecr_b))).encode()).hexdigest()
            pret_d = ss.get("dossier_zip")
            if pret_d and pret_d[0] == cle_dz:
                st.download_button("Enregistrer le dossier (ZIP)", pret_d[1], file_name=pret_d[2],
                                   mime="application/zip", type="primary", icon=":material/download:",
                                   width="stretch")
            elif st.button("Préparer le dossier", type="primary", icon=":material/folder_zip:", width="stretch",
                           disabled=not (fact or fact_isa) or len(fact) > 120, key="dossier_prep"):
                def lire_piece(f):
                    nom_l, _, contenu_l = drive.lire(C.DRIVE_URL, C.DRIVE_JETON, f["Id"])
                    return dc.chemin_zip(f, nom_l or f["Document"]), contenu_l
                try:
                    with st.spinner(f"Préparation de {pluriel(len(fact), 'document')}…"):
                        with ThreadPoolExecutor(4) as pool:
                            pieces_z = list(pool.map(lire_piece, fact))
                        excel = dc.classeur_excel(
                            nom, bu.libelle(per), fiche_d, fact + fact_isa, manquantes_d,
                            [{**e, "Journal": j} for j, l in (("Ventes", ecr_v), ("Banque", ecr_b)) for e in l
                             if e["Date"] and (e["Date"].year, e["Date"].month) == per])
                except drive.ErreurDrive as err:
                    st.error(f"Dossier non préparé, un document n'a pas pu être lu : {err}")
                else:
                    ss["dossier_zip"] = (cle_dz, bu.zip_de([("Récapitulatif.xlsx", excel)] + pieces_z),
                                         f"Dossier {drive.propre(nom, 40)} {per[0]}-{per[1]:02d}.zip")
                    st.rerun()
            if len(fact) > 120:
                st.warning("Plus de 120 documents ce mois-ci : le dossier est trop gros pour être préparé en une fois.")

if page in ("dash", "saisie", "ia"):
    entete(nom, f"{onglet}, {pluriel(len(table.salaries), 'salarié')}")
    barre_contexte()

# --------------------------------------------------------------------------- tableau de bord
if page == "dash":
    df = table.df
    k = ind.kpis(df)

    c = st.columns(4)
    sous = f"dont {k['nb_en_contrat']} en contrat" if C.COL_CONTRAT in table.colonnes else None
    c[0].metric("Salariés", k["nb_salaries"], sous, delta_color="off", delta_arrow="off", border=True)
    c[1].metric("Heures", ind.fmt_nb(k["heures"]) + " h", border=True)
    c[2].metric("Acomptes", ind.fmt_eur(k["acp"], 0), border=True)
    c[3].metric("Indemnités", ind.fmt_eur(k["indemnites"], 0), border=True,
                help="Grand déplacement + Repas + Transport")
    c = st.columns(4)
    c[0].metric("Estimation", ind.fmt_eur(k["estimation"], 0), border=True)
    c[1].metric("Net versé", ind.fmt_eur(k["net_verse"], 0), border=True)
    c[2].metric("BS finale", ind.fmt_eur(k["bs_finale"], 0), border=True)
    c[3].metric("Écart est. − BS", ind.fmt_eur(k["ecart"], 0), border=True)

    al = ind.alertes(df)
    if al:
        with st.expander(f"Points à vérifier ({len(al)})", icon=":material/error_outline:"):
            for niveau, msg in al:
                (st.warning if niveau == "warning" else st.info)(msg, icon=":material/info:")

    vide_msg = "Aucun salarié dans ce tableau pour l'instant."
    EUR = lambda *cols: {x: st.column_config.NumberColumn(format="euro") for x in cols}  # noqa: E731
    noms_onglets = [":material/groups: Salariés", ":material/schedule: Heures", ":material/payments: Paie",
                    ":material/local_shipping: Indemnités"]
    if len(du_mois) > 1:
        noms_onglets.append(":material/domain: Entreprises")
    sous_onglets = st.tabs(noms_onglets)

    with sous_onglets[0]:  # ------------------------------------------- Salariés
        colonnes = [x for x in C.COLONNES_PRINCIPALES if x in table.colonnes]
        if C.COL_CONTRAT in table.colonnes:
            colonnes.append(C.COL_CONTRAT)
        detail = ind.salaries(df).copy()
        for col in colonnes:  # cases vides affichées 0 plutôt que « None »
            if pd.api.types.is_float_dtype(detail[col]):
                detail[col] = detail[col].fillna(0.0)
        if detail.empty:
            st.caption(vide_msg)
        else:
            st.dataframe(detail[colonnes], hide_index=True, width="stretch",
                         column_config=config_colonnes(colonnes))
            st.markdown("##### Par type de salarié")
            st.dataframe(ind.par_type(df), hide_index=True, width="stretch", column_config={
                "Heures": st.column_config.NumberColumn(format="%g h"), **EUR("Estimation", "Net versé", "BS finale")})

    with sous_onglets[1]:  # ------------------------------------------- Heures
        h = ind.heures(df)
        if h.empty:
            st.caption(vide_msg)
        else:
            c = st.columns(3)
            c[0].metric("Heures", ind.fmt_nb(k["heures"]) + " h", border=True)
            c[1].metric("Jours travaillés", ind.fmt_nb(k["jours"]), border=True)
            c[2].metric("Coût / heure", ind.fmt_eur(k["cout_heure"]), border=True,
                        help="Total estimation ÷ heures")
            st.bar_chart(h, x=C.COL_NOM, y="Heures", horizontal=True, sort="-Heures",
                         color=COULEURS_GRAPHE[0], x_label="Heures", y_label="", height=max(160, 36 * len(h)))
            st.dataframe(h, hide_index=True, width="stretch", column_config={
                C.COL_NOM: st.column_config.TextColumn("Salarié", pinned=True),
                "Heures": st.column_config.NumberColumn(format="%g h"),
                **{x: st.column_config.NumberColumn(format="%g") for x in ("Jours", "Heures / jour", "Semaines")}})

    with sous_onglets[2]:  # ------------------------------------------- Paie
        p = ind.paie(df)
        if p.empty:
            st.caption(vide_msg)
        else:
            c = st.columns(4)
            c[0].metric("Acomptes", ind.fmt_eur(k["acp"], 0), border=True)
            c[1].metric("Estimation", ind.fmt_eur(k["estimation"], 0), border=True)
            c[2].metric("BS finale", ind.fmt_eur(k["bs_finale"], 0), border=True)
            c[3].metric("Reste à verser", ind.fmt_eur(k["bs_finale"] - k["acp"], 0), border=True,
                        help="BS finale − acomptes")
            st.dataframe(p, hide_index=True, width="stretch", column_config={
                C.COL_NOM: st.column_config.TextColumn("Salarié", pinned=True),
                **EUR("Acomptes", "Estimation", "Net versé", "BS finale", "Reste (BS − acomptes)")})
            st.markdown("##### Écart estimation / BS finale")
            e = ind.ecarts(df)
            if e.empty:
                st.caption("Aucun BS final renseigné pour l'instant.")
            else:
                st.dataframe(e, hide_index=True, width="stretch", column_config={
                    "Écart %": st.column_config.NumberColumn(format="%+.1f %%"), **EUR("Estimation", "BS finale", "Écart")})

    with sous_onglets[3]:  # ------------------------------------------- Indemnités
        manquantes = [x for x in (C.COL_GD, C.COL_R, C.COL_TRANSPORT) if x not in table.colonnes]
        if manquantes:
            st.caption(f"Colonne(s) introuvable(s) dans ce tableau : {', '.join(manquantes)}.")
        ie = ind.indemnites(df)
        if ie.empty:
            st.caption(vide_msg)
        else:
            c = st.columns(4)
            c[0].metric("Gd déplacement", ind.fmt_eur(k["gd"], 0), border=True, help="Grand déplacement (colonne GD)")
            c[1].metric("Repas", ind.fmt_eur(k["repas"], 0), border=True, help="Colonne R")
            c[2].metric("Transport", ind.fmt_eur(k["transport"], 0), border=True)
            part = k["indemnites"] / k["estimation"] * 100 if k["estimation"] else 0
            c[3].metric("Total indemnités", ind.fmt_eur(k["indemnites"], 0), f"{ind.fmt_nb(part)} % de l'estimation",
                        delta_color="off", delta_arrow="off", border=True)
            graphe = ie[ie["Total indemnités"] > 0]
            if not graphe.empty:
                st.markdown("##### Indemnités par salarié")
                st.bar_chart(graphe, x=C.COL_NOM, y=["Grand déplacement", "Repas", "Transport"],
                             color=COULEURS_GRAPHE, horizontal=True, sort="-Total indemnités",
                             x_label="€", y_label="", height=max(180, 40 * len(graphe) + 60))
            st.dataframe(ie, hide_index=True, width="stretch", column_config={
                C.COL_NOM: st.column_config.TextColumn("Salarié", pinned=True),
                "Jours": st.column_config.NumberColumn(format="%g"),
                "% estimation": st.column_config.NumberColumn(format="%.1f %%"),
                **EUR("Grand déplacement", "Repas", "GD + R", "Transport", "Total indemnités")})

    if len(du_mois) > 1:
        with sous_onglets[4]:  # --------------------------------------- Entreprises
            st.markdown(f"##### Toutes les entreprises – {onglet}")
            st.dataframe(ind.par_entreprise(du_mois), hide_index=True, width="stretch", column_config={
                "Heures": st.column_config.NumberColumn(format="%g h"),
                **EUR("Acomptes", "Estimation", "Net versé", "BS finale", "Grand déplacement", "Repas",
                      "Transport", "Indemnités")})

# --------------------------------------------------------------------------- saisie
if page == "saisie":
    editables = table.editables
    noms_courts = {C.COL_HJ: "Heures / jour", C.COL_JOURS: "Jours", C.COL_SEM: "Semaines", C.COL_TYPE: "Type"}
    st.caption(
        "Colonnes modifiables (icône crayon) : " + ", ".join(noms_courts.get(x, x) for x in editables) + ". "
        "Les autres sont calculées par le Google Sheet. Les lignes vides en bas servent à ajouter un salarié. "
        "Rien n'est écrit avant « Enregistrer »."
    )
    calculees = [x for x in C.COLONNES_EDITABLES if x in table.colonnes and x not in editables]
    if calculees:
        st.caption(f"« {', '.join(calculees)} » contient une formule dans ce tableau : elle reste calculée par "
                   "le Google Sheet (pour la saisir à la main, effacez d'abord la formule dans le Sheet).")
    toutes = st.toggle("Afficher toutes les colonnes")
    colonnes = list(table.colonnes) if toutes else [x for x in C.COLONNES_PRINCIPALES if x in table.colonnes]

    libres = table.lignes_libres[:3]
    base = table.df[(~table.df[C.COL_NOM].map(sheets.vide)) | table.df["_ligne"].isin(libres)].reset_index(drop=True)
    vue = base.copy()
    for col in editables:  # cases vides affichées 0 plutôt que « None »
        if col not in C.COLONNES_TEXTE and pd.api.types.is_float_dtype(vue[col]):
            vue[col] = vue[col].fillna(0.0)

    edite = st.data_editor(
        vue[colonnes + ["_ligne"]],
        key=f"editeur_{cle}_{st.session_state['version']}_{toutes}",
        hide_index=True,
        num_rows="fixed",
        width="stretch",
        column_config=config_colonnes(colonnes, editables, types_connus),
        disabled=[x for x in colonnes if x not in editables],
    )

    modifs = sheets.diff(vue, edite, editables)
    origine = table.df.set_index("_ligne")
    for m in modifs:  # valeurs réelles du Sheet (et non 0 affiché) pour la détection des conflits
        m.ancienne = origine.at[m.ligne, m.colonne]
        m.nom_attendu = str(origine.at[m.ligne, C.COL_NOM])

    if modifs:
        with st.container(border=True):
            st.markdown(f"**{len(modifs)} modification(s) en attente**")
            st.dataframe(
                pd.DataFrame([{"Ligne": m.ligne, "Salarié": m.nom_attendu or "(nouveau)", "Colonne": m.colonne,
                               "Avant": "" if sheets.vide(m.ancienne) else str(m.ancienne),
                               "Après": "" if sheets.vide(m.nouvelle) else str(m.nouvelle)} for m in modifs]),
                hide_index=True, width="stretch",
            )
            b1, b2 = st.columns(2)
            if b1.button("Enregistrer dans le Google Sheet", icon=":material/save:", type="primary", width="stretch"):
                rapport = classeur.ecrire(cle, modifs)
                if rapport.ecrites:
                    st.toast(f"{rapport.ecrites} case(s) enregistrée(s) ✅")
                montrer_rapport(rapport)
                if rapport.ok:
                    actualiser()
            if b2.button("Annuler les modifications", width="stretch"):
                actualiser()

    with st.expander("Ajouter un salarié", icon=":material/person_add:"):
        with st.form("ajout", clear_on_submit=True):
            vals: dict = {}
            c1, c2 = st.columns(2)
            vals[C.COL_NOM] = c1.text_input("Salarié (nom)")
            editables = table.editables
            if C.COL_TYPE in editables:
                vals[C.COL_TYPE] = c2.selectbox("Type", types_connus, index=None, placeholder="Choisir ou écrire…",
                                                accept_new_options=True)
            c1, c2, c3 = st.columns(3)
            if C.COL_ACP in editables:
                vals[C.COL_ACP] = c1.number_input("Acompte (ACP) €", value=None, min_value=0.0, step=50.0)
            if C.COL_JOURS in editables:
                vals[C.COL_JOURS] = c2.number_input("Jours travaillés", value=None, min_value=0.0, step=1.0)
            if C.COL_HJ in editables:
                vals[C.COL_HJ] = c3.number_input("Heures / jour", value=None, min_value=0.0, step=0.5)
            drive_ok = bool(C.DRIVE_URL and C.DRIVE_JETON)
            if drive_ok:
                d1, d2 = st.columns([3, 1.2])
                dpae = d1.file_uploader("DPAE du salarié (PDF ou photo, facultatif)", type=drive.EXTENSIONS,
                                        help="Classée dans Archives › " + nom + " › Salariés, au nom du salarié.")
                jour_dpae = d2.date_input("Date de la DPAE", value=date.today(), format="DD/MM/YYYY")
            if st.form_submit_button(f"Ajouter dans « {nom} »", type="primary"):
                nouveau = (vals.get(C.COL_NOM) or "").strip()
                if not nouveau:
                    st.error("Le nom du salarié est obligatoire.")
                else:
                    vals[C.COL_NOM] = nouveau
                    if nouveau.casefold() in {sheets.norm(x) for x in table.salaries[C.COL_NOM]}:
                        st.warning(f"« {nouveau} » existe déjà dans ce tableau (ajouté quand même).")
                    try:
                        ligne, rapport = classeur.ajouter_salarie(cle, vals)
                        montrer_rapport(rapport)
                        if rapport.ecrites:
                            st.success(f"{nouveau} ajouté en ligne {ligne}.")
                            if drive_ok and dpae is not None:
                                ok_d, msg_d = envoyer_doc_salarie(nom, nouveau, "DPAE", jour_dpae, dpae)
                                (st.success if ok_d else st.error)(msg_d)
                                if not ok_d:
                                    st.stop()  # garde le message visible
                            actualiser()
                    except ValueError as err:
                        st.error(str(err))

    if C.DRIVE_URL and C.DRIVE_JETON:
        with st.expander("Joindre une DPAE ou un contrat à un salarié", icon=":material/badge:"):
            if msg := ss.pop("doc_salarie_ok", None):
                st.success(msg, icon=":material/check_circle:")
            with st.form("joindre_doc", clear_on_submit=True):
                j1, j2 = st.columns([3, 2])
                qui = j1.selectbox("Salarié", sorted({str(x).strip() for x in table.salaries[C.COL_NOM]}, key=str.casefold),
                                   index=None, placeholder="Choisir…")
                type_j = j2.segmented_control("Type", drive.TYPES_SALARIE, default="DPAE") or "DPAE"
                j3, j4 = st.columns([3, 1.2])
                fichier_j = j3.file_uploader("Fichier (PDF ou photo)", type=drive.EXTENSIONS)
                jour_j = j4.date_input("Date du document", value=date.today(), format="DD/MM/YYYY")
                if st.form_submit_button("Classer dans les Archives", type="primary", icon=":material/cloud_upload:"):
                    if not qui or fichier_j is None:
                        st.error("Choisissez le salarié et le fichier.")
                    else:
                        ok_j, msg_j = envoyer_doc_salarie(nom, qui, type_j, jour_j, fichier_j)
                        (st.success if ok_j else st.error)(msg_j)
            st.caption("Retrouvez tous les documents des salariés dans Classeur › Archives › Salariés.")

    with st.expander("Retirer un salarié", icon=":material/person_remove:"):
        st.caption("Vide ses cases de saisie ; les formules du Google Sheet sont conservées.")
        options = {f"{r[C.COL_NOM]} (ligne {int(r['_ligne'])})": (int(r["_ligne"]), r[C.COL_NOM])
                   for _, r in table.salaries.iterrows()}
        choix = st.selectbox("Salarié", list(options), index=None, placeholder="Choisir…")
        sur = st.checkbox("Je confirme")
        if st.button("Retirer", icon=":material/delete:", disabled=not (choix and sur)):
            ligne, qui = options[choix]
            rapport = classeur.vider_ligne(cle, ligne, qui)
            montrer_rapport(rapport)
            if rapport.ecrites:
                actualiser()

# --------------------------------------------------------------------------- assistant IA
# --------------------------------------------------------------------------- cotisation salariale
@st.cache_resource(show_spinner="Connexion au Google Sheet des cotisations…")
def get_cotisations(cible: str) -> co.Cotisations:
    return co.Cotisations.connecter(cible, config.GOOGLE_INFO or config.CREDENTIALS_FILE)


@st.cache_data(ttl=300, show_spinner="Lecture de la simulation…")
def get_simulation(cible: str, version: int) -> tuple[str, dict]:
    c = get_cotisations(cible)
    onglet = c.onglet()
    return onglet, c._grille(onglet)


@st.cache_data(ttl=300, show_spinner="Lecture des indemnités kilométriques…")
def get_indemnites(cible: str, annee: int) -> ik.Tableau | None:
    return ik.Indemnites(get_cotisations(cible)).lire(annee)


def panne_cotisations(err: Exception) -> None:
    """Explique pourquoi le Google Sheet des cotisations n'a pas pu être lu."""
    compte = (C.GOOGLE_INFO or {}).get("client_email", "le compte de service")
    texte = str(err)
    if type(err).__name__ == "SpreadsheetNotFound" or not texte.strip():
        st.error("Le Google Sheet des cotisations est introuvable : il n'est pas encore partagé avec "
                 "l'application, ou l'adresse dans les Secrets n'est pas la bonne.")
    elif "not supported for this document" in texte or "FAILED_PRECONDITION" in texte:
        st.error("Ce fichier est un fichier Excel (.xlsx) : l'application ne peut pas le lire. Ouvrez-le, puis "
                 "Fichier → Enregistrer au format Google Sheets, partagez la copie et mettez son adresse "
                 "dans les Secrets.")
    elif "PERMISSION_DENIED" in texte or "403" in texte:
        st.error("Accès refusé : le Google Sheet n'est pas partagé avec l'application en tant qu'Éditeur.")
    else:
        st.error(f"Lecture impossible : {type(err).__name__} {texte}")
    st.info(f"Partagez le Google Sheet (bouton Partager, rôle Éditeur) avec : {compte}")


def saisie_indemnites(annee: int, mois: int, lignes: list[ik.Ligne]) -> None:
    """Chevaux fiscaux, électrique et km du mois choisi, à remplir ; les montants viennent du Google Sheet."""
    nom_mois = sheets.MOIS[mois - 1]
    col_km = f"Km {nom_mois}"
    st.caption(f"Touchez deux fois une case pour écrire : les chevaux fiscaux (case P.6 de la carte grise) et les km "
               f"professionnels de {nom_mois}. Enregistrez avant de changer de mois ou d'entreprise.")
    avant = pd.DataFrame({"Salarié": [x.nom for x in lignes],
                          "CV": pd.Series([x.cv for x in lignes], dtype=float),
                          col_km: pd.Series([x.km[mois - 1] or None for x in lignes], dtype=float),
                          "Électrique": [x.electrique for x in lignes],
                          "À verser": pd.Series([x.indemnites[mois - 1] for x in lignes], dtype=float),
                          "Km année": [x.km_annee for x in lignes],
                          "Indemnité année": pd.Series([x.total for x in lignes], dtype=float)})
    calcule = "Calculé par le Google Sheet après l'enregistrement"
    apres = st.data_editor(
        avant, key=f"ik_tab_{annee}_{mois}_{nom}_{ss.get('ik_n', 0)}", hide_index=True, num_rows="fixed", width="stretch",
        height=35 * (len(lignes) + 1) + 3, disabled=["Salarié", "À verser", "Km année", "Indemnité année"],
        column_config={
            "Salarié": st.column_config.TextColumn("Salarié", pinned=True),
            "CV": st.column_config.NumberColumn("CV", format="%d", min_value=1, max_value=99, step=1, help="Chevaux fiscaux"),
            col_km: st.column_config.NumberColumn(col_km, format="%g", min_value=0),
            "Électrique": st.column_config.CheckboxColumn("Électrique", help="Voiture 100 % électrique : + 20 %"),
            "Km année": st.column_config.NumberColumn("Km année", format="localized", help=calcule),
            **{k: st.column_config.NumberColumn(k, format="euro", help=calcule) for k in ("À verser", "Indemnité année")}})
    saisies, n_cases = [], 0
    for i, x in enumerate(lignes):
        cv, km, elec = apres.iloc[i]["CV"], apres.iloc[i][col_km], bool(apres.iloc[i]["Électrique"])
        cv, km = (None if pd.isna(v) else int(v) if float(v).is_integer() else float(v) for v in (cv, km))
        v = {}
        if cv != x.cv:
            v["Chevaux fiscaux"] = cv
        if (km or 0) != x.km[mois - 1]:
            v[f"Km {ik.MOIS[mois - 1]}"] = km
        if elec != x.electrique:
            v["Électrique"] = "Oui" if elec else "Non"
        if v:
            saisies.append((x, v))
            n_cases += len(v)
    if st.button(f"Enregistrer {pluriel(n_cases, 'case')}" if n_cases else "Enregistrer", icon=":material/save:",
                 type="primary", width="stretch", disabled=not n_cases, key="ik_enr"):
        try:
            with st.spinner("Enregistrement dans le Google Sheet…"):
                n_ok, refus = ik.Indemnites(get_cotisations(C.COTISATIONS_SHEET)).enregistrer(annee, saisies)
        except Exception as err:  # noqa: BLE001
            st.error(f"Enregistrement impossible : {err}")
        else:
            if n_ok:
                ss["ik_ok"] = f"{pluriel(n_ok, 'case')} enregistrée{'s' if n_ok > 1 else ''}. Indemnités recalculées."
            if refus:
                ss["ik_refus"] = refus
            ss["ik_n"] = ss.get("ik_n", 0) + 1
            get_indemnites.clear()
            st.rerun()


def vue_indemnites() -> None:
    """Indemnités kilométriques : tableau de l'année lu dans le Google Sheet, pour l'entreprise et le mois choisis."""
    annee, mois = PERIODES.get(onglet) or (auj.year, auj.month)
    barre_contexte()
    try:
        t_k = get_indemnites(C.COTISATIONS_SHEET, annee)
    except Exception as err:  # noqa: BLE001
        panne_cotisations(err)
        return
    if msg := ss.pop("ik_ok", None):
        st.success(msg, icon=":material/check_circle:")
    if refus_k := ss.pop("ik_refus", None):
        st.warning("Pas enregistré : " + " ; ".join(refus_k) + ". Vérifiez ces lignes, puis recommencez.")
    lignes = ik.de_entreprise(t_k, nom) if t_k else []
    noms_mois = [" ".join(str(x).split()) for x in table.salaries[C.COL_NOM]]
    reste = ik.absents(t_k, noms_mois, nom)

    if t_k is not None:
        c_k = st.columns(3)
        c_k[0].metric(f"À verser {MOIS_COURTS[mois - 1].lower()}", euros(sum(x.indemnites[mois - 1] or 0 for x in lignes)), border=True)
        c_k[1].metric(f"Indemnités {annee}", euros(sum(x.total or 0 for x in lignes)), border=True)
        c_k[2].metric(f"Km {annee}", f"{sum(x.km_annee for x in lignes):,.0f} km".replace(",", " "), border=True)
        for x in lignes:
            if x.souci:
                carte("attention", "À compléter",
                      f"{x.nom} : {x.souci} (ligne {x.ligne}). Ses km ne sont pas dans les indemnités.")
        if lignes:
            section(f"Chevaux fiscaux et km · {nom}")
            saisie_indemnites(annee, mois, lignes)
        else:
            carte("info", "Aucun salarié", f"Le tableau {annee} n'a pas encore de salarié de {nom}. Ajoutez-les ci-dessous.")
        if any(x.km_annee for x in lignes):
            section(f"Indemnités par mois · {annee}")
            st.bar_chart(pd.DataFrame({"Mois": [m.capitalize() for m in MOIS_COURTS],
                                       "Indemnités": [sum(x.indemnites[m] or 0 for x in lignes) for m in range(12)]}),
                         x="Mois", y="Indemnités", color=COULEURS_GRAPHE[0], sort=False, x_label="", y_label="€",
                         height=260)

    if t_k is None or reste:
        with st.container(border=True, key="ik_ajout"):
            st.markdown(f"**Créer le tableau {annee}**" if t_k is None else "**Ajouter des salariés au tableau**")
            if t_k is None:
                st.caption(f"Deux pages seront ajoutées au Google Sheet des cotisations : « {ik.page_tableau(annee)} », à "
                           f"remplir, et « {ik.page_bareme(annee)} », avec les taux. Vos autres pages ne changent pas.")
            choisis = st.multiselect(f"Salariés de {nom} qui utilisent leur voiture", reste, placeholder="Choisir",
                                     key=f"ik_noms_{annee}_{nom}_{onglet}")
            if st.button(f"Créer le tableau {annee}" if t_k is None else "Ajouter au tableau", type="primary",
                         icon=":material/add:", width="stretch", disabled=t_k is not None and not choisis, key="ik_ecrire"):
                couples = [(n, nom) for n in choisis]
                try:
                    with st.spinner("Écriture dans le Google Sheet…"):
                        ind = ik.Indemnites(get_cotisations(C.COTISATIONS_SHEET))
                        if t_k is None:
                            ind.creer(annee, couples)
                        else:
                            ind.ajouter(annee, couples)
                except Exception as err:  # noqa: BLE001
                    st.error(f"Écriture impossible : {err}")
                else:
                    ss["ik_ok"] = ((f"Tableau {annee} créé. " if t_k is None else "Salariés ajoutés. ")
                                   + "Remplissez maintenant les chevaux fiscaux et les km ci-dessous.")
                    get_indemnites.clear()  # mémoire partagée par toutes les sessions
                    st.rerun()

    a1k, a2k = st.columns(2)
    if a1k.button("Actualiser", icon=":material/refresh:", width="stretch", key="ik_actu"):
        get_indemnites.clear()
        st.rerun()
    a2k.link_button("Ouvrir le Google Sheet", get_cotisations(C.COTISATIONS_SHEET).url
                    + (f"#gid={t_k.feuille}" if t_k else ""), icon=":material/open_in_new:", width="stretch")
    st.caption(f"Le barème porte sur les km de toute l'année : quand un salarié change de tranche, le mois est "
               "régularisé automatiquement. Les taux se corrigent dans la page "
               f"« {ik.page_bareme(annee)} ». L'exonération de cotisations est à confirmer avec le cabinet.")


if page == "cotis" and C.COTISATIONS_SHEET:
    ss.setdefault("cotis_partie", "sim")
    entete("Cotisations", AUJOURDHUI)
    partie = st.segmented_control("Partie des cotisations", ["sim", "ik"], default=ss["cotis_partie"], key="cotis_choix",
                                  format_func={"sim": "Simulation", "ik": "Indemnités km"}.get,
                                  label_visibility="collapsed", width="stretch") or ss["cotis_partie"]
    ss["cotis_partie"] = partie
    if partie == "ik":
        vue_indemnites()
        st.stop()

if page == "cotis":
    ss.setdefault("cotis_version", 0)
    ss.setdefault("cotis_vides", co.LIGNES_VIDES)
    if not C.COTISATIONS_SHEET:
        entete("Cotisations", AUJOURDHUI)
        compte = (C.GOOGLE_INFO or {}).get("client_email", "l'adresse du compte de service")
        st.markdown(
            '<div class="carte-info info"><span class="tag-carte">Google Sheet non relié</span>'
            "<p>1. Dans le Google Sheet de simulation des cotisations, appuyez sur <b>Partager</b> et ajoutez "
            f"<b>{html.escape(compte)}</b> avec le rôle <b>Éditeur</b>.<br>"
            "2. Dans les Secrets de l'application, ajoutez la ligne <b>COTISATIONS_SHEET_URL = \"…\"</b> "
            "avec l'adresse de ce Google Sheet, puis redémarrez l'application.</p></div>",
            unsafe_allow_html=True,
        )
        st.stop()
    try:
        onglet_c, grille_c = get_simulation(C.COTISATIONS_SHEET, ss["cotis_version"])
        sim = co.analyser(onglet_c, grille_c, ss["cotis_vides"])
    except Exception as err:  # noqa: BLE001
        panne_cotisations(err)
        st.stop()

    if sim.titre:
        section(sim.titre)
    barre_contexte()
    st.caption("Page « Simulation » du Google Sheet des cotisations. Vous pouvez saisir uniquement les cases "
               "sans formule ; les résultats sont recalculés par le Google Sheet après l'enregistrement. "
               "Rien n'est écrit avant « Enregistrer ».")

    # ---- Remplissage depuis le Tableau (entreprise et mois choisis ci-dessus)
    def salaries_du_tableau() -> list[dict]:
        df_s = table.salaries
        def nombre(ligne, col):
            v = pd.to_numeric(ligne.get(col), errors="coerce") if col in df_s.columns else None
            return None if v is None or pd.isna(v) else float(v)
        return [{"nom": " ".join(str(l[C.COL_NOM]).split()), "heures": nombre(l, C.COL_HEURES),
                 "jours": nombre(l, C.COL_JOURS), "acompte": nombre(l, C.COL_ACP)}
                for _, l in df_s.iterrows() if str(l[C.COL_NOM]).strip()]

    periode_c = PERIODES.get(onglet)
    sal_tab = salaries_du_tableau()
    with st.container(border=True, key="cotis_remplir"):
        st.markdown(f"**Remplir avec le Tableau** · {html.escape(nom)} · {html.escape(onglet)}")
        st.caption(f"{pluriel(len(sal_tab), 'salarié')} : nom, heures, jours et acompte"
                   + (f", et le mois de paie ({bu.libelle(periode_c)})" if periode_c else "")
                   + ". Un salarié déjà présent garde sa ligne et son profil fiscal ; les lignes des salariés qui "
                     "ne sont pas dans le Tableau sont vidées. Vous vérifiez avant d'enregistrer.")
        # Listes déroulantes de la saisie (Profil fiscal, CPF CDD…) : une valeur pour toutes les cases vides
        choix_c = [c for c in sim.colonnes if c.modifiable and c.genre == "choix" and c.choix
                   and c.groupe == sim.colonnes[0].groupe]
        defauts_c: dict[int, str] = {}
        if choix_c:
            cols_d = st.columns(len(choix_c))
            for col_d, c in zip(cols_d, choix_c):
                v_d = col_d.segmented_control(
                    f"{c.titre} des nouveaux salariés", c.choix, default=None, key=f"cotis_def_{c.col}",
                    help="Rempli pour les nouveaux salariés et là où la case est vide. Les valeurs déjà "
                         "saisies ne changent pas." + (" Sans profil fiscal, le Google Sheet ne calcule pas la "
                                                       "ligne." if co.norm(c.titre).startswith("profil") else ""))
                if v_d:
                    defauts_c[c.col] = v_d
        profil_def = next((v for col, v in defauts_c.items()
                           if any(c.col == col and co.norm(c.titre).startswith("profil") for c in choix_c)), None)
        if st.button(f"Remplir avec {nom} · {onglet}", icon=":material/move_down:",
                     type="primary", width="stretch", disabled=not sal_tab, key="cotis_btn_remplir") \
                or ss.pop("cotis_remplir_suite", False):
            r_c = co.remplissage(sim, sal_tab, periode_c[1] if periode_c else None, defauts=defauts_c)
            if r_c.manque and not ss.get("cotis_remplir_essai"):
                ss["cotis_vides"] += r_c.manque  # ajoute les lignes manquantes puis recommence
                ss["cotis_remplir_suite"] = ss["cotis_remplir_essai"] = True
                st.rerun()
            ss.pop("cotis_remplir_essai", None)
            ss["cotis_prefill"] = r_c.valeurs
            ss["cotis_pf_n"] = ss.get("cotis_pf_n", 0) + 1
            ss["cotis_prefill_info"] = (r_c, nom, onglet)
            st.rerun()
    if ss.get("cotis_prefill_info"):
        info_c, nom_pf, onglet_pf = ss["cotis_prefill_info"]
        texte_c = f"Rempli avec {html.escape(nom_pf)} · {html.escape(onglet_pf)} : "
        if info_c.mis_a_jour:
            texte_c += f"{pluriel(len(info_c.mis_a_jour), 'salarié')} mis à jour"
        if info_c.nouveaux:
            texte_c += ("; " if info_c.mis_a_jour else "") + f"{len(info_c.nouveaux)} nouveau{'x' if len(info_c.nouveaux) > 1 else ''} " \
                       + ("(" if profil_def else "(<b>profil fiscal à compléter</b> : ") \
                       + f"{html.escape(', '.join(info_c.nouveaux[:8]))}" \
                       + ("…" if len(info_c.nouveaux) > 8 else "") + ")"
        if info_c.retires:
            texte_c += f"; lignes vidées : {html.escape(', '.join(info_c.retires[:6]))}"
        if info_c.manque:
            texte_c += f"; <b>{info_c.manque} salarié(s) sans ligne disponible</b>"
        noms_vus = [co.norm(x["nom"]) for x in sal_tab]
        if nom_pf == nom and onglet_pf == onglet and len(set(noms_vus)) < len(noms_vus):
            doubles = sorted({x["nom"] for x in sal_tab if noms_vus.count(co.norm(x["nom"])) > 1})
            texte_c += f"; en double dans le Tableau (repris une seule fois) : {html.escape(', '.join(doubles))}"
        st.markdown(f'<div class="carte-info info"><span class="tag-carte">À vérifier puis enregistrer</span>'
                    f"<p>{texte_c}. Les changements sont listés plus bas : rien n'est écrit avant "
                    "« Enregistrer ».</p></div>", unsafe_allow_html=True)
    if msg := ss.pop("cotis_ok", None):
        st.success(msg, icon=":material/check_circle:")
    if refus_c := ss.pop("cotis_refus", None):
        st.warning("Ces cases contiennent une formule et n'ont pas été modifiées : " + ", ".join(refus_c))
    v_c = f'{ss["cotis_version"]}_{ss.get("cotis_pf_n", 0)}'
    prefill = ss.get("cotis_prefill", {})
    nouvelles: dict[tuple[int, int], object] = {}

    if sim.parametres:
        section("Période")
        cols_p = st.columns(min(3, len(sim.parametres)))
        for i, p in enumerate(sim.parametres):
            with cols_p[i % len(cols_p)]:
                val = prefill.get((p.ligne, p.col), p.cellule.valeur)
                if not p.modifiable:
                    st.metric(p.libelle, p.cellule.affiche or "—", border=True,
                              help=(p.note + " " if p.note else "") + "Calculé par le Google Sheet (formule).")
                elif p.cellule.choix:
                    opts = p.cellule.choix
                    nouvelles[(p.ligne, p.col)] = st.selectbox(
                        p.libelle, opts, index=opts.index(val) if val in opts else None, help=p.note or None,
                        key=f"cotis_p_{p.ligne}_{p.col}_{v_c}")
                elif isinstance(val, (int, float)) or val is None:
                    entier = isinstance(val, int) or (isinstance(val, float) and val.is_integer()
                                                      and "€" not in p.cellule.affiche)
                    nouvelles[(p.ligne, p.col)] = st.number_input(
                        p.libelle + (" (€)" if "€" in p.cellule.affiche else ""),
                        value=(int(val) if entier else float(val)) if val is not None else None,
                        step=1 if entier else 0.01, format="%d" if entier else "%.2f", help=p.note or None,
                        key=f"cotis_p_{p.ligne}_{p.col}_{v_c}")
                else:
                    nouvelles[(p.ligne, p.col)] = st.text_input(p.libelle, value=str(val), help=p.note or None,
                                                                key=f"cotis_p_{p.ligne}_{p.col}_{v_c}")

    if sim.totaux:
        section("Totaux de l'équipe")
        for debut in range(0, len(sim.totaux), 4):
            cols_t = st.columns(4)
            for j, (t, aff) in enumerate(sim.totaux[debut:debut + 4]):
                cols_t[j].metric(t, aff, border=True)

    section("Saisie par salarié")
    groupes = list(dict.fromkeys(c.groupe for c in sim.colonnes if c.groupe))
    premier_groupe = sim.colonnes[0].groupe
    choisis = st.pills("Colonnes affichées", groupes, selection_mode="multi",
                       default=groupes[:2], key="cotis_groupes") or groupes[:1]
    vues = [c for c in sim.colonnes if c is sim.colonnes[0] or c.groupe in choisis or not c.groupe]
    titres_uniques: dict[int, str] = {}
    for c in vues:
        t = c.titre if c.modifiable else f"{c.titre} ·"
        while t in titres_uniques.values():
            t += " "
        titres_uniques[c.col] = t

    def case_a_cocher(c: co.Colonne) -> tuple[str, str] | None:
        """Liste à 2 choix (Oui/Non, Résident/Non-résident) : case à cocher, modifiable d'un seul toucher.
        Renvoie (valeur cochée, valeur décochée)."""
        if not (c.modifiable and c.genre == "choix" and len(c.choix) == 2):
            return None
        a, b = c.choix
        if co.norm(b) == "oui":
            return b, a
        if co.norm(a) == "oui":
            return a, b
        return b, a  # ex. coché = « Non-résident », décoché = « Résident »

    def valeur_affichee(c: co.Colonne, cel: co.Cellule):
        if not c.modifiable:
            return cel.affiche
        if (cc := case_a_cocher(c)) is not None:
            v = "" if co.vide(cel.valeur) else str(cel.valeur)
            return True if v == cc[0] else False if v == cc[1] else None
        if c.genre == "nombre":
            return float(cel.valeur) if isinstance(cel.valeur, (int, float)) else None
        return "" if co.vide(cel.valeur) else str(cel.valeur)

    def cellule_vue(r: int, c: co.Colonne) -> co.Cellule:
        if c.modifiable and (r, c.col) in prefill:  # proposé par « Remplir avec le Tableau »
            return co.Cellule(valeur=prefill[(r, c.col)])
        return sim.cellule(r, c.col)

    tableau = pd.DataFrame(
        [{titres_uniques[c.col]: valeur_affichee(c, cellule_vue(r, c)) for c in vues} for r in sim.lignes]
    )
    for c in vues:  # colonnes de nombres vides : type numérique, sinon la saisie serait refusée
        if case_a_cocher(c) is not None:
            tableau[titres_uniques[c.col]] = tableau[titres_uniques[c.col]].astype("boolean")
        elif c.modifiable and c.genre == "nombre":
            tableau[titres_uniques[c.col]] = pd.to_numeric(tableau[titres_uniques[c.col]], errors="coerce").astype(float)
    config_c = {}
    for c in vues:
        t = titres_uniques[c.col]
        aide = f"{c.groupe} · " if c.groupe else ""
        if not c.modifiable:
            config_c[t] = st.column_config.TextColumn(t, disabled=True, help=aide + "Calculé par le Google Sheet")
        elif (cc := case_a_cocher(c)) is not None:
            lib = c.titre if co.norm(cc[0]) == "oui" else f"{c.titre} : {cc[0]}"
            config_c[t] = st.column_config.CheckboxColumn(
                lib, help=aide + f"Un toucher : coché = {cc[0]}, décoché = {cc[1]}. Case grise = vide.")
        elif c.genre == "choix":
            config_c[t] = st.column_config.SelectboxColumn(t, options=[""] + c.choix, help=aide + "À saisir")
        elif c.genre == "nombre":
            fmt = {"euro": "%.2f €", "pourcent": "percent"}.get(c.format, "%g")
            config_c[t] = st.column_config.NumberColumn(t, format=fmt, help=aide + "À saisir")
        else:
            config_c[t] = st.column_config.TextColumn(t, help=aide + "À saisir")
    st.caption("Colonnes à saisir : celles avec le crayon. Les colonnes marquées « · » sont calculées par le "
               "Google Sheet. « None » signifie case vide. Touchez deux fois une case pour la modifier ; les cases à "
               "cocher (profil fiscal, CPF) changent d'un seul toucher.")
    edite_c = st.data_editor(tableau, key=f"cotis_tab_{v_c}_{ss['cotis_vides']}_{'|'.join(choisis)}",
                             hide_index=True, num_rows="fixed", width="stretch", column_config=config_c,
                             disabled=[titres_uniques[c.col] for c in vues if not c.modifiable])
    for (r, col), v in prefill.items():  # cases remplies dans des colonnes masquées
        nouvelles.setdefault((r, col), v)
    for i, r in enumerate(sim.lignes):
        for c in vues:
            if c.modifiable:
                v_e = edite_c.iloc[i][titres_uniques[c.col]]
                if (cc := case_a_cocher(c)) is not None:  # case à cocher -> valeur de la liste
                    v_e = cellule_vue(r, c).valeur if pd.isna(v_e) else cc[0] if bool(v_e) else cc[1]
                nouvelles[(r, c.col)] = v_e
    if st.button("Ajouter une ligne vide", icon=":material/add:"):
        ss["cotis_vides"] += 1
        st.rerun()

    modifs_c, refus_avant = co.changements(sim, nouvelles)
    noms_col = {c.col: c.titre for c in sim.colonnes}  # paramètres : libellé à part (libelles_p)
    libelles_p = {(p.ligne, p.col): p.libelle for p in sim.parametres}
    if refus_avant:
        st.warning("Ces cases contiennent une formule et ne peuvent pas être modifiées : " + ", ".join(refus_avant))
    if modifs_c:
        with st.container(border=True):
            st.markdown(f"**{len(modifs_c)} modification(s) en attente**")
            premiere = sim.colonnes[0].col
            st.dataframe(pd.DataFrame([{
                "Case": f"{co.lettre(m.col)}{m.ligne}",
                "Salarié / paramètre": libelles_p.get((m.ligne, m.col))
                or str(sim.cellule(m.ligne, premiere).valeur or "(nouvelle ligne)"),
                "Colonne": "" if (m.ligne, m.col) in libelles_p else noms_col.get(m.col, ""),
                "Avant": "" if co.vide(m.avant) else str(m.avant),
                "Après": "" if co.vide(m.apres) else str(m.apres)} for m in modifs_c]),
                hide_index=True, width="stretch")
            b1, b2 = st.columns(2)
            if b1.button("Enregistrer dans le Google Sheet", icon=":material/save:", type="primary",
                         width="stretch", key="cotis_enr"):
                try:
                    with st.spinner("Enregistrement…"):
                        n_c, refus_c = get_cotisations(C.COTISATIONS_SHEET).ecrire(sim, modifs_c)
                except Exception as err:  # noqa: BLE001
                    st.error(f"Enregistrement impossible : {err}")
                else:
                    ss["cotis_ok"] = f"{n_c} case(s) enregistrée(s) dans le Google Sheet. Résultats recalculés."
                    if refus_c:
                        ss["cotis_refus"] = refus_c
                    ss["cotis_version"] += 1
                    for k in ("cotis_prefill", "cotis_prefill_info"):
                        ss.pop(k, None)
                    st.rerun()
            if b2.button("Annuler les modifications", width="stretch", key="cotis_annuler"):
                ss["cotis_version"] += 1
                for k in ("cotis_prefill", "cotis_prefill_info"):
                    ss.pop(k, None)
                st.rerun()
    a1c, a2c = st.columns(2)
    if a1c.button("Actualiser", icon=":material/refresh:", width="stretch", key="cotis_actu"):
        ss["cotis_version"] += 1
        for k in ("cotis_prefill", "cotis_prefill_info"):
            ss.pop(k, None)
        st.rerun()
    a2c.link_button("Ouvrir le Google Sheet", get_cotisations(C.COTISATIONS_SHEET).url,
                    icon=":material/open_in_new:", width="stretch")


if page == "ia":
    with st.container():
        if not C.ANTHROPIC_API_KEY:
            st.info(
                "Assistant désactivé. Pour l'activer, ajoutez ANTHROPIC_API_KEY dans les secrets. "
                "Il peut répondre à des questions (« qui a dépassé son estimation ? ») et préparer des "
                "modifications que vous validez avant écriture."
            )
        else:
            st.caption(
                "L'assistant lit vos données (envoyées à l'API Anthropic) et propose des modifications ; "
                "il n'écrit jamais lui-même dans le Google Sheet."
            )
            for role, texte in st.session_state["chat"]:
                st.chat_message(role).write(texte)

            question = st.chat_input("Ex. : ajoute Martin Dupont dans LIN, Bûcheron, 5 jours de 7 h")
            if question:
                import anthropic

                agent = agent_ia.AgentIA(anthropic.Anthropic(api_key=C.ANTHROPIC_API_KEY), tables)
                st.session_state["chat"].append(("user", question))
                with st.spinner("Réflexion…"):
                    try:
                        texte = agent.repondre(st.session_state["api_msgs"], question)
                    except Exception as err:  # noqa: BLE001
                        texte = f"Erreur lors de l'appel à l'API : {err}"
                st.session_state["chat"].append(("assistant", texte))
                st.session_state["propositions"] += agent.propositions
                st.rerun()

            if st.session_state["propositions"]:
                st.subheader("Propositions à valider")
                for i, p in enumerate(list(st.session_state["propositions"])):
                    a, b, c2 = st.columns([6, 1, 1])
                    a.write(p.resume())
                    if b.button("✅", key=f"ok{i}", help="Appliquer"):
                        rapport = agent_ia.appliquer(classeur, p)
                        montrer_rapport(rapport)
                        if rapport.ok:
                            st.session_state["propositions"].remove(p)
                            actualiser()
                    if c2.button("❌", key=f"ko{i}", help="Refuser"):
                        st.session_state["propositions"].remove(p)
                        st.rerun()
            if st.session_state["chat"] and st.button("Nouvelle conversation"):
                st.session_state.update(chat=[], api_msgs=[], propositions=[])
                st.rerun()
