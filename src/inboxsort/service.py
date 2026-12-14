"""Orchestrates one run: parse each message, classify it, suggest a reply. No I/O of its own."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

from inboxsort.limits import Limits
from inboxsort.mime import parse_message
from inboxsort.models import Result
from inboxsort.ports import Classifier
from inboxsort.redact import redact
from inboxsort.reply import suggest_reply

MAX_SUBJECT_CHARS = 200


def sort_messages(
    items: Iterable[tuple[str, bytes]], classifier: Classifier, limits: Limits, *, replies: bool
) -> list[Result]:
    results = []
    for message_id, raw in items:
        email = parse_message(raw, message_id, limits)
        classification = classifier.classify(email)
        reply = suggest_reply(email, classification) if replies else None
        results.append(
            Result(
                id=message_id,
                subject=redact(email.subject)[:MAX_SUBJECT_CHARS],
                classification=replace(classification, reply=reply),
            )
        )
    return results
