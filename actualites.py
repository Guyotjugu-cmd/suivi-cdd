"""Actualités de l'accueil : vigne, forêt et agriculture dans le Grand Est (sans Streamlit, sans IA, sans frais).

Les titres viennent des flux RSS que ces sites mettent à disposition ; l'article se lit sur le site d'origine. Rien de ROTTA
ne leur est envoyé. La lecture se fait en arrière-plan : l'accueil ne l'attend jamais.
"""
from __future__ import annotations

import html
import re
import threading
import time
import unicodedata
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import requests

VIGNE, FORET, AGRICOLE, AIDES = "Vigne", "Forêt", "Agricole", "Aides"
THEMES = [VIGNE, FORET, AGRICOLE, AIDES]

# theme : rubrique donnée à tous les articles du site (None = d'après les mots du titre, sinon article écarté).
# regional : tout le site parle du Grand Est ; sinon on ne garde que les articles qui citent la région.
SOURCES = [
    {"nom": "DRAAF Grand Est", "url": "https://draaf.grand-est.agriculture.gouv.fr/spip.php?page=backend-actu",
     "theme": None, "regional": True},
    {"nom": "FIBOIS Grand Est", "url": "https://fibois-grandest.com/feed/", "theme": FORET, "regional": True},
    {"nom": "La Champagne Viticole", "url": "https://lachampagneviticole.fr/feed/", "theme": VIGNE, "regional": True},
    {"nom": "Chambres d'agriculture du vignoble champenois",
     "url": "https://vignoble-champenois.chambres-agriculture.fr/actualites.rss", "theme": VIGNE, "regional": True},
    {"nom": "Chambre d'agriculture Grand Est", "url": "https://grandest.chambres-agriculture.fr/actualites.rss",
     "theme": AGRICOLE, "regional": True},
    {"nom": "Réussir", "url": "https://www.reussir.fr/rss.xml", "theme": None, "regional": False},
]

# Mots cherchés sans accents, en début de mot.
MOTS = {
    VIGNE: r"vign|viti|vini|vin\b|vins\b|vendang|champagne|cepage|millesime|raisin|oeno|cuvee|aoc\b",
    FORET: r"foret|forest|bois\b|sylvi|bucheron|scierie|scolyte|etf\b|arbres?\b",
    AGRICOLE: r"agri|exploitant|ferme|phyto|elevage|cereal|recolte|sols?\b|peste porcine|nitrate|saisonnier|pac\b|paec|msa\b",
    AIDES: r"aides?\b|subvention|appels? a (projet|candidature|manifestation)|financement|credit d'impot|exonerat",
}
REGION = (r"grand[ -]est|champagne|champenois|alsac|lorrain|ardenn|marn|aub(e|ois)\b|moselle|meus|meurthe|vosg|rhin\b"
          r"|strasbourg|reims|epernay|colmar|troyes|nancy|metz")
HORS_SUJET = r"^recrut|libraire|^offre d(e|')"

JOURS_MAX = 60
DUREE = 3 * 3600  # une relecture toutes les 3 heures au plus
REESSAI = 10 * 60  # quand aucun site n'a répondu
TAILLE_MAX = 3_000_000


def _simple(s: str) -> str:
    s = s.replace("œ", "oe").replace("Œ", "oe").replace("’", "'")
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c)).casefold()


def _trouve(motif: str, texte: str) -> bool:
    return re.search(rf"\b(?:{motif})", texte) is not None


def _texte(s: str | None) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s or "")).split())


def _date(s: str) -> datetime | None:
    for lire in (parsedate_to_datetime, lambda x: datetime.fromisoformat(x.replace("Z", "+00:00"))):
        try:
            d = lire(s.strip())
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except (ValueError, TypeError, IndexError):
            continue
    return None


