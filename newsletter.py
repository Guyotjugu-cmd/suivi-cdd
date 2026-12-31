"""Newsletter : prépare une page HTML pour les messageries, sans jamais l'envoyer (voir courrier.py).

Les messageries n'affichent pas les images écrites dans la page : elles sont jointes au mail et appelées par « cid: ».
Le style est recopié sur chaque élément, car certaines messageries ignorent l'en-tête de la page.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import html
import re
from dataclasses import dataclass, field

import css_inline

MARQUE_MENTION = "<!--mention-->"  # où écrire la mention légale dans une page faite par ROTTA
LIEN = "{{unsubscribe_url}}"  # remplacé par le script mail, un lien différent pour chaque client
TAILLE_FICHIER = 8 * 1024 * 1024
# Gmail coupe un message au-delà de 102 Ko : le lien de désinscription, tout en bas, ne serait plus visible.
TAILLE_CORPS = 95 * 1024

IMAGE = re.compile(r"""(<img\b[^>]*?\bsrc\s*=\s*)(["'])data:(image/(?:png|jpeg|jpg|gif));base64,([A-Za-z0-9+/=\s]+)\2""", re.I)
_CROCHETS = re.compile(r"\[[^\[\]<>{}]{3,60}\]")
_INTERDIT = re.compile(r"<\s*(script|iframe|object|embed|form|base)\b|[\s/\"']on[a-z]+\s*=|javascript:", re.I)


class ErreurNewsletter(Exception):
    pass


@dataclass
class Prete:
    corps: str  # HTML final, images en « cid: »
    texte: str  # version sans mise en forme
    images: list[tuple[str, str, str]] = field(default_factory=list)  # (cid, type MIME, base64)


def lire(octets: bytes) -> str:
    if len(octets) > TAILLE_FICHIER:
        raise ErreurNewsletter("Ce fichier dépasse 8 Mo : allégez les images.")
    try:
        page = octets.decode("utf-8-sig")
    except UnicodeDecodeError:
        page = octets.decode("cp1252", errors="replace")
    if not re.search(r"<(html|body|table|div)\b", page, re.I):
        raise ErreurNewsletter("Ce fichier n'est pas une page HTML.")
    if _INTERDIT.search(_sans_images(page)):
        raise ErreurNewsletter("Cette page contient du code ou un formulaire, que les messageries bloquent.")
    return page


def _sans_images(page: str) -> str:
    return re.sub(r"data:image/[^\"')]+", "", page)


def _visible(page: str) -> str:
    return re.sub(r"<style\b.*?</style>|<!--.*?-->", "", _sans_images(page), flags=re.I | re.S)


def titre(page: str) -> str:
    m = re.search(r"<title>(.*?)</title>", page, re.I | re.S)
    return " ".join(html.unescape(m[1]).split()) if m else ""


def a_completer(page: str) -> list[str]:
    """Les mentions entre crochets restées dans le texte, comme « [Adresse professionnelle] »."""
    return list(dict.fromkeys(_CROCHETS.findall(re.sub(r"<[^>]*>", " ", _visible(page)))))


def completer(page: str, valeurs: dict[str, str]) -> str:
    for mention, valeur in valeurs.items():
        if valeur.strip():
            page = page.replace(mention, html.escape(valeur.strip()))
    return page


def parle_de(page: str, nom: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(nom)}(?!\w)", en_texte(page), re.I))


def en_texte(page: str) -> str:
    t = re.sub(r"<head\b.*?</head>", "", _visible(page), flags=re.I | re.S)
    t = re.sub(r"""<a\b[^>]*href=["']([^"']+)["'][^>]*>(.*?)</a>""", r"\2 : \1", t, flags=re.I | re.S)
    t = re.sub(r"<br\s*/?>|</(p|div|h\d|tr|td|li)>", "\n", t, flags=re.I)
    t = html.unescape(re.sub(r"<[^>]*>", "", t)).replace("\xa0", " ")
    lignes = [" ".join(l.split()) for l in t.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lignes)).strip()


