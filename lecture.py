"""Lecture des montants (HT, TVA, TTC) dans les factures et tickets.

Tout se passe dans l'application : le texte des PDF est lu directement, les photos et les scans avec Tesseract
(installé par packages.txt). Aucun document n'est envoyé à un service extérieur.
Un résultat n'est « sûr » que s'il se vérifie par le calcul ; dans tous les cas, l'utilisateur valide.
"""
from __future__ import annotations

import io
import itertools
import os
import re
import shutil
import subprocess
import unicodedata

from PIL import Image, ImageOps

TAUX = (20.0, 10.0, 5.5, 2.1)
COTE_LECTURE = 2300  # pixels : environ 200 points par pouce pour une page A4
PAGES_MAX = 3
SUR, A_VERIFIER, NON_LU = "✅ Lu et vérifié", "⚠️ À vérifier", "❌ Non lu"

_MONTANT = re.compile(r"(?<![\d.,/])(\d{1,3}(?:[ .\u00a0\u202f]\d{3})+|\d+)\s?[.,]\s?(\d{2})(?![\d]|[.,/]\d)")
_SANS_TVA = re.compile(r"293\s*b\b|tva non applicable|exonerat|exonere|autoliquid|auto-liquid")
_LIGNE_TTC = re.compile(r"t\W?t\W?c|a payer|a regler|montant du|total eur|carte bancaire|\bcb\b")


def ocr_disponible() -> bool:
    return shutil.which("tesseract") is not None