def lire_flux(contenu: bytes, source: dict) -> list[dict]:
    """Articles utiles d'un flux RSS : [{titre, lien, date, source, themes}]."""
    if b"<!DOCTYPE" in contenu or b"<!ENTITY" in contenu:  # jamais utile dans un flux, et peut saturer la mémoire
        raise ValueError("flux refusé")
    out = []
    for item in ET.fromstring(contenu.lstrip()).iter("item"):
        champs: dict[str, str] = {}
        categories = []
        for e in item:
            nom = e.tag.rsplit("}", 1)[-1]
            if nom == "category":
                categories.append(_texte(e.text))
            else:
                champs.setdefault(nom, e.text or "")
        titre, lien = _texte(champs.get("title")), champs.get("link", "").strip()
        jour = _date(champs.get("pubDate") or champs.get("date") or "")
        if not titre or not jour or not re.match(r"https?://[^\s\"'<>]+$", lien):
            continue
        t = _simple(titre)
        tout = _simple(" ".join([titre, *categories]))
        if _trouve(HORS_SUJET, t) or not (source["regional"] or _trouve(REGION, tout)):
            continue
        themes = [x for x in THEMES if _trouve(MOTS[x], tout)]
        if source["theme"] and source["theme"] not in themes:
            themes.insert(0, source["theme"])
        if not set(themes) - {AIDES}:
            continue
        out.append({"titre": titre, "lien": lien, "date": jour, "source": source["nom"], "themes": themes})
    return out


def _mots(titre: str) -> set[str]:
    return {m for m in re.findall(r"[a-z0-9]+", _simple(titre)) if len(m) > 3}


def trier(articles: list[dict], maintenant: datetime | None = None) -> list[dict]:
    """Du plus récent au plus ancien, sans les vieux articles ni la même nouvelle reprise par un autre site."""
    maintenant = maintenant or datetime.now(timezone.utc)
    gardes: list[tuple[set[str], dict]] = []
    for a in sorted(articles, key=lambda x: x["date"], reverse=True):
        if not maintenant - timedelta(days=JOURS_MAX) <= a["date"] <= maintenant + timedelta(days=1):
            continue
        m = _mots(a["titre"])
        if any(a["lien"] == g["lien"] or (min(len(m), len(mg)) >= 4 and len(m & mg) / min(len(m), len(mg)) >= 0.7)
               for mg, g in gardes):
            continue
        gardes.append((m, a))
    return [a for _, a in gardes]


def _telecharger(source: dict) -> list[dict] | None:
    """None si le site ne répond pas ou si son flux est illisible."""
    try:
        with requests.get(source["url"], timeout=(5, 10), stream=True,
                          headers={"User-Agent": "Mozilla/5.0 (compatible; lecteur RSS)"}) as r:
            r.raise_for_status()
            contenu = b""
            for bloc in r.iter_content(65536):
                contenu += bloc
                if len(contenu) > TAILLE_MAX:
                    return None
        return lire_flux(contenu, source)
    except Exception:  # noqa: BLE001 - un site en panne ne doit pas priver des autres
        return None


class Actualites:
    """Mémoire partagée par toutes les sessions. `articles` vaut None tant que rien n'a été lu."""

    def __init__(self, telecharger=_telecharger):
        self._telecharger = telecharger
        self._verrou = threading.Lock()
        self._par_source: dict[str, list[dict]] = {}
        self._prochaine = 0.0
        self.en_cours = False
        self.articles: list[dict] | None = None
        self.muets: list[str] = []
        self.lu_le: datetime | None = None

    def rafraichir(self, force: bool = False) -> None:
        """Lance une lecture en arrière-plan si la dernière est trop vieille. Rend la main tout de suite."""
        with self._verrou:
            if self.en_cours or (not force and time.time() < self._prochaine):
                return
            self.en_cours = True
        threading.Thread(target=self._lire, name="actualites", daemon=True).start()

    def _lire(self) -> None:
        muets = [s["nom"] for s in SOURCES]
        try:
            with ThreadPoolExecutor(len(SOURCES)) as pool:
                resultats = list(pool.map(self._telecharger, SOURCES))
            muets = [s["nom"] for s, r in zip(SOURCES, resultats) if r is None]
            for s, r in zip(SOURCES, resultats):
                if r is not None:  # un site muet garde ses derniers articles connus
                    self._par_source[s["nom"]] = r
            if self._par_source:
                self.articles = trier([a for r in self._par_source.values() for a in r])
            if len(muets) < len(SOURCES):
                self.lu_le = datetime.now(timezone.utc)
        finally:
            self.muets = muets
            self._prochaine = time.time() + (REESSAI if len(muets) == len(SOURCES) else DUREE)
            self.en_cours = False
