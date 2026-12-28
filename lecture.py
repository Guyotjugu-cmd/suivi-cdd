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

TAUX = (20.0, 10.0, 5.5)
TAUX_RARE = 2.1  # presse, médicaments : accepté seulement s'il est écrit sur le document
LARGEUR_LECTURE = 1700  # pixels : environ 200 points par pouce pour une page A4
HAUTEUR_MAX = 7000  # ticket très long
PAGES_MAX = 3  # photos et scans ; les PDF avec du texte sont lus en entier (PAGES_TEXTE)
PAGES_TEXTE = 12
SUR, A_VERIFIER, NON_LU, RELEVE = "✅ Lu et vérifié", "⚠️ À vérifier", "❌ Non lu", "🏦 Relevé de banque"

_MONTANT = re.compile(r"(?<![\d.,/])(\d{1,3}(?:[ .\u00a0\u202f']\d{3})+|\d+)\s?[.,]\s?(\d{2})(?![\d]|[.,/]\d|\s?%)")
_SANS_TVA = re.compile(r"293\s*b\b|tva non applicable|exoneration de tva|exonere de tva|autoliquid|auto-liquid")
_LIGNE_TTC = re.compile(r"\bt\W?t\W?c\b|a payer|a regler|montant du\b|total eur|carte bancaire|\bcb\b|total general")
_LIGNE_HT = re.compile(r"\bh\W?t\b|hors taxe|\bbase\b")
_LIGNE_TVA = re.compile(r"t\W?v\W?a\b")
_RELEVE = re.compile(r"releve de (?:votre )?compte|releve d'operations|ancien solde|nouveau solde|solde (?:crediteur|debiteur)|extrait de compte")
_CARBURANT = re.compile(r"\bpompe\b|gazole|gasoil|sans plomb|\bsp ?9[58]\b|carburant|\be85\b")
_MOTS = re.compile(r"total|tva|ttc|eur|montant|facture|date|\d+[.,]\d\d")


def ocr_disponible() -> bool:
    return shutil.which("tesseract") is not None


def _simple(t: str) -> str:
    t = unicodedata.normalize("NFD", t.lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


# --------------------------------------------------------------------------- texte du document
def _texte_en_lignes(contenu: bytes) -> str:
    """Texte d'un PDF, remis en lignes d'après sa position : dans un tableau, « Total HT » et son montant sont
    souvent écrits séparément dans le fichier."""
    import pypdfium2 as pdfium
    lignes: list[str] = []
    doc = pdfium.PdfDocument(contenu)
    try:
        for n in range(min(PAGES_TEXTE, len(doc))):
            page = doc[n].get_textpage()
            texte, lettres = page.get_text_range(), []
            if len(texte) == page.count_chars():
                for k, c in enumerate(texte):
                    if not c.isspace():
                        g, b, d, h = page.get_charbox(k, loose=True)
                        lettres.append(((b + h) / 2, max(h - b, 1), g, d, c))
            else:
                lignes += texte.splitlines()
            page.close()
            lettres.sort(key=lambda x: -x[0])
            groupe: list[tuple] = []
            for x in lettres + [None]:
                if groupe and (x is None or abs(groupe[-1][0] - x[0]) > 0.4 * min(groupe[-1][1], x[1])):
                    ligne, fin = "", None
                    for _, haut, g, d, c in sorted(groupe, key=lambda y: y[2]):
                        ecart = 0 if fin is None else (g - fin) / haut
                        ligne += ("   " if ecart > 0.8 else " " if ecart > 0.12 else "") + c
                        fin = d
                    lignes.append(ligne)
                    groupe = []
                if x:
                    groupe.append(x)
    finally:
        doc.close()
    return "\n".join(lignes)


def _tesseract(img: Image.Image, *options: str) -> str:
    b = io.BytesIO()
    img.save(b, "PNG", compress_level=1)
    try:
        r = subprocess.run(["tesseract", "stdin", "stdout", *options], input=b.getvalue(), capture_output=True, timeout=60,
                           env={**os.environ, "OMP_THREAD_LIMIT": "1"})
        return r.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return ""


def _a_l_echelle(img: Image.Image) -> Image.Image:
    """Taille de lecture réglée sur la largeur : un long ticket réduit à la hauteur d'une page serait illisible."""
    img = ImageOps.exif_transpose(img).convert("L")
    k = min(LARGEUR_LECTURE / min(img.size), HAUTEUR_MAX / max(img.size), 3.0)
    return img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)


