from __future__ import annotations

import pytest

from inboxsort import service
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


def test_a_message_the_parser_cannot_handle_does_not_stop_the_others(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(raw: bytes, message_id: str, limits: Limits) -> object:
        raise RuntimeError("unforeseen parser bug")

    monkeypatch.setattr(service, "parse_message", boom)
    results = sort_messages(
        [("a.eml", raw()), ("b.eml", raw())], RulesClassifier(), Limits(), replies=False
    )
    assert [r.id for r in results] == ["a.eml", "b.eml"]
    assert "parse-error" in results[0].classification.flags
