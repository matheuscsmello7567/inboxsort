"""The offline baseline: keyword and header rules, bilingual (pt-BR and en). Deterministic.

Text is lowercased and stripped of accents, and keywords match whole words only.
Reasons name the rule that fired ("billing:fatura"), never text taken from the message.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from pathlib import PurePosixPath

from inboxsort.injection import looks_like_injection
from inboxsort.models import Category, Classification, Email, Priority

KEYWORDS: dict[Category, tuple[str, ...]] = {
    Category.BILLING: (
        "fatura",
        "boleto",
        "cobranca",
        "vencimento",
        "vencida",
        "vencido",
        "pagamento",
        "segunda via",
        "pix",
        "debito",
        "invoice",
        "payment due",
        "amount due",
        "past due",
        "overdue",
        "bill",
        "billing",
        "balance due",
    ),
    Category.PROMOTION: (
        "oferta",
        "desconto",
        "promocao",
        "cupom",
        "frete gratis",
        "black friday",
        "liquidacao",
        "off",
        "sale",
        "coupon",
        "deal",
        "deals",
        "newsletter",
        "limited time",
        "ultimas horas",
    ),
    Category.NOTIFICATION: (
        "codigo de verificacao",
        "verification code",
        "seu pedido",
        "pedido foi enviado",
        "your order",
        "shipped",
        "entrega",
        "delivery",
        "recibo",
        "receipt",
        "novo acesso",
        "new sign-in",
        "senha",
        "password",
        "alerta",
        "alert",
        "notificacao",
        "notification",
    ),
    Category.IMPORTANT: (
        "urgente",
        "urgent",
        "asap",
        "reuniao",
        "meeting",
        "prazo",
        "deadline",
        "contrato",
        "contract",
        "please review",
        "por favor",
        "pode confirmar",
        "can you",
        "action required",
        "acao necessaria",
        "responder",
        "feedback",
        "aprovacao",
        "approval",
    ),
}
URGENT = (
    "urgente",
    "urgent",
    "asap",
    "imediato",
    "hoje",
    "today",
    "vencida",
    "vencido",
    "overdue",
    "past due",
    "ultimo aviso",
    "last notice",
    "protesto",
    "suspensao",
    "suspension",
)
SECURITY = (
    "codigo de verificacao",
    "verification code",
    "senha",
    "password",
    "novo acesso",
    "new sign-in",
)
_TIE_ORDER = (Category.BILLING, Category.IMPORTANT, Category.NOTIFICATION, Category.PROMOTION)
_NOREPLY = re.compile(r"^(no-?reply|do-?not-?reply|notifications?|alerts?|mailer-daemon)\b")
_RISKY = {
    "cpl",
    "msc",
    "one",
    "svg",
    "xll",
    "docm",
    "xlsm",
    "pptm",
    "exe",
    "scr",
    "js",
    "jse",
    "vbs",
    "vbe",
    "bat",
    "cmd",
    "com",
    "msi",
    "jar",
    "ps1",
    "hta",
    "iso",
    "img",
    "lnk",
    "htm",
    "html",
    "wsf",
    "reg",
    "dll",
    "apk",
}
_ADDRESS = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")


def normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _pattern(words: tuple[str, ...]) -> re.Pattern[str]:
    return re.compile(r"(?<!\w)(" + "|".join(re.escape(word) for word in words) + r")(?!\w)")


_PATTERNS = {category: _pattern(words) for category, words in KEYWORDS.items()}
_URGENT = _pattern(URGENT)
_SECURITY = _pattern(SECURITY)


class RulesClassifier:
    def classify(self, email: Email) -> Classification:
        subject = normalize(email.subject)
        body = normalize(email.text)
        scores = dict.fromkeys(_TIE_ORDER, 0)
        reasons: list[str] = []
        for category, pattern in _PATTERNS.items():
            in_subject = {m.group(1) for m in pattern.finditer(subject)}
            in_body = {m.group(1) for m in pattern.finditer(body)} - in_subject
            scores[category] += 2 * len(in_subject) + len(in_body)
            reasons += [f"{category}:{word}" for word in sorted(in_subject | in_body)]
        headers = email.headers
        high_header = _high_priority_header(headers)
        if "list-unsubscribe" in headers or "list-id" in headers:
            scores[Category.PROMOTION] += 2
            reasons.append("promotion:list-header")
        if headers.get("precedence", "").lower() in ("bulk", "list", "junk"):
            scores[Category.PROMOTION] += 1
            reasons.append("promotion:precedence")
        if headers.get("auto-submitted", "no").lower() != "no":
            scores[Category.NOTIFICATION] += 3
            reasons.append("notification:auto-submitted")
        if _NOREPLY.match(email.sender.split("@")[0]):
            scores[Category.NOTIFICATION] += 2
            reasons.append("notification:noreply-sender")
        if high_header:
            scores[Category.IMPORTANT] += 2
            reasons.append("important:priority-header")
        best = max(_TIE_ORDER, key=lambda category: scores[category])
        category = best if scores[best] > 0 else Category.OTHER
        urgent = high_header or bool(_URGENT.search(subject) or _URGENT.search(body))
        security = bool(_SECURITY.search(subject) or _SECURITY.search(body))
        return Classification(
            category=category,
            priority=_priority(category, urgent=urgent, security=security),
            source="rules",
            reasons=tuple(reasons),
            flags=flags(email),
        )


def _high_priority_header(headers: Mapping[str, str]) -> bool:
    x_priority = headers.get("x-priority", "").strip()[:1]
    return x_priority in ("1", "2") or headers.get("importance", "").lower() == "high"


def _priority(category: Category, *, urgent: bool, security: bool) -> Priority:
    if category is Category.PROMOTION:
        return Priority.LOW  # "last hours!" is marketing, not urgency
    if category is Category.NOTIFICATION:
        return Priority.NORMAL if security or urgent else Priority.LOW
    return Priority.HIGH if urgent else Priority.NORMAL


def flags(email: Email) -> tuple[str, ...]:
    found: list[str] = list(email.defects)
    named = _ADDRESS.search(email.sender_name)
    sender_domain = email.sender.rpartition("@")[2]
    if named and named.group(1).lower() != sender_domain:
        found.append("display-name-spoof")
    for attachment in email.attachments:
        # Windows drops trailing dots and spaces ("fatura.exe." runs as fatura.exe), and
        # a colon starts an NTFS stream name ("fatura.exe::$DATA" is fatura.exe).
        name = attachment.filename.split(":")[0].rstrip(". ")
        suffixes = [s.lower().lstrip(".") for s in PurePosixPath(name).suffixes]
        if suffixes and suffixes[-1] in _RISKY:
            found.append("risky-attachment")
            break
    if looks_like_injection(email.subject + "\n" + email.text):
        found.append("prompt-injection")
    return tuple(dict.fromkeys(found))
