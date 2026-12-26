"""Bulletins de salaire (PDF) : reconnaissance du salarié et du mois, nom de fichier, export ZIP.

Les bulletins sont classés uniquement dans les Archives privées (Entreprise › Salariés › Nom),
jamais dans le dossier partagé.
"""
from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from collections import Counter
from datetime import date

TYPE = "Bulletin de salaire"
MOIS = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août", "Septembre", "Octobre",
        "Novembre", "Décembre"]


def _plat(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9/.\-]", " ", s).split())


_MOIS_PLATS = [_plat(m) for m in MOIS]


def libelle(periode: tuple[int, int]) -> str:
    annee, mois = periode
    return f"{MOIS[mois - 1]} {annee}" if annee and 1 <= mois <= 12 else "Sans date"


def periodes_recentes(n: int = 24, depuis: date | None = None) -> list[tuple[int, int]]:
    """Les n derniers mois (le plus récent d'abord), mois en cours compris."""
    d = depuis or date.today()
    a, m = d.year, d.month
    out = []
    for _ in range(n):
        out.append((a, m))
        a, m = (a, m - 1) if m > 1 else (a - 1, 12)
    return out


def mois_de_onglet(onglet: str, annee: int | None = None) -> tuple[int, int] | None:
    """« BS Novembre » -> (année, 11). L'année : celle donnée, sinon la plus récente déjà passée."""
    t = _plat(onglet)
    for i, m in enumerate(_MOIS_PLATS):
        if re.search(rf"\b{m}\b", t):
            trouvee = re.search(r"\b(20\d\d)\b", t)
            if trouvee:
                return int(trouvee.group(1)), i + 1
            if annee:
                return annee, i + 1
            auj = date.today()
            return (auj.year if i + 1 <= auj.month else auj.year - 1), i + 1
    import difflib  # faute de frappe dans le nom de l'onglet (« BS Novemebre ») : mois le plus proche
    for mot in t.split():
        proche = difflib.get_close_matches(mot, _MOIS_PLATS, n=1, cutoff=0.8) if len(mot) >= 4 else []
        if proche:
            return mois_de_onglet(onglet.replace(mot, proche[0]) if mot in onglet else proche[0], annee)
    return None


