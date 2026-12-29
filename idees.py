"""Idées de newsletters : des modèles selon la saison, et des brouillons rédigés par Claude si une clé API est réglée.

Rien n'est inventé : ce que ROTTA ne sait pas reste entre crochets, et l'envoi est bloqué tant qu'il en reste.
"""
from __future__ import annotations

import json
from datetime import date

import config
from sheets import MOIS

NB = 3
# (mois où l'idée est proposée, titre, pourquoi, objet, message) ; les plus liées à la saison d'abord
MODELES: list[tuple[tuple[int, ...], str, str, str, str]] = [
    ((12, 1), "Vœux de début d'année", "Un mot simple pour remercier vos clients.", "Nos meilleurs vœux",
     "Bonjour,\n\nToute l'équipe de {nom} vous souhaite une très belle année.\n\nMerci pour votre confiance. Cette année, nous "
     "restons à vos côtés pour [vos services].\n\nVous préparez déjà vos prochains travaux ? Répondez à ce mail, nous en parlerons."),
    ((11, 12, 1, 2), "Travaux d'hiver : la taille", "La taille se prépare pendant l'hiver.", "Vos travaux d'hiver dans les vignes",
     "Bonjour,\n\nLa saison de la taille est là. {nom} peut mettre une équipe à votre disposition à partir du [date].\n\nPour préparer "
     "l'intervention, il nous suffit de connaître la surface, le type de taille et les dates qui vous conviennent.\n\nRépondez à ce "
     "mail, nous vous rappelons."),
    ((2, 3, 4), "Préparer le printemps", "Liage et remise en état avant la pousse.", "Vos travaux de printemps",
     "Bonjour,\n\nLe printemps approche, et avec lui le liage et l'entretien du palissage.\n\n{nom} organise ses équipes dès maintenant. "
     "Nous avons des disponibilités [période].\n\nDites-nous ce que vous prévoyez en répondant à ce mail."),
    ((4, 5, 6, 7), "Travaux en vert", "Ébourgeonnage, relevage et palissage demandent du monde.", "Vos travaux en vert",
     "Bonjour,\n\nÉbourgeonnage, relevage, palissage : la vigne pousse vite et les travaux se suivent.\n\n{nom} peut renforcer vos équipes "
     "[période]. Indiquez-nous vos parcelles et vos dates, nous vous dirons ce qui est possible.\n\nRépondez simplement à ce mail."),
    ((6, 7, 8), "Préparer les vendanges", "Les équipes se réservent avant l'été.", "Vos équipes pour les vendanges",
     "Bonjour,\n\nLes vendanges se préparent maintenant. {nom} constitue ses équipes et peut vous réserver [nombre] personnes.\n\nPour vous "
     "répondre vite, nous avons besoin de la surface, des dates envisagées et du nombre de personnes souhaité.\n\nRépondez à ce mail pour "
     "réserver."),
    ((9, 10, 11), "Merci après les vendanges", "Remercier et recueillir un avis.", "Merci pour cette saison",
     "Bonjour,\n\nLes vendanges se terminent. Merci d'avoir travaillé avec {nom}.\n\nVotre avis nous aide à progresser : qu'est-ce qui "
     "s'est bien passé, et que pourrions-nous améliorer ?\n\nRépondez en une ligne à ce mail, nous lisons tout."),
    (tuple(range(1, 13)), "Présenter vos services", "Utile pour les clients qui n'en connaissent qu'un.", "Ce que {nom} peut faire pour vous",
     "Bonjour,\n\nVous connaissez peut-être {nom} pour une prestation. Nous proposons aussi :\n\n[premier service]\n[deuxième service]\n"
     "[troisième service]\n\nUn besoin, une question ? Répondez à ce mail."),
    (tuple(range(1, 13)), "Vos disponibilités", "Un mail court quand une équipe se libère.", "Une équipe disponible",
     "Bonjour,\n\nUne équipe de {nom} est disponible [période] pour [type de travaux].\n\nSi cela peut vous aider, répondez à ce mail avec "
     "vos dates."),
]

SYSTEME = """Tu rédiges des newsletters par e-mail pour une entreprise française de travaux viticoles, agricoles ou forestiers.

- Écris en français, au vouvoiement, avec des phrases courtes et concrètes. 60 à 130 mots par message.
- Commence par « Bonjour, ». N'écris pas de signature : elle est ajoutée ensuite.
- Sépare les paragraphes par une ligne vide. Pas de Markdown, de lien, d'emoji ni de liste à puces.
- N'affirme que ce qui est écrit dans la demande. Tout ce que tu ignores (dates, prix, chiffres, services, certifications, références,
  noms de clients) s'écrit entre crochets, par exemple [date] ou [vos services], pour que l'utilisateur le complète.
- Pas de promesse, d'urgence artificielle ni d'argument écologique qui ne figure pas dans la demande.
- L'objet fait moins de 60 caractères et dit ce que contient le mail.
- Pour une prospection, le lecteur ne connaît pas l'entreprise : présente-la en une phrase et finis par une question simple."""

_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["idees"], "properties": {"idees": {
    "type": "array", "items": {"type": "object", "additionalProperties": False,
                               "required": ["titre", "pourquoi", "objet", "message"],
                               "properties": {c: {"type": "string"} for c in ("titre", "pourquoi", "objet", "message")}}}}}


class ErreurIdees(Exception):
    pass


def signer(message: str, nom: str) -> str:
    return f"{message.strip()}\n\nCordialement,\n{nom}"


def de_saison(nom: str, jour: date, deja: list[str] = ()) -> list[dict]:
    """Trois modèles pour le mois, en laissant de côté ceux dont l'objet a déjà servi cette année."""
    faits = {o.casefold() for o in deja}
    out = [{"titre": t, "pourquoi": p, "objet": o.format(nom=nom), "message": signer(m.format(nom=nom), nom)}
           for mois, t, p, o, m in MODELES if jour.month in mois]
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
    return [{**i, "message": signer(i["message"], nom)} for i in idees]
