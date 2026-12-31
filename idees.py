"""Idées de newsletters : des modèles selon la saison, et des brouillons rédigés par Claude si une clé API est réglée.

Rien n'est inventé : ce que ROTTA ne sait pas reste entre crochets, et l'envoi est bloqué tant qu'il en reste.
"""
from __future__ import annotations

import json
from datetime import date

import config
import modele_mail as mm
from sheets import MOIS

NB = 3
TOUTE_L_ANNEE = tuple(range(1, 13))
# « clients » : idée à ne pas proposer en prospection, elle remercie quelqu'un qui connaît déjà l'entreprise.
# Les plus liées à la saison d'abord. « mois » : quand l'idée est proposée ; les autres textes vont dans le mail (modele_mail.CHAMPS).
MODELES: list[dict] = [
    {"mois": (12, 1), "clients": True, "idee": "Vœux de début d'année", "pourquoi": "Un mot simple pour remercier vos clients.",
     "objet": "Nos meilleurs vœux", "titre": "Très belle année à vous et à vos équipes",
     "message": "Bonjour,\n\nToute l'équipe de {nom} vous souhaite une très belle année.\n\nMerci pour votre confiance. "
                "Nous restons à vos côtés pour vos prochains travaux.",
     "inter": "Cette année, parlons de",
     "points": [("Vos travaux", "Les chantiers que vous prévoyez et ceux qui vous préoccupent."),
                ("Vos dates", "Plus tôt nous les connaissons, mieux nous organisons les équipes."),
                ("Vos attentes", "Ce qui vous a convenu, et ce que nous pouvons améliorer.")],
     "fin": "Vous préparez déjà la saison ? Écrivez-nous, nous en parlerons."},
    {"mois": (11, 12, 1, 2), "idee": "Travaux d'hiver : la taille", "pourquoi": "La taille se prépare pendant l'hiver.",
     "objet": "Vos travaux d'hiver dans les vignes", "titre": "La saison de la taille est là",
     "message": "Bonjour,\n\nL'hiver est le moment de tailler. {nom} peut mettre une équipe à votre disposition à partir du [date].",
     "inter": "Pour préparer l'intervention",
     "points": [("La surface", "Le nombre d'hectares et les parcelles concernées."),
                ("Le type de taille", "Votre mode de conduite et vos consignes."),
                ("Vos dates", "La période qui vous convient pour commencer.")],
     "fin": "Envoyez-nous ces trois informations, nous vous rappelons."},
    {"mois": (2, 3, 4), "idee": "Préparer le printemps", "pourquoi": "Liage et remise en état avant la pousse.",
     "objet": "Vos travaux de printemps", "titre": "Le printemps se prépare maintenant",
     "message": "Bonjour,\n\nLe printemps approche. {nom} organise ses équipes dès maintenant, avec des disponibilités [période].",
     "inter": "Les travaux du moment",
     "points": [("Le liage", "Attacher les baguettes avant la reprise de la végétation."),
                ("Le palissage", "Vérifier les fils et les piquets avant la pousse."),
                ("La suite", "Réserver dès maintenant les équipes des travaux en vert.")],
     "fin": "Dites-nous ce que vous prévoyez, nous vous dirons ce qui est possible."},
    {"mois": (4, 5, 6, 7), "idee": "Travaux en vert", "pourquoi": "Ébourgeonnage, relevage et palissage demandent du monde.",
     "objet": "Vos travaux en vert", "titre": "La vigne pousse vite, nos équipes suivent",
     "message": "Bonjour,\n\nLes travaux en vert s'enchaînent en quelques semaines. {nom} peut renforcer vos équipes [période].",
     "inter": "Trois étapes à prévoir",
     "points": [("L'ébourgeonnage", "Garder les rameaux utiles et aérer la souche."),
                ("Le relevage", "Remonter les rameaux dans les fils au bon moment."),
                ("Le palissage", "Bien répartir la végétation avant l'été.")],
     "fin": "Indiquez-nous vos parcelles et vos dates, nous vous répondrons."},
    {"mois": (6, 7, 8), "idee": "Préparer les vendanges", "pourquoi": "Les équipes se réservent avant l'été.",
     "objet": "Vos équipes pour les vendanges", "titre": "Les vendanges se préparent maintenant",
     "message": "Bonjour,\n\n{nom} constitue ses équipes pour les vendanges et peut vous réserver [nombre] personnes.",
     "inter": "Pour vous répondre vite",
     "points": [("La surface", "Les hectares à vendanger et leur situation."),
                ("Les dates", "La période que vous envisagez, même approximative."),
                ("L'équipe", "Le nombre de personnes que vous souhaitez.")],
     "fin": "Répondez-nous avec ces trois informations pour réserver."},
    {"mois": (9, 10, 11), "clients": True, "idee": "Merci après les vendanges", "pourquoi": "Remercier et recueillir un avis.",
     "objet": "Merci pour cette saison", "titre": "Merci pour cette saison",
     "message": "Bonjour,\n\nLes vendanges se terminent. Merci d'avoir travaillé avec {nom}.",
     "inter": "Votre avis nous aide à progresser",
     "points": [("Ce qui a marché", "Ce que vous aimeriez retrouver l'année prochaine."),
                ("Ce qui a manqué", "Ce que nous pouvons mieux faire."),
                ("La suite", "Les travaux que vous prévoyez cet hiver.")],
     "fin": "Une ligne suffit, nous lisons toutes les réponses."},
    {"mois": TOUTE_L_ANNEE, "idee": "Présenter vos services", "pourquoi": "Utile pour ceux qui n'en connaissent qu'un.",
     "objet": "Ce que {nom} peut faire pour vous", "titre": "Ce que nous pouvons faire pour vous",
     "message": "Bonjour,\n\n{nom} intervient auprès des professionnels de [votre région]. Voici ce que nous proposons.",
     "inter": "Nos services",
     "points": [("[Premier service]", "[Une phrase sur ce service]"), ("[Deuxième service]", "[Une phrase sur le deuxième]"),
                ("[Troisième service]", "[Une phrase sur le troisième]")],
     "fin": "Un besoin, une question ? Écrivez-nous."},
    {"mois": TOUTE_L_ANNEE, "idee": "Vos disponibilités", "pourquoi": "Un mail court quand une équipe se libère.",
     "objet": "Une équipe disponible", "titre": "Une équipe disponible pour vos travaux",
     "message": "Bonjour,\n\nUne équipe de {nom} est disponible [période] pour [type de travaux].",
     "inter": "", "points": [], "fin": "Si cela peut vous aider, répondez-nous avec vos dates."},
]