def _redresser(img: Image.Image) -> Image.Image:
    """Page photographiée de côté ou à l'envers : remise à l'endroit d'après le sens des lettres."""
    m = re.search(r"Rotate: (\d+)", _tesseract(img, "--psm", "0"))
    return img.rotate(-int(m[1]), expand=True) if m and int(m[1]) else img


def _sans_ombre(img: Image.Image) -> Image.Image:
    """Fond ramené au blanc : efface les ombres et le papier gris."""
    import cv2
    import numpy as np
    a = np.asarray(img)
    fond = cv2.medianBlur(cv2.dilate(a, np.ones((9, 9), np.uint8)), 51)
    return Image.fromarray(cv2.divide(a, fond, scale=255))


def _images(contenu: bytes) -> list[Image.Image]:
    if contenu[:5] == b"%PDF-":
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(contenu)
        try:
            n = len(doc)
            pages = list(range(n)) if n <= PAGES_MAX else [0, 1, n - 1]  # le total est souvent sur la dernière
            return [doc[i].render(scale=min(LARGEUR_LECTURE / min(doc[i].get_size()), HAUTEUR_MAX / max(doc[i].get_size()))
                                  ).to_pil() for i in pages]
        finally:
            doc.close()
    import scan  # enregistre aussi la lecture des photos HEIC de l'iPhone
    assert scan
    return [ImageOps.exif_transpose(Image.open(io.BytesIO(contenu))).convert("RGB")]


def lire(contenu: bytes, ttc: float | None = None) -> dict:
    """{HT, TVA, TTC, etat, detail, nature} d'un document. `ttc` : montant déjà connu (nom du fichier), pour contrôler.
    `nature` : « Carburant » si le document le dit, car sa TVA suit des règles particulières."""
    return lire_texte(contenu, ttc)[0]


def lire_texte(contenu: bytes, ttc: float | None = None) -> tuple[dict, str]:
    """(résultat de `lire`, texte du document). Le texte est celui de la lecture qui a trouvé le plus de mots utiles."""
    textes: list[str] = []
    r = _lire(contenu, ttc, textes)
    nature = "Carburant" if _CARBURANT.search(_simple(" ".join(textes))) else ""
    return {**r, "nature": nature}, max(textes, key=lambda t: len(_MOTS.findall(_simple(t))), default="")


def texte_pdf(contenu: bytes) -> str:
    """Texte d'un PDF ('' si c'est une photo, un scan ou un PDF abîmé)."""
    if contenu[:5] != b"%PDF-":
        return ""
    try:
        return _texte_en_lignes(contenu)
    except Exception:  # noqa: BLE001
        return ""


