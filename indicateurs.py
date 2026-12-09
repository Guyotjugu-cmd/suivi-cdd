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
    return df[~df[config.COL_NOM].map(vide)]


def en_contrat(df: pd.DataFrame) -> pd.Series:
    if config.COL_CONTRAT not in df.columns:
        return pd.Series(False, index=df.index)
    return df[config.COL_CONTRAT].map(lambda v: norm(v) == "oui")


def kpis(df: pd.DataFrame) -> dict:
    s = salaries(df)
    heures = _num(s, config.COL_HEURES).sum()
    estimation = _num(s, config.COL_EST).sum()
    bs = _num(s, config.COL_BS).sum()
    return {
        "nb_salaries": int(len(s)),
        "nb_en_contrat": int(en_contrat(s).sum()),
        "jours": float(_num(s, config.COL_JOURS).sum()),
        "heures": float(heures),
        "estimation": float(estimation),
        "net_verse": float(_num(s, config.COL_NET).sum()),
        "bs_finale": float(bs),
        "ecart": float(estimation - bs),
        "transport": float(_num(s, config.COL_TRANSPORT).sum()),
        "gd_r": float(_num(s, config.COL_GD_R).sum()),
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
    s = s[s["BS finale"] > 0]
    s["Écart"] = s["Estimation"] - s["BS finale"]
    s["Écart %"] = (s["Écart"] / s["BS finale"] * 100).round(1)
    cols = [c for c in ("Feuille", config.COL_NOM) if c in s.columns] + ["Estimation", "BS finale", "Écart", "Écart %"]
    return s[cols].sort_values("Écart %", key=lambda x: x.abs(), ascending=False)


def alertes(df: pd.DataFrame) -> list[tuple[str, str]]:
    """Contrôles de cohérence. Renvoie [(niveau, message)], niveau = 'warning' ou 'info'."""
    out: list[tuple[str, str]] = []
    s = salaries(df)
    groupes = [("", s)] if "Feuille" not in s.columns else [(f" (feuille {k})", g) for k, g in s.groupby("Feuille")]

    for suffixe, g in groupes:
        noms = g[config.COL_NOM].map(norm)
        for nom in sorted(set(noms[noms.duplicated(keep=False)])):
            lignes = ", ".join(str(int(x)) for x in g.loc[noms == nom, "_ligne"])
            out.append(("warning", f"Nom en double « {nom.title()} » (lignes {lignes}){suffixe} : vérifiez que ce n'est pas une erreur de saisie."))

    for _, r in s.iterrows():
        nom = r[config.COL_NOM]
        if config.COL_TYPE in s.columns and vide(r[config.COL_TYPE]):
            out.append(("warning", f"{nom} : type de salarié non renseigné."))
        if en_contrat(pd.DataFrame([r])).iloc[0] and _num(pd.DataFrame([r]), config.COL_HEURES).iloc[0] == 0:
            out.append(("info", f"{nom} : en contrat mais 0 heure comptabilisée."))

    vides = df[df[config.COL_NOM].map(vide)]
    for _, r in vides.iterrows():
        saisie = [c for c in config.COLONNES_EDITABLES if c != config.COL_NOM and c in df.columns and not vide(r[c]) and r[c] != 0]
        if saisie:
            suffixe = f" (feuille {r['Feuille']})" if "Feuille" in df.columns else ""
            out.append(("info", f"Ligne {int(r['_ligne'])}{suffixe} sans nom mais avec des données ({', '.join(saisie)}) : à vérifier."))

    e = ecarts(df)
    for _, r in e[e["Écart %"].abs() > config.SEUIL_ECART_PCT].iterrows():
        out.append(("warning", f"{r[config.COL_NOM]} : estimation et BS finale diffèrent de {r['Écart %']:+.1f} %."))
    return out


def fmt_eur(x: float) -> str:
    return f"{x:,.2f}".replace(",", " ").replace(".", ",") + " €"


def fmt_nb(x: float, decimales: int = 1) -> str:
    return f"{x:,.{decimales}f}".replace(",", " ").replace(".", ",")
