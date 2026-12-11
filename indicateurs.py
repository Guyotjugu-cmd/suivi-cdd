"""Calcul des indicateurs du tableau de bord (aucune dépendance à Streamlit)."""
from __future__ import annotations

import pandas as pd

import config
from sheets import norm, vide


def _num(df: pd.DataFrame, col: str) -> pd.Series:
    if col not in df.columns:
        return pd.Series(0.0, index=df.index)
    return pd.to_numeric(df[col], errors="coerce").fillna(0.0)


def salaries(df: pd.DataFrame) -> pd.DataFrame:
    return df[~df[config.COL_NOM].map(vide).astype(bool)]


def en_contrat(df: pd.DataFrame) -> pd.Series:
    if config.COL_CONTRAT not in df.columns:
        return pd.Series(False, index=df.index)
    return df[config.COL_CONTRAT].map(lambda v: norm(v) == "oui").astype(bool)


def _gd_r(df: pd.DataFrame) -> pd.Series:
    """GD + R : la colonne du Sheet si elle existe, sinon GD + R recalculé."""
    if config.COL_GD_R in df.columns:
        return _num(df, config.COL_GD_R)
    return _num(df, config.COL_GD) + _num(df, config.COL_R)


def indemnites(df: pd.DataFrame) -> pd.DataFrame:
    """Détail des indemnités (grand déplacement, repas, transport) par salarié."""
    s = salaries(df)
    out = pd.DataFrame({
        config.COL_NOM: s[config.COL_NOM],
        "Jours": _num(s, config.COL_JOURS),
        "Grand déplacement": _num(s, config.COL_GD),
        "Repas": _num(s, config.COL_R),
        "GD + R": _gd_r(s),
        "Transport": _num(s, config.COL_TRANSPORT),
    })
    if "Tableau" in s.columns:
        out.insert(0, "Tableau", s["Tableau"])
    out["Total indemnités"] = out["GD + R"] + out["Transport"]
    est = _num(s, config.COL_EST)
    out["% estimation"] = (out["Total indemnités"] / est.where(est > 0) * 100).round(1)
    return out.sort_values("Total indemnités", ascending=False)


def heures(df: pd.DataFrame) -> pd.DataFrame:
    s = salaries(df)
    out = pd.DataFrame({config.COL_NOM: s[config.COL_NOM], "Jours": _num(s, config.COL_JOURS),
                        "Heures / jour": _num(s, config.COL_HJ), "Heures": _num(s, config.COL_HEURES),
                        "Semaines": _num(s, config.COL_SEM)})
    return out.sort_values("Heures", ascending=False)


def paie(df: pd.DataFrame) -> pd.DataFrame:
    s = salaries(df)
    out = pd.DataFrame({config.COL_NOM: s[config.COL_NOM], "Acomptes": _num(s, config.COL_ACP),
                        "Estimation": _num(s, config.COL_EST), "Net versé": _num(s, config.COL_NET),
                        "BS finale": _num(s, config.COL_BS)})
    out["Reste (BS − acomptes)"] = out["BS finale"] - out["Acomptes"]
    return out.sort_values("BS finale", ascending=False)


def kpis(df: pd.DataFrame) -> dict:
    s = salaries(df)
    heures = _num(s, config.COL_HEURES).sum()
    estimation = _num(s, config.COL_EST).sum()
    bs = _num(s, config.COL_BS).sum()
    return {
        "nb_salaries": int(len(s)),
        "nb_en_contrat": int(en_contrat(s).sum()),
        "jours": float(_num(s, config.COL_JOURS).sum()),
        "acp": float(_num(s, config.COL_ACP).sum()),
        "heures": float(heures),
        "estimation": float(estimation),
        "net_verse": float(_num(s, config.COL_NET).sum()),
        "bs_finale": float(bs),
        "ecart": float(estimation - bs),
        "gd": float(_num(s, config.COL_GD).sum()),
        "repas": float(_num(s, config.COL_R).sum()),
        "transport": float(_num(s, config.COL_TRANSPORT).sum()),
        "gd_r": float(_gd_r(s).sum()),
        "indemnites": float((_gd_r(s) + _num(s, config.COL_TRANSPORT)).sum()),
        "cout_heure": float(estimation / heures) if heures else 0.0,
    }


def par_type(df: pd.DataFrame) -> pd.DataFrame:
    s = salaries(df).copy()
    if config.COL_TYPE not in s.columns or s.empty:
        return pd.DataFrame(columns=[config.COL_TYPE, "Salariés", "Heures", "Estimation", "Net versé", "BS finale"])
    s[config.COL_TYPE] = s[config.COL_TYPE].map(lambda v: "Non renseigné" if vide(v) else v)
    s["_h"] = _num(s, config.COL_HEURES)
    s["_e"] = _num(s, config.COL_EST)
    s["_n"] = _num(s, config.COL_NET)
    s["_b"] = _num(s, config.COL_BS)
    g = s.groupby(config.COL_TYPE).agg(
        Salariés=(config.COL_NOM, "count"), Heures=("_h", "sum"), Estimation=("_e", "sum"),
        **{"Net versé": ("_n", "sum"), "BS finale": ("_b", "sum")},
    )
    return g.reset_index()


