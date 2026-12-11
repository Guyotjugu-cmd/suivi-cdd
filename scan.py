"""Fonction « scanner » : transforme des photos de documents (tickets, factures) en un PDF propre.

Pour chaque photo : remise à l'endroit, détection des bords du papier et redressement,
puis rendu « document » (fond blanc, texte net) ou couleur. Les pages sont réunies en un PDF.
Tout se fait en mémoire : aucune image n'est écrite sur disque.
"""
from __future__ import annotations

import io

import cv2
import numpy as np
from PIL import Image, ImageOps

try:  # photos HEIC de l'iPhone / iPad
    import pillow_heif

    pillow_heif.register_heif_opener()
except ImportError:  # pragma: no cover
    pass

Image.MAX_IMAGE_PIXELS = 60_000_000  # refuse les images démesurées (protection mémoire)
COTE_MAX = 2200  # pixels, côté le plus long d'une page du PDF

RENDUS = ["Document (noir et blanc)", "Couleur"]


class ErreurScan(Exception):
    pass


def ouvrir(contenu: bytes) -> Image.Image:
    try:
        img = Image.open(io.BytesIO(contenu))
        img = ImageOps.exif_transpose(img)  # photo prise à la verticale -> remise à l'endroit
        return img.convert("RGB")
    except Exception as e:  # noqa: BLE001
        raise ErreurScan("Image illisible : envoyez une photo JPG, PNG ou HEIC.") from e


def _ordonner(pts: np.ndarray) -> np.ndarray:
    """Coins dans l'ordre haut-gauche, haut-droit, bas-droit, bas-gauche."""
    s, d = pts.sum(axis=1), np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]], dtype="float32")


def contour_document(bgr: np.ndarray) -> np.ndarray | None:
    """Les 4 coins du papier dans la photo, ou None si on ne le trouve pas nettement."""
    h, w = bgr.shape[:2]
    echelle = 900 / max(h, w)
    petit = cv2.resize(bgr, (int(w * echelle), int(h * echelle)))
    gris = cv2.GaussianBlur(cv2.cvtColor(petit, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    bords = cv2.dilate(cv2.Canny(gris, 40, 140), np.ones((3, 3), np.uint8), iterations=2)
    contours, _ = cv2.findContours(bords, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    surface_min = 0.2 * petit.shape[0] * petit.shape[1]
    for c in sorted(contours, key=cv2.contourArea, reverse=True)[:6]:
        if cv2.contourArea(c) < surface_min:
            break
        approx = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
        if len(approx) == 4 and cv2.isContourConvex(approx):
            return _ordonner(approx.reshape(4, 2).astype("float32") / echelle)
    return None


def redresser(bgr: np.ndarray, coins: np.ndarray) -> np.ndarray:
    (hg, hd, bd, bg) = coins
    largeur = int(max(np.linalg.norm(bd - bg), np.linalg.norm(hd - hg)))
    hauteur = int(max(np.linalg.norm(hd - bd), np.linalg.norm(hg - bg)))
    if largeur < 50 or hauteur < 50:
        return bgr
    cible = np.array([[0, 0], [largeur - 1, 0], [largeur - 1, hauteur - 1], [0, hauteur - 1]], dtype="float32")
    page = cv2.warpPerspective(bgr, cv2.getPerspectiveTransform(coins, cible), (largeur, hauteur))
    m = max(2, int(0.012 * min(largeur, hauteur)))  # rogne le liseré de table resté sur les bords
    return page[m:-m, m:-m]


def effet_document(bgr: np.ndarray) -> np.ndarray:
    """Fond blanc uniforme et texte foncé, même avec une photo mal éclairée."""
    gris = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    fond = cv2.medianBlur(cv2.dilate(gris, np.ones((7, 7), np.uint8)), 31)
    net = 255 - cv2.absdiff(gris, fond)
    net = cv2.normalize(net, None, 0, 255, cv2.NORM_MINMAX)
    _, net = cv2.threshold(net, 230, 255, cv2.THRESH_TRUNC)  # blanchit le fond
    return cv2.normalize(net, None, 0, 255, cv2.NORM_MINMAX)


def traiter(contenu: bytes, rendu: str = RENDUS[0], recadrer: bool = True) -> tuple[Image.Image, bool]:
    """Une photo -> une page propre. Renvoie (page, papier_detecte)."""
    img = ouvrir(contenu)
    img.thumbnail((4000, 4000))
    bgr = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)
    coins = contour_document(bgr) if recadrer else None
    if coins is not None:
        bgr = redresser(bgr, coins)
    if rendu == RENDUS[0]:
        page = Image.fromarray(effet_document(bgr), mode="L")
    else:
        page = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        page = ImageOps.autocontrast(page, cutoff=1)
    page.thumbnail((COTE_MAX, COTE_MAX))
    return page, coins is not None


def en_pdf(pages: list[Image.Image]) -> bytes:
    if not pages:
        raise ErreurScan("Aucune page à assembler.")
    sortie = io.BytesIO()
    premiere, *suite = pages
    premiere.save(sortie, "PDF", save_all=True, append_images=suite, resolution=200.0, quality=80)
    return sortie.getvalue()


def apercu(page: Image.Image, cote: int = 700) -> bytes:
    p = page.copy()
    p.thumbnail((cote, cote))
    b = io.BytesIO()
    p.convert("RGB").save(b, "JPEG", quality=75)
    return b.getvalue()
