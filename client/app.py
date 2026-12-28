"""ROTTA Client sur Streamlit Community Cloud, comme ROTTA.

Streamlit ne sert ici que les fichiers de « site/ », dans un cadre plein écran. Le navigateur parle directement à la base :
ni mot de passe, ni code, ni donnée d'un client ne passe par ce programme.
"""
import hashlib
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

SITE = Path(__file__).parent / "site"

st.set_page_config(page_title="ROTTA, espace client", page_icon=str(SITE / "embleme.png"), layout="wide")
st.markdown(
    """<style>
    header[data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stStatusWidget"] {display: none}
    .stApp, .stMain {overflow: hidden}
    iframe[data-testid="stCustomComponentV1"] {position: fixed; inset: 0; width: 100% !important; height: 100% !important;
      border: 0; z-index: 10}
    </style>""",
    unsafe_allow_html=True,
)


@st.cache_resource
def _version() -> str:
    """Change dès qu'un fichier change : l'adresse aussi, donc le navigateur ne garde pas une ancienne version."""
    empreinte = hashlib.sha256()
    for f in sorted(SITE.rglob("*")):
        if f.is_file():
            empreinte.update(f.read_bytes())
    return empreinte.hexdigest()[:12]


components.declare_component(f"rotta_client_{_version()}", path=str(SITE))(key="site")
