"""Assistant IA (optionnel) : un agent qui lit vos données et PROPOSE des modifications.

Règle de sécurité : l'agent n'écrit jamais lui-même dans le Google Sheet. Il dépose des
"propositions" que vous validez une par une dans l'application, qui les applique ensuite
avec les mêmes protections que la saisie manuelle (colonnes autorisées, pas de formules
écrasées, détection des conflits).

Confidentialité : quand l'onglet « Assistant IA » est utilisé, les données des salariés
lues par l'agent sont envoyées à l'API Anthropic. N'activez pas la clé API si vous ne le souhaitez pas.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import config
from sheets import Classeur, Modif, Table, vide

SYSTEME = f"""Tu es l'assistant de suivi des salariés en CDD d'une exploitation. Tu réponds en français, de façon brève.
Tu travailles sur un Google Sheet. Chaque onglet (un mois, ex. « BS Décembre ») contient un tableau de salariés par entreprise (ex. LIN, RCN VITICOL). Un tableau est désigné par « onglet › entreprise », ex. « BS Décembre › LIN ».

Règles :
- Appelle toujours `lire_donnees` avant de répondre à une question chiffrée ou de proposer une modification. N'invente jamais de chiffres.
- Tu ne peux PAS modifier le Google Sheet directement : utilise `proposer_ajout`, `proposer_modification` ou `proposer_suppression`. L'utilisateur validera chaque proposition dans l'application.
- Colonnes modifiables : {', '.join(config.COLONNES_EDITABLES)}. Les autres colonnes sont des calculs du Sheet (lecture seule).
- Identifie un salarié par son numéro de `ligne` (fourni par `lire_donnees`), car des noms peuvent être en double.
- Les nombres s'écrivent avec un point décimal (ex. 7.5). « EN contrat » vaut OUI ou NON.
- Si la demande est ambiguë, pose une question avant de proposer quoi que ce soit.
- Après avoir déposé des propositions, résume-les en une phrase et rappelle de les valider.
"""

OUTILS = [
    {
        "name": "lire_donnees",
        "description": "Renvoie les salariés (toutes colonnes, y compris les colonnes calculées) d'un tableau, avec leur numéro de ligne, plus la liste des lignes libres.",
        "input_schema": {
            "type": "object",
            "properties": {"feuille": {"type": "string", "description": "Tableau « onglet › entreprise » (optionnel : tous les tableaux si omis)"}},
        },
    },
    {
        "name": "proposer_ajout",
        "description": "Propose d'ajouter un salarié dans la première ligne libre d'un tableau (« onglet › entreprise »).",
        "input_schema": {
            "type": "object",
            "properties": {
                "feuille": {"type": "string"},
                "valeurs": {"type": "object", "description": "Colonne -> valeur. Doit contenir 'Salarié'."},
            },
            "required": ["feuille", "valeurs"],
        },
    },
    {
        "name": "proposer_modification",
        "description": "Propose de modifier une cellule de saisie d'un salarié existant.",
        "input_schema": {
            "type": "object",
            "properties": {
                "feuille": {"type": "string"},
                "ligne": {"type": "integer", "description": "Numéro de ligne dans le Google Sheet"},
                "colonne": {"type": "string"},
                "valeur": {"description": "Nouvelle valeur (nombre ou texte)"},
            },
            "required": ["feuille", "ligne", "colonne", "valeur"],
        },
    },
    {
        "name": "proposer_suppression",
        "description": "Propose de vider la ligne d'un salarié (ses cellules de saisie sont effacées, les formules restent).",
        "input_schema": {
            "type": "object",
            "properties": {"feuille": {"type": "string"}, "ligne": {"type": "integer"}},
            "required": ["feuille", "ligne"],
        },
    },
]


@dataclass
class Proposition:
    type: str  # 'ajout' | 'modification' | 'suppression'
    feuille: str
    ligne: int | None = None
    colonne: str | None = None
    valeur: Any = None
    valeurs: dict[str, Any] = field(default_factory=dict)
    salarie: str = ""

    def resume(self) -> str:
        if self.type == "ajout":
            détail = ", ".join(f"{k} = {v}" for k, v in self.valeurs.items())
            return f"➕ Ajouter dans « {self.feuille} » : {détail}"
        if self.type == "modification":
            return f"✏️ « {self.feuille} » – {self.salarie} (ligne {self.ligne}) : {self.colonne} → {self.valeur}"
        return f"🗑️ « {self.feuille} » – vider la ligne {self.ligne} ({self.salarie})"


class AgentIA:
    def __init__(self, client, tables: dict[str, Table], modele: str | None = None):
        self.client = client
        self.tables = tables
        self.modele = modele or config.ANTHROPIC_MODEL
        self.propositions: list[Proposition] = []

    # -- outils -----------------------------------------------------------------------
    def _table(self, feuille: str) -> Table:
        if feuille not in self.tables:
            raise ValueError(f"Tableau inconnu « {feuille} ». Tableaux disponibles : {', '.join(self.tables)}")
        return self.tables[feuille]

    def _ligne_salarie(self, t: Table, ligne: int) -> str:
        sel = t.df[t.df["_ligne"] == ligne]
        if sel.empty or vide(sel.iloc[0][config.COL_NOM]):
            raise ValueError(f"La ligne {ligne} ne contient pas de salarié.")
        return str(sel.iloc[0][config.COL_NOM])

    def _lire(self, feuille: str | None = None) -> dict:
        out = {}
        for titre in ([feuille] if feuille else list(self.tables)):
            t = self._table(titre)
            lignes = []
            for _, r in t.salaries.iterrows():
                d = {"ligne": int(r["_ligne"])}
                for c in t.colonnes:
                    v = r[c]
                    d[c] = None if vide(v) else (round(float(v), 2) if isinstance(v, float) else v)
                lignes.append(d)
            out[titre] = {"salaries": lignes, "lignes_libres": t.lignes_libres[:5], "nb_lignes_libres": len(t.lignes_libres)}
        return out

    def _executer(self, nom: str, a: dict) -> Any:
        if nom == "lire_donnees":
            return self._lire(a.get("feuille"))
        t = self._table(a["feuille"])
        if nom == "proposer_ajout":
            valeurs = {k: v for k, v in a["valeurs"].items() if k in config.COLONNES_EDITABLES}
            if vide(valeurs.get(config.COL_NOM)):
                raise ValueError("Le nom du salarié est obligatoire.")
            if not t.lignes_libres:
                raise ValueError("Aucune ligne libre dans ce tableau.")
            self.propositions.append(Proposition("ajout", a["feuille"], valeurs=valeurs, salarie=str(valeurs[config.COL_NOM])))
        elif nom == "proposer_modification":
            if a["colonne"] not in config.COLONNES_EDITABLES:
                raise ValueError(f"Colonne non modifiable : {a['colonne']}. Colonnes modifiables : {', '.join(config.COLONNES_EDITABLES)}")
            salarie = self._ligne_salarie(t, int(a["ligne"]))
            self.propositions.append(Proposition("modification", a["feuille"], int(a["ligne"]), a["colonne"], a["valeur"], salarie=salarie))
        elif nom == "proposer_suppression":
            salarie = self._ligne_salarie(t, int(a["ligne"]))
            self.propositions.append(Proposition("suppression", a["feuille"], int(a["ligne"]), salarie=salarie))
        else:
            raise ValueError(f"Outil inconnu : {nom}")
        return {"ok": True, "message": "Proposition enregistrée ; l'utilisateur doit la valider dans l'application."}

    # -- conversation -----------------------------------------------------------------
    def repondre(self, historique: list[dict], question: str, max_tours: int = 8) -> str:
        """Ajoute la question à `historique` (liste de messages API), fait tourner la boucle
        d'outils et renvoie le texte final. `historique` est modifié sur place."""
        historique.append({"role": "user", "content": question})
        for _ in range(max_tours):
            rep = self.client.messages.create(
                model=self.modele, max_tokens=2000, system=SYSTEME, tools=OUTILS, messages=historique
            )
            historique.append({"role": "assistant", "content": rep.content})
            if rep.stop_reason != "tool_use":
                return "".join(b.text for b in rep.content if b.type == "text").strip()
            resultats = []
            for b in rep.content:
                if b.type != "tool_use":
                    continue
                try:
                    contenu, erreur = json.dumps(self._executer(b.name, b.input), ensure_ascii=False, default=str), False
                except Exception as e:  # l'erreur est renvoyée à l'agent pour qu'il se corrige
                    contenu, erreur = f"Erreur : {e}", True
                resultats.append({"type": "tool_result", "tool_use_id": b.id, "content": contenu, "is_error": erreur})
            historique.append({"role": "user", "content": resultats})
        return "Je n'ai pas réussi à terminer (trop d'étapes). Reformulez ou précisez la demande."


def appliquer(classeur: Classeur, p: Proposition):
    """Applique une proposition validée par l'utilisateur. Renvoie un Rapport."""
    if p.type == "ajout":
        _, rapport = classeur.ajouter_salarie(p.feuille, p.valeurs)
        return rapport
    t = classeur.lire(p.feuille)
    idx = t.df.set_index("_ligne")
    if p.ligne not in idx.index:
        from sheets import Rapport
        return Rapport(conflits=[f"ligne {p.ligne} introuvable"])
    if p.type == "suppression":
        return classeur.vider_ligne(p.feuille, p.ligne, p.salarie)
    return classeur.ecrire(p.feuille, [Modif(p.ligne, p.colonne, idx.at[p.ligne, p.colonne], p.valeur, p.salarie)])
