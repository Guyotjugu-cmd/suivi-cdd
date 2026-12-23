"""Fonction « scanner » : transforme des photos de documents (tickets, factures) en un PDF propre.

Pour chaque photo : remise à l'endroit, détection des bords du papier (plusieurs méthodes, la
meilleure est retenue), coins ajustables à la main, redressement, puis amélioration du rendu.
Les pages sont réunies en un PDF. Tout se fait en mémoire : aucune image n'est écrite sur disque.
"""
from __future__ import annotations

import io
from itertools import combinations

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
COTE_TRAVAIL = 2600  # la photo est réduite à cette taille avant traitement (rapide, reste net)

RENDUS = ["Naturel", "Éclairci", "Noir et blanc"]
MARGE = 0.012  # on rogne 1,2 % sur chaque bord : plus de bout de table ni de liseré
TOUT = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]  # coins = photo entière


class ErreurScan(Exception):
    pass


# --------------------------------------------------------------------------- ouverture
def ouvrir(contenu: bytes, rotation: int = 0) -> Image.Image:
    """Photo remise à l'endroit (EXIF), puis tournée de `rotation` degrés (multiple de 90, sens horaire)."""
    try:
        img = Image.open(io.BytesIO(contenu))
        img = ImageOps.exif_transpose(img).convert("RGB")
    except Exception as e:  # noqa: BLE001
        raise ErreurScan("Image illisible : envoyez une photo JPG, PNG ou HEIC.") from e
    img.thumbnail((COTE_TRAVAIL, COTE_TRAVAIL))
    if rotation % 360:
        img = img.rotate(-(rotation % 360), expand=True)
    return img


def _bgr(img: Image.Image) -> np.ndarray:
    return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)


# --------------------------------------------------------------------------- détection
def _ordonner(pts: np.ndarray) -> np.ndarray:
    """Coins dans l'ordre haut-gauche, haut-droit, bas-droit, bas-gauche."""
    pts = np.asarray(pts, dtype="float32").reshape(4, 2)
    centre = pts.mean(axis=0)
    angles = np.arctan2(pts[:, 1] - centre[1], pts[:, 0] - centre[0])
    pts = pts[np.argsort(angles)]  # sens horaire à partir du haut-gauche environ
    debut = np.argmin(pts.sum(axis=1))
    return np.roll(pts, -debut, axis=0)


def _quad_max(points: np.ndarray) -> np.ndarray | None:
    """Le plus grand quadrilatère formé par 4 sommets de l'enveloppe convexe."""
    enveloppe = cv2.convexHull(points.astype("float32"))
    peri = cv2.arcLength(enveloppe, True)
    sommets = cv2.approxPolyDP(enveloppe, 0.004 * peri, True).reshape(-1, 2)
    eps = 0.004
    while len(sommets) > 24 and eps < 0.05:
        eps *= 1.6
        sommets = cv2.approxPolyDP(enveloppe, eps * peri, True).reshape(-1, 2)
    if len(sommets) < 4:
        return None
    meilleur, aire_max = None, 0.0
    for combo in combinations(range(len(sommets)), 4):
        q = sommets[list(combo)]
        aire = cv2.contourArea(q.astype("float32"))
        if aire > aire_max:
            aire_max, meilleur = aire, q
    return _ordonner(meilleur) if meilleur is not None else None


def _score(quad: np.ndarray, masque_aire: float, w: int, h: int) -> float:
    aire = cv2.contourArea(quad)
    frac = aire / (w * h)
    if frac < 0.12 or frac > 0.985:
        return 0.0
    # angles proches de 90° et côtés opposés de longueurs voisines
    angles = []
    for i in range(4):
        a, b, c = quad[i - 1], quad[i], quad[(i + 1) % 4]
        v1, v2 = a - b, c - b
        cos = abs(np.dot(v1, v2) / (np.linalg.norm(v1) * np.linalg.norm(v2) + 1e-6))
        angles.append(cos)
    if max(angles) > 0.55:  # angle hors de ~57°..123° : pas une feuille
        return 0.0
    remplissage = min(masque_aire / (aire + 1e-6), 1.0)
    return frac * (1.0 - 0.6 * float(np.mean(angles))) * (0.5 + 0.5 * remplissage)


