"""Agent de classement : propose le type, le nom, la date et les montants d'un document du dossier « À classer ».

Tout se passe dans l'application (texte des PDF, Tesseract pour les photos) : rien n'est envoyé à une IA.
L'agent propose seulement ; aucun document n'est rangé sans l'accord de l'utilisateur.
"""
from __future__ import annotations

import re
from datetime import date

import bulletins as bu
import lecture as lec
from dossier import tiers_du_nom

PRET, A_VERIFIER, A_COMPLETER = "✅ Prêt", "⚠️ À vérifier", "❌ À compléter"
DPAE, CONTRAT, BULLETIN, AUTRE_SALARIE = "DPAE", "Contrat de travail", bu.TYPE, "Autre document salarié"
FACTURE, TICKET, FRAIS, AUTRE = "Facture", "Ticket de caisse", "Note de frais", "Autre"
TYPES_SALARIE = [BULLETIN, DPAE, CONTRAT, AUTRE_SALARIE]  # archives privées uniquement, jamais le dossier partagé
TYPES_ACHAT = [FACTURE, TICKET, FRAIS]
TYPES = TYPES_ACHAT + [AUTRE] + TYPES_SALARIE

_BULLETIN = re.compile(r"bulletin de (?:paie|salaire)|bulletin de paye|net a payer avant impot|net imposable|net social")
_DPAE = re.compile(r"declaration prealable a l.?embauche|\bdpae\b")
_CONTRAT = re.compile(r"contrat (?:de travail|a duree (?:in)?determinee|saisonnier|vendanges?)|periode d.?essai")
_PERSONNEL = re.compile(r"carte (?:nationale d.?identite|vitale|de sejour)|titre de sejour|passeport|permis de conduire|"
                        r"releve d.?identite bancaire|attestation (?:de droits|vitale)|arret de travail|visite medicale|"
                        r"certificat de travail|solde de tout compte|numero de securite sociale")
_FRAIS = re.compile(r"note de frais|frais professionnels|remboursement de frais")
_FACTURE = re.compile(r"\bfactures?\b|\bavoir n|\binvoice\b")
_TICKET = re.compile(r"ticket|\bcaisse\b|carte bancaire|merci de votre visite|a bientot|\bpompe\b|\bcaissi|\bclient n|"
                     r"transaction|debit\b|\bcb\b")

# enseignes courantes : cherchées seulement en haut du document (« orange » ou « total » sont aussi des mots)
ENSEIGNES = ["Intermarché", "Carrefour", "E.Leclerc", "Leclerc", "Lidl", "Aldi", "Auchan", "Super U", "Hyper U", "Casino",
             "Cora", "Monoprix", "TotalEnergies", "Avia", "Esso", "Shell", "Orange", "SFR", "Bouygues Telecom", "EDF", "Engie",
             "Amazon", "PayPal", "Leroy Merlin", "Castorama", "Bricomarché", "Brico Dépôt", "Point P", "Gamm Vert", "Norauto",
             "Feu Vert", "Midas", "Euromaster", "Ibis", "Booking", "Airbnb", "La Poste", "Decathlon", "Action", "Metro",
             "Groupama", "MMA", "Axa", "Allianz", "Vinci Autoroutes", "Sanef", "APRR"]
_BANALS = re.compile(r"factur|ticket|client|duplicata|\bpage\b|siret|siren|\btel\b|telephone|bienvenue|merci|\bdate\b|\brue\b|"
                     r"avenue|boulevard|chemin|\broute\b|cedex|france|total|montant|adresse|commande|www|@|http|description|"
                     r"designation|\btva\b|\bdevis\b|livraison|numero|carte|transaction|copie|original|reference|"
                     r"destinataire|emetteur|vendeur|cher\b|bonjour|\bobjet\b|cheque|especes|caisse|heure|document")
