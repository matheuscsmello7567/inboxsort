from __future__ import annotations

import pytest

from inboxsort.models import Category, Classification, Email, Priority
from inboxsort.reply import suggest_reply


def _email(text: str, subject: str = "") -> Email:
    return Email("m", "a@example.com", "", subject, text)


def _c(category: Category) -> Classification:
    return Classification(category, Priority.NORMAL, "rules")


@pytest.mark.parametrize("category", [Category.PROMOTION, Category.NOTIFICATION])
def test_no_reply_for_bulk_mail(category: Category) -> None:
    assert suggest_reply(_email("x"), _c(category)) is None


def test_portuguese_mail_gets_a_portuguese_reply() -> None:
    reply = suggest_reply(
        _email("Olá, você pode confirmar a reunião? Obrigado"), _c(Category.IMPORTANT)
    )
    assert reply is not None
    assert reply.startswith("Olá")


def test_english_mail_gets_an_english_reply() -> None:
    reply = suggest_reply(
        _email("Hi, can you confirm the meeting? Thanks"), _c(Category.IMPORTANT)
    )
    assert reply is not None
    assert reply.startswith("Hi")


def test_reply_never_echoes_the_message() -> None:
    text = "Olá, você viu <script>x</script> ana@example.com?"
    for category in (Category.IMPORTANT, Category.BILLING, Category.OTHER):
        reply = suggest_reply(_email(text), _c(category))
        assert reply is not None
        assert "script" not in reply
        assert "@" not in reply


def test_an_llm_reply_wins_over_the_template() -> None:
    llm = Classification(Category.IMPORTANT, Priority.HIGH, "llm", reply="Combinado.")
    assert suggest_reply(_email("x"), llm) == "Combinado."
