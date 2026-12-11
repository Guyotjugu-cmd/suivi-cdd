"""Suivi des salariés CDD – interface Streamlit reliée à votre Google Sheet.

Lancement :  streamlit run app.py
"""
from __future__ import annotations

import hmac
import html
from pathlib import Path

import pandas as pd
import streamlit as st

import agent_ia
import config
import indicateurs as ind
import logos
import sheets

st.set_page_config(page_title="ROTTA · Suivi CDD", page_icon=logos.EMBLEME, layout="wide")

# Finitions de style (le thème principal est dans .streamlit/config.toml)
st.markdown(
    """
    <style>
    :root { --nuit: #172A49; --or: #D9A43A; --or-fonce: #B8832A; --bleu: #2F6FB8; --vert: #1E9E8C; }
    h1, h2, h3, h4, h5 { letter-spacing: 0.01em; color: var(--nuit); }
    /* Cartes chiffres : fond blanc, liseré de couleur différent par colonne */
    [data-testid="stMetric"] { background: #FFFFFF; border: 1px solid #E3E9F2 !important;
        border-top: 4px solid var(--accent, var(--nuit)) !important; border-radius: 12px;
        box-shadow: 0 4px 14px rgba(23, 42, 73, 0.06); padding: 0.9rem 1.1rem; }
    [data-testid="stColumn"]:nth-child(4n+1) { --accent: var(--nuit); }
    [data-testid="stColumn"]:nth-child(4n+2) { --accent: var(--or); }
    [data-testid="stColumn"]:nth-child(4n+3) { --accent: var(--bleu); }
    [data-testid="stColumn"]:nth-child(4n+4) { --accent: var(--vert); }
    [data-testid="stMetricLabel"] p { text-transform: uppercase; letter-spacing: 0.08em; font-size: 0.74rem;
        font-weight: 600; color: #6B7A93; }
    [data-testid="stMetricValue"] { color: var(--nuit); font-family: 'Montserrat', sans-serif; font-weight: 700;
        font-size: clamp(1.25rem, 1.9vw, 1.85rem); }
    /* Bandeau de titre */
    .bandeau { background: linear-gradient(120deg, #172A49 0%, #22406E 65%, #2F5A94 100%); color: #FFFFFF;
        border-radius: 14px; padding: 1.3rem 1.6rem; margin: 0 0 1rem 0; position: relative; overflow: hidden;
        box-shadow: 0 8px 24px rgba(23, 42, 73, 0.18); }
    .bandeau::after { content: ""; position: absolute; right: -40px; top: -40px; width: 180px; height: 180px;
        border-radius: 50%; border: 18px solid rgba(217, 164, 58, 0.18); }
    .bandeau .titre { font-family: 'Montserrat', sans-serif; font-weight: 700; font-size: 1.9rem; margin: 0;
        letter-spacing: 0.02em; }
    .bandeau .trait { height: 3px; width: 56px; background: var(--or); border-radius: 2px; margin: 0.45rem 0; }
    .bandeau .sous { color: #C9D5E8; font-size: 0.95rem; margin: 0; }
    .bandeau .puce { display: inline-block; background: rgba(217, 164, 58, 0.18); color: #F3D08A;
        border: 1px solid rgba(217, 164, 58, 0.45); border-radius: 999px; padding: 0.1rem 0.7rem;
        font-size: 0.8rem; margin-left: 0.5rem; }
    /* Onglets */
    [data-baseweb="tab"] p { font-weight: 600; }
    [data-testid="stSidebar"] hr { border-color: #2E4A78; }
    [data-testid="stExpander"] details { background: #FFFFFF; border-radius: 12px; }
    [data-testid="stDataFrame"] { border-radius: 10px; overflow: hidden; }
    </style>
    """,
    unsafe_allow_html=True,
)

# --------------------------------------------------------------------------- mot de passe
if config.APP_PASSWORD and not st.session_state.get("connecte"):
    _, centre, _ = st.columns([1, 2, 1])
    centre.image(logos.LOGO_COULEUR, width=240)
    centre.markdown("### Suivi des salariés CDD")
    mdp = centre.text_input("Mot de passe", type="password")
    if mdp:
        if hmac.compare_digest(mdp.encode(), config.APP_PASSWORD.encode()):
            st.session_state["connecte"] = True
            st.rerun()
        centre.error("Mot de passe incorrect.")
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
    st.caption("Les autres colonnes (Net versé, MSA, notes…) sont copiées telles quelles.")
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


# --------------------------------------------------------------------------- barre latérale
onglets = list(dict.fromkeys(t.onglet for t in tables.values()))
with st.sidebar:
    st.image(C.LOGO_URL or logos.LOGO_BLANC, width=190)
    st.markdown('<p style="text-align:center;color:#D9A43A;letter-spacing:.18em;font-size:.72rem;'
                'font-weight:600;margin:.2rem 0 1rem">SUIVI DES SALARIÉS CDD</p>', unsafe_allow_html=True)
    a_ouvrir = st.session_state.pop("onglet_a_ouvrir", None)
    if a_ouvrir in onglets:
        st.session_state["onglet"] = a_ouvrir
    onglet = st.selectbox("Mois (onglet)", onglets, key="onglet")
    if st.button("Nouveau mois", icon=":material/calendar_add_on:", width="stretch"):
        fenetre_nouveau_mois(onglets, onglet)
    du_mois = {k: t for k, t in tables.items() if t.onglet == onglet}
    noms = [t.nom for t in du_mois.values()]
    nom = st.radio("Entreprise", noms)
    cle = sheets.cle_table(onglet, nom)
    table = tables[cle]
    st.divider()
    if st.button("Actualiser", icon=":material/refresh:", width="stretch"):
        actualiser()
    st.link_button("Ouvrir le Google Sheet", classeur.url, icon=":material/open_in_new:", width="stretch")
    st.caption("Données relues toutes les 60 s, ou avec « Actualiser ».")

types_connus = sorted(
    set(C.TYPES_SALARIE)
    | {v for t in tables.values() if C.COL_TYPE in t.colonnes for v in t.df[C.COL_TYPE] if not sheets.vide(v)}
)

nb = len(table.salaries)
st.markdown(
    f'<div class="bandeau"><p class="titre">{html.escape(nom)}<span class="puce">{nb} salarié{"s" if nb > 1 else ""}'
    f'</span></p><div class="trait"></div><p class="sous">{html.escape(onglet)}</p></div>',
    unsafe_allow_html=True,
)
tab_dash, tab_saisie, tab_ia = st.tabs([":material/dashboard: Tableau de bord", ":material/edit: Saisie", ":material/smart_toy: Assistant IA"])

# --------------------------------------------------------------------------- tableau de bord
with tab_dash:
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
with tab_saisie:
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
                            actualiser()
                    except ValueError as err:
                        st.error(str(err))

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
with tab_ia:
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
