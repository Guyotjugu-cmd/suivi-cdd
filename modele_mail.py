"""Mise en page des mails de campagne : logo, photo, grand titre, trois points, bouton et coordonnées.

Les textes sont saisis dans ROTTA, le logo et la photo gardés dans l'onglet « ROTTA - Images ». Tout est en tableaux HTML :
Outlook ne comprend pas les mises en page plus récentes.
"""
from __future__ import annotations

import base64
import html
import io
import json
import re
from datetime import date

from PIL import Image, ImageOps

import config
import newsletter as nl
from dossier import Registre, texte
from sheets import MOIS, cle

CHAMPS = ["titre", "message", "inter", "p1t", "p1x", "p2t", "p2x", "p3t", "p3x", "fin", "bouton"]
BOUTON = "Répondez à ce mail"
ONGLET_IMAGES = config.PREFIXE_ONGLETS_APP + "Images"
COLONNES_IMAGES = ["Entreprise", "Image", "Partie", "Données", "Modifié le"]
LOGO, PHOTO = "Logo", "Photo"
_CASE = 45_000  # une case de Google Sheet contient 50 000 caractères au plus

VERT, OR, FOND, SABLE, TEXTE = "#143b2a", "#8a6a2f", "#f2f0e9", "#f6f4ee", "#46534a"
_SERIF, _SANS = "Georgia,'Times New Roman',serif", "Arial,Helvetica,sans-serif"


class ErreurImage(Exception):
    pass


# --------------------------------------------------------------------------- textes
def vide() -> dict[str, str]:
    return {**dict.fromkeys(CHAMPS, ""), "bouton": BOUTON}


def garder(b: dict) -> str:
    """Les textes, tels qu'ils sont gardés avec la campagne. Sert aussi à reconnaître un message déjà envoyé :
    changer la photo ou l'adresse de l'entreprise n'en fait pas un nouveau message."""
    return json.dumps({"v": 2, **{c: b[c].strip() for c in CHAMPS}}, ensure_ascii=False)


def relire(message: str) -> dict[str, str] | None:
    """None : message d'avant la mise en page, un simple texte."""
    try:
        d = json.loads(message)
    except ValueError:
        return None
    return {c: str(d.get(c, "")) for c in CHAMPS} if isinstance(d, dict) and d.get("v") == 2 else None


def _paragraphes(message: str, style: str) -> str:
    return "".join(f'<p style="{style}">{html.escape(p.strip()).replace(chr(10), "<br>")}</p>'
                   for p in re.split(r"\n\s*\n", message.replace("\r", "")) if p.strip())


