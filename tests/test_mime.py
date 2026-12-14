from __future__ import annotations

import base64
from typing import Any

import pytest

from inboxsort import mime
from inboxsort.limits import Limits
from inboxsort.mime import parse_message
from tests.mail import multipart, raw


def test_plain_message_fields() -> None:
    email = parse_message(raw(subject="Fatura de março", body="Olá, segue."), "m1")
    assert email.id == "m1"
    assert email.subject == "Fatura de março"
    assert email.sender == "ana@example.com"
    assert email.sender_name == "Ana"
    assert email.text.strip() == "Olá, segue."
    assert email.defects == ()
    assert email.attachments == ()


def test_encoded_word_subject_is_decoded() -> None:
    subject = "=?utf-8?b?" + base64.b64encode("Cobrança vencida".encode()).decode() + "?="
    assert parse_message(raw(subject=subject), "m").subject == "Cobrança vencida"


def test_header_injection_through_encoded_word_is_flattened_and_flagged() -> None:
    email = parse_message(raw(subject="=?utf-8?q?Hi=0D=0ABcc=3A_x=40example=2Eorg?="), "m")
    assert "\n" not in email.subject
    assert "\r" not in email.subject
    assert email.subject == "Hi Bcc: x@example.org"
    assert "header-injection" in email.defects


def test_control_characters_are_removed_from_headers() -> None:
    email = parse_message(raw(subject="a\x1b[31mred\x07"), "m")
    assert email.subject == "a[31mred"


def test_unknown_charset_falls_back_and_is_flagged() -> None:
    email = parse_message(raw(body="caf\xe9", content_type='text/plain; charset="x-nope"'), "m")
    assert "bad-charset" in email.defects
    assert email.text.startswith("caf")


def test_bytes_to_bytes_codec_is_not_a_charset() -> None:
    email = parse_message(raw(body="eJw=", content_type='text/plain; charset="zlib_codec"'), "m")
    assert "bad-charset" in email.defects


def test_invalid_bytes_in_a_valid_charset_are_replaced() -> None:
    message = raw(body="x").replace(b"x\r\n", b"\xff\xfe ok\r\n")
    email = parse_message(message, "m")
    assert "ok" in email.text
    assert "�" in email.text


def test_bad_encoded_word_charset_keeps_raw_text() -> None:
    email = parse_message(raw(subject="=?x-nope?q?abc?="), "m")
    assert "abc" in email.subject


def test_html_only_body_becomes_text_without_scripts_and_links_are_collected() -> None:
    body = (
        "<html><head><style>p{color:red}</style><script>alert(1)</script></head>"
        '<body><p class="x">Pay <a href="https://pay.example.net/x?a=1">here</a>'
        " now &amp; then</p>"
        '<img src="http://tracker.example.org/p.gif"></body></html>'
    )
    email = parse_message(raw(body=body, content_type='text/html; charset="utf-8"'), "m")
    assert "alert" not in email.text
    assert "color" not in email.text
    assert "Pay here now & then" in " ".join(email.text.split())
    assert email.link_hosts == ("pay.example.net", "tracker.example.org")


def test_plain_text_is_preferred_and_links_found_in_it() -> None:
    message = multipart(
        [
            ('Content-Type: text/plain; charset="utf-8"', "see https://Docs.Example.com/a"),
            ('Content-Type: text/html; charset="utf-8"', "<p>html version</p>"),
        ],
        subtype="alternative",
    )
    email = parse_message(message, "m")
    assert "html version" not in email.text
    assert email.link_hosts == ("docs.example.com",)


def test_attachments_are_metadata_only() -> None:
    payload = base64.b64encode(b"MZ" + b"\x00" * 300).decode()
    message = multipart(
        [
            ('Content-Type: text/plain; charset="utf-8"', "see attached"),
            (
                "Content-Type: application/octet-stream\r\n"
                'Content-Disposition: attachment; filename="../../inv\x07oice.pdf.exe"\r\n'
                "Content-Transfer-Encoding: base64",
                payload,
            ),
        ]
    )
    email = parse_message(message, "m")
    assert len(email.attachments) == 1
    attachment = email.attachments[0]
    assert attachment.filename == "invoice.pdf.exe"
    assert attachment.content_type == "application/octet-stream"
    assert attachment.size > 0
    assert "MZ" not in email.text


def test_attachment_without_a_name() -> None:
    message = multipart(
        [("Content-Type: application/zip\r\nContent-Disposition: attachment", "UEsDBA==")]
    )
    assert parse_message(message, "m").attachments[0].filename == "unnamed"


