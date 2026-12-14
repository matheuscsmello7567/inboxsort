"""Every limit the parser enforces. A message is hostile input: each knob bounds CPU or memory."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Limits:
    max_message_bytes: int = 10 * 1024 * 1024
    max_header_chars: int = 998  # RFC 5322 line limit
    max_text_chars: int = 100_000
    max_parts: int = 100
    max_depth: int = 8
    max_attachments: int = 50
    max_links: int = 50
    max_messages: int = 10_000
    max_mbox_bytes: int = 512 * 1024 * 1024


DEFAULT_LIMITS = Limits()