_FORMES = re.compile(r"\b(?:sarl|sas|sasu|eurl|earl|scea|scev|gaec|sci|snc|ets|etablissements|s\.a\.s|s\.a\.r\.l)\b")
_NOM_VIDE = re.compile(r"\b(?:img|image|images|photo|photos|pxl|dsc|dscn|scan|scans|scanne|numerisation|numerise|document|"
                       r"documents|doc|docs|fichier|file|sans titre|untitled|capture|decran|ecran|screenshot|whatsapp|"
                       r"facture|factures|ticket|tickets|caisse|note de frais|recu|copie|copy|new|nouveau|pdf|jpg|jpeg|png|"
                       r"heic|le|la|du|de|des|at|invoice|avoir|autre|n|no|num|numero|telechargement|download|bulletin|salaire|"
                       r"paie|page)\b")
_MOIS_LETTRES = [("janvier", "janv"), ("fevrier", "fevr"), ("mars",), ("avril", "avr"), ("mai",), ("juin",),
                 ("juillet", "juil"), ("aout",), ("septembre", "sept"), ("octobre", "oct"), ("novembre", "nov"),
                 ("decembre", "dec")]
_MOIS_NUM = {m: i for i, noms in enumerate(_MOIS_LETTRES, 1) for m in noms}
_DATE = re.compile(r"(?<![\d.,/-])(\d{1,2})\s?([/.\-])\s?(\d{1,2})\s?\2\s?(20\d\d|\d\d)(?!\d|[.,/-]\d)|(?<!\d)(20\d\d)-(\d\d)-(\d\d)(?!\d)|"
                   r"(?<!\d)(\d{1,2})(?:er)?[ .\-]+(" + "|".join(sorted(_MOIS_NUM, key=len, reverse=True))
                   + r")\.?[ \-]+(20\d\d)(?!\d)")
_BONNE_DATE = re.compile(r"\bdate\b|factur|emis|\ble\b|ticket|vente|achat")
_AUTRE_DATE = re.compile(r"echeance|a payer|avant le|livraison|naissance|\bnee?\b|valab|valid|expir|commande|periode|\bdu\b.*\bau\b|"
                         r"prelev|arrivee|depart|sejour|garantie|limite|contrat|capital|immatric|prochain|releve")


def _mots(t: str) -> str:
    """Texte sans accent ni ponctuation, pour comparer des noms."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", lec._simple(str(t or ""))).split())


def genre(texte: str, nom: str = "") -> tuple[str, bool]:
    """(type de document, sûr). Les documents de salariés passent d'abord : ils sont confidentiels."""
    t = " ".join(lec._simple(texte).split())
    n = _mots(nom)
    debut = t[:900]
    if _DPAE.search(debut) or re.search(r"\bdpae\b", n):
        return DPAE, True
    if len(set(_BULLETIN.findall(t))) >= 2 or re.search(r"bulletin de (?:paie|paye|salaire)", debut) \
            or re.search(r"bulletin|fiche de paie", n):
        return BULLETIN, True
    if _CONTRAT.search(debut) and not re.search(r"\bfacture (?:n|du)", debut):
        return CONTRAT, "salarie" in t or "employeur" in t
    if _PERSONNEL.search(debut) and not re.search(r"\bfacture (?:n|du)|total ttc", t):
        return AUTRE_SALARIE, False
    if _FRAIS.search(debut) or "note de frais" in n:
        return FRAIS, True
    if lec._RELEVE.search(t):
        return AUTRE, True
    if _FACTURE.search(t):
        ticket = re.search(r"ticket client|merci de votre visite", t) and not re.search(r"\bfacture (?:n|du)", t)
        return (TICKET if ticket else FACTURE), True
    if _TICKET.search(t):
        return TICKET, True
    if re.search(r"\btva\b|\bt\W?t\W?c\b", t):
        return FACTURE, False
    return (FACTURE if "facture" in n else TICKET if "ticket" in n else AUTRE), False


