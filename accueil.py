"""Liste « À faire » de l'accueil : ce qui demande une action, le plus urgent d'abord (sans Streamlit)."""
from __future__ import annotations

from datetime import date

import pandas as pd

import bulletins as bu
import config
import indicateurs as ind
import isanet as isa
from sheets import MOIS, Table, norm

URGENT, A_CORRIGER, A_COMPLETER, SUIVI = 0, 1, 2, 3


def _pluriel(n: int, mot: str) -> str:
    return f"{n} {mot}{'s' if n > 1 else ''}"


def _noms(t: Table) -> dict[str, str]:
    return {norm(n): str(n).strip() for n in t.salaries[config.COL_NOM] if str(n).strip()}


def _liste(noms: list[str], maxi: int = 4) -> str:
    return ", ".join(noms[:maxi]) + (f" et {len(noms) - maxi} autre(s)" if len(noms) > maxi else "")


def _de_mois(periode: tuple[int, int] | None) -> str:
    """« de novembre », « d'octobre », ou rien si le mois n'est pas connu."""
    if not periode or not 1 <= periode[1] <= 12:
        return ""
    mois = MOIS[periode[1] - 1]
    return f" d'{mois}" if mois[0] in "aeiou" else f" de {mois}"


def sans_bs(t: Table) -> list[str]:
    s = t.salaries
    if config.COL_BS not in s.columns:
        return []
    return [str(n).strip() for n, v in zip(s[config.COL_NOM], pd.to_numeric(s[config.COL_BS], errors="coerce").fillna(0))
            if v <= 0]


def a_faire(mois: str, tableaux: list[Table], precedents: list[Table] = (), periode_prec: tuple[int, int] | None = None,
            docs: dict[str, dict | None] | None = None, ventes: list[dict] = (), devis: list[dict] = (),
            jour: date | None = None, periode: tuple[int, int] | None = None, imports: list[dict] = ()) -> list[dict]:
    """[{poids, entreprise, titre, texte, bouton, page, choix}]. `docs` : documents archivés par entreprise (None = pas encore
    lus). DPAE et bulletins ne sont signalés que si l'entreprise en a déjà classé : sinon l'outil n'est pas utilisé."""
    docs = docs or {}
    jour = jour or date.today()
    # avant le 20 du mois, des heures pas encore saisies sont normales
    trop_tot = periode is not None and (periode > (jour.year, jour.month)
                                        or (periode == (jour.year, jour.month) and jour.day < 20))
    out: list[dict] = []

    def ajouter(poids, nom, titre, texte, bouton, page, **choix):
        out.append({"poids": poids, "entreprise": nom, "titre": titre, "texte": texte, "bouton": bouton, "page": page,
                    "choix": {"entreprise": nom, **choix}})

    for t in precedents:
        manque = sans_bs(t)
        if manque:
            ajouter(URGENT, t.nom, f"Terminer {_pluriel(len(manque), 'bulletin')}{_de_mois(periode_prec)}",
                    f"BS final manquant pour {_liste(manque)}.", "Terminer", "saisie", onglet=t.onglet)

    for t in tableaux:
        k = isa.indicateurs(isa.de(ventes, t.nom), jour)
        if k["nb_retard"]:
            ajouter(URGENT, t.nom, f"Relancer {_pluriel(k['nb_retard'], 'facture')} en retard",
                    f"Il reste {ind.fmt_eur(k['retard'], 0)} à encaisser, d'après le dernier import Isanet.",
                    "Voir les factures", "dossier", dossier_partie="ventes")
        al = ind.alertes(t.df)
        rouges, bleus = [m for n, m in al if n == "warning"], [m for n, m in al if n != "warning"
                                                                    and not (trop_tot and "sans heures saisies" in m)]
        if rouges:
            ajouter(A_CORRIGER, t.nom, f"Corriger {_pluriel(len(rouges), 'point')} dans la saisie", " ".join(rouges[:2])
                    + (f" Et {len(rouges) - 2} autre(s) point(s)." if len(rouges) > 2 else ""),
                    "Corriger", "saisie")
        if bleus:
            ajouter(A_COMPLETER, t.nom, "Compléter la saisie", " ".join(bleus), "Compléter", "saisie")

        fichiers = (docs.get(t.nom) or {}).get("fichiers", [])
        neufs = isa.a_importer(fichiers, isa.de(imports, t.nom))
        if neufs:
            ajouter(A_CORRIGER, t.nom, f"Importer {_pluriel(len(neufs), 'export')} Isanet", "Dans le dossier Isanet du "
                    f"Drive : {_liste([d.get('nom', '') for d in neufs], 3)}.", "Importer", "docs", choix_vue_docs="dossier")
        attente = [d for d in fichiers if d.get("axe") == "a_classer" and d.get("id")]
        if attente:
            ajouter(A_CORRIGER, t.nom, f"Classer {_pluriel(len(attente), 'document')}", "Dans le dossier « À classer » du "
                    f"Drive : {_liste([d.get('nom', '') for d in attente], 3)}.", "Classer", "docs", choix_vue_docs="classer")
        salaries = [d for d in fichiers if d.get("axe") == "salaries"]

        def genre(d):
            return (d.get("description") or "").split(" · ")[0].split("\n")[0]
        dpae = {norm(d.get("salarie", "")) for d in salaries if genre(d) == "DPAE"}
        if dpae:
            manque = [n for c, n in _noms(t).items() if c not in dpae]
            if manque:
                ajouter(A_CORRIGER, t.nom, f"Classer {len(manque)} DPAE manquante{'s' if len(manque) > 1 else ''}",
                        f"Pas encore de DPAE classée pour {_liste(manque)}.", "Classer", "archives", archive_axe="salaries")
        bulletins = [d for d in salaries if genre(d) == bu.TYPE]
        prec = next((p for p in precedents if config.meme_entreprise(p.nom, t.nom)), None)
        if bulletins and prec is not None and periode_prec:
            ont = {norm(d.get("salarie", "")) for d in bulletins
                   if (bu.periode_du_nom(d.get("nom", "")) or bu.periode_de_description(d.get("description", "")))
                   == periode_prec}
            manque = [n for c, n in _noms(prec).items() if c not in ont]
            if manque:
                ajouter(A_COMPLETER, t.nom, f"Classer {_pluriel(len(manque), 'bulletin')}{_de_mois(periode_prec)}",
                        f"Pas encore classé pour {_liste(manque)}.", "Classer", "archives", onglet=prec.onglet,
                        archive_axe="bulletins")
        vieux = [d for d in isa.suivi_devis(isa.de(devis, t.nom), isa.de(ventes, t.nom), jour)
                 if d["État"] == "En attente" and (d["Jours"] or 0) > 30]
        if vieux:
            ajouter(SUIVI, t.nom, f"Relancer {len(vieux)} devis", "En attente depuis plus de 30 jours, pour "
                    f"{ind.fmt_eur(isa.somme(vieux, 'HT'), 0)} HT.", "Voir les devis", "dossier", dossier_partie="ventes")
    return sorted(out, key=lambda x: x["poids"])