def composer(b: dict, nom: str, coord: dict, images: dict[str, str], jour: date) -> str:
    """`coord` : fiche de l'entreprise. `images` : LOGO et PHOTO en « data: », facultatives."""
    e = html.escape
    copie = f"margin:0 0 14px;font-family:{_SANS};font-size:16px;line-height:1.65;color:{TEXTE}"
    sur = f"margin:0;font-family:{_SANS};font-size:12px;letter-spacing:2px;text-transform:uppercase;color:{OR};font-weight:bold"
    h2 = f"margin:6px 0 16px;font-family:{_SERIF};font-size:26px;line-height:1.25;font-weight:normal;color:{VERT}"
    periode = f"{MOIS[jour.month - 1]} {jour.year}"

    def rang(contenu: str, fond: str = "#ffffff", classe: str = "pad", style: str = "padding:32px 48px", centre: bool = False) -> str:
        return (f'<tr><td class="{classe}" bgcolor="{fond}"{" align=center" if centre else ""} style="{style};background:{fond}">'
                f"{contenu}</td></tr>")

    lignes = [rang((f'<img src="{images[LOGO]}" width="240" alt="{e(nom, quote=True)}" style="width:240px;max-width:100%;height:auto">'
                    if images.get(LOGO) else f'<p style="margin:0;font-family:{_SERIF};font-size:28px;letter-spacing:1px;color:{VERT}">'
                    f"{e(nom)}</p>") + f'<p style="{sur};margin-top:16px">{periode}</p>', classe="", style="padding:26px 24px 20px",
                   centre=True)]
    titre = b["titre"].strip()
    if images.get(PHOTO):
        lignes.append(rang(f'<img src="{images[PHOTO]}" width="680" alt="" style="width:100%;max-width:680px;height:auto">',
                           classe="", style="padding:0"))
    elif titre:
        lignes.append(rang(f'<h1 class="h1" style="margin:0;font-family:{_SERIF};font-size:38px;line-height:1.15;font-weight:normal;'
                           f'color:#ffffff">{e(titre)}</h1>', VERT, style="padding:44px 48px"))
        titre = ""
    lignes.append(rang((f'<h1 class="h1" style="margin:0 0 18px;font-family:{_SERIF};font-size:38px;line-height:1.15;font-weight:normal;'
                        f'color:{VERT}">{e(titre)}</h1>' if titre else "") + _paragraphes(b["message"], copie), SABLE))

    points = [(b[f"p{i}t"].strip(), b[f"p{i}x"].strip()) for i in (1, 2, 3)]
    points = [p for p in points if any(p)]
    if points:
        cartes = '<td class="vide" width="10" style="font-size:1px">&nbsp;</td>'.join(
            f'<td class="carte" width="{100 // len(points)}%" valign="top" style="border:1px solid #e6e1d4;padding:18px 16px">'
            f'<p style="margin:0 0 8px;font-family:{_SANS};font-size:20px;color:{OR}">0{i}</p>'
            + (f'<p style="margin:0 0 8px;font-family:{_SERIF};font-size:19px;line-height:1.3;color:{VERT}">{e(t)}</p>' if t else "")
            + (f'<p style="margin:0;font-family:{_SANS};font-size:14px;line-height:1.6;color:{TEXTE}">{e(x)}</p>' if x else "") + "</td>"
            for i, (t, x) in enumerate(points, 1))
        lignes.append(rang((f'<h2 style="{h2}">{e(b["inter"].strip())}</h2>' if b["inter"].strip() else "")
                           + f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>{cartes}</tr></table>'))

    bouton = b["bouton"].strip()
    if b["fin"].strip() or bouton:
        style_b = (f"display:inline-block;background:{VERT};color:#ffffff;font-family:{_SANS};font-size:16px;font-weight:bold;"
                   "text-decoration:none;padding:15px 24px")
        mail = coord.get("E-mail", "").strip()
        action = "" if not bouton else (f'<a href="mailto:{e(mail, quote=True)}" style="{style_b}">{e(bouton)}</a>'
                                        if re.fullmatch(r"[^\s@<>\"'?&]+@[^\s@<>\"'?&]+\.\w+", mail)
                                        else f'<span style="{style_b}">{e(bouton)}</span>')
        lignes.append(rang(_paragraphes(b["fin"], copie) + (f'<p style="margin:6px 0 0">{action}</p>' if action else ""),
                           SABLE if points else "#ffffff"))
    contact = " · ".join(e(" ".join(coord.get(c, "").split())) for c in ("Adresse", "Téléphone", "E-mail") if coord.get(c, "").strip())
    petit = f"margin:0;font-family:{_SANS};font-size:12px;line-height:1.7;color:#59675c"
    lignes.append(rang(f'<p style="margin:0 0 8px;font-family:{_SERIF};font-size:20px;color:{VERT}">{e(nom)}</p>'
                       + (f'<p style="{petit}">{contact}</p>' if contact else "")
                       + f'<p style="{petit}">{nl.MARQUE_MENTION}<a href="{nl.LIEN}" style="color:#59675c">Se désinscrire</a></p>',
                       style="padding:28px 28px 32px;border-top:1px solid #d7c79d", centre=True))
    return ('<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{e(b['titre'].strip() or nom)}</title><style>img{{border:0;display:block;margin:0 auto}}table{{border-collapse:collapse}}"
            "@media(max-width:600px){.pad{padding:26px 22px!important}.h1{font-size:30px!important}"
            ".carte{display:block!important;width:auto!important;margin-bottom:10px}.vide{display:none!important}}</style></head>"
            f'<body style="margin:0;padding:0;background:{FOND}"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'bgcolor="{FOND}"><tr><td align="center" style="padding:16px 8px"><table role="presentation" width="680" cellpadding="0" '
            'cellspacing="0" style="width:100%;max-width:680px">' + "".join(lignes) + "</table></td></tr></table></body></html>")


# --------------------------------------------------------------------------- logo et photo
def reduire(octets: bytes, role: str) -> str:
    """Image allégée pour un mail, en « data: ». Refaite entièrement : ni position GPS ni autre donnée cachée de l'appareil."""
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(octets)))
        im.load()
    except Exception as err:  # noqa: BLE001 - fichier abîmé ou format inconnu
        raise ErreurImage("Cette image ne peut pas être lue. Essayez avec une image JPEG ou PNG.") from err
    sortie = io.BytesIO()
    if role == LOGO:
        im = im.convert("RGBA")
        if boite := im.getchannel("A").getbbox():
            im = im.crop(boite)
        im.thumbnail((480, 300))
        fond = Image.new("RGBA", im.size, "white")  # un logo sombre resterait invisible sur un mail affiché en noir
        Image.alpha_composite(fond, im).convert("RGB").quantize(128).save(sortie, "PNG", optimize=True)
        return "data:image/png;base64," + base64.b64encode(sortie.getvalue()).decode()
    im = im.convert("RGB")
    if im.height > im.width * 2 / 3:
        im = ImageOps.fit(im, (im.width, round(im.width * 2 / 3)))
    im.thumbnail((1360, 1360))
    for qualite in (78, 65, 50, 35):
        sortie = io.BytesIO()
        im.save(sortie, "JPEG", quality=qualite, optimize=True, progressive=True)
        if sortie.tell() < 220_000:
            break
    return "data:image/jpeg;base64," + base64.b64encode(sortie.getvalue()).decode()


