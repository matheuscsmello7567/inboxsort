"""Fake transports: record requests, answer from a script. No network."""

from __future__ import annotations

import json
from typing import Any

from inboxsort.ports import HttpReply, ProviderError


class FakeTransport:
    def __init__(self, *replies: HttpReply | ProviderError) -> None:
        self.replies = list(replies)
        self.calls: list[tuple[str, dict[str, str], dict[str, Any], float]] = []

    def post_json(
        self, url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float
    ) -> HttpReply:
        self.calls.append((url, headers, payload, timeout))
        reply = self.replies.pop(0) if self.replies else HttpReply(500, b"")
        if isinstance(reply, ProviderError):
            raise reply
        return reply


def anthropic_reply(text: str) -> HttpReply:
    return HttpReply(200, json.dumps({"content": [{"type": "text", "text": text}]}).encode())


def openai_reply(text: str) -> HttpReply:
    return HttpReply(200, json.dumps({"choices": [{"message": {"content": text}}]}).encode())