SYSTEME = """Tu rédiges des newsletters par e-mail pour une entreprise française de travaux viticoles, agricoles ou forestiers.

- Écris en français, au vouvoiement, avec des phrases courtes et concrètes.
- Le mail est mis en page ainsi : un grand titre, le message, une rubrique de trois points, une phrase de fin, puis un bouton pour répondre.
- « titre_mail » : le grand titre, 3 à 8 mots. « message » : 30 à 80 mots, commence par « Bonjour, », sans signature.
- « rubrique » : le titre de la rubrique, 2 à 6 mots. « points » : exactement trois, chacun avec un titre de 1 à 4 mots et une phrase.
- « fin » : une phrase qui invite à répondre.
- Sépare les paragraphes par une ligne vide. Pas de Markdown, de lien, d'emoji ni de liste à puces.
- N'affirme que ce qui est écrit dans la demande. Tout ce que tu ignores (dates, prix, chiffres, services, certifications, références,
  noms de clients) s'écrit entre crochets, par exemple [date] ou [vos services], pour que l'utilisateur le complète.
- Pas de promesse, d'urgence artificielle ni d'argument écologique qui ne figure pas dans la demande.
- L'objet fait moins de 60 caractères et dit ce que contient le mail.
- Pour une prospection, le lecteur ne connaît pas l'entreprise : présente-la en une phrase et finis par une question simple."""

_TEXTES = ("titre", "pourquoi", "objet", "titre_mail", "message", "rubrique", "fin")
_POINT = {"type": "object", "additionalProperties": False, "required": ["titre", "texte"],
          "properties": {"titre": {"type": "string"}, "texte": {"type": "string"}}}