def _simple(t: str) -> str:
    t = unicodedata.normalize("NFD", t.lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


# --------------------------------------------------------------------------- texte du document
def _ocr(img: Image.Image, mode: str) -> str:
    img = ImageOps.autocontrast(ImageOps.exif_transpose(img).convert("L"))
    img.thumbnail((COTE_LECTURE, COTE_LECTURE))
    if max(img.size) < 1400:
        img = img.resize((img.width * 2, img.height * 2))
    b = io.BytesIO()
    img.save(b, "PNG")
    try:
        r = subprocess.run(["tesseract", "stdin", "stdout", "-l", "fra", "--psm", mode], input=b.getvalue(),
                           capture_output=True, timeout=45, env={**os.environ, "OMP_THREAD_LIMIT": "1"})
        return r.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return ""


def _images(contenu: bytes) -> list[Image.Image]:
    if contenu[:5] == b"%PDF-":
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(contenu)
        try:
            return [doc[i].render(scale=COTE_LECTURE / max(doc[i].get_size())).to_pil()
                    for i in range(min(PAGES_MAX, len(doc)))]
        finally:
            doc.close()
    import scan  # ouvre aussi les photos HEIC de l'iPhone
    return [scan.ouvrir(contenu)]


def lire(contenu: bytes, ttc: float | None = None) -> dict:
    """{HT, TVA, TTC, etat, detail} d'un document. `ttc` : montant déjà connu (nom du fichier), pour contrôler."""
    if contenu[:5] == b"%PDF-":
        from bulletins import texte_pdf
        t = texte_pdf(contenu, PAGES_MAX)
        if _MONTANT.search(t):
            r = montants(t, ttc)
            if r["etat"] != NON_LU:
                return r
    if not ocr_disponible():
        return _vide("La lecture des photos n'est pas installée.", ttc)
    try:
        images = _images(contenu)
    except Exception:  # noqa: BLE001 - document abîmé ou protégé
        return _vide("Document illisible.", ttc)
    meilleur = _vide("Montants non trouvés.", ttc)
    for mode in ("4", "6"):  # colonnes d'une facture, puis bloc de texte d'un ticket
        r = montants("\n".join(_ocr(i, mode) for i in images), ttc)
        if r["etat"] == SUR:
            return r
        if r["etat"] == A_VERIFIER and meilleur["etat"] == NON_LU:
            meilleur = r
    return meilleur


# --------------------------------------------------------------------------- montants
def _vide(detail: str, ttc: float | None = None) -> dict:
    return {"HT": None, "TVA": None, "TTC": ttc, "etat": NON_LU, "detail": detail}


def _centimes(ligne: str) -> set[int]:
    """Montants d'une ligne, en centimes. « 2 150,00 » peut être 2150,00 ou la quantité 2 puis 150,00 : les deux
    lectures sont gardées, le calcul départage."""
    out = set()
    for m in _MONTANT.finditer(ligne):
        blocs = re.split(r"[ .\u00a0\u202f]", m[1])
        for i in range(len(blocs)):
            if i == 0 or m[1][sum(len(x) + 1 for x in blocs[:i]) - 1] != ".":
                out.add(int("".join(blocs[i:])) * 100 + int(m[2]))
    return out - {0}


def _couples(valeurs: set[int]) -> list[tuple[int, int, float]]:
    """(HT, TVA, taux) dont le calcul tombe juste, à 1 centime près."""
    return [(ht, tva, taux) for ht in valeurs for taux in TAUX
            for tva in (round(ht * taux / 100) + d for d in (-1, 0, 1)) if tva in valeurs and tva >= 5]


def montants(texte: str, ttc: float | None = None) -> dict:
    """HT, TVA et TTC trouvés dans le texte d'une facture. Seules les combinaisons qui se vérifient sont retenues :
    HT × taux = TVA et HT + TVA = TTC, avec un ou plusieurs taux."""
    lignes = [_simple(l) for l in texte.splitlines() if l.strip()]
    par_ligne = [(l, _centimes(l)) for l in lignes]
    valeurs = set().union(*(v for _, v in par_ligne)) if par_ligne else set()
    attendu = round(ttc * 100) if ttc else None
    if not valeurs:
        return _vide("Aucun montant lisible.", ttc)
    marques = set().union(set(), *(v for l, v in par_ligne if _LIGNE_TTC.search(l)))
    lignes_tva = set().union(set(), *(v for l, v in par_ligne if "tva" in l or "t.v.a" in l or "%" in l))

    couples = _couples(valeurs)
    trouves: dict[int, set[tuple[int, int]]] = {}  # TTC -> {(HT, TVA)}
    for ht, tva, _ in couples:
        trouves.setdefault(ht + tva, set()).add((ht, tva))
    if len(couples) <= 60:  # facture à plusieurs taux : la somme de couples de taux différents
        for n in (2, 3):
            for combi in itertools.combinations(couples, n):
                if len({t for *_, t in combi}) == n:
                    ht, tva = sum(c[0] for c in combi), sum(c[1] for c in combi)
                    if ht + tva == attendu or ht + tva in marques:
                        trouves.setdefault(ht + tva, set()).add((ht, tva))

    def rendre(total: int, sols: set[tuple[int, int]], sur: bool, detail: str) -> dict:
        # plusieurs solutions : celle dont la TVA est sur une ligne « TVA », puis la plus forte
        ht, tva = max(sols, key=lambda s: (s[1] in lignes_tva, s[1] in valeurs, s[1]))
        sur = sur and len({s[1] for s in sols if s[1] in lignes_tva} or {s[1] for s in sols}) == 1
        return {"HT": ht / 100, "TVA": tva / 100, "TTC": total / 100, "etat": SUR if sur else A_VERIFIER, "detail": detail}

    if attendu is not None:
        proches = [t for t in trouves if abs(t - attendu) <= 1]
        if proches:
            sols = set().union(*(trouves[t] for t in proches))
            sols = {(attendu - tva, tva) for _, tva in sols}
            return rendre(attendu, sols, True, "Correspond au TTC du nom du document.")
    justes = {t: s for t, s in trouves.items() if t in valeurs}  # le TTC est lui-même écrit sur le document
    if justes:
        total = max(justes, key=lambda t: (t in marques, t))
        sur = attendu is None and total in marques and total == max(marques)
        return rendre(total, justes[total], sur, f"Le nom du document indique {ttc:.2f} €.".replace(".", ",", 1)
                      if attendu is not None else "HT + TVA = TTC sur le document.")
    # ticket : seulement le TTC et la TVA, sans le HT
    total = attendu or max(marques, default=None)
    if total and (total in valeurs or attendu):
        sols = {(total - tva, tva) for tva in lignes_tva if tva >= 5 and any(
            abs(tva - total * taux / (100 + taux)) <= 1 for taux in TAUX)}
        if sols:
            return rendre(total, sols, True, "TVA et TTC lus, HT calculé.")
    if _SANS_TVA.search(" ".join(lignes)):
        if total:
            return {"HT": total / 100, "TVA": 0.0, "TTC": total / 100, "etat": A_VERIFIER,
                    "detail": "Le document indique une facture sans TVA."}
        return _vide("Le document indique une facture sans TVA, mais le total n'est pas lisible.", ttc)
    return _vide("Montants lus, mais aucun calcul ne tombe juste.", ttc)