def depuis_page(page: str) -> dict[str, str]:
    """Le logo et la photo d'une newsletter HTML : une image en tête, puis la plus large des autres."""
    images = [base64.b64decode(m[4]) for m in nl.IMAGE.finditer(page)]
    if not images:
        raise ErreurImage("Cette page ne contient pas d'image.")
    out = {LOGO: reduire(images[0], LOGO)}
    if len(images) > 1:
        out[PHOTO] = reduire(max(images[1:], key=len), PHOTO)
    return out


def charger_images(reg: Registre) -> dict[str, dict[str, str]]:
    """{entreprise: {LOGO: …, PHOTO: …}}"""
    parties: dict[tuple[str, str], list[tuple[int, str]]] = {}
    for l in reg.lire(ONGLET_IMAGES):
        if texte(l.get("Données")):
            parties.setdefault((cle(texte(l.get("Entreprise"))), texte(l.get("Image"))), []).append(
                (int(l.get("Partie") or 0), texte(l.get("Données"))))
    out: dict[str, dict[str, str]] = {}
    for (ent, role), morceaux in parties.items():
        out.setdefault(ent, {})[role] = "".join(d for _, d in sorted(morceaux))
    return out


def images_de(toutes: dict[str, dict[str, str]], entreprise: str) -> dict[str, str]:
    return toutes.get(cle(config.canonique(entreprise)), {})


def enregistrer_image(reg: Registre, entreprise: str, role: str, donnees: str) -> None:
    """`donnees` vide : image retirée."""
    ent = config.canonique(entreprise)
    morceaux = [donnees[i:i + _CASE] for i in range(0, len(donnees), _CASE)]
    avant = sum(cle(texte(l.get("Entreprise"))) == cle(ent) and texte(l.get("Image")) == role for l in reg.lire(ONGLET_IMAGES))
    morceaux += [""] * (avant - len(morceaux))  # les cases d'une image plus lourde sont vidées
    reg.ecrire(ONGLET_IMAGES, COLONNES_IMAGES, lambda l: f"{cle(texte(l.get('Entreprise')))}|{texte(l.get('Image'))}|{int(l.get('Partie') or 0)}",
               [{"Entreprise": ent, "Image": role, "Partie": i, "Données": m} for i, m in enumerate(morceaux, 1)])
