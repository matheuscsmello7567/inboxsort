"""Builds synthetic raw messages for the tests. Only example.com / example.org addresses."""

from __future__ import annotations


def raw(
    *,
    subject: str = "Hello",
    sender: str = "Ana <ana@example.com>",
    body: str = "Hi there.",
    headers: dict[str, str] | None = None,
    content_type: str = 'text/plain; charset="utf-8"',
    encoding: str = "8bit",
) -> bytes:
    lines = [
        f"From: {sender}",
        "To: team@example.org",
        f"Subject: {subject}",
        "MIME-Version: 1.0",
        f"Content-Type: {content_type}",
        f"Content-Transfer-Encoding: {encoding}",
    ]
    lines += [f"{name}: {value}" for name, value in (headers or {}).items()]
    return ("\r\n".join(lines) + "\r\n\r\n" + body + "\r\n").encode("utf-8")


def multipart(
    parts: list[tuple[str, str]], *, subtype: str = "mixed", subject: str = "Hi"
) -> bytes:
    """Each part is (headers block, body)."""
    boundary = "BOUNDARY-test-1"
    out = [
        "From: bot@example.com",
        f"Subject: {subject}",
        "MIME-Version: 1.0",
        f'Content-Type: multipart/{subtype}; boundary="{boundary}"',
        "",
    ]
    for head, body in parts:
        out += [f"--{boundary}", head, "", body]
    out.append(f"--{boundary}--")
    return ("\r\n".join(out) + "\r\n").encode("utf-8")