_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["idees"], "properties": {"idees": {
    "type": "array", "items": {"type": "object", "additionalProperties": False, "required": [*_TEXTES, "points"],
                               "properties": {**{c: {"type": "string"} for c in _TEXTES}, "points": {"type": "array", "items": _POINT}}}}}}


class ErreurIdees(Exception):
    pass


def _idee(idee: str, pourquoi: str, objet: str, titre: str, message: str, inter: str, points: list[tuple[str, str]], fin: str) -> dict:
    """« mail » : les textes, prêts pour modele_mail."""
    mail = {**mm.vide(), "titre": titre, "message": message, "inter": inter, "fin": fin}
    for i, (t, x) in enumerate(points[:3], 1):
        mail[f"p{i}t"], mail[f"p{i}x"] = t, x
    return {"titre": idee, "pourquoi": pourquoi, "objet": objet, "mail": mail}


def de_saison(nom: str, prospection: bool, jour: date, deja: list[str] = ()) -> list[dict]:
    """Trois modèles pour le mois, en laissant de côté ceux dont l'objet a déjà servi cette année."""
    faits = {o.casefold() for o in deja}
    out = [_idee(m["idee"], m["pourquoi"], m["objet"].format(nom=nom), m["titre"], m["message"].format(nom=nom), m["inter"],
                 m["points"], m["fin"]) for m in MODELES if jour.month in m["mois"] and not (prospection and m.get("clients"))]
    return [i for i in out if i["objet"].casefold() not in faits][:NB]


def proposer(client, nom: str, prospection: bool, sujet: str, jour: date, deja: list[str] = ()) -> list[dict]:
    """Trois brouillons rédigés par Claude. Seuls le nom de l'entreprise, le sujet et les anciens objets sont transmis."""
    import anthropic
    demande = {"entreprise": nom, "type": "prospection" if prospection else "newsletter aux clients",
               "mois": f"{MOIS[jour.month - 1]} {jour.year}", "sujet_souhaite": sujet.strip() or "libre, selon la saison",
               "objets_deja_envoyes": list(deja)[:10]}
    try:
        rep = client.messages.create(
            model=config.ANTHROPIC_MODEL, max_tokens=8000, system=SYSTEME,
            output_config={"format": {"type": "json_schema", "schema": _SCHEMA}},
            messages=[{"role": "user", "content": f"Propose {NB} newsletters différentes pour cette demande. « titre » nomme l'idée en "
                       "moins de 6 mots, « pourquoi » dit en une phrase à quoi elle sert.\n\n"
                       + json.dumps(demande, ensure_ascii=False)}])
    except anthropic.AuthenticationError as e:
        raise ErreurIdees("La clé de l'assistant IA est refusée. Vérifiez ANTHROPIC_API_KEY dans les Secrets.") from e
    except anthropic.RateLimitError as e:
        raise ErreurIdees("L'assistant est très demandé. Réessayez dans une minute.") from e
    except anthropic.APIStatusError as e:
        raise ErreurIdees(f"L'assistant n'a pas pu répondre ({e.status_code}). Vérifiez le crédit de votre compte Anthropic.") from e
    except anthropic.APIConnectionError as e:
        raise ErreurIdees("L'assistant est injoignable. Réessayez dans un instant.") from e
    if rep.stop_reason != "end_turn":
        raise ErreurIdees("L'assistant n'a pas terminé sa réponse. Réessayez, avec un sujet plus précis.")
    try:
        idees = json.loads(next(b.text for b in reversed(rep.content) if b.type == "text"))["idees"]
    except (StopIteration, ValueError, KeyError) as e:
        raise ErreurIdees("La réponse de l'assistant est illisible. Réessayez.") from e
    idees = [i for i in idees if i["message"].strip()][:NB]
    if not idees:
        raise ErreurIdees("L'assistant n'a rien proposé. Précisez le sujet.")
    return [_idee(i["titre"], i["pourquoi"], i["objet"], i["titre_mail"], i["message"], i["rubrique"],
                  [(p["titre"], p["texte"]) for p in i["points"]], i["fin"]) for i in idees]