def test_message_over_the_size_limit_is_truncated_and_flagged() -> None:
    limits = Limits(max_message_bytes=400)
    email = parse_message(raw(body="a" * 2000), "m", limits)
    assert "truncated" in email.defects
    assert len(email.text) < 400


def test_body_text_is_capped() -> None:
    limits = Limits(max_text_chars=50)
    email = parse_message(raw(body="word " * 100), "m", limits)
    assert 45 <= len(email.text) <= 50
    assert "text-capped" in email.defects


def test_too_many_parts_stops_the_walk() -> None:
    parts = [('Content-Type: text/plain; charset="utf-8"', f"part {n}") for n in range(15)]
    email = parse_message(multipart(parts), "m", Limits(max_parts=5))
    assert "too-many-parts" in email.defects
    assert "part 0" in email.text
    assert "part 10" not in email.text


def test_too_many_attachments_are_counted_up_to_the_limit() -> None:
    parts = [
        (
            "Content-Type: application/pdf\r\n"
            f'Content-Disposition: attachment; filename="f{n}.pdf"',
            "x",
        )
        for n in range(10)
    ]
    email = parse_message(multipart(parts), "m", Limits(max_attachments=3))
    assert len(email.attachments) == 3
    assert "too-many-attachments" in email.defects


def _nested(depth: int) -> bytes:
    inner = 'Content-Type: text/plain; charset="utf-8"\r\n\r\ndeep text'
    for level in range(depth):
        boundary = f"b{level}"
        inner = (
            f'Content-Type: multipart/mixed; boundary="{boundary}"\r\n\r\n'
            f"--{boundary}\r\n{inner}\r\n--{boundary}--"
        )
    return ("From: x@example.com\r\nSubject: deep\r\nMIME-Version: 1.0\r\n" + inner).encode()


def test_nesting_deeper_than_the_limit_is_not_walked() -> None:
    email = parse_message(_nested(12), "m", Limits(max_depth=5))
    assert "too-deep" in email.defects
    assert "deep text" not in email.text
    assert "deep text" in parse_message(_nested(3), "m").text


def test_attached_message_is_walked_as_a_part() -> None:
    inner = "Subject: inner\r\nContent-Type: text/plain\r\n\r\nforwarded words"
    message = multipart(
        [
            ('Content-Type: text/plain; charset="utf-8"', "top"),
            ("Content-Type: message/rfc822", inner),
        ]
    )
    assert "forwarded words" in parse_message(message, "m").text


def test_garbage_does_not_raise() -> None:
    email = parse_message(b"\x00\xff\xfe not an email at all \r\n\r\n\x00", "m")
    assert email.id == "m"
    assert email.sender == ""


def test_long_header_is_capped() -> None:
    email = parse_message(raw(subject="s" * 50_000), "m")
    assert len(email.subject) <= 998


def test_display_name_and_address_parsing() -> None:
    email = parse_message(raw(sender='"Bank <help@bank.example.com>" <x@example.net>'), "m")
    assert email.sender == "x@example.net"
    assert email.sender_name == "Bank <help@bank.example.com>"


def test_selected_headers_are_kept_lowercase() -> None:
    message = raw(headers={"List-Unsubscribe": "<mailto:u@example.com>", "X-Spam": "no"})
    headers = parse_message(message, "m").headers
    assert headers["list-unsubscribe"] == "<mailto:u@example.com>"
    assert "x-spam" not in headers


def test_link_hosts_are_capped_and_deduplicated() -> None:
    body = " ".join(f"https://h{n}.example.com/x https://h{n}.example.com/y" for n in range(80))
    hosts = parse_message(raw(body=body), "m", Limits(max_links=10)).link_hosts
    assert len(hosts) == 10
    assert len(set(hosts)) == 10


def test_base64_body_is_decoded() -> None:
    body = base64.b64encode("Boleto disponível".encode()).decode()
    email = parse_message(raw(body=body, encoding="base64"), "m")
    assert "Boleto disponível" in email.text


def test_stray_end_tags_and_other_text_types() -> None:
    message = multipart(
        [
            ('Content-Type: text/html; charset="utf-8"', "</script>visible</style> text"),
            ('Content-Type: text/calendar; charset="utf-8"', "BEGIN:VCALENDAR secret-invite"),
        ]
    )
    email = parse_message(message, "m")
    assert "visible" in email.text
    assert "secret-invite" not in email.text


def test_repr_hides_the_body_and_the_address() -> None:
    email = parse_message(raw(body="segredo", sender="ana@example.com"), "m1")
    assert "segredo" not in repr(email)
    assert "ana@" not in repr(email)
    assert "m1" in repr(email)


