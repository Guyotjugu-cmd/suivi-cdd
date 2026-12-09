"""Suivi des salariés CDD – interface Streamlit reliée à votre Google Sheet.

Lancement :  streamlit run app.py
"""
from __future__ import annotations

import hmac
from pathlib import Path

import pandas as pd
import streamlit as st

import agent_ia
import config
import indicateurs as ind
import sheets

st.set_page_config(page_title="Suivi salariés CDD", page_icon="📋", layout="wide")

# --------------------------------------------------------------------------- mot de passe
if config.APP_PASSWORD and not st.session_state.get("connecte"):
    st.title("📋 Suivi salariés CDD")
    mdp = st.text_input("Mot de passe", type="password")
    if mdp:
        if hmac.compare_digest(mdp.encode(), config.APP_PASSWORD.encode()):
            st.session_state["connecte"] = True
            st.rerun()
        st.error("Mot de passe incorrect.")
    st.stop()

# --------------------------------------------------------------------------- connexion
if not config.SHEET:
    st.error("Renseignez SHEET_URL_OU_ID dans le fichier .env ou dans les secrets (voir LISEZMOI.md).")
    st.stop()
if config.GOOGLE_INFO is None and not Path(config.CREDENTIALS_FILE).exists():
    st.error(f"Identifiants Google introuvables : {config.CREDENTIALS_FILE} ou section [gcp_service_account] "
             "des secrets (voir LISEZMOI.md).")
    st.stop()


@st.cache_resource(show_spinner="Connexion à Google Sheets…")
def get_classeur() -> sheets.Classeur:
    return sheets.Classeur.connecter(config.SHEET, config.GOOGLE_INFO or config.CREDENTIALS_FILE)


@st.cache_data(ttl=60, show_spinner="Lecture du Google Sheet…")
def get_tables(_classeur: sheets.Classeur, version: int) -> dict[str, sheets.Table]:
    return _classeur.tables()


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
    st.warning(f"Aucun onglet avec une colonne « {config.COL_NOM} » n'a été trouvé.")
    st.stop()

# --------------------------------------------------------------------------- barre latérale
st.sidebar.title("📋 Suivi CDD")
feuille = st.sidebar.selectbox("Feuille", list(tables))
if st.sidebar.button("🔄 Actualiser les données"):
    actualiser()
st.sidebar.link_button("Ouvrir dans Google Sheets", classeur.url)
st.sidebar.caption("Les données sont relues toutes les 60 s ou à la demande.")
table = tables[feuille]

tab_dash, tab_saisie, tab_ia = st.tabs(["📊 Tableau de bord", "✏️ Saisie & modification", "🤖 Assistant IA"])

# --------------------------------------------------------------------------- tableau de bord
with tab_dash:
    conso = st.toggle("Consolider toutes les feuilles", value=False, disabled=len(tables) < 2)
    if conso:
        df = pd.concat([t.df.assign(Feuille=n) for n, t in tables.items()], ignore_index=True)
    else:
        df = table.df
    k = ind.kpis(df)

    c = st.columns(4)
    c[0].metric("Salariés", k["nb_salaries"], f"{k['nb_en_contrat']} en contrat", delta_color="off")
    c[1].metric("Heures totales", ind.fmt_nb(k["heures"]))
    c[2].metric("Total estimation", ind.fmt_eur(k["estimation"]))
    c[3].metric("Net versé", ind.fmt_eur(k["net_verse"]))
    c = st.columns(4)
    c[0].metric("Total BS finale", ind.fmt_eur(k["bs_finale"]))
    c[1].metric("Écart estimation − BS", ind.fmt_eur(k["ecart"]))
    c[2].metric("Transport", ind.fmt_eur(k["transport"]))
    c[3].metric("Coût estimé / heure", ind.fmt_eur(k["cout_heure"]))

    for niveau, msg in ind.alertes(df):
        (st.warning if niveau == "warning" else st.info)(msg)

    g1, g2 = st.columns(2)
    pt = ind.par_type(df)
    with g1:
        st.subheader("Par type de salarié")
        if pt.empty:
            st.caption("Pas encore de données.")
        else:
            st.dataframe(pt, hide_index=True)
            st.bar_chart(pt.set_index(config.COL_TYPE)[["Estimation", "Net versé", "BS finale"]])
    with g2:
        st.subheader("Écart estimation / BS finale")
        e = ind.ecarts(df)
        if e.empty:
            st.caption("Aucun BS final renseigné pour l'instant.")
        else:
            st.dataframe(e, hide_index=True)

    st.subheader("Détail des salariés")
    detail = ind.salaries(df).drop(columns=["_ligne"])
    st.dataframe(detail, hide_index=True)