def ecarts(df: pd.DataFrame) -> pd.DataFrame:
    """Écart Estimation / BS finale par salarié (uniquement quand le BS final est renseigné)."""
    s = salaries(df).copy()
    s["Estimation"] = _num(s, config.COL_EST)
    s["BS finale"] = _num(s, config.COL_BS)
    s = s[s["BS finale"] > 0].copy()
    s["Écart"] = s["Estimation"] - s["BS finale"]
    s["Écart %"] = (s["Écart"] / s["BS finale"] * 100).round(1)
    cols = [c for c in ("Tableau", config.COL_NOM) if c in s.columns] + ["Estimation", "BS finale", "Écart", "Écart %"]
    return s[cols].sort_values("Écart %", key=lambda x: x.abs(), ascending=False)


def par_entreprise(tables: dict) -> pd.DataFrame:
    """Une ligne par tableau (entreprise) + une ligne Total."""
    lignes = []
    for t in tables.values():
        k = kpis(t.df)
        lignes.append({"Entreprise": t.nom, "Salariés": k["nb_salaries"], "Heures": k["heures"],
                       "Acomptes": k["acp"], "Estimation": k["estimation"], "Net versé": k["net_verse"],
                       "BS finale": k["bs_finale"], "Grand déplacement": k["gd"], "Repas": k["repas"],
                       "Transport": k["transport"], "Indemnités": k["indemnites"]})
    df = pd.DataFrame(lignes)
    if len(df) > 1:
        tot = df.drop(columns=["Entreprise"]).sum()
        df = pd.concat([df, pd.DataFrame([{"Entreprise": "Total", **tot.to_dict()}])], ignore_index=True)
    return df


def _liste(noms: list[str], maxi: int = 6) -> str:
    noms = [str(x) for x in noms]
    return ", ".join(noms[:maxi]) + (f" et {len(noms) - maxi} autre(s)" if len(noms) > maxi else "")


def alertes(df: pd.DataFrame) -> list[tuple[str, str]]:
    """Contrôles de cohérence, regroupés. Renvoie [(niveau, message)], niveau = 'warning' ou 'info'."""
    out: list[tuple[str, str]] = []
    s = salaries(df)
    groupes = [("", s)] if "Tableau" not in s.columns else [(f" ({k})", g) for k, g in s.groupby("Tableau")]

    for suffixe, g in groupes:
        noms = g[config.COL_NOM].map(norm)
        for nom in sorted(set(noms[noms.duplicated(keep=False)])):
            lignes = ", ".join(str(int(x)) for x in g.loc[noms == nom, "_ligne"])
            out.append(("warning", f"Nom en double « {nom.title()} » (lignes {lignes}){suffixe}."))

    if config.COL_TYPE in s.columns:
        sans_type = s.loc[s[config.COL_TYPE].map(vide), config.COL_NOM].tolist()
        if sans_type:
            out.append(("info", f"Type non renseigné pour {len(sans_type)} salarié(s) : {_liste(sans_type)}."))

    if config.COL_CONTRAT in s.columns:
        sans_h = s.loc[en_contrat(s) & (_num(s, config.COL_HEURES) == 0), config.COL_NOM].tolist()
        if sans_h:
            out.append(("info", f"{len(sans_h)} salarié(s) en contrat sans heures saisies : {_liste(sans_h)}."))

    vides = df[df[config.COL_NOM].map(vide)]
    for _, r in vides.iterrows():
        saisie = [c for c in config.COLONNES_EDITABLES if c != config.COL_NOM and c in df.columns and not vide(r[c]) and r[c] != 0]
        if saisie:
            suffixe = f" ({r['Tableau']})" if "Tableau" in df.columns else ""
            out.append(("warning", f"Ligne {int(r['_ligne'])}{suffixe} sans nom mais avec des données ({', '.join(saisie)})."))

    e = ecarts(df)
    for _, r in e[e["Écart %"].abs() > config.SEUIL_ECART_PCT].iterrows():
        out.append(("warning", f"{r[config.COL_NOM]} : estimation et BS finale diffèrent de {r['Écart %']:+.1f} %."))
    return out


def fmt_eur(x: float, decimales: int = 2) -> str:
    return f"{x:,.{decimales}f}".replace(",", "\u202f").replace(".", ",") + " €"


def fmt_nb(x: float, decimales: int = 1) -> str:
    return f"{x:,.{decimales}f}".replace(",", " ").replace(".", ",")