def test_charset_with_a_null_byte_is_a_bad_charset_not_a_crash() -> None:
    message = b'Content-Type: text/plain; charset="utf-8\x00"\r\n\r\nhello'
    email = parse_message(message, "m")
    assert "bad-charset" in email.defects
    assert "hello" in email.text


def _deep_boundaries(depth: int) -> bytes:
    head = "".join(
        f'Content-Type: multipart/mixed; boundary="b{n}"\r\n\r\n--b{n}\r\n' for n in range(depth)
    )
    tail = "".join(f"\r\n--b{n}--" for n in reversed(range(depth)))
    return ("Subject: deep\r\n" + head + "Content-Type: text/plain\r\n\r\nx" + tail).encode()


def test_nesting_that_overflows_the_stdlib_parser_is_not_a_crash() -> None:
    for message in (
        _deep_boundaries(3000),
        ("Subject: deep\r\n" + "Content-Type: message/rfc822\r\n\r\n" * 3000 + "x").encode(),
    ):
        email = parse_message(message, "m", Limits(max_parts=100_000))
        assert email.subject == "deep"
        assert "too-deep" in email.defects


def test_html_is_capped_before_the_html_parser_sees_it(monkeypatch: pytest.MonkeyPatch) -> None:
    fed: list[int] = []
    original = mime._HtmlText.feed

    def spy(self: mime._HtmlText, data: str) -> None:
        fed.append(len(data))
        original(self, data)

    monkeypatch.setattr(mime._HtmlText, "feed", spy)
    body = "<p>" + "<" * 50_000 + "</p>"
    parse_message(raw(body=body, content_type="text/html"), "m", Limits(max_text_chars=100))
    assert fed
    assert max(fed) <= 400


@pytest.mark.parametrize(
    "message",
    [
        b"From: a@example.com\r\nSubject: =?utf-8?b?a?=\r\n\r\nhi\r\n",
        b"From: a@example.com\r\nContent-Type: text/plain; charset=idna\r\n\r\nhi \xff\r\n",
        b"From: a@example.com\r\nContent-Type: text/plain; charset=undefined\r\n\r\nhi\r\n",
    ],
)
def test_hostile_encodings_never_raise(message: bytes) -> None:
    email = parse_message(message, "m")
    assert email.id == "m"
    assert {"bad-header", "bad-charset"} & set(email.defects)


def test_cuts_never_leave_half_a_word() -> None:
    email = parse_message(raw(body="aaa joao.silva@example.com"), "m", Limits(max_text_chars=14))
    assert email.text == "aaa"
    subject = "s " * 497 + "joao.silva@example.com"
    assert "joao" not in parse_message(raw(subject=subject), "m").subject
    assert parse_message(raw(body="z" * 40), "m", Limits(max_text_chars=10)).text == ""


def test_a_part_bomb_never_reaches_the_full_parser(monkeypatch: pytest.MonkeyPatch) -> None:
    def full_parser(*args: object, **kwargs: object) -> None:
        raise AssertionError("the full parser would build one object per part")

    monkeypatch.setattr(mime, "message_from_bytes", full_parser)
    parts = [('Content-Type: text/plain; charset="utf-8"', "x")] * 500
    email = parse_message(multipart(parts, subject="bomb"), "m", Limits(max_parts=100))
    assert email.subject == "bomb"
    assert "too-many-parts" in email.defects


def test_a_long_attachment_name_keeps_its_extension() -> None:
    long_name = "fatura" + "_" * 150 + ".exe"
    message = multipart(
        [
            (
                f"Content-Type: application/x-msdownload\r\nContent-Disposition: attachment; "
                f'filename="{long_name}"',
                "x",
            )
        ]
    )
    name = parse_message(message, "m").attachments[0].filename
    assert len(name) <= 100
    assert name.endswith(".exe")


def test_a_giant_header_block_is_capped_before_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[int] = []
    original = mime.message_from_bytes  # type: ignore[attr-defined]

    def spy(data: bytes, **kwargs: Any) -> Any:
        seen.append(len(data))
        return original(data, **kwargs)

    monkeypatch.setattr(mime, "message_from_bytes", spy)
    message = b"Subject: many\r\n" + b"X-A: b\r\n" * 150_000 + b"\r\nhello body\r\n"
    email = parse_message(message, "m")
    assert email.subject == "many"
    assert "hello body" in email.text
    assert "headers-capped" in email.defects
    assert seen[0] < 300 * 1024