# --------------------------------------------------------------------------- saisie & modification
with tab_saisie:
    editables = [c for c in config.COLONNES_EDITABLES if c in table.colonnes]
    st.caption(
        "Modifiez directement les cases blanches. Les colonnes grisées sont des calculs de votre Google Sheet "
        "(lecture seule). Rien n'est écrit tant que vous n'avez pas cliqué sur « Enregistrer »."
    )

    base = table.salaries.reset_index(drop=True)
    cfg = {}
    for col in table.colonnes:
        if col == config.COL_CONTRAT:
            cfg[col] = st.column_config.SelectboxColumn(col, options=["OUI", "NON"])
        elif col in config.COLONNES_TEXTE:
            cfg[col] = st.column_config.TextColumn(col)
        elif pd.api.types.is_float_dtype(base[col]):
            cfg[col] = st.column_config.NumberColumn(col, format="%.2f")
    cle = f"editeur_{feuille}_{st.session_state['version']}"
    edite = st.data_editor(
        base,
        key=cle,
        hide_index=True,
        num_rows="fixed",
        column_order=table.colonnes,
        column_config=cfg,
        disabled=[c for c in table.colonnes if c not in editables],
    )

    modifs = sheets.diff(base, edite, editables)
    if modifs:
        with st.expander(f"{len(modifs)} modification(s) en attente", expanded=True):
            st.dataframe(
                pd.DataFrame(
                    [{"Ligne": m.ligne, "Salarié": m.nom_attendu, "Colonne": m.colonne,
                      "Avant": "" if sheets.vide(m.ancienne) else m.ancienne,
                      "Après": "" if sheets.vide(m.nouvelle) else m.nouvelle} for m in modifs]
                ),
                hide_index=True,
            )
        if st.button(f"💾 Enregistrer dans Google Sheets ({len(modifs)})", type="primary"):
            rapport = classeur.ecrire(feuille, modifs)
            if rapport.ecrites:
                st.toast(f"{rapport.ecrites} cellule(s) enregistrée(s) ✅")
            for msg in rapport.conflits + rapport.ignorees:
                st.warning(msg)
            if rapport.ok:
                actualiser()
            else:
                st.info("Cliquez sur « Actualiser les données » dans la barre latérale pour recharger.")

    st.divider()
    left, right = st.columns([3, 2])

    with left:
        st.subheader("➕ Ajouter un salarié")
        with st.form("ajout", clear_on_submit=True):
            vals: dict = {}
            champs = st.columns(2)
            for i, col in enumerate(editables):
                zone = champs[i % 2]
                if col == config.COL_CONTRAT:
                    vals[col] = zone.selectbox(col, ["OUI", "NON"])
                elif col in config.COLONNES_TEXTE:
                    vals[col] = zone.text_input(col)
                else:
                    vals[col] = zone.number_input(col, value=None, step=0.5)
            if st.form_submit_button("Ajouter dans le Google Sheet", type="primary"):
                nom = (vals.get(config.COL_NOM) or "").strip()
                if not nom:
                    st.error("Le nom du salarié est obligatoire.")
                else:
                    vals[config.COL_NOM] = nom
                    if nom.casefold() in {sheets.norm(x) for x in table.salaries[config.COL_NOM]}:
                        st.warning(f"Un salarié « {nom} » existe déjà dans cet onglet (ajouté quand même).")
                    try:
                        ligne, rapport = classeur.ajouter_salarie(feuille, vals)
                        for msg in rapport.conflits + rapport.ignorees:
                            st.warning(msg)
                        if rapport.ecrites:
                            st.success(f"{nom} ajouté en ligne {ligne}.")
                            actualiser()
                    except ValueError as e:
                        st.error(str(e))

    with right:
        st.subheader("🗑️ Retirer un salarié")
        st.caption("Vide ses cases de saisie ; les formules du Google Sheet sont conservées.")
        options = {f"Ligne {int(r['_ligne'])} – {r[config.COL_NOM]}": (int(r["_ligne"]), r[config.COL_NOM])
                   for _, r in table.salaries.iterrows()}
        choix = st.selectbox("Salarié", list(options), index=None, placeholder="Choisir…")
        sur = st.checkbox("Je confirme")
        if st.button("Retirer", disabled=not (choix and sur)):
            ligne, nom = options[choix]
            rapport = classeur.vider_ligne(feuille, ligne, nom)
            for msg in rapport.conflits + rapport.ignorees:
                st.warning(msg)
            if rapport.ecrites:
                actualiser()

# --------------------------------------------------------------------------- assistant IA
with tab_ia:
    if not config.ANTHROPIC_API_KEY:
        st.info(
            "Assistant désactivé. Pour l'activer, ajoutez ANTHROPIC_API_KEY dans le fichier .env. "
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

        question = st.chat_input("Ex. : ajoute Martin Dupont, Bûcheron, 5 jours de 7 h, en contrat")
        if question:
            import anthropic

            agent = agent_ia.AgentIA(anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY), tables)
            st.session_state["chat"].append(("user", question))
            with st.spinner("Réflexion…"):
                try:
                    texte = agent.repondre(st.session_state["api_msgs"], question)
                except Exception as e:  # noqa: BLE001
                    texte = f"Erreur lors de l'appel à l'API : {e}"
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
                    for msg in rapport.conflits + rapport.ignorees:
                        st.warning(msg)
                    if rapport.ok:
                        st.session_state["propositions"].remove(p)
                        actualiser()
                if c2.button("❌", key=f"ko{i}", help="Refuser"):
                    st.session_state["propositions"].remove(p)
                    st.rerun()
        if st.session_state["chat"] and st.button("Nouvelle conversation"):
            st.session_state.update(chat=[], api_msgs=[], propositions=[])
            st.rerun()