def depuis_texte(message: str, entete: str = "") -> str:
    """Message des campagnes d'avant la mise en page (voir modele_mail.py), gardé pour pouvoir les continuer. `entete` : nom de l'entreprise en haut (newsletter) ; vide : comme un mail personnel."""
    paragraphes = "".join(f'<p style="margin:0 0 16px">{html.escape(p.strip()).replace(chr(10), "<br>")}</p>'
                          for p in re.split(r"\n\s*\n", message.replace("\r", "")) if p.strip())
    haut = (f'<div style="font-family:Georgia,\'Times New Roman\',serif;font-size:24px;color:#143b2a;padding:0 0 14px;margin:0 0 22px;'
            f'border-bottom:2px solid #d7c79d">{html.escape(entete)}</div>') if entete else ""
    return ('<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1"></head><body style="margin:0;background:#ffffff">'
            '<div style="font-family:Arial,Helvetica,sans-serif;font-size:16px;line-height:1.6;color:#222222;max-width:600px;'
            f'padding:20px">{haut}{paragraphes}</div></body></html>')


def preparer(page: str, expediteur: str, mention: str = "") -> Prete:
    """Page prête à partir, `mention` ajoutée tout en bas. Lève ErreurNewsletter tant qu'il reste quelque chose à compléter."""
    if reste := a_completer(page):
        raise ErreurNewsletter("Il reste à compléter : " + ", ".join(reste))
    if MARQUE_MENTION in page:
        page = page.replace(MARQUE_MENTION, html.escape(mention) + "<br>" if mention else "")
        mention = ""
    lien = "" if LIEN in page else f'<a href="{LIEN}" style="color:#666">Se désinscrire</a>'  # toujours un moyen de refuser
    if lien or mention:
        pied = ('<p style="font-family:Arial,sans-serif;font-size:12px;line-height:1.5;color:#666;text-align:center;padding:16px">'
                + " · ".join(x for x in (html.escape(expediteur), html.escape(mention), lien) if x) + "</p>")
        page = re.sub(r"</body>", lambda m: pied + m[0], page, count=1, flags=re.I) if re.search("</body>", page, re.I) \
            else page + pied
    if inconnues := set(re.findall(r"\{\{.*?\}\}", _visible(page))) - {LIEN}:
        raise ErreurNewsletter("ROTTA ne sait pas remplir : " + ", ".join(sorted(inconnues)))

    images: dict[str, tuple[str, str, str]] = {}

    def joindre(m: re.Match) -> str:
        donnees = "".join(m[4].split())
        try:
            base64.b64decode(donnees, validate=True)
        except binascii.Error as e:
            raise ErreurNewsletter("Une image de la page est abîmée.") from e
        cid = "img" + hashlib.sha256(donnees.encode()).hexdigest()[:16]
        images[cid] = (cid, m[3].lower().replace("jpg", "jpeg"), donnees)
        return f"{m[1]}{m[2]}cid:{cid}{m[2]}"

    page = IMAGE.sub(joindre, page)
    if "data:image/" in page:
        raise ErreurNewsletter("Une image est dans un format que les messageries n'affichent pas. Utilisez PNG ou JPEG.")
    texte = en_texte(page)
    # le lien est mis de côté : l'outil de style réécrirait ses accolades
    page = page.replace(LIEN, "https://desinscription.invalid/")
    page = css_inline.CSSInliner(link_tags="remove").inline(page)
    page = page.replace("https://desinscription.invalid/", LIEN)
    if len(page.encode()) > TAILLE_CORPS:
        raise ErreurNewsletter("Le texte de la page est trop long : Gmail couperait la fin du mail.")
    return Prete(page, texte, list(images.values()))


def apercu(page: str) -> str:
    """Page enfermée dans un cadre « sandbox » : rien de ce fichier ne peut agir sur ROTTA."""
    return ('<iframe sandbox title="Aperçu de la newsletter" style="border:0;width:100%;height:calc(100vh - 20px)" '
            f'srcdoc="{html.escape(page.replace(LIEN, "#"))}"></iframe>')


def reference(page_d_origine: str, expediteur: str, email: str) -> str:
    """La même newsletter, du même expéditeur, à la même adresse : même référence, donc un seul envoi."""
    return hashlib.sha256("\0".join([page_d_origine, expediteur, email.casefold()]).encode()).hexdigest()[:32]