def _candidats(bgr: np.ndarray) -> list[tuple[np.ndarray, float]]:
    h, w = bgr.shape[:2]
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    canaux = [lab[:, :, 0], hsv[:, :, 1], cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)]
    candidats: list[tuple[np.ndarray, float]] = []

    def depuis_masque(masque: np.ndarray) -> None:
        contours, _ = cv2.findContours(masque, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in sorted(contours, key=cv2.contourArea, reverse=True)[:3]:
            if cv2.contourArea(c) < 0.08 * w * h:
                break
            q = _quad_max(c.reshape(-1, 2))
            if q is not None:
                candidats.append((q, float(cv2.contourArea(c))))

    # 1. contours (bords nets) sur plusieurs canaux
    for canal in canaux:
        flou = cv2.bilateralFilter(canal, 9, 60, 60)
        med = float(np.median(flou))
        for bas, haut in ((0.4 * med, 1.0 * med), (0.2 * med, 0.6 * med), (10, 40)):
            bords = cv2.Canny(flou, max(5, bas), max(15, haut))
            bords = cv2.morphologyEx(bords, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8), iterations=2)
            bords[:2, :] = bords[-2:, :] = 255  # le bord de la photo ferme une feuille coupée
            bords[:, :2] = bords[:, -2:] = 255
            remplis = bords.copy()
            # zones fermées par les bords : on garde les composantes, pas les traits
            inv = cv2.bitwise_not(bords)
            n, etiquettes, stats, _ = cv2.connectedComponentsWithStats(inv, connectivity=4)
            for k in range(1, n):
                if stats[k, cv2.CC_STAT_AREA] > 0.12 * w * h:
                    masque = np.uint8(etiquettes == k) * 255
                    masque = cv2.morphologyEx(masque, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
                    depuis_masque(masque)
            del remplis

    # 2. luminosité : la feuille est en général plus claire et moins colorée que le fond
    blanc = cv2.GaussianBlur(cv2.subtract(lab[:, :, 0], hsv[:, :, 1] // 2), (0, 0), 5)
    _, masque = cv2.threshold(blanc, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    masque = cv2.morphologyEx(masque, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    masque = cv2.morphologyEx(masque, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))
    depuis_masque(masque)
    # 3. variante : seuil sur fond lissé (feuille blanche sur fond clair mais ombré)
    fond = cv2.GaussianBlur(lab[:, :, 0], (0, 0), 25)
    ecart = cv2.subtract(cv2.GaussianBlur(lab[:, :, 0], (0, 0), 3), fond)
    _, masque2 = cv2.threshold(ecart, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    masque2 = cv2.morphologyEx(masque2, cv2.MORPH_CLOSE, np.ones((31, 31), np.uint8))
    depuis_masque(masque2)
    return candidats


def _carte_bords(petit: np.ndarray) -> np.ndarray:
    lab = cv2.cvtColor(petit, cv2.COLOR_BGR2LAB)
    total = np.zeros(petit.shape[:2], np.uint8)
    for canal in (lab[:, :, 0], lab[:, :, 1], lab[:, :, 2]):
        flou = cv2.bilateralFilter(canal, 9, 50, 50)
        total |= cv2.Canny(flou, 12, 36)
    return total


def _sans_texte(bords: np.ndarray) -> np.ndarray:
    """Garde seulement les longs traits (bords de feuille), pas les lettres ni les petits motifs."""
    h, w = bords.shape
    n, etiquettes, stats, _ = cv2.connectedComponentsWithStats(bords, connectivity=8)
    garder = np.zeros(n, bool)
    mini = 0.12 * min(w, h)
    for k in range(1, n):
        bw, bh = stats[k, cv2.CC_STAT_WIDTH], stats[k, cv2.CC_STAT_HEIGHT]
        densite = stats[k, cv2.CC_STAT_AREA] / float(bw * bh)
        if max(bw, bh) >= mini and (densite < 0.08 or min(bw, bh) < 0.04 * min(w, h)):
            garder[k] = True
    return np.where(garder[etiquettes], 255, 0).astype(np.uint8)


def _lignes(bords: np.ndarray) -> tuple[list, list]:
    """Grandes droites de l'image, séparées en « verticales » et « horizontales » (forme normale rho, theta)."""
    h, w = bords.shape
    segs = cv2.HoughLinesP(bords, 1, np.pi / 360, threshold=40, minLineLength=int(0.18 * min(w, h)),
                           maxLineGap=int(0.04 * max(w, h)))
    verticales, horizontales = [], []
    if segs is None:
        return verticales, horizontales
    for x1, y1, x2, y2 in segs.reshape(-1, 4)[:300]:
        theta = np.arctan2(x2 - x1, -(y2 - y1))  # normale à la droite
        rho = x1 * np.cos(theta) + y1 * np.sin(theta)
        if rho < 0:
            rho, theta = -rho, theta + np.pi
        theta = theta % (2 * np.pi)
        longueur = np.hypot(x2 - x1, y2 - y1)
        angle = abs(np.degrees(np.arctan2(y2 - y1, x2 - x1))) % 180
        cible = verticales if 60 < angle < 120 else horizontales if (angle < 30 or angle > 150) else None
        if cible is None:
            continue
        for ligne in cible:  # fusion des segments d'une même droite
            if abs(ligne[0] - rho) < 0.03 * max(w, h) and abs((ligne[1] - theta + np.pi) % (2 * np.pi) - np.pi) < 0.06:
                ligne[2] += longueur
                break
        else:
            cible.append([rho, theta, longueur])
    verticales.sort(key=lambda l: -l[2])
    horizontales.sort(key=lambda l: -l[2])
    return verticales[:8], horizontales[:8]


def _inter(a, b) -> np.ndarray | None:
    m = np.array([[np.cos(a[1]), np.sin(a[1])], [np.cos(b[1]), np.sin(b[1])]])
    if abs(np.linalg.det(m)) < 1e-3:
        return None
    return np.linalg.solve(m, np.array([a[0], b[0]]))


def _support(quad: np.ndarray, bords_larges: np.ndarray) -> list[float]:
    """Part de chaque côté qui suit un vrai bord ; un côté posé sur le bord de la photo vaut 0,35."""
    h, w = bords_larges.shape
    res = []
    for i in range(4):
        a, b = quad[i], quad[(i + 1) % 4]
        if (max(a[0], b[0]) < 3 or min(a[0], b[0]) > w - 4 or max(a[1], b[1]) < 3 or min(a[1], b[1]) > h - 4):
            res.append(0.35)
            continue
        t = np.linspace(0.05, 0.95, 60)
        xs = np.clip((a[0] + (b[0] - a[0]) * t).astype(int), 0, w - 1)
        ys = np.clip((a[1] + (b[1] - a[1]) * t).astype(int), 0, h - 1)
        res.append(float(np.mean(bords_larges[ys, xs] > 0)))
    return res


def _homogeneite(quad: np.ndarray, lum: np.ndarray) -> float:
    """1 si la bande juste à l'intérieur de chaque côté ressemble au papier (même clarté que l'intérieur)."""
    h, w = lum.shape
    masque = np.zeros((h, w), np.uint8)
    cv2.fillConvexPoly(masque, quad.astype(np.int32), 1)
    interieur = lum[masque > 0]
    if interieur.size < 50:
        return 0.0
    ref = float(np.percentile(interieur, 60))
    centre = quad.mean(axis=0)
    decal = 0.025 * min(w, h)
    notes = []
    for i in range(4):
        a, b = quad[i], quad[(i + 1) % 4]
        t = np.linspace(0.1, 0.9, 40)[:, None]
        pts = a + (b - a) * t
        vers = centre - pts
        pts = pts + vers / (np.linalg.norm(vers, axis=1, keepdims=True) + 1e-6) * decal
        xs = np.clip(pts[:, 0].astype(int), 0, w - 1)
        ys = np.clip(pts[:, 1].astype(int), 0, h - 1)
        bande = float(np.median(lum[ys, xs]))
        notes.append(max(0.0, 1.0 - abs(bande - ref) / 35.0))
    return float(np.mean(notes)) * float(min(notes)) ** 0.5


def detecter(img: Image.Image) -> list[list[float]] | None:
    """Coins du document (fractions 0..1 de la largeur/hauteur, ordre HG, HD, BD, BG), ou None."""
    bgr = _bgr(img)
    h, w = bgr.shape[:2]
    echelle = 700 / max(h, w)
    petit = cv2.resize(bgr, (int(w * echelle), int(h * echelle)), interpolation=cv2.INTER_AREA)
    ph, pw = petit.shape[:2]
    bords = _carte_bords(petit)
    lum = cv2.medianBlur(cv2.cvtColor(petit, cv2.COLOR_BGR2LAB)[:, :, 0], 7)  # clarté, sans le texte
    larges = cv2.dilate(bords, np.ones((5, 5), np.uint8))
    quads = [q for q, _ in _candidats(petit)]
    # quadrilatères formés par les grandes droites (et les bords de la photo, si la feuille est coupée)
    verticales, horizontales = _lignes(_sans_texte(bords))
    verticales += [[0.0, np.pi, 0.0], [float(pw - 1), 0.0, 0.0]]
    horizontales += [[0.0, 3 * np.pi / 2, 0.0], [float(ph - 1), np.pi / 2, 0.0]]
    for g, d in combinations(verticales, 2):
        for hh, b in combinations(horizontales, 2):
            coins = [_inter(g, hh), _inter(d, hh), _inter(d, b), _inter(g, b)]
            if any(c is None for c in coins):
                continue
            q = np.array(coins, dtype="float32")
            if (q[:, 0].min() < -0.03 * pw or q[:, 0].max() > 1.03 * pw or q[:, 1].min() < -0.03 * ph
                    or q[:, 1].max() > 1.03 * ph):
                continue
            q[:, 0] = np.clip(q[:, 0], 0, pw - 1)
            q[:, 1] = np.clip(q[:, 1], 0, ph - 1)
            q = _ordonner(q)
            if cv2.isContourConvex(q.reshape(-1, 1, 2)):
                quads.append(q)
    meilleur, score_max = None, 0.0
    for q in quads:
        base = _score(q, cv2.contourArea(q), pw, ph)
        if base <= 0:
            continue
        sup = _support(q, larges)
        sur_photo = sum(1 for x in sup if x == 0.35)
        if sur_photo > 2 or min(sup) < 0.12:  # une feuille a au moins deux vrais bords visibles
            continue
        s = (np.mean(sup) ** 2) * (0.35 + base) * (0.2 + _homogeneite(q, lum))
        if s > score_max:
            score_max, meilleur = s, q
    if meilleur is None or score_max < 0.03:
        return None
    return [[float(x / pw), float(y / ph)] for x, y in meilleur]


# --------------------------------------------------------------------------- redressement et rendu
def redresser(img: Image.Image, coins: list[list[float]]) -> Image.Image:
    bgr = _bgr(img)
    h, w = bgr.shape[:2]
    pts = _ordonner(np.array([[x * w, y * h] for x, y in coins], dtype="float32"))
    (hg, hd, bd, bg) = pts
    largeur = int(max(np.linalg.norm(bd - bg), np.linalg.norm(hd - hg)))
    hauteur = int(max(np.linalg.norm(hd - bd), np.linalg.norm(hg - bg)))
    if largeur < 50 or hauteur < 50:
        return img
    cible = np.array([[0, 0], [largeur - 1, 0], [largeur - 1, hauteur - 1], [0, hauteur - 1]], dtype="float32")
    page = cv2.warpPerspective(bgr, cv2.getPerspectiveTransform(pts, cible), (largeur, hauteur),
                               flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    mx, my = int(largeur * MARGE), int(hauteur * MARGE)
    page = page[my:hauteur - my, mx:largeur - mx]
    return Image.fromarray(cv2.cvtColor(page, cv2.COLOR_BGR2RGB))


def _fond(canal: np.ndarray) -> np.ndarray:
    """Estimation de l'éclairage (le papier sans l'encre)."""
    k = max(15, (min(canal.shape[:2]) // 25) | 1)
    fond = cv2.morphologyEx(canal, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    return cv2.GaussianBlur(fond, (0, 0), k / 3)


def ameliorer(img: Image.Image, rendu: str) -> Image.Image:
    """Naturel : la photo telle quelle (seulement recadrée).
    Éclairci : réglage doux et uniforme sur toute la page (comme le curseur luminosité d'un téléphone),
    aucune retouche locale, donc pas d'ombre ni d'effet « retouché ».
    Noir et blanc : texte noir sur fond blanc."""
    if rendu not in RENDUS[1:]:
        return img
    bgr = _bgr(img)
    if rendu == RENDUS[2]:
        gris = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
        norm = np.clip(gris / (_fond(gris.astype(np.uint8)).astype(np.float32) + 1) * 255, 0, 255)
        norm = np.clip((norm - 70) * 255 / (235 - 70), 0, 255).astype(np.uint8)
        return Image.fromarray(norm, mode="L")
    f = bgr.astype(np.float32)
    gris = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    noir = float(np.percentile(gris, 1))
    papier = np.percentile(f.reshape(-1, 3), 90, axis=0)  # couleur du papier
    blanc = float(np.mean(papier))
    # papier un peu plus blanc et neutre, sans toucher au reste ; effet limité
    gain = np.clip(blanc / (papier + 1), 0.85, 1.15)
    f = f * gain
    bas, haut = min(noir, 40.0), max(blanc, 150.0)
    f = (f - bas) * 245.0 / (haut - bas)
    return Image.fromarray(cv2.cvtColor(np.clip(f, 0, 255).astype(np.uint8), cv2.COLOR_BGR2RGB))


def traiter(contenu: bytes, rendu: str = RENDUS[0], coins: list[list[float]] | None = None,
            rotation: int = 0, auto: bool = True) -> tuple[Image.Image, bool]:
    """Une photo -> une page propre. coins=None et auto=True : détection automatique.
    Renvoie (page, document_detecte_ou_coins_fournis)."""
    img = ouvrir(contenu, rotation)
    if coins is None and auto:
        coins = detecter(img)
    trouve = coins is not None
    if coins is not None and coins != TOUT:
        img = redresser(img, coins)
    page = ameliorer(img, rendu)
    page.thumbnail((COTE_MAX, COTE_MAX))
    return page, trouve


# --------------------------------------------------------------------------- sortie
def en_pdf(pages: list[Image.Image]) -> bytes:
    if not pages:
        raise ErreurScan("Aucune page à assembler.")
    sortie = io.BytesIO()
    premiere, *suite = [p if p.mode in ("RGB", "L") else p.convert("RGB") for p in pages]
    premiere.save(sortie, "PDF", save_all=True, append_images=suite, resolution=200.0, quality=90)
    return sortie.getvalue()


def jpeg(img: Image.Image, cote: int = 900, qualite: int = 78) -> bytes:
    p = img.copy()
    p.thumbnail((cote, cote))
    b = io.BytesIO()
    p.convert("RGB").save(b, "JPEG", quality=qualite)
    return b.getvalue()


def apercu(page: Image.Image, cote: int = 700) -> bytes:
    return jpeg(page, cote, 75)