def dates(ligne: str) -> list[date]:
    out = []
    for m in _DATE.finditer(lec._simple(ligne)):
        if m[1]:
            j, mo, a = int(m[1]), int(m[3]), int(m[4])
        elif m[5]:
            a, mo, j = int(m[5]), int(m[6]), int(m[7])
        else:
            j, mo, a = int(m[8]), _MOIS_NUM[m[9]], int(m[10])
        try:
            out.append(date(a + 2000 if a < 100 else a, mo, j))
        except ValueError:
            continue
    return out


def date_document(texte: str, jour: date | None = None) -> tuple[date | None, bool]:
    """(date du document, sûr) : jamais dans le futur, et pas une échéance, une livraison ou une naissance."""
    jour = jour or date.today()
    lignes = [l for l in texte.splitlines() if l.strip()]
    notes: dict[date, int] = {}
    for i, l in enumerate(lignes):
        s = lec._simple(l)
        contexte = s if dates(l) and len(_mots(s)) > 14 else (lec._simple(lignes[i - 1]) + " " if i else "") + s
        for d in dates(l):
            if not (2015 <= d.year and d <= jour):
                continue
            n = 1 + (3 if _BONNE_DATE.search(contexte) else 0) - (4 if _AUTRE_DATE.search(contexte) else 0) \
                + (1 if i < 15 else 0) - (1 if (jour - d).days > 730 else 0)
            notes[d] = max(notes.get(d, -9), n)
    if not notes:
        return None, False
    haut = max(notes.values())
    meilleures = [d for d, n in notes.items() if n == haut]
    return meilleures[0], haut >= 1 and len(meilleures) == 1 and (haut >= 3 or len(notes) == 1)


def fournisseur(texte: str, nom: str = "", connus: list[str] = (), a_nous: list[str] = ()) -> tuple[str, bool]:
    """(fournisseur, sûr). `connus` : fournisseurs déjà enregistrés ; `a_nous` : nos entreprises, qui sont les clientes."""
    nous = {_mots(x) for x in a_nous if _mots(x)}
    du_nom = _du_nom(nom, nous)
    lignes = [l.strip() for l in texte.splitlines() if l.strip()]
    plat = [f" {_mots(l)} " for l in lignes]

    def cherche(noms, maxi_lignes):
        trouves = []
        for x in noms:
            m = _mots(x)
            if len(m) < 3 or m in nous or _NOM_VIDE.sub("", m).strip() == "":
                continue
            for i, l in enumerate(plat[:maxi_lignes]):
                if f" {m} " in l and (len(m) > 3 or re.search(rf"\b{re.escape(x.upper())}\b", lignes[i])):
                    trouves.append((i, -len(m), x))
                    break
        return min(trouves)[2] if trouves else ""

    if du_nom:  # l'utilisateur a nommé le fichier : on suit son nom, avec l'écriture déjà connue
        deja = next((x for x in list(connus) + ENSEIGNES if _mots(x) == _mots(du_nom)), "")
        return deja or du_nom, bool(deja) or f" {_mots(du_nom)} " in " ".join(plat)
    if x := cherche(connus, 40):
        return x, True
    if x := cherche(ENSEIGNES, 12):
        return x, True
    candidats = []
    for i, (l, p) in enumerate(zip(lignes[:12], plat)):
        s, m = lec._simple(l), p.strip()
        lettres = sum(c.isalpha() for c in l)
        if lettres < 3 or lettres < 0.6 * len(l.replace(" ", "")) or len(l) > 45 or _BANALS.search(s) \
                or any(f" {x} " in p for x in nous) or dates(l) or len(m.split()) > 6:
            continue
        candidats.append((0 if _FORMES.search(s) else 1, i, l))
    if not candidats:
        return "", False
    brut = re.split(r"\s{3,}", min(candidats)[2])[0]
    return re.sub(r"\s+", " ", re.sub(r"[^\w&'’. \-]+", " ", brut)).strip(" -.")[:60], False