def _lire(contenu: bytes, ttc: float | None, textes: list[str]) -> dict:
    meilleur = _vide("Montants non trouvés.", ttc)

    def mieux(r: dict) -> bool:
        nonlocal meilleur
        rang = {SUR: 3, RELEVE: 2, A_VERIFIER: 2, NON_LU: 0}
        if rang[r["etat"]] > rang[meilleur["etat"]] or (r["etat"] == NON_LU == meilleur["etat"]):
            meilleur = r
        return meilleur["etat"] in (SUR, RELEVE)

    if contenu[:5] == b"%PDF-":
        try:
            t = _texte_en_lignes(contenu)
        except Exception:  # noqa: BLE001 - PDF abîmé : on essaiera comme une image
            t = ""
        textes.append(t)
        if len(_MONTANT.findall(t)) >= 2 and mieux(montants(t, ttc)):
            return meilleur
    if not ocr_disponible():
        return meilleur if meilleur["etat"] != NON_LU else _vide("La lecture des photos n'est pas installée.", ttc)
    try:
        images = [_a_l_echelle(i) for i in _images(contenu)]
    except Exception:  # noqa: BLE001 - document abîmé ou protégé
        return _vide("Document illisible.", ttc)
    # du plus simple au plus poussé : on s'arrête dès que le calcul tombe juste
    for etape, (mode, prepare) in enumerate((("4", None), ("6", None), ("4", _sans_ombre), ("6", _sans_ombre))):
        t = "\n".join(_tesseract(prepare(i) if prepare else i, "-l", "fra", "--psm", mode) for i in images)
        if etape == 0 and len(_MOTS.findall(_simple(t))) < 6:
            images = [_redresser(i) for i in images]
            t = "\n".join(_tesseract(i, "-l", "fra", "--psm", mode) for i in images)
        textes.append(t)
        if mieux(montants(t, ttc)):
            return meilleur
    mieux(montants("\n".join(textes), ttc))  # un montant raté par une lecture est souvent vu par une autre
    if meilleur["etat"] == SUR and ttc is None:  # sans TTC connu pour contrôler, on reste prudent
        meilleur = {**meilleur, "etat": A_VERIFIER, "detail": "Lecture difficile : comparez avec le document."}
    return meilleur


# --------------------------------------------------------------------------- montants
def _vide(detail: str, ttc: float | None = None, etat: str = NON_LU) -> dict:
    return {"HT": None, "TVA": None, "TTC": ttc, "etat": etat, "detail": detail}


def _centimes(ligne: str) -> set[int]:
    """Montants d'une ligne, en centimes. « 2 150,00 » peut être 2150,00 ou la quantité 2 puis 150,00 : les deux
    lectures sont gardées, le calcul départage."""
    out = set()
    for m in _MONTANT.finditer(ligne):
        blocs = re.split(r"[ .\u00a0\u202f']", m[1])
        for i in range(len(blocs)):
            if i == 0 or m[1][sum(len(x) + 1 for x in blocs[:i]) - 1] != ".":
                out.add(int("".join(blocs[i:])) * 100 + int(m[2]))
    return out - {0}


def corriger(ht: float | None, tva: float | None, ttc: float | None) -> tuple[float, float, float, float] | None:
    """(HT, TVA, TTC, taux) quand deux des trois montants vont ensemble avec un vrai taux et que le troisième est faux.
    None si rien, ou plusieurs corrections, sont possibles."""
    if None in (ht, tva, ttc):
        return None
    h, v, t = (round(x * 100) for x in (ht, tva, ttc))
    pistes = {(h, t - h, t), (h, v, h + v), (t - v, v, t)}
    bons = [(p, x) for p in pistes if p[0] > 0 and p[1] >= 5 and (x := _taux_de(p[0], p[1]))]
    return (*(x / 100 for x in bons[0][0]), bons[0][1]) if len(bons) == 1 else None


def _taux_de(ht: int, tva: int, marge: int = 1, taux: tuple = TAUX) -> float | None:
    return next((t for t in taux if abs(ht * t / 100 - tva) <= marge + 0.5), None)


