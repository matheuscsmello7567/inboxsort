from __future__ import annotations

from inboxsort.limits import Limits
from inboxsort.rules import RulesClassifier
from inboxsort.service import MAX_SUBJECT_CHARS, sort_messages
from tests.mail import raw


def test_report_subject_is_redacted_and_capped() -> None:
    items = [
        ("a.eml", raw(subject="Fatura de ana@example.com CPF 123.456.789-09")),
        ("b.eml", raw(subject="x" * 900)),
    ]
    results = sort_messages(items, RulesClassifier(), Limits(), replies=False)
    assert results[0].subject == "Fatura de [email] CPF [number]"
    assert len(results[1].subject) == MAX_SUBJECT_CHARS
    assert results[0].classification.reply is None


def test_replies_only_when_asked() -> None:
    items = [("a.eml", raw(subject="Fatura", body="Segue a fatura."))]
    result = sort_messages(items, RulesClassifier(), Limits(), replies=True)[0]
    assert result.classification.reply is not None