def _du_nom(nom: str, nous: set[str]) -> str:
    """Le nom écrit par l'utilisateur dans le nom du fichier, ou '' s'il ne dit rien (« IMG_0752.jpeg »)."""
    brut = tiers_du_nom(nom)
    m = _mots(brut)
    reste = " ".join(w for w in _NOM_VIDE.sub(" ", m).split() if not any(c.isdigit() for c in w) and w not in bu._MOIS_PLATS)
    if len(reste) < 3 or reste in nous or re.fullmatch(r"[a-f ]+", reste):
        return ""
    gardes = [w for w in re.split(r"[\s_]+", brut) if _mots(w) and all(x in reste.split() for x in _mots(w).split())]
    return " ".join(gardes).strip(" -–_.")[:60]


def _vide(nom: str, detail: str) -> dict:
    return {"type": AUTRE, "nom": "", "date": None, "HT": None, "TVA": None, "TTC": None, "nature": "", "etat": A_COMPLETER,
            "detail": detail, "sans_tva": False}


def analyser(nom: str, contenu: bytes, salaries: list[str] = (), connus: list[str] = (), a_nous: list[str] = (),
             ttc: float | None = None, jour: date | None = None) -> dict:
    """{type, nom (fournisseur ou salarié), date, HT, TVA, TTC, nature, etat, detail, sans_tva} proposés."""
    texte = lec.texte_pdf(contenu)
    type_d, sur_t = genre(texte, nom)
    montants = {"HT": None, "TVA": None, "TTC": None}
    lu = None
    if type_d not in TYPES_SALARIE or not texte.strip():
        lu, texte = lec.lire_texte(contenu, ttc)
        type_d, sur_t = genre(texte, nom)
    if not texte.strip():
        return {**_vide(nom, (lu or {}).get("detail") or "Aucun texte lisible."), "nom": _du_nom(nom, set()),
                "date": date_du_fichier(nom, jour), "TTC": ttc}
    r = {"type": type_d, "nature": "", "sans_tva": False, **montants}
    doutes = [] if sur_t else ["type"]
    if type_d in TYPES_SALARIE:
        qui = bu.detecter_salarie(texte, list(salaries)) or bu.detecter_salarie(nom.replace("_", " "), list(salaries))
        r["nom"] = qui or ""
        if type_d == BULLETIN:
            p = bu.detecter_periode(texte) or bu.detecter_periode(nom)
            r["date"] = date(p[0], p[1], 1) if p and p[0] else None
        else:
            r["date"], sur_d = date_document(texte, jour)
            if r["date"] and not sur_d:
                doutes.append("date")
        manque = ([] if qui else ["salarié"]) + ([] if r["date"] else ["date"])
    else:
        r["nom"], sur_n = fournisseur(texte, nom, connus, a_nous)
        ecrite = date_du_fichier(nom, jour)
        r["date"], sur_d = date_document(texte, jour)
        if ecrite and (not r["date"] or not sur_d):
            r["date"], sur_d = ecrite, True
        if r["nom"] and not sur_n:
            doutes.append("fournisseur")
        if r["date"] and not sur_d:
            doutes.append("date")
        manque = ([] if r["nom"] else ["fournisseur"]) + ([] if r["date"] else ["date"])
        r["nature"] = lu["nature"]
        r["sans_tva"] = lu["etat"] == lec.RELEVE
        if type_d in TYPES_ACHAT:
            r.update({m: lu[m] for m in montants})
            if lu["etat"] == lec.NON_LU:
                doutes.append("montants")
            elif lu["etat"] == lec.A_VERIFIER:
                doutes.append("TVA")
    r["etat"] = A_COMPLETER if manque else A_VERIFIER if doutes else PRET
    r["detail"] = " ".join(([f"À compléter : {', '.join(manque)}."] if manque else [])
                           + ([f"À vérifier : {', '.join(doutes)}."] if doutes else [])) or "Tout a été trouvé."
    return r


def date_du_fichier(nom: str, jour: date | None = None) -> date | None:
    import drive
    d = drive.date_du_nom(nom)
    return d if d and d <= (jour or date.today()) else None
