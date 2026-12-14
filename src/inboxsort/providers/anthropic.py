"""Anthropic Messages API adapter (https://docs.anthropic.com/en/api/messages)."""

from __future__ import annotations

from inboxsort.llm import LlmSettings
from inboxsort.ports import Completion, CompletionRequest, ProviderError, Transport
from inboxsort.providers.common import checked_json

API_VERSION = "2023-06-01"


class AnthropicProvider:
    def __init__(self, settings: LlmSettings, api_key: str, transport: Transport) -> None:
        self._settings = settings
        self._key = api_key
        self._transport = transport

    def __repr__(self) -> str:
        return f"AnthropicProvider(model={self._settings.model!r})"  # never the key

    def complete(self, request: CompletionRequest) -> Completion:
        settings = self._settings
        reply = self._transport.post_json(
            f"{settings.base_url}/v1/messages",
            {"x-api-key": self._key, "anthropic-version": API_VERSION},
            {
                "model": settings.model,
                "max_tokens": settings.max_output_tokens,
                "temperature": 0,
                "system": request.system,
                "messages": [{"role": "user", "content": request.user}],
            },
            settings.timeout_s,
        )
        data = checked_json(reply)
        blocks = data.get("content")
        if not isinstance(blocks, list):
            raise ProviderError("bad_response")
        texts = [b.get("text") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
        if not texts or not all(isinstance(text, str) for text in texts):
            raise ProviderError("bad_response")
        return Completion("".join(str(text) for text in texts))