def montants(texte: str, ttc: float | None = None) -> dict:
    """HT, TVA et TTC trouvés dans le texte d'une facture. Seules les combinaisons qui se vérifient sont retenues :
    HT + TVA = TTC, avec une TVA expliquée par son taux ou par les mots écrits à côté."""
    lignes = [_simple(l) for l in texte.splitlines() if l.strip()]
    tout = " ".join(lignes)
    par_ligne = [(l, _centimes(l)) for l in lignes]

    def sur_lignes(motif) -> set[int]:
        return set().union(set(), *(v for l, v in par_ligne if motif.search(l)))
    valeurs = set().union(set(), *(v for _, v in par_ligne))
    attendu = round(ttc * 100) if ttc else None
    ecrits = {float(x.replace(",", ".")) for x in re.findall(r"(?<![\d.,])(\d{1,2}(?:[.,]\d{1,2})?)\s?%", tout)}
    for l in lignes:  # ticket : le « % » est souvent mal imprimé, « TVA 20.00 5 »
        if m := re.search(r"t\W?v\W?a\b\D{0,6}(20|10|5)\s?[.,]?\s?(00|50)\b(?![.,]\d)", l):
            ecrits |= {float(f"{m[1]}.{m[2]}")} & set(TAUX)
    taux = TAUX + ((TAUX_RARE,) if TAUX_RARE in ecrits else ())
    if _RELEVE.search(tout):
        return _vide("Ce document est un relevé, pas une facture.", ttc, RELEVE)
    if not valeurs:
        return _vide("Aucun montant lisible.", ttc)
    l_ttc, l_ht, l_tva = sur_lignes(_LIGNE_TTC), sur_lignes(_LIGNE_HT), sur_lignes(_LIGNE_TVA)
    l_pct = {v for l, vs in par_ligne if "%" in l for v in vs}

    # (HT, TVA, taux) dont le calcul tombe juste, lus en HT + TVA ou en TTC + TVA
    couples = {(ht, tva, t) for ht in valeurs for t in taux
               for tva in {round(ht * t / 100) + d for d in (-1, 0, 1)} & valeurs if tva >= 5}
    couples |= {(brut - tva, tva, t) for brut in valeurs for t in taux
                for tva in {round(brut * t / (100 + t)) + d for d in (-1, 0, 1)} & (l_tva | l_pct) if tva >= 5}
    tva_justes = {c[1] for c in couples}

    sols: dict[tuple[int, int, int], int] = {}  # (HT, TVA, TTC) -> points ; 100 et plus : la TVA est expliquée

    def proposer(ht: int, tva: int, total: int, explique: bool) -> None:
        points = (100 if explique else 0) + 8 * (total == attendu) + 4 * (total in l_ttc) + 2 * (tva in l_tva) + 2 * (ht in l_ht)
        sols[(ht, tva, total)] = max(points, sols.get((ht, tva, total), 0))

    totaux = valeurs | ({attendu} if attendu else set())
    if len(valeurs) <= 1500:
        for total in totaux:  # les trois montants sont écrits
            for tva in valeurs:
                ht = total - tva
                if 5 <= tva <= 0.21 * ht:
                    for h in (ht, ht - 1, ht + 1):
                        if h in valeurs:
                            # une partie peut être à 0 % (taxe de séjour, consigne) : la TVA se vérifie alors sur sa propre base
                            etiquettes = tva in l_tva and h in l_ht and (total in l_ttc or total == attendu)
                            if tva not in l_tva and not _taux_de(ht, tva, 3, taux):
                                break  # ex. des frais de port : la somme est juste, mais rien ne dit que c'est la TVA
                            proposer(ht, tva, total, bool(_taux_de(ht, tva, 3, taux)) or (tva in tva_justes and tva in l_tva) or etiquettes)
                            break
    for ht, tva, _ in couples:  # ticket : le HT ou le total de la ligne manque
        if ht + tva in totaux:
            proposer(ht, tva, ht + tva, tva in l_tva or tva in l_pct or ht in valeurs)
    if len(couples) <= 60:  # plusieurs taux : somme de couples de taux différents
        for n in (2, 3):
            for combi in itertools.combinations(couples, n):
                if len({c[2] for c in combi}) == n:
                    ht, tva = sum(c[0] for c in combi), sum(c[1] for c in combi)
                    if ht + tva == attendu or ht + tva in l_ttc:
                        proposer(ht, tva, ht + tva, True)

    def rendre(s: tuple[int, int, int], etat: str, detail: str) -> dict:
        return {"HT": s[0] / 100, "TVA": s[1] / 100, "TTC": s[2] / 100, "etat": etat, "detail": detail}

    # TVA simplement lue à côté de son taux : utile quand une partie du total est à 0 %, mais à vérifier
    par_taux: dict[float, int] = {}
    for l, vs in par_ligne:
        for m in re.finditer(r"(\d{1,2}(?:[.,]\d{1,2})?)\s?%", l):
            t = float(m[1].replace(",", "."))
            if t in taux:
                dans = {c[1] for c in couples if c[2] == t and c[1] in vs and (c[0] in vs or c[0] + c[1] in vs)}
                if not dans and _LIGNE_TVA.search(l) and len(_MONTANT.findall(l)) == 1:
                    dans = {max(vs)} if vs else set()
                if dans:
                    par_taux[t] = max(dans)
    total_lu = attendu or max(l_ttc, default=0)
    tva_lue = sum(par_taux.values())
    explicable = tva_lue and sum(round(v * (100 + t) / t) for t, v in par_taux.items()) <= total_lu + 5

    # TVA mal imprimée ou mal lue : le HT et le TTC vont ensemble, avec le taux écrit sur le document
    if total_lu and not any(x[2] == total_lu and n >= 100 for x, n in sols.items()):
        effaces = {(ht, total_lu - ht) for ht in valeurs for t in taux if t in ecrits and ht < total_lu
                   and _taux_de(ht, total_lu - ht, 1, (t,))}
        if len(effaces) == 1:
            ht, tva = effaces.pop()
            return rendre((ht, tva, total_lu), SUR if attendu and ecrits & set(taux) and l_tva else A_VERIFIER,
                          "TVA illisible, calculée avec le HT, le TTC et le taux.")

    if sols:
        s = max(sols, key=lambda x: (x[2] == attendu, sols[x] >= 100 and x[2] in l_ttc, sols[x], x[2], x[1]))
        rivales = {x[1] for x in sols if x[2] == s[2] and sols[x] >= sols[s]}
        if explicable and (sols[s] < 100 or s[2] != total_lu):
            return rendre((total_lu - tva_lue, tva_lue, total_lu), A_VERIFIER, "TVA lue, mais une partie du total semble sans TVA.")
        if attendu is not None and s[2] != attendu:
            return rendre(s, A_VERIFIER, f"Le nom du document indique {f'{ttc:.2f}'.replace('.', ',')} €.")
        complet = {s[0], s[1], s[2]} <= valeurs and s[1] in l_tva and s[2] == max(valeurs) and bool(_taux_de(s[0], s[1], 1, taux))
        fiable = sols[s] >= 100 and len(rivales) == 1 and (
            s[2] == attendu or (s[2] in l_ttc and s[2] == max(l_ttc)) or complet)
        return rendre(s, SUR if fiable else A_VERIFIER,
                      ("Correspond au TTC du nom du document." if attendu else "HT + TVA = TTC sur le document.") if fiable
                      else "Plusieurs lectures possibles : comparez avec le document.")
    if explicable:
        return rendre((total_lu - tva_lue, tva_lue, total_lu), A_VERIFIER, "TVA lue, mais une partie du total semble sans TVA.")
    ecrits &= set(taux)
    if total_lu and len(ecrits) == 1:
        t = next(iter(ecrits))
        tva = round(total_lu * t / (100 + t))
        return rendre((total_lu - tva, tva, total_lu), A_VERIFIER,
                      f"TVA mal lue : calculée avec le TTC et le taux de {t:g} %.".replace("5.5 %", "5,5 %"))
    total = attendu or max(l_ttc, default=None)
    if _SANS_TVA.search(tout):
        if total:
            return rendre((total, 0, total), A_VERIFIER, "Le document indique une facture sans TVA.")
        return _vide("Le document indique une facture sans TVA, mais le total n'est pas lisible.", ttc)
    if total and not l_tva:
        return _vide("Aucune TVA écrite sur ce document.", total / 100)
    return _vide("Montants lus, mais aucun calcul ne tombe juste.", total / 100 if total else None)