def periodes_onglets(onglets: list[str], jour: date | None = None) -> dict[str, tuple[int, int]]:
    """Mois de chaque onglet : {« BS Novembre »: (2026, 11), …}. Les noms n'ont souvent pas d'année : elle est déduite
    de l'ordre des onglets, le dernier étant au plus tard le mois prochain (préparé à l'avance)."""
    jour = jour or date.today()
    lus = [(o, p[1], bool(re.search(r"\b20\d\d\b", o)), p[0]) for o in onglets if (p := mois_de_onglet(o))]
    limite = jour.year * 12 + jour.month  # rang (base 0) du mois prochain

    def dernier(mois: int, maxi: int) -> int:
        """Rang du mois le plus récent portant ce numéro, sans dépasser `maxi`."""
        return maxi - (maxi - (mois - 1)) % 12

    # du plus récent au plus ancien, en suivant l'ordre du classeur
    rangs: dict[str, int] = {}
    suivant = None
    for o, mois, explicite, annee in reversed(lus):
        r = annee * 12 + mois - 1 if explicite else dernier(mois, limite if suivant is None else min(limite, suivant - 1))
        if suivant is not None and not 0 < suivant - r <= 6:  # onglets dans le désordre : chacun pour soi
            pris = {a_ * 12 + m_ - 1 for _, m_, e_, a_ in lus if e_}
            for o2, m2, e2, a2 in lus:
                r2 = a2 * 12 + m2 - 1 if e2 else dernier(m2, limite)
                while not e2 and r2 in pris:
                    r2 -= 12
                rangs[o2] = r2
            break
        rangs[o] = suivant = r
    return {o: (rangs[o] // 12, rangs[o] % 12 + 1) for o, *_ in lus}


def mois_a_creer(onglets: list[str], jour: date | None = None) -> tuple[str, str] | None:
    """(onglet à copier, nom du nouvel onglet) si le mois du calendrier n'a pas encore son onglet, sinon None."""
    import sheets

    jour = jour or date.today()
    per = periodes_onglets(onglets, jour)
    voulu = jour.year * 12 + jour.month - 1
    rangs = {o: a * 12 + m - 1 for o, (a, m) in per.items()}
    avant = [o for o, r in rangs.items() if r < voulu]
    if voulu in rangs.values() or not avant:
        return None
    source = max(avant, key=lambda o: rangs[o])
    nom = source
    for _ in range(voulu - rangs[source]):
        nom = sheets.nom_mois_suivant(nom)
    if "(suite)" in nom:  # mois mal orthographié dans l'onglet copié
        nom = f"BS {MOIS[jour.month - 1]}"
    if nom.casefold() in {o.casefold() for o in onglets}:  # même mois, un an plus tôt
        nom = f"{nom} {jour.year}"
    return source, nom


def texte_pdf(contenu: bytes, pages: int = 2) -> str:
    """Texte des premières pages d'un PDF ('' si illisible ou scanné)."""
    try:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(contenu)
        morceaux = []
        for i in range(min(pages, len(doc))):
            tp = doc[i].get_textpage()
            morceaux.append(tp.get_text_range())
            tp.close()
        doc.close()
        return "\n".join(morceaux)
    except Exception:  # noqa: BLE001 - PDF protégé, abîmé ou image : on devinera avec le nom du fichier
        return ""


def detecter_salarie(texte: str, noms: list[str]) -> str | None:
    """Le salarié de la liste dont tous les mots du nom figurent dans le texte (le plus complet gagne)."""
    mots = set(_plat(texte).replace("-", " ").split())
    meilleur, score = None, 0
    for nom in noms:
        parties = [p for p in _plat(nom).replace("-", " ").split() if len(p) >= 2]
        if parties and all(p in mots for p in parties) and len(parties) > score:
            meilleur, score = nom, len(parties)
    return meilleur


def detecter_periode(texte: str) -> tuple[int, int] | None:
    """Mois de paie : « Période du 01/11/2026 au 30/11/2026 », sinon « Novembre 2026 », sinon la date
    la plus fréquente (jj/mm/aaaa), sinon « 2026-11 » / « 11-2026 » (noms de fichiers)."""
    t = _plat(texte)
    p = re.search(r"(?:periode|paie)\D{0,25}?(\d{1,2})[/.\-](\d{1,2})[/.\-](20\d\d)", t)
    if p and 1 <= int(p.group(2)) <= 12:
        return int(p.group(3)), int(p.group(2))
    vus = Counter()
    for i, m in enumerate(_MOIS_PLATS):
        for a in re.findall(rf"\b{m}\s+(20\d\d)\b", t):
            vus[(int(a), i + 1)] += 1
    if vus:
        return vus.most_common(1)[0][0]
    dates = Counter((int(a), int(m)) for _, m, a in re.findall(r"\b(\d{1,2})[/.](\d{1,2})[/.](20\d\d)\b", t)
                    if 1 <= int(m) <= 12)
    if dates:
        return dates.most_common(1)[0][0]
    p = re.search(r"\b(20\d\d)[\-_. ](0?[1-9]|1[0-2])\b", t) or None
    if p:
        return int(p.group(1)), int(p.group(2))
    p = re.search(r"\b(0?[1-9]|1[0-2])[\-_. ](20\d\d)\b", t)
    if p:
        return int(p.group(2)), int(p.group(1))
    return None


def periode_du_nom(nom_fichier: str) -> tuple[int, int] | None:
    """Mois écrit dans le nom d'un bulletin archivé : « … (11-2026).pdf »."""
    p = re.search(r"\((\d{2})-(20\d\d)\)", nom_fichier or "")
    return (int(p.group(2)), int(p.group(1))) if p and 1 <= int(p.group(1)) <= 12 else None


def periode_de_description(description: str) -> tuple[int, int] | None:
    """Mois noté dans la description d'un bulletin archivé (« … · 2026-11 ») : garde le bon mois
    même si le fichier a été renommé."""
    p = re.search(r"·\s*(20\d\d)-(\d{2})\s*(?:\n|$)", description or "")
    return (int(p.group(1)), int(p.group(2))) if p and 1 <= int(p.group(2)) <= 12 else None


def zip_de(fichiers: list[tuple[str, bytes]]) -> bytes:
    """Un ZIP des bulletins ; deux fichiers du même nom ne s'écrasent pas."""
    b = io.BytesIO()
    pris: set[str] = set()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for nom, contenu in fichiers:
            base, point, ext = nom.rpartition(".")
            n, i = nom, 2
            while n.lower() in pris:
                n = f"{base} ({i}).{ext}" if point else f"{nom} ({i})"
                i += 1
            pris.add(n.lower())
            z.writestr(n, contenu)
    return b.getvalue()
