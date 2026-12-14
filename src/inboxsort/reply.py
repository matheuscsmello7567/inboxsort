"""Offline reply suggestions: a fixed template per category, in the message's language.

A template never quotes the message, so a hostile message cannot put a link or a script into
the suggestion. Nothing is ever sent: the suggestion goes into the report for a human.
"""

from __future__ import annotations

import re

from inboxsort.models import Category, Classification, Email
from inboxsort.rules import normalize

_PORTUGUESE = re.compile(
    r"(?<!\w)(voce|nao|obrigad[oa]|ola|bom dia|boa tarde|fatura|segue|por favor|reuniao|"
    r"pagamento|prezad[oa]|att|atenciosamente|tudo bem)(?!\w)"
)
_ENGLISH = re.compile(
    r"(?<!\w)(you|thanks|thank you|hi|hello|please|meeting|invoice|regards|dear|the)(?!\w)"
)
TEMPLATES: dict[Category, tuple[str, str]] = {
    Category.IMPORTANT: (
        "Olá, recebi sua mensagem e vou responder com calma até amanhã. Obrigado!",
        "Hi, I got your message and will reply properly by tomorrow. Thanks!",
    ),
    Category.BILLING: (
        "Olá, recebi a cobrança. Vou conferir os valores e retorno se houver algo errado.",
        "Hi, I received the bill. I will check the amounts and get back to you if anything "
        "is off.",
    ),
    Category.OTHER: (
        "Olá, obrigado pela mensagem! Respondo assim que puder.",
        "Hi, thanks for your message! I will reply as soon as I can.",
    ),
}


def suggest_reply(email: Email, classification: Classification) -> str | None:
    if classification.reply is not None:
        return classification.reply
    template = TEMPLATES.get(classification.category)
    if template is None:
        return None
    text = normalize(email.subject + " " + email.text[:5000])
    portuguese = len(_PORTUGUESE.findall(text)) >= len(_ENGLISH.findall(text))
    return template[0] if portuguese else template[1]
