from __future__ import annotations

import pytest

from inboxsort.redact import redact


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("write to ana.souza+x@example.com now", "write to [email] now"),
        ("see https://pay.example.net/a?b=c ok", "see [link] ok"),
        ("www.example.org/promo", "[link]"),
        ("call (11) 99876-5432 today", "call [number] today"),
        ("CPF 123.456.789-09", "CPF [number]"),
        ("card 4111 1111 1111 1111", "card [number]"),
        ("order 2026 of 12 items", "order 2026 of 12 items"),
        ("Fatura de março", "Fatura de março"),
    ],
)
def test_redact(text: str, expected: str) -> None:
    assert redact(text) == expected
